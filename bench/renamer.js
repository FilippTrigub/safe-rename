// The renamer in JavaScript, for Node 26 or later: the same steps, output and renames as
// ../renamer/src. With HASHED=1 in the environment it uses a Map. Otherwise it scans arrays from the
// start, as the proved planner does. For benchmarks only: it leaves out the long report if a step
// fails. Names are strings with one character for each byte ("latin1"), since not all are UTF-8.
"use strict";
const fs = require("node:fs");

const PREFIX = "renamer-tmp-";
const CANDIDATES = 8;
const RENAME_NOREPLACE = 1;
const ESCAPES = { "\t": "\\t", "\r": "\\r", "\n": "\\n", "'": "\\'", '"': '\\"', "\\": "\\\\" };

/** Finds the first position of a name in a list, or -1. */
class Scanned {
  constructor(names) {
    this.names = names;
  }
  find(name) {
    return this.names.indexOf(name);
  }
  findOther(name, but) {
    const at = this.names.indexOf(name);
    return at === but ? this.names.indexOf(name, but + 1) : at;
  }
}

/** The same with a Map of the first position, and one of the second. */
class Hashed {
  constructor(names) {
    this.first = new Map();
    this.second = new Map();
    names.forEach((name, at) => {
      if (!this.first.has(name)) this.first.set(name, at);
      else if (!this.second.has(name)) this.second.set(name, at);
    });
  }
  find(name) {
    return this.first.get(name) ?? -1;
  }
  findOther(name, but) {
    const at = this.find(name);
    return at === but ? (this.second.get(name) ?? -1) : at;
  }
}

const Index = process.env.HASHED ? Hashed : Scanned;

const isValid = (name) =>
  name.length >= 1 && name.length <= 255 && !name.includes("\0") && !name.includes("/") &&
  name !== "." && name !== "..";

const escaped = (character) =>
  ESCAPES[character] ?? "\\x" + character.charCodeAt(0).toString(16).padStart(2, "0");
const quoted = (name) => `"${name.replace(/[^ !#-&(-[\]-~]/g, escaped)}"`;
const renaming = ({ from, to }) => `${quoted(from)} -> ${quoted(to)}`;

class Refused extends Error {}

function plan(names, requests, candidates) {
  const ask = (at) => `request ${at + 1} (${renaming(requests[at])})`;
  const folder = new Index(names);
  names.forEach((name, i) => {
    if (!isValid(name)) {
      throw new Refused(`the folder lists ${quoted(name)}, which is not a valid name.`);
    }
    if (folder.find(name) < i) {
      throw new Refused(`the folder lists ${quoted(name)} twice. ` +
        "Another program may be changing it. Try again.");
    }
  });

  const sources = new Index(requests.map((request) => request.from));
  const targets = new Index(requests.map((request) => request.to));
  requests.forEach(({ from, to }, at) => {
    if (!isValid(from) || !isValid(to)) {
      throw new Refused(`${ask(at)} has an invalid name. A name has 1 to 255 bytes and no slash, ` +
        'and is not "." or "..".');
    }
    if (folder.find(from) < 0) {
      throw new Refused(`${ask(at)} renames a file that is not in the folder.`);
    }
    let other = sources.findOther(from, at);
    if (other >= 0) throw new Refused(`${ask(at)} and ${ask(other)} rename the same file.`);
    other = targets.findOther(to, at);
    if (other >= 0) throw new Refused(`${ask(at)} and ${ask(other)} ask for the same new name.`);
    const holder = folder.find(to);
    if (holder >= 0 && sources.find(to) < 0) {
      throw new Refused(`${ask(at)} would overwrite ${quoted(names[holder])}, ` +
        "which is in the folder and is not being renamed.");
    }
  });

  const temporary = candidates.find(
    (name) => isValid(name) && folder.find(name) < 0 && targets.find(name) < 0);
  if (!temporary) throw new Refused("none of the random temporary names is free. Try again.");

  const blockedBy = requests.map((request) => sources.find(request.to));
  const done = new Array(requests.length).fill(false);
  const steps = [];
  requests.forEach(({ from, to }, start) => {
    if (done[start] || from === to) return;
    const path = [start];
    let closed = false;
    for (let next = blockedBy[start]; next >= 0 && !done[next]; next = blockedBy[next]) {
      if (next === start) {
        closed = true;
        break;
      }
      path.push(next);
    }
    if (closed) steps.push({ from, to: temporary });
    for (let left = path.length - 1; left >= (closed ? 1 : 0); left--) steps.push(requests[path[left]]);
    if (closed) steps.push({ from: temporary, to });
    for (const at of path) done[at] = true;
  });
  return steps;
}

function write(descriptor, text) {
  let data = Buffer.from(text);
  while (data.length) data = data.subarray(fs.writeSync(descriptor, data));
}

function main() {
  // process.argv would lose the bytes of names that are not UTF-8.
  const all = fs.readFileSync("/proc/self/cmdline", "latin1").split("\0").slice(0, -1);
  // The parts of a split string refer to the whole, which makes comparing slow. Real copies don't.
  const rest = all.slice(process.execArgv.length + 2)
    .map((name) => Buffer.from(name, "latin1").toString("latin1"));
  const apply = rest[0] === "--apply";
  if (apply) rest.shift();
  const path = Buffer.from(rest.shift() ?? "", "latin1");
  if (!rest.length || rest.length % 2) {
    write(2, "Usage: renamer [--apply] FOLDER FROM TO [FROM TO]...\n");
    return 2;
  }
  const requests = [];
  for (let i = 0; i < rest.length; i += 2) requests.push({ from: rest[i], to: rest[i + 1] });
  const folder = fs.openSync(path, fs.constants.O_RDONLY | fs.constants.O_DIRECTORY);
  const names = fs.readdirSync(path, "latin1");
  const { randomBytes } = require("node:crypto");
  const candidates = Array.from({ length: CANDIDATES }, () => PREFIX + randomBytes(8).toString("hex"));

  const leftovers = names.filter((name) => name.startsWith(PREFIX));
  if (leftovers.length) {
    write(2, "Note: an earlier run that was interrupted may have left these temporary names:\n" +
      leftovers.map((name) => `  ${quoted(name)}\n`).join(""));
  }
  let steps;
  try {
    steps = plan(names, requests, candidates);
  } catch (why) {
    if (!(why instanceof Refused)) throw why;
    write(2, `Refused: ${why.message}\nNothing has been renamed.\n`);
    return 1;
  }

  const count = steps.length;
  let text = !count ? "Nothing to do: every file already has the requested name.\n"
    : count === 1 ? "Plan with 1 step:\n" : `Plan with ${count} steps:\n`;
  steps.forEach((step, at) => { text += `${at + 1}. ${renaming(step)}\n`; });
  if (!apply) text += "Dry run: nothing has been renamed.\n";
  write(1, text);
  if (!apply || !count) return 0;

  // Node has no function of its own for a rename that never overwrites.
  const { renameat2 } = require("node:ffi").dlopen(null, {
    renameat2: { arguments: ["int32", "buffer", "int32", "buffer", "uint32"], return: "int32" },
  }).functions;
  const terminated = (name) => Buffer.from(name + "\0", "latin1");
  for (const [at, step] of steps.entries()) {
    write(1, `Step ${at + 1} of ${count}: ${renaming(step)}\n`);
    if (renameat2(folder, terminated(step.from), folder, terminated(step.to), RENAME_NOREPLACE)) {
      write(2, `Error: step ${at + 1} failed\n`);
      return at ? 3 : 2;
    }
  }
  write(1, count === 1 ? "Done: 1 rename.\n" : `Done: ${count} renames.\n`);
  return 0;
}

process.exitCode = main();
