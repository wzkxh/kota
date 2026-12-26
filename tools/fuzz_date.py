#!/usr/bin/env python3
"""Dev tool: check d@k (rt_date) of dates and timestamps and the date literals in the emulator against an independent calendar (days counted year by year).
Needs `pip install unicorn pefile`. Usage: python tools/fuzz_date.py [count] [seed]"""
import os, random, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kota, emu


def calendar():
  """[(day number, year, month, day, day of year, day of week)] for -4713.11.24 (day 0, a Monday) ... 9999.12.31, proleptic Gregorian"""
  days, wd, n = [], 1, -327                             # 328 days of -4713 are before day 0
  wd = (n % 7) + 1
  for y in range(-4713, 10000):
    leap = y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)
    yd = 0
    for m, length in enumerate((31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31), 1):
      for d in range(1, length + 1):
        yd += 1
        days.append((n, y, m, d, yd, wd))
        n += 1
        wd = wd % 7 + 1
  return [x for x in days if x[0] >= 0]


def main():
  count = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
  rnd = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 1)
  cal = calendar()
  assert cal[-1][0] == kota.CJD_MAX
  by_date = {x[1:4]: x for x in cal}
  picks = [cal[0], cal[-1]] + [by_date[k] for k in ((-4713, 12, 31), (-1, 12, 31), (0, 1, 1), (0, 2, 29), (1582, 10, 4), (1582, 10, 15), (1582, 12, 31),
                                                    (1583, 1, 1), (1600, 2, 29), (1700, 2, 28), (1700, 3, 1), (2000, 2, 29), (2100, 3, 1))]
  picks += [rnd.choice(cal) for _ in range(count)]
  # each day as a day number, as a timestamp, and (years 0 ... 9999) as a literal
  src = "\\d(x): print! x@1,' ',x@2,' ',x@3,' ',x@_3,' ',x@7\n"
  want = []
  for n, y, m, d, yd, wd in picks:
    args = [str(n), str((kota.TS_BASE_DAYS + n) * kota.US_PER_DAY + rnd.randrange(kota.US_PER_DAY))]
    args.append(f"{'_' if y < 0 else ''}{abs(y):04}.{m:02}.{d:02}")
    for a in args:
      src += f"d({a})\n"
      want.append(f"{y} {m} {d} {yd} {wd}")
    assert kota.ymd2dn(y, m, d) == n and kota.dn2ymd(n) == (y, m, d)
  open("/tmp/fuzz_date.exe", "wb").write(kota.compile_source(src))
  out, code, err = emu.run_pe("/tmp/fuzz_date.exe", max_insns=2_000_000_000)
  lines = out.decode().split("\n")
  bad = [(w, g) for w, g in zip(want, lines) if w != g]
  for w, g in bad[:10]:
    print("expected", w, " got", g)
  print("all fine" if not bad and len(lines) == len(want) + 1 and code == 0 else f"{len(bad)} wrong of {len(want)}, exit {code}")


main()
