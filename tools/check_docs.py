"""Run before a delivery: no line of the .md and .txt files is longer than 105 characters (the wanted width is 100 +- 5),
and no line of a file of the project ends with a blank. Usage: python tools/check_docs.py"""
import glob, os, subprocess, sys
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
bad = 0
for name in sorted(glob.glob(os.path.join(ROOT, "*.md")) + glob.glob(os.path.join(ROOT, "*.txt"))):
  base = os.path.basename(name)
  if base in ("PLANS.md", "TODO.txt"):                 # the owner's own files
    continue
  long = [(i + 1, len(l)) for i, l in enumerate(open(name, encoding="utf-8").read().replace("\r\n", "\n").split("\n")) if len(l) > 105]
  if long:
    bad += 1
    print(f"{base}: {len(long)} lines longer than 105: {long[:10]}")
for name in subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split("\n"):
  if not name or name.endswith((".png", ".exe", ".zip", ".in")) or name in ("PLANS.md", "TODO.txt"):
    continue
  try:
    lines = open(os.path.join(ROOT, name), encoding="utf-8", newline="").read().replace("\r\n", "\n").split("\n")
  except (OSError, UnicodeDecodeError):
    continue
  trailing = [i + 1 for i, l in enumerate(lines) if l != l.rstrip(" \t")]
  if trailing:
    bad += 1
    print(f"{name}: lines that end with a blank: {trailing[:8]}")
print("ok" if not bad else f"{bad} problem(s)")
sys.exit(1 if bad else 0)
