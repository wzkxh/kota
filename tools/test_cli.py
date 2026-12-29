#!/usr/bin/env python3
"""Dev test of the kota.py command line (-e, -k, -c) without Windows: run_exe is replaced by the emulator.
Needs `pip install unicorn pefile`. Usage: python tools/test_cli.py"""
import contextlib, io, os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import kota, emu

ran = []


def fake_run_exe(path, args=()):
  out, code, err = emu.run_pe(path, cmdline=subprocess.list2cmdline([path, *args]))
  ran.append((path, os.path.exists(path)))
  sys.stdout.write(out.decode("utf-8"))
  return code


kota.run_exe = fake_run_exe
failures = 0


def run(argv):
  """run kota.main with these arguments; returns (exit code, stdout, stderr)"""
  global ran
  ran = []
  o, e = io.StringIO(), io.StringIO()
  sys.argv = ["kota.py"] + argv
  with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
    try:
      code = kota.main()
    except SystemExit as x:                       # argparse errors
      code = x.code
  return code, o.getvalue(), e.getvalue()


def check(what, ok):
  global failures
  print(("ok    " if ok else "FAIL  ") + what)
  failures += 0 if ok else 1


with tempfile.TemporaryDirectory() as d:
  os.chdir(d)
  open("p.ko", "w").write('print "hello", 1+2\n')
  open("bad.ko", "w").write("print +\n")
  open("three.ko", "w").write("exit 3\n")

  code, o, e = run(["p.ko"])
  check("plain compile writes p.exe, does not run it", code == 0 and os.path.exists("p.exe") and not ran and o.startswith("wrote p.exe"))
  os.remove("p.exe")

  code, o, e = run(["-e", "p.ko"])
  check("-e runs the program and deletes the exe", code == 0 and o == "hello 3\n" and len(ran) == 1 and ran[0][1] and not os.path.exists("p.exe"))
  check("-e leaves nothing behind", sorted(os.listdir(d)) == ["bad.ko", "p.ko", "three.ko"])

  code, o, e = run(["-e", "-k", "p.ko"])
  check("-e -k keeps p.exe", code == 0 and o == "hello 3\n" and os.path.exists("p.exe") and "kept p.exe" in e)
  os.remove("p.exe")

  code, o, e = run(["-e", "-k", "p.ko", "-o", "q.exe"])
  check("-e -k -o keeps q.exe", code == 0 and os.path.exists("q.exe") and not os.path.exists("p.exe"))
  os.remove("q.exe")

  code, o, e = run(["-e", "p.ko", "-o", "r.exe"])
  check("-e -o runs r.exe and deletes it", code == 0 and o == "hello 3\n" and not os.path.exists("r.exe"))

  code, o, e = run(["-e", "three.ko"])
  check("the exit code of the program is the exit code of kota.py", code == 3)

  code, o, e = run(["-c", 'print "cmd", 6*7'])
  check("-c runs the text", code == 0 and o == "cmd 42\n" and sorted(os.listdir(d)) == ["bad.ko", "p.ko", "three.ko"])

  code, o, e = run(["-c", "x = 1\nx += 4\nprint x"])
  check("-c with several lines", code == 0 and o == "5\n")

  code, o, e = run(["-c", 'print "kept"', "-k"])
  exes = [f for f in os.listdir(d) if f.endswith(".exe")]
  check("-c -k keeps yyyymmdd_HHMMSS.exe in the current directory",
        code == 0 and o == "kept\n" and len(exes) == 1 and len(exes[0]) == len("20261127_011500.exe") and exes[0][8] == "_")
  for f in exes:
    os.remove(f)

  code, o, e = run(["-c", 'print "named"', "-k", "-o", "n.exe"])
  check("-c -k -o keeps n.exe", code == 0 and os.path.exists("n.exe") and not [f for f in os.listdir(d) if f.endswith(".exe") and f != "n.exe"])
  os.remove("n.exe")

  code, o, e = run(["-c", "print +"])
  check("-c: a compile error is reported as <command>, nothing runs", code == 1 and e.startswith("<command>: error:") and not ran)
  code, o, e = run(["-e", "bad.ko"])
  check("-e: a compile error is reported with the file name, nothing runs, nothing left", code == 1 and e.startswith("bad.ko: error:") and not ran and not os.path.exists("bad.exe"))

  for argv, what in ((["-k", "p.ko"], "-k without -e"), (["-c", "print 1", "p.ko"], "-c with a file"), ([], "nothing to compile"),
                     (["-k", "-c", "print 1", "p.ko"], "-k -c with a file")):
    code, o, e = run(argv)
    check(f"usage error: {what}", code == 2 and not ran)
  code, o, e = run(["missing.xx"])
  check("a missing source file is an error message, not a crash", code == 1 and "missing.xx: error: cannot read the source file" in e and "Traceback" not in e)
  # switches and preprocessor variables
  code, o, e = run(["-c", "print! %V, '|', %W, '|', %Z, '|', %U", "-dV", "-d", "W=x y", "-dZ=", "-d", "V2=1"])
  check("-d: -dV is '1', -d W=x y, -dZ= is empty, an undefined one is empty", code == 0 and o == "1|x y||\n")
  code, o, e = run(["-c", "if %V: print 'on'\nelse: print 'off'", "-dV=0"])
  check("-dV=0: a defined variable (any non-empty value) is true", code == 0 and o == "on\n")
  code, o, e = run(["-c", "if %V: print 'on'\nelse: print 'off'"])
  check("no -d: the else is taken", code == 0 and o == "off\n")
  code, o, e = run(["-c", "x = 1", "-d", "1x"])
  check("-d: a bad name is a usage error", code == 2 and not ran)
  big = "x = 9223372036854775807\nprint x+1"
  code, o, e = run(["-c", big])
  check("overflow is checked by default", "integer overflow" in o)
  code, o, e = run(["-c", big, "-n"])
  check("-n: no overflow check, the number wraps", code == 0 and o == "-9223372036854775808\n")
  code, o, e = run(["-c", big, "-n", "+n"])
  check("-n +n: the last one wins", "integer overflow" in o)
  code, o, e = run(["-c", "assert 1 == 2\nprint 'x'"])
  check("asserts are checked by default", "assertion failed" in o)
  code, o, e = run(["-c", "assert 1 == 2\nprint 'x'", "-a"])
  check("-a: asserts are dropped", code == 0 and o == "x\n")
  code, o, e = run(["-c", "print ~2.5"])
  check("round half to even by default", o == "2\n")
  code, o, e = run(["-c", "print ~2.5", "+r"])
  check("+r: round half up", o == "3\n")
  code, o, e = run(["-c", "print ~2.5"])
  check("the switches do not stay from run to run", o == "2\n")
  code, o, e = run(["-c", "a = [1,2]\nprint a[1]", "-b", "-i"])
  check("-b -i are accepted", code == 0 and o == "2\n")
  code, o, e = run(["-c", "print 1", "+m"])
  check("+m: the heap statistics", code == 0 and "heap:" in o)
  code, o, e = run(["-c", "1+2\nprint 1"])
  check("no warning by default", "warning" not in e)
  code, o, e = run(["-c", "1+2\nprint 1", "+w"])
  check("+w: a warning about an unused value", "warning" in e)
  # pragmas in the file; the command line decides
  prog = "%-n\nx = 9223372036854775807\nprint x+1"
  code, o, e = run(["-c", prog])
  check("%-n in the file: the ints wrap", code == 0 and o == "-9223372036854775808\n")
  code, o, e = run(["-c", prog, "+n"])
  check("+n on the command line wins over %-n in the file", "integer overflow" in o)
  code, o, e = run(["-c", "%+n\nx = 9223372036854775807\nprint x+1", "-n"])
  check("-n on the command line wins over %+n in the file", code == 0 and o == "-9223372036854775808\n")
  code, o, e = run(["-c", "x = 1+2\n%-n\nprint x"])
  check("a pragma after code that depends on it is an error", code == 1 and not ran)
  # the prelude
  open("pre.ko", "w").write("zed = \\12\n")
  code, o, e = run(["-c", "print sin(0.0)"])
  check("the built-in prelude: sin", code == 0 and o == "0.0\n")
  code, o, e = run(["-c", "print sin(0.0)", "-pOFF"])
  check("-pOFF: no prelude", code == 1 and "undefined function 'sin'" in e)
  code, o, e = run(["-c", "print zed(0.0)", "-p", "pre.ko"])
  check("-p FILE: the prelude of the file", code == 0 and o == "1.0\n")
  code, o, e = run(["-c", "print sin(0.0)", "-p", "pre.ko"])
  check("-p FILE: the built-in names are gone", code == 1)
  # arguments of the program
  show = "for a::\\90(): print! '<', a, '>', ..\nprint"
  given = ["a b", "-n", "--", 'q"q', ""]
  want = "<a b><-n><--><q\"q><>\n"
  open("args.ko", "w").write(show)
  code, o, e = run(["-e", "args.ko", "--"] + given)
  check("-e file -- args: the program gets them", code == 0 and o == want)
  code, o, e = run(["-c", show, "--"] + given)
  check("-c text -- args", code == 0 and o == want)
  code, o, e = run(["-e", "args.ko", "--"])
  check("nothing after --: no arguments", code == 0 and o == "\n")
  code, o, e = run(["args.ko", "--", "x"])
  check("arguments without -e or -c are a usage error", code == 2 and not ran)
print("all fine" if not failures else f"{failures} failed")
sys.exit(1 if failures else 0)
