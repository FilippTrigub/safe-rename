"""The versions to compare: how to start each one, and its environment."""

import pathlib

HERE = pathlib.Path(__file__).resolve().parent
BUILT = HERE.parent / ".cache" / "bench"
PYTHON = ["/usr/bin/python3", "-I", HERE / "renamer.py"]
NODE = ["/usr/bin/node", "--no-warnings", HERE / "renamer.js"]
HASHED = {"HASHED": "1"}

VERSIONS = {
    "rattle-default": ([BUILT / "rattle-default"], {}),
    "rattle": ([BUILT / "rattle"], {}),
    "c": ([BUILT / "c-gcc"], {}),
    "rust": ([BUILT / "rust"], {}),
    "javascript": (NODE, {}),
    "python": (PYTHON, {}),
    "c-hashed": ([BUILT / "c-hashed"], {}),
    "rust-hashed": ([BUILT / "rust-hashed"], {}),
    "javascript-hashed": (NODE, HASHED),
    "python-hashed": (PYTHON, HASHED),
}
