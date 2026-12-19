"""Check \\30 (repr): floats against Python's repr (the shortest digits), every value by compiling its repr again.
python tools/fuzz_repr.py [number of floats] [seed]"""
import math, os, random, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import kota, emu


def run(src):
  open("/tmp/fuzz_repr.exe", "wb").write(kota.compile_source(src))
  out, code = emu.run_pe("/tmp/fuzz_repr.exe", b"", 10**10)[:2]
  assert code == 0, (code, out[-200:])
  return out


def expected(x):
  """the literal that \\30 gives: Python's shortest digits in the layout of `print`"""
  if x != x:
    return "#nan"
  if math.copysign(1.0, x) < 0:
    return "_" + expected(-x)
  if x == math.inf:
    return "#inf"
  if x == 0:
    return "0.0"
  m, _, e = repr(x).partition("e")
  whole, _, frac = m.partition(".")
  digits = (whole + frac).lstrip("0")
  x10 = len(whole) - 1 + int(e or 0) if whole != "0" else -(len(frac) - len(frac.lstrip("0"))) - 1 + int(e or 0)
  digits = digits.rstrip("0")
  if x10 < -4 or x10 >= 15:
    return digits[0] + ("." + digits[1:] if digits[1:] else "") + "e%s%02d" % ("-" if x10 < 0 else "+", abs(x10))
  if x10 < 0:
    return "0." + "0" * (-x10 - 1) + digits
  if len(digits) <= x10 + 1:
    return digits + "0" * (x10 + 1 - len(digits)) + ".0"
  return digits[:x10 + 1] + "." + digits[x10 + 1:]


def lit(x):
  """a literal of x for the source of the test"""
  return ("_" if math.copysign(1.0, x) < 0 else "") + ("#inf" if math.isinf(x) else repr(abs(x)))


def main():
  count = int(sys.argv[1]) if len(sys.argv) > 1 else 600
  rnd = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 1)
  xs = [0.0, -0.0, 0.1, 1 / 3, math.pi, 1e15, 1e14, 1e16, 1e23, 1e-4, 1e-5, 2.0**53, 2.0**-1074, 2.0**-1022, 1.7976931348623157e308, math.inf, -math.inf]
  xs += [2.0**k for k in rnd.sample(range(-1070, 1023), 40)]
  while len(xs) < count:
    x = struct.unpack("<d", struct.pack("<Q", rnd.getrandbits(64)))[0] if rnd.random() < 0.5 else rnd.randrange(-10**6, 10**6) / 10**rnd.randrange(8)
    if x == x:
      xs.append(x)
  got = run("".join(f"print \\30({lit(x)})\n" for x in xs)).decode().split("\n")[:-1]
  bad = [(x, g, expected(x)) for x, g in zip(xs, got) if g != expected(x)]
  print(f"{len(xs)} floats: {len(bad)} mismatches {bad[:5]}")

  chars = ["a", "b", " ", "'", '"', "^", "\0", "\n", "\t", "\r", "\x01", "\x7f", "\x85", "я", "€", "😀", "\u2028", "\ufeff", "#", "-", "{", "["]
  values = []
  for _ in range(150):
    s = "".join(rnd.choice(chars) for _ in range(rnd.randrange(8)))
    b = s.encode() if rnd.random() < 0.7 else bytes(rnd.randrange(256) for _ in range(rnd.randrange(8)))
    values.append(("str", "#'" + b.hex() + "'"))
    values.append(("text", '""$' + "#'" + s.lstrip("\ufeff").encode().hex() + "'"))
  values += [("[]str", "['a','^00','--']"), ("[]text", '["я","^""]'), ("[]float", "[1.5,_0.0,#inf]"), ("[]int", "[_9223372036854775808,0]"),
             ("[str]int", "#['^'':1,'':_2]"), ("[int][]", "#[1:2.5,_3:_1e-300]"), ("[text]text", '#["#[":"]"]')]
  values = [(t, v) for t, v in values]
  first = run("".join(f"v{i} = {v}\nprint \\30(v{i})\n" for i, (_, v) in enumerate(values))).split(b"\n")[:-1]
  assert len(first) == len(values), (len(first), len(values))
  again = run("".join(f"w{i} = {r.decode()}\nprint \\30(w{i})\n" for i, r in enumerate(first))).split(b"\n")[:-1]
  same = "".join(f"v{i} = {v}\nw{i} = {r.decode()}\nassert v{i}{'==' if t in ('str', 'text') else '==='}w{i}, {i}\n" for i, ((t, v), r) in enumerate(zip(values, first)))
  run(same)
  print(f"{len(values)} strings and containers: {sum(a != b for a, b in zip(first, again))} mismatches")


main()
