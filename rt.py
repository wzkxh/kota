#!/usr/bin/env python3
"""
rt.py (run tests) - compile every tests/*.ko, run the program, compare with expectations.

    python rt.py              run everything (on Windows: really runs the .exe files)
    python rt.py -k closure   only tests whose name contains "closure"
    python rt.py -v           show expected/actual on failures
    python rt.py --emu        run in the Unicorn emulator instead (Linux/macOS; needs
                                     `pip install unicorn pefile`)
    python rt.py --keep       keep the generated .exe files in ./build

Test files (same base name; the programs are in tests/, everything else in tests/results/):
    tests/NAME.ko                program
    tests/results/NAME.expected  expected stdout (optional; defaults to results/ok.expected)
    tests/results/ok.expected    shared expected stdout ('ok\n') for assert-based tests
    tests/results/NAME.in        stdin to feed              (optional)
    tests/results/NAME.defs      the preprocessor variables, one per line: V or V=X  (optional)
    tests/results/NAME.args      the arguments after the program name, one line  (optional)
    tests/results/NAME.exit      expected exit code         (optional, default 0)
    tests/results/NAME.warn      text that must appear in a compiler warning (optional)
    tests/mod_NAME.ko            a module that tests import: not a test by itself
    tests/erNNN_NAME.ko + tests/results/erNNN_NAME.error : the compiler must FAIL, and its message must
                                     contain the text in the .error file (first line)
"""

import argparse, glob, re, time, sys, tempfile, subprocess, os

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tools"))
import kota  # noqa: E402


# older tests that show the wrap around of the ints (before 11.12 the only behavior): compiled without CHECK_OVERFLOW
WRAPS = {"013_int_limits", "023_power", "076_abs_length"}

def read(path, mode="r"):
  if not os.path.exists(path):
    return None
  with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as f:
    return f.read()


def norm(b):
  return b.replace(b"\r\n", b"\n")


def run_exe(exe, stdin, emu, args=None):
  if emu:
    import emu as emumod
    out, code, err = emumod.run_pe(exe, stdin, cmdline=None if args is None else "C:\\test\\prog.exe " + args, console=True)
    if err:
      return norm(out), code, err
    return norm(out), code, None
  try:
    p = subprocess.run(exe if args is None else f'"{exe}" {args}', input=stdin, capture_output=True, timeout=30)
  except subprocess.TimeoutExpired:
    return b"", None, "timeout (30 s)"
  return norm(p.stdout), p.returncode, None


# the programs of examples/ that may be tests too (the modules test themselves, expectations in examples/results/): off for now, maybe later
# EXAMPLES = ("bigint", "security", "security_demo")
EXAMPLES = ()


def run_one(path, outdir, emu):
  name = os.path.basename(path)[:-len(".ko")]
  base = os.path.join(os.path.dirname(path), "results", name)      # expectations: tests/results/NAME.*
  src = read(path)
  warnings = []
  try:
    kota.DEBUG_HEAP = bool(re.match(r"hp\d+_", name))   # hpNN_*.ko: the program prints "heap: allocs=A frees=F live=L" before it ends
    kota.ROUND_HALF_UP = "half_up" in name             # *half_up*.ko: compiled with ROUND_HALF_UP
    kota.CHECK_OVERFLOW = "wrap" not in name and name not in WRAPS   # *wrap*.ko and WRAPS: compiled without CHECK_OVERFLOW (the ints wrap around)
    defs = {}                                          # NAME.defs: the preprocessor variables (-d), one per line: V or V=X
    for d in (read(base + ".defs") or "").splitlines():
      defs[d.partition("=")[0]] = d.partition("=")[2] if "=" in d else "1"
    exe_bytes = kota.compile_source(src, warnings, path, dict(defs or {}, EMU="1") if emu else defs)
    compile_error = None
  except kota.CompileError as e:
    exe_bytes, compile_error = None, str(e)
  finally:
    kota.DEBUG_HEAP = False
    kota.ROUND_HALF_UP = False

  if re.match(r"er\d+_", name):
    want = (read(base + ".error") or "").strip()
    if compile_error is None:
      return False, "expected a compile error but compilation succeeded"
    if want not in compile_error:
      return False, f"error message mismatch\n   expected to contain: {want}\n   got: {compile_error}"
    return True, ""
  if compile_error is not None:
    return False, f"unexpected compile error: {compile_error}"

  want_warn = (read(base + ".warn") or "").strip()
  if want_warn and not any(want_warn in w for w in warnings):
    return False, f"expected a warning containing: {want_warn}\n   got: {warnings}"
  exe = os.path.join(outdir, name + ".exe")
  with open(exe, "wb") as f:
    f.write(exe_bytes)
  stdin = read(base + ".in", "rb") or b""
  raw_out = read(base + ".expected", "rb")
  if raw_out is None:
    raw_out = read(os.path.join(os.path.dirname(path), "results", "ok.expected"), "rb") or b""
  want_out = raw_out.replace(b"\r\n", b"\n")
  want_code = int((read(base + ".exit") or "0").strip())
  args = read(base + ".args")                           # NAME.args: the arguments of the command line, as Windows gets them (optional)
  out, code, err = run_exe(exe, stdin, emu, args.rstrip("\r\n") if args is not None else None)
  problems = []
  if err:
    problems.append(err)
  if out != want_out:
    problems.append(f"stdout differs\n--- expected\n{want_out.decode('utf-8', 'replace')}--- actual\n{out.decode('utf-8', 'replace')}---")
  if code != want_code:
    problems.append(f"exit code {code}, expected {want_code}")
  return (not problems), "\n   ".join(problems)


def main():
  ap = argparse.ArgumentParser()
  ap.add_argument("-k", default="", help="only tests whose name contains this")
  ap.add_argument("-v", action="store_true")
  ap.add_argument("--emu", action="store_true")
  ap.add_argument("--keep", action="store_true")
  args = ap.parse_args()
  if not args.emu and sys.platform != "win32":
    print("note: not Windows, using --emu automatically")
    args.emu = True

  tests = sorted(p for p in glob.glob(os.path.join(HERE, "tests", "*.ko"))
                 if args.k in os.path.basename(p) and not os.path.basename(p).startswith("mod_"))
  tests += [os.path.join(HERE, "examples", name + ".ko") for name in EXAMPLES if args.k in name]      # modules that test themselves, expectations in examples/results/
  outdir = os.path.join(HERE, "build") if args.keep else tempfile.mkdtemp(prefix="katests_")
  os.makedirs(outdir, exist_ok=True)
  failed, t0 = [], time.time()
  def clean():                                # the files that the tests of file operations write
    for f in glob.glob("tmp_test_*.txt") + glob.glob("demo_*.tmp"):        # (the demo of security.ko makes demo_*.tmp)
      os.remove(f)
  clean()
  for path in tests:
    name = os.path.basename(path)[:-3]
    try:
      ok, msg = run_one(path, outdir, args.emu)
    except Exception as e:                      # compiler crash etc.
      ok, msg = False, f"internal error: {type(e).__name__}: {e}"
    if os.path.basename(os.path.dirname(path)) == "examples":
      name = "examples/" + name
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
      failed.append(name)
      print("   " + (msg if args.v or "\n" not in msg else msg.split("\n")[0] + "   (use -v for details)"))
  clean()
  print(f"\n{len(tests) - len(failed)}/{len(tests)} passed in {time.time() - t0:.1f}s")
  if failed:
    print("failed: " + ", ".join(failed))
  return 1 if failed else 0


if __name__ == "__main__":
  sys.exit(main())
