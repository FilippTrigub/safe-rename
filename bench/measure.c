// Runs a command with its output thrown away, and prints on standard error: the time from start to
// end, the processor time in the program and in Linux (all in microseconds), and the peak memory in
// KB. It is small and starts the command with vfork, so it adds little to any of them.
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdio.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static double micros(struct timeval time) { return time.tv_sec * 1e6 + time.tv_usec; }

int main(int argc, char **argv) {
    if (argc < 2) return 125;
    int nowhere = open("/dev/null", O_WRONLY | O_CLOEXEC);
    struct timespec start, end;
    clock_gettime(CLOCK_MONOTONIC, &start);
    pid_t child = vfork();
    if (child == 0) {
        dup2(nowhere, 1);
        execv(argv[1], argv + 1);
        _exit(126);
    }
    int status;
    struct rusage usage;
    if (child < 0 || wait4(child, &status, 0, &usage) < 0) return 125;
    clock_gettime(CLOCK_MONOTONIC, &end);
    fprintf(stderr, "%.1f %.0f %.0f %ld\n",
            (end.tv_sec - start.tv_sec) * 1e6 + (end.tv_nsec - start.tv_nsec) / 1e3,
            micros(usage.ru_utime), micros(usage.ru_stime), usage.ru_maxrss);
    return WIFEXITED(status) ? WEXITSTATUS(status) : 125;
}
