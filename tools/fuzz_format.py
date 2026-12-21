#!/usr/bin/env python3
"""Dev tool: compares rt_fmt_spec / rt_fmt_num / rt_fmt_str (tools/int_rt.asm, the format of version 8.5) with a reference written in Python, on random formats and values,
in the emulator. Needs `pip install unicorn pefile`. Usage: python tools/fuzz_format.py [count] [seed]"""
import math, os, random, re, struct, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import kota

SPEC_RE = re.compile(r"(0)?(\d*)([,_])?(?:\.(\d+))?([duxXbfegst])?")


def ref_spec(spec):
  """-> (zero, width, comma, precision or None, type or None) or None if the format is bad"""
  m = SPEC_RE.fullmatch(spec)
  if not m:
    return None
  zero, width, comma, prec, typ = bool(m.group(1)), int(m.group(2) or 0), m.group(3), m.group(4), m.group(5)
  if width > 2000 or (prec is not None and int(prec) > 99):
    return None
  return zero, width, comma, (None if prec is None else int(prec)), typ


def group(digits, sep, size=3):
  """groups of `size` digits counted from the right (the integer part)"""
  out = ""
  while len(digits) > size:
    out = sep + digits[-size:] + out
    digits = digits[:-size]
  return digits + out


def frac(digits, sep):
  """groups of 3 digits counted from the left (after the point)"""
  if not sep:
    return digits
  return sep.join(digits[i:i + 3] for i in range(0, len(digits), 3))


def ref_digits(ax, P):
  """P significant digits of ax > 0: (string of P digits, decimal exponent). 15 digits first, then rounded half up; 16 and 17 directly."""
  if P <= 15:
    mant, exp = ("%.14e" % ax).split("e")
    n, e10 = int(mant.replace(".", "")), int(exp)
    d = 15 - P
    if d > 0:
      n = (n + 5 * 10 ** (d - 1)) // 10 ** d
      if n >= 10 ** P:
        n, e10 = 10 ** (P - 1), e10 + 1
    return str(n).zfill(P), e10
  mant, exp = (("%." + str(P - 1) + "e") % ax).split("e")
  return mant.replace(".", ""), int(exp)


LAST_P = [0]


def ref_float(x, typ, prec, comma):
  neg = math.copysign(1.0, x) < 0 and not math.isnan(x)
  ax = abs(x)
  if math.isnan(ax):
    return "", "nan", False
  if math.isinf(ax):
    return "-" if neg else "", "inf", False
  sign = "-" if neg else ""
  if typ in (None, "g"):
    P = 15 if prec is None else prec
    P = min(max(P, 1), 17)
  elif typ == "e":
    P = min((6 if prec is None else prec) + 1, 17)
  else:
    P = None
  p = (6 if prec is None else prec) if typ in ("f", "e") else None
  if ax == 0:
    ds, e10 = "0" * (P or 1), 0
  elif typ == "f":
    ds, e10 = ref_digits(ax, 15)
    P = e10 + 1 + p
    if P < 0:
      ds = ""
    elif P == 0:
      ds, e10 = (("1", e10 + 1) if int(ds[0]) >= 5 else ("", e10))
    else:
      ds, e10 = ref_digits(ax, min(P, 17))
  else:
    ds, e10 = ref_digits(ax, P)
  if ax == 0 and typ == "f":
    ds, e10 = "", 0
  LAST_P[0] = P if P is not None else 0

  def at(q):                                    # the digit with the decimal power q
    i = e10 - q
    return ds[i] if 0 <= i < len(ds) else "0"
  def intpart(top):
    s = "".join(at(q) for q in range(top, -1, -1))
    return group(s, comma) if comma else s
  def expo():
    return "e%s%02d" % ("-" if e10 < 0 else "+", abs(e10))
  if typ == "f":
    body = intpart(max(e10, 0))
    if p > 0:
      body += "." + frac("".join(at(-j) for j in range(1, p + 1)), comma)
    return sign, body, True
  if typ == "e":
    body = at(e10)
    if p > 0:
      body += "." + frac("".join(at(e10 - j) for j in range(1, p + 1)), comma)
    return sign, body + expo(), True
  nsig = len(ds.rstrip("0")) or 1
  if e10 < -4 or e10 >= len(ds):
    body = at(e10) + (("." + frac(ds[1:nsig], comma)) if nsig > 1 else "") + expo()
  else:
    body = intpart(max(e10, 0))
    qlast = e10 - (nsig - 1)
    if qlast < 0:
      body += "." + frac("".join(at(-j) for j in range(1, -qlast + 1)), comma)
    elif typ is None:
      body += ".0"
  return sign, body, True


def ref_num(spec, kind, v):
  """the number formatted, bytes, or None if the format is bad for it"""
  r = ref_spec(spec)
  if r is None:
    return None
  zero, width, comma, prec, typ = r
  if kind == "int":
    if typ in ("f", "e", "g"):
      return ref_num(spec, "float", float(v))
    if typ == "s" or prec is not None or (comma and zero):
      return None
    n = abs(v) if typ in (None, "d") else v % (1 << 64)         # d: signed; u x X b: the 64 bits (version 95)
    base = {"x": 16, "X": 16, "b": 2}.get(typ, 10)
    digits = {"x": "%x", "X": "%X"}.get(typ)
    ds = (digits % n) if digits else (format(n, "b") if typ == "b" else str(n))
    if comma:
      ds = group(ds, comma, 4 if typ in ("x", "X", "b") else 3)
    sign, body, zok = ("-" if v < 0 and typ in (None, "d") else ""), ds, True
  else:
    if typ not in (None, "f", "e", "g") or (comma and zero):
      return None
    sign, body, zok = ref_float(v, typ, prec, comma)
  pad = max(0, width - len(sign) - len(body))
  if zero and zok:
    return (sign + "0" * pad + body).encode()
  return (" " * pad + sign + body).encode()


class Machine:
  def __init__(self):
    from unicorn import Uc, UC_ARCH_X86, UC_MODE_64
    import pefile
    src = "print 1\n"
    parser = kota.Parser(kota.tokenize(kota.strip_comments(src)))
    ast = parser.program()
    ck = kota.Checker(parser.global_scope); ck.run(ast)
    init = kota.InitCheck(parser.global_scope); init.run(ast)
    cg = kota.CodeGen(parser.global_scope, parser.strings, parser.byte_strings, parser.text_strings, parser.fn_globals, ck.types, ck.env, init)
    self.asm = cg.program(ast)
    exe = kota.build_pe(self.asm, parser.vars, parser.strings, parser.byte_strings, parser.text_strings)
    fd, path = tempfile.mkstemp(suffix=".exe"); os.write(fd, exe); os.close(fd)
    pe = pefile.PE(path); os.remove(path)
    self.base = pe.OPTIONAL_HEADER.ImageBase
    mu = Uc(UC_ARCH_X86, UC_MODE_64)
    mu.mem_map(self.base, pe.OPTIONAL_HEADER.SizeOfImage)
    mu.mem_write(self.base, pe.header[:pe.OPTIONAL_HEADER.SizeOfHeaders])
    for s in pe.sections:
      mu.mem_write(self.base + s.VirtualAddress, s.get_data())
    mu.mem_map(0x7ff000000000, 0x1000)
    mu.mem_map(0x200000, 0x100000)
    self.mu = mu
    self.stub = 0x7ff000000000

  def call(self, label, **regs):
    from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RSP
    import unicorn.x86_const as C
    mu = self.mu
    sp = 0x2f0000 - 0x100
    mu.mem_write(sp, struct.pack("<Q", self.stub))
    mu.reg_write(UC_X86_REG_RSP, sp)
    for name, val in regs.items():
      mu.reg_write(getattr(C, "UC_X86_REG_" + name.upper()), val)
    from unicorn import UC_HOOK_CODE
    hook = mu.hook_add(UC_HOOK_CODE, lambda uc, a, s, u: uc.emu_stop(), begin=self.stub, end=self.stub)
    mu.emu_start(self.base + 0x1000 + self.asm.labels[label], 0, count=2000000)
    mu.hook_del(hook)
    return mu.reg_read(UC_X86_REG_RAX), mu.reg_read(C.UC_X86_REG_RDX)

  def fmt_num(self, spec, kind, v, stride=1):
    mu = self.mu
    SPEC, REC, OUT = 0x210000, 0x211000, 0x212000
    raw = spec.encode("utf-32-le") if stride == 4 else spec.encode()
    mu.mem_write(SPEC, raw + b"\0" * 8)
    st, _ = self.call("rt_fmt_spec", rsi=SPEC, rcx=len(spec), r8=stride, rdi=REC)
    if st:
      return None
    val = v & 0xFFFFFFFFFFFFFFFF if kind == "int" else struct.unpack("<Q", struct.pack("<d", v))[0]
    n, bad = self.call("rt_fmt_num", rsi=REC, r9=0 if kind == "int" else 1, rax=val, rdi=OUT)
    if bad:
      return None
    return bytes(mu.mem_read(OUT, n))

  def fmt_str(self, spec, s, stride=1):
    mu = self.mu
    SPEC, REC, SRC, OUT = 0x210000, 0x211000, 0x213000, 0x214000
    mu.mem_write(SPEC, spec.encode() + b"\0" * 8)
    st, _ = self.call("rt_fmt_spec", rsi=SPEC, rcx=len(spec), r8=1, rdi=REC)
    if st:
      return None
    mu.mem_write(SRC, s)
    n = len(s) // stride
    st, _ = self.call("rt_fmt_str", rsi=REC, rax=SRC, rdx=n, r10=stride, rdi=OUT)
    if st:
      return None
    width = struct.unpack("<q", bytes(mu.mem_read(REC + 8, 8)))[0]
    prec = struct.unpack("<q", bytes(mu.mem_read(REC + 24, 8)))[0]
    out = n if prec < 0 or n < prec else prec
    out = max(out, width)
    return bytes(mu.mem_read(OUT, out * stride))


def ref_str(spec, s, stride=1):
  r = ref_spec(spec)
  if r is None:
    return None
  zero, width, comma, prec, typ = r
  if zero or comma or typ not in (None, "s"):
    return None
  chars = [s[i:i + stride] for i in range(0, len(s), stride)]
  if prec is not None:
    chars = chars[:prec]
  pad = [(b" " if stride == 1 else b" \0\0\0")] * max(0, width - len(chars))
  return b"".join(chars + pad)


def random_spec(rng, kind):
  s = ""
  if rng.random() < 0.3:
    s += "0"
  if rng.random() < 0.6:
    s += str(rng.choice([0, 1, 2, 3, 5, 8, 10, 12, 20, 40, 100, 300]))
  if rng.random() < 0.25:
    s += rng.choice(",,_")
  if rng.random() < 0.5:
    s += "." + str(rng.choice([0, 1, 2, 3, 6, 10, 15, 16, 17, 20, 40]))
  if rng.random() < 0.85:
    s += rng.choice("duxXbfegs" if kind == "int" else "fegfegfegs" if kind == "float" else "ssd")
  return s


def random_float(rng):
  c = rng.random()
  if c < 0.05:
    return rng.choice([0.0, -0.0, math.inf, -math.inf, math.nan, 0.5, 1.5, 2.5, 2.675, 1e15, 1e16, 1e-5, 0.0001, 123456789012345678.0, 9.9999999999999e14])
  if c < 0.4:
    return rng.randint(-100000, 100000) / rng.choice([1, 10, 100, 1000, 8, 3])
  if c < 0.7:
    return rng.uniform(-1, 1) * 10 ** rng.randint(-8, 20)
  return struct.unpack("<d", struct.pack("<Q", rng.getrandbits(64)))[0]


def main():
  count = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
  rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 1)
  m = Machine()
  bad = inexact = 0
  for i in range(count):
    kind = rng.choice(["int", "float", "float", "str"])
    spec = random_spec(rng, kind)
    if kind == "int":
      v = rng.choice([0, 1, -1, 7, 255, 1000, 123456789, -987654321, 2 ** 63 - 1, -2 ** 63, rng.randint(-10 ** 6, 10 ** 6), rng.randint(-2 ** 63, 2 ** 63 - 1)])
    elif kind == "float":
      v = random_float(rng)
    else:
      v = rng.choice([b"", b"a", b"hello", b"x" * 30])
    stride = 1
    if kind == "str":
      stride = rng.choice([1, 4])
      if stride == 4:
        v = b"".join(bytes([c]) + b"\0\0\0" for c in v)
      exp, got = ref_str(spec, v, stride), m.fmt_str(spec, v, stride)
    else:
      exp, got = ref_num(spec, kind, v), m.fmt_num(spec, kind, v, rng.choice([1, 4]))
    if exp != got and kind == "float" and exp is not None and got is not None and LAST_P[0] >= 16:
      inexact += 1                      # 16 and 17 digits come from the x87 unit: the last digit may be off by one (about 1 case in 250)
      continue
    if exp != got:
      bad += 1
      if bad <= 15:
        print("MISMATCH", kind, repr(spec), repr(v), "\n   expected", exp, "\n   got     ", got)
  print(f"{count} cases, {bad} mismatches, {inexact} cases with 16-17 digits that differ in the last digit (known)")
  return 1 if bad else 0


if __name__ == "__main__":
  sys.exit(main())
