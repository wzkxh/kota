"""Migrates programs to the `print` of version 85, in which `print a,b` puts a blank between the items.
  print x1,' ',x2        ->  print x1,x2                 (the blanks that stood between the items are dropped)
  print x1,x2            ->  print print x1,x2           (no separators, as the old `print`; also `!`  ->  `!!`)
  !!e                    ->  ! !e                        (the old `!!e` printed the negation of e)
  print >>s              ->  print (>>s)                 (`>>`, `+>` and `*>` after `print` name a file now)
Only the statements of two or more items are changed. Usage: python tools/migrate_print.py FILE.ko ...
RUN IT ONCE for a file: it cannot tell a statement that is migrated already from an old one (both are
`print a,b`), so a second run would change the meaning again. The files are rewritten."""
import os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import kota

REDIRECTS = (">>", "+>", "*>")
CLOSE = {")": "(", "]": "[", "}": "{"}


def blank_comments(src):
  """src with the comments replaced by blanks of the same length (a newline in a block comment becomes LINE)"""
  out, i, n = [], 0, len(src)
  while i < n:
    c = src[i]
    if c in "\"'":
      j = i + 1
      while j < n and src[j] != c and src[j] != "\n":
        if src[j] == "^" and j + 1 < n and src[j + 1] != "\n":
          j += 1
        j += 1
      end = j + 1 if j < n and src[j] == c else j
      out.append(src[i:end])
      i = end
    elif src.startswith("--", i):
      m = kota.COMMENT_OPEN.match(src, i)
      if m:
        end = src.find("]" * len(m[1]), m.end())
        end = n if end == -1 else end + len(m[1])          # (a comment that is never closed: the rest of the text)
        out.append("".join(kota.LINE if ch == "\n" else " " for ch in src[i:end]))
      else:
        end = src.find("\n", i)
        end = n if end == -1 else end
        out.append(" " * (end - i))
      i = end
    elif c == "#" and src[i + 1:i + 2] in (" ", "\n", "") and not (i > 0 and src[i - 1] in "0123456789"):
      end = src.find("\n", i)
      end = n if end == -1 else end
      out.append(" " * (end - i))
      i = end
    else:
      out.append(c)
      i += 1
  return "".join(out)


def tokens(s):
  """[(kind, text, start, end, boundary)]: boundary is for the newlines that end a statement"""
  toks, pos, depth, n = [], 0, 0, len(s)
  while pos < n:
    c = s[pos]
    if c in " \r\t" or c in (kota.BLANK, kota.LINE):
      pos += 1
      continue
    if c == "\n":
      last = toks[-1] if toks else None
      cont = last is not None and last[0] == "op" and last[1] in kota.CONT_OPS and last[1] != "!"
      toks.append(("nl", "\n", pos, pos + 1, depth <= 0 and not cont))
      pos += 1
      continue
    if c in "\"'":
      try:
        _, _, end = kota.lex_string(s, pos, 0)
      except kota.CompileError:
        end = pos + 1
      toks.append(("str", s[pos:end], pos, end, False))
      pos = end
      continue
    m = kota.TOKEN_RE.match(s, pos)
    if not m:
      toks.append(("op", c, pos, pos + 1, False))                  # a character that is not ours (an alias, ...)
      pos += 1
      continue
    kind, text = m.lastgroup, m.group()
    if kind == "id" and text in kota.KEYWORDS:
      kind = "kw"
    elif kind != "id" and kind not in ("hex", "hexstr", "hextext", "date", "flt", "num"):
      kind = "op"
    if kind == "op":
      if text in ("(", "[", "{", "#["):
        depth += 1
      elif text in (")", "]", "}"):
        depth -= 1
    toks.append((kind, text, pos, m.end(), False))
    pos = m.end()
  return toks


def migrate(src):
  s = blank_comments(src)
  toks = tokens(s)
  edits = []
  count = 0
  for i, (kind, text, start, end, _) in enumerate(toks):
    is_print = kind == "kw" and text == "print"
    if kind == "op" and text == "!":
      prev = toks[i - 1] if i else None
      is_print = prev is None or prev[0] == "nl" and prev[4] or (prev[0] == "op" and prev[1] in (";", "{", "}", ":"))
      if prev is not None and prev[0] == "op" and prev[1] == ":":      # `a ? b : c` has no colon; a dictionary does, inside brackets
        d = 0
        for t in toks[:i]:
          if t[0] == "op" and t[1] in ("(", "[", "{", "#["):
            d += 1
          elif t[0] == "op" and t[1] in (")", "]", "}"):
            d -= 1
        is_print = d == 0
    if not is_print:
      continue
    prv = toks[i - 1] if i else None
    if kind == "kw" and prv is not None and prv[0] == "kw" and prv[1] == "print":
      continue                                                       # the second word of `print print`
    nxt = toks[i + 1] if i + 1 < len(toks) else None
    if nxt is not None and nxt[0] == "kw" and nxt[1] == "print":
      continue                                                       # `print print`
    if kind == "op" and nxt is not None and nxt[0] == "op" and nxt[1] == "!" and nxt[2] == end:
      edits.append((end, end, " "))                                  # `!!e` printed `!e`: now `!!` is a print itself, `! !e`
    if kind == "op" and text == "\u203c":
      continue
    # the items: up to the end of the statement
    j, d, items, cur = i + 1, 0, [], []
    while j < len(toks):
      k2, t2, s2, e2, b2 = toks[j]
      if d == 0 and ((k2 == "nl" and b2) or (k2 == "op" and t2 == ";") or (k2 == "kw" and t2 in ("else", "elif", "when"))):
        break
      if k2 == "op" and t2 in ("(", "[", "{", "#["):
        d += 1
      elif k2 == "op" and t2 in (")", "]", "}"):
        if d == 0:
          break
        d -= 1
      if k2 == "op" and t2 == "," and d == 0:
        items.append(cur)
        cur = []
      elif k2 != "nl":
        cur.append(toks[j])
      j += 1
    if cur:
      items.append(cur)
    if not items:
      continue
    first = items[0][0]
    if first[0] == "op" and first[1] in REDIRECTS:                   # print >>s: an expression, not a file now
      edits.append((first[2], first[2], "("))
      edits.append((items[0][-1][3], items[0][-1][3], ")"))
      count += 1
    if len(items) < 2:
      continue
    blank = [len(it) == 1 and it[0][0] == "str" and it[0][1] in ("' '", '" "') for it in items]
    if len(items) % 2 == 1 and all(blank[k] for k in range(1, len(items), 2)) and not any(blank[k] for k in range(0, len(items), 2)):
      for k in range(1, len(items), 2):                              # the blank items between the others go
        edits.append((items[k - 1][-1][3], items[k][-1][3], ""))
    elif kind == "kw":
      edits.append((end, end, " print"))                             # print print: the old print
    else:
      edits.append((start, end, "!!"))
    count += 1
  out = src
  for a, b, text in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
    out = out[:a] + text + out[b:]
  return out, count


def main(paths):
  total = 0
  for p in paths:
    raw = open(p, "rb").read().decode("utf-8")
    crlf = "\r\n" in raw
    out, n = migrate(raw.replace("\r\n", "\n"))
    if n:
      open(p, "wb").write((out.replace("\n", "\r\n") if crlf else out).encode("utf-8"))
      print(f"{p}: {n} statements")
      total += n
  print(f"{total} statements changed")


if __name__ == "__main__":
  main(sys.argv[1:])
