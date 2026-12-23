//! The renamer in Rust: the same steps, output and system calls as ../renamer/src.
//! Without `--cfg hashed` it looks names up as the proved planner does, by scanning a list from the
//! start. With it, it uses the standard hash map. For benchmarks only: it leaves out the long
//! report that the tool prints if a step fails.

use std::ffi::{CString, c_char, c_int, c_long, c_uint, c_void};
use std::fmt::Write as _;
use std::fs::{File, OpenOptions};
use std::io::{self, Write as _};
use std::os::fd::AsRawFd;
use std::os::unix::ffi::OsStringExt;
use std::os::unix::fs::OpenOptionsExt;
use std::process::ExitCode;

const O_DIRECTORY: c_int = 0o200000;
const RENAME_NOREPLACE: c_uint = 1;
const SYS_GETDENTS64: c_long = 217;
const SYS_RENAMEAT2: c_long = 316;
const PREFIX: &str = "renamer-tmp-";
const CANDIDATES: usize = 8;
const BUFFER_BYTES: usize = 32768;

// The standard library links the C library anyway.
unsafe extern "C" {
    fn syscall(number: c_long, ...) -> c_long;
    fn getrandom(buffer: *mut c_void, length: usize, flags: c_uint) -> isize;
}

type Name = Vec<u8>;

struct Pair {
    from: Name,
    to: Name,
}

#[cfg(not(hashed))]
mod index {
    /// Finds the first position of a name in a list.
    pub struct Index<'a, T, F: Fn(&'a T) -> &'a [u8]>(&'a [T], F);

    impl<'a, T, F: Fn(&'a T) -> &'a [u8]> Index<'a, T, F> {
        pub fn new(items: &'a [T], name: F) -> Self {
            Index(items, name)
        }
        pub fn find(&self, name: &[u8]) -> Option<usize> {
            self.0.iter().position(|item| (self.1)(item) == name)
        }
        pub fn find_other(&self, name: &[u8], except: usize) -> Option<usize> {
            self.0.iter().enumerate().position(|(at, item)| at != except && (self.1)(item) == name)
        }
    }
}

#[cfg(hashed)]
mod index {
    use std::collections::HashMap;
    use std::marker::PhantomData;

    /// The first and second position of each name in a list.
    pub struct Index<'a, T, F>(HashMap<&'a [u8], (usize, Option<usize>)>, PhantomData<(&'a T, F)>);

    impl<'a, T, F: Fn(&'a T) -> &'a [u8]> Index<'a, T, F> {
        pub fn new(items: &'a [T], name: F) -> Self {
            let mut map = HashMap::with_capacity(items.len());
            for (at, item) in items.iter().enumerate() {
                map.entry(name(item))
                    .and_modify(|(_, second): &mut (usize, Option<usize>)| {
                        second.get_or_insert(at);
                    })
                    .or_insert((at, None));
            }
            Index(map, PhantomData)
        }
        pub fn find(&self, name: &[u8]) -> Option<usize> {
            self.0.get(name).map(|&(first, _)| first)
        }
        pub fn find_other(&self, name: &[u8], except: usize) -> Option<usize> {
            let &(first, second) = self.0.get(name)?;
            if first == except { second } else { Some(first) }
        }
    }
}

use index::Index;

fn is_valid(name: &[u8]) -> bool {
    (1..=255).contains(&name.len())
        && !name.contains(&0)
        && !name.contains(&b'/')
        && name != b"."
        && name != b".."
}

fn quoted(name: &[u8]) -> String {
    format!("\"{}\"", name.escape_ascii())
}

fn renaming(pair: &Pair) -> String {
    format!("{} -> {}", quoted(&pair.from), quoted(&pair.to))
}

fn plan(names: &[Name], requests: &[Pair], candidates: &[Name]) -> Result<Vec<Pair>, String> {
    let ask = |at: usize| format!("request {} ({})", at + 1, renaming(&requests[at]));
    let folder = Index::new(names, |name: &Name| name.as_slice());
    for (i, name) in names.iter().enumerate() {
        if !is_valid(name) {
            return Err(format!("the folder lists {}, which is not a valid name.", quoted(name)));
        }
        if folder.find(name).is_some_and(|first| first < i) {
            return Err(format!(
                "the folder lists {} twice. Another program may be changing it. Try again.",
                quoted(name)
            ));
        }
    }

    let sources = Index::new(requests, |request: &Pair| request.from.as_slice());
    let targets = Index::new(requests, |request: &Pair| request.to.as_slice());
    for (at, request) in requests.iter().enumerate() {
        if !is_valid(&request.from) || !is_valid(&request.to) {
            return Err(format!(
                "{} has an invalid name. A name has 1 to 255 bytes and no slash, and is not \".\" or \"..\".",
                ask(at)
            ));
        }
        if folder.find(&request.from).is_none() {
            return Err(format!("{} renames a file that is not in the folder.", ask(at)));
        }
        if let Some(other) = sources.find_other(&request.from, at) {
            return Err(format!("{} and {} rename the same file.", ask(at), ask(other)));
        }
        if let Some(other) = targets.find_other(&request.to, at) {
            return Err(format!("{} and {} ask for the same new name.", ask(at), ask(other)));
        }
        if let Some(holder) = folder.find(&request.to) {
            if sources.find(&request.to).is_none() {
                return Err(format!(
                    "{} would overwrite {}, which is in the folder and is not being renamed.",
                    ask(at),
                    quoted(&names[holder])
                ));
            }
        }
    }

    let temporary = candidates
        .iter()
        .find(|name| is_valid(name) && folder.find(name).is_none() && targets.find(name).is_none())
        .ok_or("none of the random temporary names is free. Try again.")?;

    let blocked_by: Vec<_> = requests.iter().map(|request| sources.find(&request.to)).collect();
    let mut done = vec![false; requests.len()];
    let mut steps = Vec::new();
    for (start, first) in requests.iter().enumerate() {
        if done[start] || first.from == first.to {
            continue;
        }
        let mut path = vec![start];
        let mut last = start;
        let mut closed = false;
        while let Some(blocker) = blocked_by[last] {
            if done[blocker] {
                break;
            }
            if blocker == start {
                closed = true;
                break;
            }
            path.push(blocker);
            last = blocker;
        }
        if closed {
            steps.push(Pair { from: first.from.clone(), to: temporary.clone() });
        }
        for &at in path[usize::from(closed)..].iter().rev() {
            steps.push(Pair { from: requests[at].from.clone(), to: requests[at].to.clone() });
        }
        if closed {
            steps.push(Pair { from: temporary.clone(), to: first.to.clone() });
        }
        for at in path {
            done[at] = true;
        }
    }
    Ok(steps)
}

fn names_in(folder: &File) -> io::Result<Vec<Name>> {
    let mut buffer = [0u8; BUFFER_BYTES];
    let mut names = Vec::new();
    loop {
        // SAFETY: Linux writes at most BUFFER_BYTES bytes to the buffer.
        let count = unsafe {
            syscall(SYS_GETDENTS64, folder.as_raw_fd(), buffer.as_mut_ptr(), BUFFER_BYTES)
        };
        let count = usize::try_from(count).map_err(|_| io::Error::last_os_error())?;
        if count == 0 {
            return Ok(names);
        }
        let mut entries = &buffer[..count];
        while !entries.is_empty() {
            let size = usize::from(u16::from_le_bytes([entries[16], entries[17]]));
            let text = &entries[19..size];
            let name = &text[..text.iter().position(|&byte| byte == 0).expect("an end")];
            if name != b"." && name != b".." {
                names.push(name.to_vec());
            }
            entries = &entries[size..];
        }
    }
}

fn rename_if_free(folder: &File, step: &Pair) -> io::Result<()> {
    let from = CString::new(step.from.as_slice())?;
    let to = CString::new(step.to.as_slice())?;
    let folder = folder.as_raw_fd();
    let (from, to): (*const c_char, *const c_char) = (from.as_ptr(), to.as_ptr());
    // SAFETY: both names end with a zero and live until the call returns.
    match unsafe { syscall(SYS_RENAMEAT2, folder, from, folder, to, RENAME_NOREPLACE) } {
        0 => Ok(()),
        _ => Err(io::Error::last_os_error()),
    }
}

fn candidates() -> io::Result<Vec<Name>> {
    (0..CANDIDATES)
        .map(|_| {
            let mut bytes = [0u8; 8];
            // SAFETY: Linux writes at most 8 bytes to the 8 bytes.
            if unsafe { getrandom(bytes.as_mut_ptr().cast(), 8, 0) } != 8 {
                return Err(io::Error::last_os_error());
            }
            Ok(format!("{PREFIX}{:016x}", u64::from_le_bytes(bytes)).into_bytes())
        })
        .collect()
}

/// Writes without the line buffer of `io::stdout()`, as the tool does.
fn print(mut output: &File, text: &str) -> io::Result<()> {
    output.write_all(text.as_bytes())
}

fn run() -> io::Result<ExitCode> {
    let mut arguments = std::env::args_os().skip(1).map(OsStringExt::into_vec).peekable();
    let apply = arguments.next_if(|first| first == b"--apply").is_some();
    let folder = arguments.next();
    let mut requests = Vec::new();
    while let Some(from) = arguments.next() {
        let to = arguments.next().ok_or(io::Error::other("the number of names is odd"))?;
        requests.push(Pair { from, to });
    }
    let Some(folder) = folder.filter(|_| !requests.is_empty()) else {
        return Err(io::Error::other("Usage: renamer [--apply] FOLDER FROM TO [FROM TO]..."));
    };
    let folder = OpenOptions::new()
        .read(true)
        .custom_flags(O_DIRECTORY)
        .open(std::ffi::OsString::from_vec(folder))?;
    let output = File::from(std::os::fd::AsFd::as_fd(&io::stdout()).try_clone_to_owned()?);
    let names = names_in(&folder)?;
    let candidates = candidates()?;

    let mut leftovers = String::new();
    for name in names.iter().filter(|name| name.starts_with(PREFIX.as_bytes())) {
        leftovers.push_str(&format!("  {}\n", quoted(name)));
    }
    if !leftovers.is_empty() {
        eprint!("Note: an earlier run that was interrupted may have left these temporary names:\n{leftovers}");
    }

    let steps = match plan(&names, &requests, &candidates) {
        Ok(steps) => steps,
        Err(why) => {
            eprint!("Refused: {why}\nNothing has been renamed.\n");
            return Ok(ExitCode::from(1));
        }
    };
    let mut text = match steps.len() {
        0 => String::from("Nothing to do: every file already has the requested name.\n"),
        1 => String::from("Plan with 1 step:\n"),
        count => format!("Plan with {count} steps:\n"),
    };
    for (at, step) in steps.iter().enumerate() {
        writeln!(text, "{}. {}", at + 1, renaming(step)).expect("a string takes any text");
    }
    if !apply {
        text.push_str("Dry run: nothing has been renamed.\n");
    }
    print(&output, &text)?;
    if !apply || steps.is_empty() {
        return Ok(ExitCode::SUCCESS);
    }
    for (at, step) in steps.iter().enumerate() {
        print(&output, &format!("Step {} of {}: {}\n", at + 1, steps.len(), renaming(step)))?;
        if let Err(error) = rename_if_free(&folder, step) {
            eprintln!("Error: step {} failed: {error}", at + 1);
            return Ok(ExitCode::from(if at == 0 { 2 } else { 3 }));
        }
    }
    match steps.len() {
        1 => print(&output, "Done: 1 rename.\n")?,
        count => print(&output, &format!("Done: {count} renames.\n"))?,
    }
    Ok(ExitCode::SUCCESS)
}

fn main() -> ExitCode {
    run().unwrap_or_else(|error| {
        eprintln!("Error: {error}");
        ExitCode::from(2)
    })
}
