#!/usr/bin/env python3
"""Dev tool: random programs with slices, index arrays and their assignments (int arrays and str arrays) against a Python model; also checks that nothing leaks.
  python tools/fuzz_slices.py SEED        one program (a failing one is written to /tmp/fuzz_fail.ko); example: for i in $(seq 1 250); do python tools/fuzz_slices.py $i; done"""
import os
import sys, random, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, '..'))
import kota, emu
random.seed(int(sys.argv[1]))
def norm(i, n): return i + n if i < 0 else i
def rd(a, lo, hi, incl):   # read slice like Python-cut
  n = len(a)
  if hi is None: h = n
  else:
    h = hi + 1 if incl else hi
    if incl and hi == -1: h = n
  l = 0 if lo is None else lo
  if l < 0: l = max(l + n, 0)
  l = min(l, n)
  if h < 0: h = max(h + n, 0)
  h = min(h, n)
  return a[l:max(h, l)]
lines, out = [], []
n = 6
objs = random.random() < 0.5
a = [random.randint(0, 9) for _ in range(n)]
def lit(x): return "[" + ", ".join(("'s%d'" % v if objs else str(v)) for v in x) + "]"
def fmt(x): return " ".join(("s%d" % v if objs else str(v)) for v in x)
lines.append("a = " + lit(a))
for _ in range(25):
  k = random.choice(["rd", "wr", "wrs", "idx", "idxw", "idxws"])
  def rb(): return random.choice([None, random.randint(-8, 8)])
  if k == "rd":
    lo, hi, incl = rb(), rb(), random.random() < .3
    if hi is None: incl = False
    if lo is None and incl: incl = False
    s = "a[%s%s%s]" % ("" if lo is None else lo, "..." if incl else "..", "" if hi is None else hi)
    s = s.replace("[-", "[_").replace("..-", ".._").replace("...-", "..._")
    lines.append("print " + s); out.append(fmt(rd(a, lo, hi, incl)))
  elif k in ("wr", "wrs"):
    lo, hi = rb(), rb()
    incl = hi is not None and lo is not None and random.random() < .3
    nn = len(a); l = 0 if lo is None else norm(lo, nn)
    h = nn if hi is None else (nn if (incl and hi == -1) else norm(hi + 1 if incl else hi, nn))
    if not (0 <= l <= nn and 0 <= h <= nn): continue
    cnt = max(h - l, 0)
    s = "a[%s%s%s]" % ("" if lo is None else lo, "..." if incl else "..", "" if hi is None else hi)
    s = s.replace("[-", "[_").replace("..-", ".._").replace("...-", "..._")
    if k == "wr":
      src = [random.randint(0, 9) for _ in range(cnt)] if random.random() < .5 else None
      if src is None:
        # copy from a slice of itself with the same length
        sl = random.randint(0, len(a) - cnt) if len(a) >= cnt else 0
        lines.append("%s = a[%d..%d]" % (s, sl, sl + cnt)); src = a[sl:sl + cnt]
      else:
        lines.append(s + " = " + (lit(src) if cnt else "0$a"))
      a[l:l + cnt] = src
    else:
      v = random.randint(0, 9)
      lines.append(s + " = " + ("'s%d'" % v if objs else str(v)))
      for i in range(l, l + cnt): a[i] = v
    lines.append("print a"); out.append(fmt(a))
  elif k == "idx":
    ix = [random.randint(-len(a), len(a) - 1) for _ in range(random.randint(0, 5))]
    if not ix: continue
    lines.append("print a[%s]" % " ".join(("_%d" % -i if i < 0 else str(i)) for i in ix))
    out.append(fmt([a[i] for i in ix]))
  else:
    ix = [random.randint(-len(a), len(a) - 1) for _ in range(random.randint(2, 5))]
    ixs = " ".join(("_%d" % -i if i < 0 else str(i)) for i in ix)
    if k == "idxw":
      vals = [random.randint(0, 9) for _ in ix]
      lines.append("a[%s] = %s" % (ixs, lit(vals) if len(vals) > 1 else ("[%s]" % ("'s%d'" % vals[0] if objs else vals[0]))))
      for i, v in zip(ix, vals): a[i] = v
    else:
      v = random.randint(0, 9)
      lines.append("a[%s] = %s" % (ixs, "'s%d'" % v if objs else v))
      for i in ix: a[i] = v
    lines.append("print a"); out.append(fmt(a))
src = "function w():\n" + "".join("  " + l + "\n" for l in lines) + "w()\n"
kota.DEBUG_HEAP = True
try:
  exe = kota.compile_source(src, [])
except kota.CompileError as ex:
  print("SEED", sys.argv[1], "COMPILE", ex); open("/tmp/fuzz_fail.ko", "w").write(src); sys.exit()
p = tempfile.mktemp(suffix='.exe'); open(p, 'wb').write(exe)
o, code, err = emu.run_pe(p, b'')
got = o.decode().rstrip("\n").split("\n")
heap = got.pop()
bad = got != out or "live=0" not in heap
if bad:
  print("SEED", sys.argv[1], "MISMATCH", heap)
  open("/tmp/fuzz_fail.ko", "w").write(src)
  for i, (g, e) in enumerate(zip(got, out)):
    if g != e: print(i, g, "!=", e); break
  print(len(got), len(out))
