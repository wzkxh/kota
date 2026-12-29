# [Kota](LANGUAGE.md) - a small language compiled to Windows .exe

<img src="private_docs/cat_head_256x256.png" width="256"/>

```
kota.py program.ko           # -> program.exe
kota.py program.ko -o p.exe  # -> p.exe
kota.py -e program.ko        # compile, run the .exe, delete it (Windows); -e -k keeps the .exe
kota.py -c "print 1+2"       # compile the text, run & delete .exe; -c … -k keeps yyyymmdd_HHMMSS.exe
kota.py -e prog.ko -- a b c  # what follows '--' are the program's arguments (\90), also with -c
kota.py -n +b -dDEBUG=2 p.ko # switches -𝘹 off, +𝘹 on; -d: a preprocessor variable

options:
  -h, --help           show this help message and exit
  -o, --output OUTPUT  the name of the .exe
  -e, --execute        compile, run the .exe, delete it (the exit code is the one of the program)
  -k, --keep           with -e or -c: do not delete the .exe
  -c, --command TEXT   Kota source text instead of a file: compile, run, delete (like python -c)
  -v, --version        show program's version number and exit
  -i, +i               -i: off, +i: on (check variables that may be not initialized [+])
  -b, +b               -b: off, +b: on (check string/array bounds [+])
  -n, +n               -n: off, +n: on (check too big numbers/int overflow [+])
  -a, +a               -a: off, +a: on (check asserts [+])
  -w, +w               -w: off, +w: on (warn about unused values [-])
  -r, +r               -r: off, +r: on (floating-point round half up [-])
  -m, +m               -m: off, +m: on (debug heap/print memory allocations [-])
  -d, --define V[=X]   define the preprocessor variable V (as '1', or as the str X)

rt.py                # on Windows: compiles and RUNS every test
rt.py -k closure -v  # subset, verbose
rt.py --emu          # Linux/macOS: run tests in an emulator (pip install unicorn pefile)
```

- `kota.py`: the compiler (comment stripper, lexer, parser, type checker, x86-64 codegen, PE writer)
- `LANGUAGE.md`: the language as its user sees it (short and exact)
- `IMPLEMENTATION.txt`: the internals worth knowing: decisions, reasons, memory layouts, algorithms,
  known issues; completes LANGUAGE.md
- `LIBRARY.txt`: the runtime routines as readable C code (keep in sync with `kota.py` and
  `tools/*.asm`)
- `NOTES.md`: how the code works, rules for the files (mainly for Claude)
- `RELEASE_NOTES.md`: what changed in each version (a list), newest first
- `PLANS.md`: the owner's list of plans
- `tests/`: the test programs, only `.ko` files; `erNNN_*.ko` must not compile
- `tests/results/`: what a test must give: `NAME.expected` (stdout, default `ok.expected`),
  `NAME.exit`, `NAME.warn`, `erNNN_NAME.error` (text of the error)
- `rt.py`: test runner (run tests)
- `performance/`: some benchmarks vs Python 3.3; 5x to 16x faster
- `kota.vim`: Vim syntax for Kota
- `kota.ico`, `kota.reg`: the icon of the `.ko` files and the Windows registry entries that make a
  double click run a program: `.ko` files get the icon `kota.ico` and are opened with
  `py.exe kota.py "%1"` (compile, as with `kota.py program.ko`). The paths in `kota.reg` are
  `C:\BIN\kota.ico` and `C:\BIN\kota.py`: edit them if the files are elsewhere, then double click
  `kota.reg` (it changes only the current user's keys, `HKEY_CURRENT_USER\Software\Classes`).
- `tools/emu.py`: Unicorn-based `.exe` emulator used for checking without Windows
- `tools/float_rt.asm`, `tools/time_rt.asm`, `tools/int_rt.asm`, `tools/dict_rt.asm`,
  `tools/file_rt.asm`,
  `tools/build_float_rt.py`: source of the float, time, integer, dictionary and file runtime machine code
  embedded in `kota.py`; the script rebuilds it (dev only, needs `keystone-engine`)
- `tools/test_keys.py`: test of `<<1` `<<_1` on a fake console
- `tools/test_cli.py`: test of the command line options `-e -k -c`, the switches and `-d` with the
  emulator in place of Windows (dev only)
- `tools/fuzz_float.py`, `tools/fuzz_time.py`, `tools/fuzz_prime.py`: fuzz tests of the float,
  time-format and prime routines in Unicorn against Python (dev only)

## Resuming work in a new Claude chat
Upload this folder (or the zip) and write, for example:

> We continue the Kota compiler. Read NOTES.md, LANGUAGE.md, IMPLEMENTATION.txt and RELEASE_NOTES.md
> first, then let's work on: \<what you want\>. At the end update the docs, run the tests
> (`python rt.py --emu`), and give me a new zip.

After that, run `python rt.py` on Windows and send Claude the failing output (use `-v`).

