"""Checks the form of the files (run it before every delivery): the comments of the switches at the top of kota.py
are aligned, the lines of the .md and .txt files are not longer than 105 characters (the wanted width is 100 +- 5).
Usage: python tools/check_docs.py"""
import glob, os, re, sys
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LIMIT = 105
bad = 0


def read(name):
  return open(os.path.join(ROOT, name), encoding="utf-8").read().replace("\r\n", "\n").split("\n")


# 1. kota.py: the `#` of the lines VERSION ... DEBUG_HEAP stand in one column
L = read("kota.py")
start = next(i for i, l in enumerate(L) if l.startswith("VERSION ="))
end = next(i for i, l in enumerate(L) if l.startswith("DEBUG_HEAP ="))
cols = {}
for i in range(start, end + 2):
  m = re.match(r'^((?:[A-Z_]+ = [^#]*?)|\s*)(\s+)#', L[i]) if i < len(L) else None
  if L[i].lstrip().startswith("#") or (m and "#" in L[i] and not L[i].startswith(" ") and "=" in L[i].split("#")[0]):
    cols.setdefault(L[i].index("#"), []).append(i + 1)
if len(cols) > 1:
  bad += 1
  print("kota.py: the comments of the switches are not aligned (column: lines):", {c: v[:3] for c, v in cols.items()})

# 2. the width of the documents
for name in sorted(glob.glob(os.path.join(ROOT, "*.md")) + glob.glob(os.path.join(ROOT, "*.txt"))):
  base = os.path.basename(name)
  if base in ("PLANS.md", "TODO.txt"):                 # the owner's own files
    continue
  long = [(i + 1, len(l)) for i, l in enumerate(read(base)) if len(l) > LIMIT]
  if long:
    bad += 1
    print(f"{base}: {len(long)} lines longer than {LIMIT}: {long[:10]}")
# 3. no line of any text file of the project ends with a blank or a tab (also the expected outputs of the tests)
import subprocess
files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split("\n")
for name in files:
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
