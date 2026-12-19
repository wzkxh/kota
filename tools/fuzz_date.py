#!/usr/bin/env python3
"""Dev tool: check d@k (rt_date) and the date literals in the emulator against an independent calendar (days counted year by year).
Needs `pip install unicorn pefile`. Usage: python tools/fuzz_date.py [count] [seed]"""
import os, random, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kota, emu


def calendar():
  """[(day number, year, month, day, day of year, day of week)] for 0001.01.01 ... 9999.12.31"""
  days, wd = [], 6                                      # 0001.01.01 (Julian) was a Saturday
  for y in range(1, 10000):
    leap = y % 4 == 0 and (y < 1583 or y % 100 != 0 or y % 400 == 0)
    yd = 0
    for m, n in enumerate((31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31), 1):
      for d in range(1, n + 1):
        if y == 1582 and m == 10 and 5 <= d <= 14:
          continue
        yd += 1
        days.append((y, m, d, yd, wd))
        wd = wd % 7 + 1
  zero = next(i for i, x in enumerate(days) if x[:3] == (1968, 5, 24))
  return [(i - zero,) + x for i, x in enumerate(days)]


def main():
  count = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
  rnd = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 1)
  cal = calendar()
  by_date = {x[1:4]: x for x in cal}
  picks = [cal[0], cal[-1]] + [by_date[k] for k in ((1582, 10, 4), (1582, 10, 15), (1582, 12, 31), (1583, 1, 1), (1600, 2, 29), (1700, 2, 28), (1700, 3, 1),
                                                    (1968, 5, 24), (1970, 1, 1), (2000, 2, 29), (2100, 3, 1), (2400, 12, 31))]
  picks += [rnd.choice(cal) for _ in range(count)]
  src = "\\d(x): print print x,' ',x@1,' ',x@2,' ',x@3,' ',x@_3,' ',x@7\n"
  src += "".join(f"d({y:04}.{m:02}.{d:02})\n" for _, y, m, d, _, _ in picks)
  open("/tmp/fuzz_date.exe", "wb").write(kota.compile_source(src))
  out, code, err = emu.run_pe("/tmp/fuzz_date.exe", max_insns=2_000_000_000)
  lines = out.decode().split("\n")
  bad = [(want, got) for want, got in zip(picks, lines) if got != " ".join(map(str, want))]
  for want, got in bad[:10]:
    print("expected", *want, " got", got)
  print("all fine" if not bad and len(lines) == len(picks) + 1 and code == 0 else f"{len(bad)} wrong of {len(picks)}, exit {code}")


main()
