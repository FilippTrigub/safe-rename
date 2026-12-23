// The renamer in C: the same steps, output and system calls as ../renamer/src.
// Without HASHED it looks names up as the proved planner does, by scanning a list from the start.
// With -DHASHED it uses a hash table. For benchmarks only: it leaves out the long report that the
// tool prints if a step fails, and exits when memory runs out.

#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/fs.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/random.h>
#include <sys/syscall.h>
#include <unistd.h>

#define NONE SIZE_MAX
#define PREFIX "renamer-tmp-"
#define CANDIDATES 8
#define BUFFER_BYTES 32768

typedef struct { char *bytes; size_t length; } Name;
typedef struct { Name from, to; } Pair;
typedef struct { char *bytes; size_t length, room; } Text;
typedef struct { Name *items; size_t count, room; } Names;

static void *checked(void *memory) {
    if (!memory) { perror("memory"); exit(2); }
    return memory;
}

static Name copy(const char *bytes, size_t length) {
    Name name = {checked(malloc(length + 1)), length};
    memcpy(name.bytes, bytes, length);
    name.bytes[length] = 0;
    return name;
}

static void add_bytes(Text *text, const char *bytes, size_t length) {
    if (text->room - text->length < length) {
        text->room = text->room * 2 + length;
        text->bytes = checked(realloc(text->bytes, text->room));
    }
    memcpy(text->bytes + text->length, bytes, length);
    text->length += length;
}

__attribute__((format(printf, 2, 3))) static void add(Text *text, const char *format, ...) {
    char line[256];
    va_list values;
    va_start(values, format);
    int length = vsnprintf(line, sizeof line, format, values);
    va_end(values);
    add_bytes(text, line, (size_t)length);
}

static void add_quoted(Text *text, Name name) {
    add_bytes(text, "\"", 1);
    for (size_t i = 0; i < name.length; i++) {
        unsigned char byte = (unsigned char)name.bytes[i];
        switch (byte) {
        case '\t': add_bytes(text, "\\t", 2); break;
        case '\r': add_bytes(text, "\\r", 2); break;
        case '\n': add_bytes(text, "\\n", 2); break;
        case '\'': add_bytes(text, "\\'", 2); break;
        case '"': add_bytes(text, "\\\"", 2); break;
        case '\\': add_bytes(text, "\\\\", 2); break;
        default:
            if (byte >= 0x20 && byte < 0x7f) add_bytes(text, name.bytes + i, 1);
            else add(text, "\\x%02x", byte);
        }
    }
    add_bytes(text, "\"", 1);
}

static void add_renaming(Text *text, Name from, Name to) {
    add_quoted(text, from);
    add_bytes(text, " -> ", 4);
    add_quoted(text, to);
}

static void write_text(int descriptor, const Text *text) {
    size_t done = 0;
    while (done < text->length) {
        ssize_t count = write(descriptor, text->bytes + done, text->length - done);
        if (count < 0 && errno == EINTR) continue;
        if (count <= 0) exit(2);
        done += (size_t)count;
    }
}

static bool same(Name one, Name other) {
    return one.length == other.length && memcmp(one.bytes, other.bytes, one.length) == 0;
}

static bool is_valid(Name name) {
    if (name.length < 1 || name.length > 255 || memchr(name.bytes, 0, name.length)
        || memchr(name.bytes, '/', name.length)) return false;
    return !same(name, (Name){".", 1}) && !same(name, (Name){"..", 2});
}

// Finds the first position of a name in a list whose entries are `stride` bytes apart, other than
// the position `except`.
typedef struct {
    const char *first;
    size_t stride, count;
#ifdef HASHED
    size_t *slots, mask, *next;
#endif
} Index;

static Name name_at(const Index *index, size_t at) {
    return *(const Name *)(const void *)(index->first + at * index->stride);
}

#ifdef HASHED
static size_t hash(Name name) {  // FNV-1a
    uint64_t value = 0xcbf29ce484222325;
    for (size_t i = 0; i < name.length; i++)
        value = (value ^ (unsigned char)name.bytes[i]) * 0x100000001b3;
    return (size_t)(value ^ value >> 32);
}

static size_t *slot_of(const Index *index, Name name) {
    size_t slot = hash(name) & index->mask;
    while (index->slots[slot] != NONE && !same(name_at(index, index->slots[slot]), name))
        slot = (slot + 1) & index->mask;
    return &index->slots[slot];
}

static Index make_index(const void *first, size_t stride, size_t count) {
    size_t size = 16;
    while (size < count * 2) size *= 2;
    Index index = {first, stride, count, checked(malloc(size * sizeof(size_t))), size - 1,
                   checked(malloc((count + 1) * sizeof(size_t)))};
    memset(index.slots, 0xff, size * sizeof(size_t));
    for (size_t at = count; at-- > 0;) {  // Backwards, so that the slot ends with the first one.
        size_t *slot = slot_of(&index, name_at(&index, at));
        index.next[at] = *slot;
        *slot = at;
    }
    return index;
}

static size_t find_other(const Index *index, Name name, size_t except) {
    size_t at = *slot_of(index, name);
    return at != NONE && at == except ? index->next[at] : at;
}
#else
static Index make_index(const void *first, size_t stride, size_t count) {
    return (Index){first, stride, count};
}

static size_t find_other(const Index *index, Name name, size_t except) {
    for (size_t at = 0; at < index->count; at++)
        if (at != except && same(name_at(index, at), name)) return at;
    return NONE;
}
#endif

static size_t find(const Index *index, Name name) { return find_other(index, name, NONE); }

typedef struct { Pair *items; size_t count; } Steps;

static void add_request(Text *text, const Pair *requests, size_t at) {
    add(text, "request %zu (", at + 1);
    add_renaming(text, requests[at].from, requests[at].to);
    add_bytes(text, ")", 1);
}

// Fills in the steps, or adds the reason for a refusal to `why`.
static bool plan(const Names *names, const Pair *requests, size_t count, const Name *candidates,
                 Steps *steps, Text *why) {
    Index folder = make_index(names->items, sizeof(Name), names->count);
    for (size_t i = 0; i < names->count; i++) {
        if (!is_valid(names->items[i])) {
            add(why, "the folder lists ");
            add_quoted(why, names->items[i]);
            add(why, ", which is not a valid name.");
            return false;
        }
        if (find(&folder, names->items[i]) < i) {
            add(why, "the folder lists ");
            add_quoted(why, names->items[i]);
            add(why, " twice. Another program may be changing it. Try again.");
            return false;
        }
    }

    Index sources = make_index(&requests->from, sizeof(Pair), count);
    Index targets = make_index(&requests->to, sizeof(Pair), count);
    for (size_t at = 0; at < count; at++) {
        Name from = requests[at].from, to = requests[at].to;
        size_t other;
        if (!is_valid(from) || !is_valid(to)) {
            add_request(why, requests, at);
            add(why, " has an invalid name. A name has 1 to 255 bytes and no slash, "
                     "and is not \".\" or \"..\".");
            return false;
        }
        if (find(&folder, from) == NONE) {
            add_request(why, requests, at);
            add(why, " renames a file that is not in the folder.");
            return false;
        }
        if ((other = find_other(&sources, from, at)) != NONE) {
            add_request(why, requests, at);
            add(why, " and ");
            add_request(why, requests, other);
            add(why, " rename the same file.");
            return false;
        }
        if ((other = find_other(&targets, to, at)) != NONE) {
            add_request(why, requests, at);
            add(why, " and ");
            add_request(why, requests, other);
            add(why, " ask for the same new name.");
            return false;
        }
        size_t holder = find(&folder, to);
        if (holder != NONE && find(&sources, to) == NONE) {
            add_request(why, requests, at);
            add(why, " would overwrite ");
            add_quoted(why, names->items[holder]);
            add(why, ", which is in the folder and is not being renamed.");
            return false;
        }
    }

    const Name *temporary = NULL;
    for (size_t i = 0; i < CANDIDATES && !temporary; i++)
        if (is_valid(candidates[i]) && find(&folder, candidates[i]) == NONE
            && find(&targets, candidates[i]) == NONE) temporary = &candidates[i];
    if (!temporary) {
        add(why, "none of the random temporary names is free. Try again.");
        return false;
    }

    size_t *blocked_by = checked(malloc(count * sizeof *blocked_by));
    for (size_t at = 0; at < count; at++) blocked_by[at] = find(&sources, requests[at].to);
    bool *done = checked(calloc(count, 1));
    size_t *path = checked(malloc(count * sizeof *path));
    // A cycle has at least two requests and needs one step more.
    steps->items = checked(malloc((count + count / 2) * sizeof(Pair)));
    for (size_t start = 0; start < count; start++) {
        if (done[start] || same(requests[start].from, requests[start].to)) continue;
        size_t length = 0, last = start;
        bool closed = false;
        for (;;) {
            path[length++] = last;
            size_t blocker = blocked_by[last];
            if (blocker == NONE || done[blocker]) break;
            if (blocker == start) { closed = true; break; }
            last = blocker;
        }
        if (closed) steps->items[steps->count++] = (Pair){requests[start].from, *temporary};
        for (size_t left = length; left > (closed ? 1 : 0);)
            steps->items[steps->count++] = requests[path[--left]];
        if (closed) steps->items[steps->count++] = (Pair){*temporary, requests[start].to};
        for (size_t i = 0; i < length; i++) done[path[i]] = true;
    }
    return true;
}

static Names names_in(int folder) {
    Names names = {0};
    static char buffer[BUFFER_BYTES] __attribute__((aligned(8)));
    for (;;) {
        long count = syscall(SYS_getdents64, folder, buffer, BUFFER_BYTES);
        if (count < 0) { perror("can't list the folder"); exit(2); }
        if (count == 0) return names;
        for (long at = 0; at < count;) {
            uint16_t size;
            memcpy(&size, buffer + at + 16, sizeof size);
            const char *name = buffer + at + 19;
            at += size;
            if (!strcmp(name, ".") || !strcmp(name, "..")) continue;
            if (names.count == names.room) {
                names.room = names.room ? names.room * 2 : 4;
                names.items = checked(realloc(names.items, names.room * sizeof(Name)));
            }
            names.items[names.count++] = copy(name, strlen(name));
        }
    }
}

int main(int argc, char **argv) {
    int at = 1;
    bool apply = argc > 1 && !strcmp(argv[1], "--apply");
    if (apply) at++;
    if (argc - at < 3 || (argc - at) % 2 == 0) {
        fputs("Usage: renamer [--apply] FOLDER FROM TO [FROM TO]...\n", stderr);
        return 2;
    }
    const char *path = argv[at++];
    size_t count = (size_t)(argc - at) / 2;
    Pair *requests = checked(malloc(count * sizeof *requests));
    for (size_t i = 0; i < count; i++) {
        const char *from = argv[at++], *to = argv[at++];
        requests[i] = (Pair){copy(from, strlen(from)), copy(to, strlen(to))};
    }

    int folder = open(path, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (folder < 0) { perror("can't open the folder"); return 2; }
    Names names = names_in(folder);
    Name candidates[CANDIDATES];
    for (int i = 0; i < CANDIDATES; i++) {
        uint64_t number;
        char name[32];
        if (getrandom(&number, sizeof number, 0) != sizeof number) { perror("getrandom"); return 2; }
        int length = snprintf(name, sizeof name, PREFIX "%016llx", (unsigned long long)number);
        candidates[i] = copy(name, (size_t)length);
    }

    Text leftovers = {0};
    for (size_t i = 0; i < names.count; i++) {
        if (strncmp(names.items[i].bytes, PREFIX, strlen(PREFIX))) continue;
        if (!leftovers.length)
            add(&leftovers, "Note: an earlier run that was interrupted may have left these "
                            "temporary names:\n");
        add_bytes(&leftovers, "  ", 2);
        add_quoted(&leftovers, names.items[i]);
        add_bytes(&leftovers, "\n", 1);
    }
    write_text(STDERR_FILENO, &leftovers);

    Steps steps = {0};
    Text why = {0}, text = {0};
    if (!plan(&names, requests, count, candidates, &steps, &why)) {
        add(&text, "Refused: ");
        add_bytes(&text, why.bytes, why.length);
        add(&text, "\nNothing has been renamed.\n");
        write_text(STDERR_FILENO, &text);
        return 1;
    }

    if (!steps.count) add(&text, "Nothing to do: every file already has the requested name.\n");
    else if (steps.count == 1) add(&text, "Plan with 1 step:\n");
    else add(&text, "Plan with %zu steps:\n", steps.count);
    for (size_t i = 0; i < steps.count; i++) {
        add(&text, "%zu. ", i + 1);
        add_renaming(&text, steps.items[i].from, steps.items[i].to);
        add_bytes(&text, "\n", 1);
    }
    if (!apply) add(&text, "Dry run: nothing has been renamed.\n");
    write_text(STDOUT_FILENO, &text);
    if (!apply || !steps.count) return 0;

    for (size_t i = 0; i < steps.count; i++) {
        Pair step = steps.items[i];
        text.length = 0;
        add(&text, "Step %zu of %zu: ", i + 1, steps.count);
        add_renaming(&text, step.from, step.to);
        add_bytes(&text, "\n", 1);
        write_text(STDOUT_FILENO, &text);
        if (syscall(SYS_renameat2, folder, step.from.bytes, folder, step.to.bytes,
                    RENAME_NOREPLACE)) {
            fprintf(stderr, "Error: step %zu failed: %s\n", i + 1, strerror(errno));
            return i ? 3 : 2;
        }
    }
    text.length = 0;
    if (steps.count == 1) add(&text, "Done: 1 rename.\n");
    else add(&text, "Done: %zu renames.\n", steps.count);
    write_text(STDOUT_FILENO, &text);
    return 0;
}
