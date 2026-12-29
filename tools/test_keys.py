#!/usr/bin/env python3
"""Dev test of the keyboard (<<1, <<_1) on a fake console of the emulator. Usage: python tools/test_keys.py"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import tempfile, kota, emu

def down(vk, ch=0):
  return (1, 1, vk, ch)

def up(vk, ch=0):
  return (1, 0, vk, ch)

failures = 0

def check(what, src, keys, want):
  global failures
  with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "k.exe")
    open(path, "wb").write(kota.compile_source(src + "\n", [], "k.ko"))
    out, code, err = emu.run_pe(path, keys=keys)
  ok = code == 0 and err is None and out.decode("utf-8") == want
  print(("ok    " if ok else "FAIL  ") + what + ("" if ok else f": {out!r} {code} {err}"))
  failures += 0 if ok else 1

read = "for i=..{}: print! '[', <<1, ']', ..\nprint"
named = [(0x25, "left"), (0x26, "up"), (0x27, "right"), (0x28, "down"), (0x24, "home"), (0x23, "end"), (0x21, "pgup"), (0x22, "pgdn"),
         (0x2d, "ins"), (0x2e, "del"), (0x70, "f1"), (0x79, "f10"), (0x7b, "f12")]
check("named keys", read.format(len(named)), [e for vk, n in named for e in (down(vk), up(vk))], "".join(f"[{n}]" for vk, n in named) + "\n")
check("characters; releases, Shift and other events are dropped", read.format(3),
      [(4, 0, 0, 0), up(0x0d, 13), down(0x10), down(0x41, 65), up(0x41, 65), (2, 0, 0, 0), down(0x14), down(0x1b, 27), down(0x25, 0x34)], "[A][\x1b][4]\n")
check("non-ASCII is UTF-8, a surrogate pair is one character, Alt+digits", read.format(3),
      [down(0, 0x44b), down(0, 0xd83d), up(0, 0xd83d), down(0, 0xde00), down(0x12), up(0x12, 0x20ac)], "[\u044b][\U0001f600][\u20ac]\n")
check("<<_1 with nothing", "k = <<_1\nprint |k, |<<_1", [], "0 0\n")
check("<<_1 drops other events", "print |<<_1", [(4, 0, 0, 0), down(0x10), up(0x41, 97)], "0\n")
check("<<_1 leaves the key for <<1", "a = <<_1\nb = <<_1\nc = <<1\nprint a, b, c, |<<_1", [down(0x10), down(0x26)], "up up up 0\n")
loop = "n = 0\nfor i=..1000:\n  if <<_1: case <<1:\n    when 'left': n -= 1\n    when 'right': n += 1\n    when 'q': break\nprint n"
check("a loop of a game", loop, [down(0x27), down(0x27), down(0x25), down(0x27), down(0x51, 113)], "2\n")
print("all fine" if not failures else f"{failures} failed")
sys.exit(1 if failures else 0)
