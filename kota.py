#!/usr/bin/env python3
"""
kota - a compiler for the language "Kota" that produces a native Windows x64 console
executable (PE32+) directly. Pure Python 3, no dependencies (the compiler runs on any
OS; the produced .exe runs on Windows 8/10/11).

Usage:
  kota.py program.ko             -> program.exe
  kota.py program.ko -o out.exe  -> out.exe
  kota.py -e program.ko          compile, run the .exe, delete it (-k: keep it)
  kota.py -c "print 1+2"         compile the text, run and delete (-k: save as yyyymmdd_HHMMSS.exe)

The language is described in LANGUAGE.md. Pipeline:
  strip comments -> tokenize (NEWLINE/INDENT/DEDENT) -> parse to AST (tuples)
    -> type check (static inference) -> x86-64 code -> PE image
"""

import argparse, bisect, itertools, math, os, re, struct, subprocess, sys, tempfile, time, copy


VERSION = "138"            # see RELEASE_NOTES.md
VERS_DATE = "2027.01.02"

CHECK_INIT = True          # runtime checks of variables that are not provably assigned (InitCheck)
CHECK_BOUNDS = True        # an array index out of range is a runtime error (False: not checked,
                           # faster, a bad index reads or writes other memory)
CHECK_OVERFLOW = True      # an int result that does not fit into 64 bits (`+ - * ^`, `-x`, `|x`, the
                           # smallest int `\\` -1) and an int that is not exact as a float (`++n`)
                           # are runtime errors (False: the int wraps around, as in C; a bit faster)
CHECK_ASSERTS = True       # `assert` statements are checked at run time;
                           # False: they are parsed and dropped (no code, nothing evaluated)
WARN_UNUSED_VALUE = False  # warning for an expression statement that is not a call; off by default

UNICODE_ALIASES = True     # experimental (10.1.1): the characters of UNICODE_FORMS are other
                           # spellings of for, ..., \\, ~~ and :: (False: errors like any other)
ROUND_HALF_UP = False      # True: `~x` of a float rounds a tie up (2.5 -> 3.0, -2.5 -> -2.0),
                           # not to the even number (2.5 -> 2.0)
DEBUG_HEAP = False         # True: the program counts its allocations and frees and prints them
                           # before it ends (tests hpNN_*.ko)


class CompileError(Exception):
  pass


class Qualified(str):
  """a name written `m.x` in the source"""


class Names:
  """how the names of one file (the program or a module) are renamed, see Parser.rename"""
  def __init__(self, prefix):
    self.prefix = prefix       # the name of the module; None: the program itself
    self.aliases = set()       # the modules imported by `<m`: their names are written m.x
    self.star = {}             # the names populated by `<*m`: x -> m.x
    self.used = set()          # the (renamed) names that the file uses


LINE_STEP = 1_000_000      # line numbers of a module (the n-th, from 1) are n * LINE_STEP + the line in that file


def localize(msg, files):
  """the `line N` of a message from a module -> `line M in name` (files[n]: the name of the n-th file)"""
  def one(m):
    n = int(m[1])
    return m[0] if n < LINE_STEP else f"line {n % LINE_STEP} in {files[n // LINE_STEP]}"
  return re.sub(r"\bline (\d+)", one, msg)


# ----------------------------------------------------------------------------
# Source preparation: comment removal
# ----------------------------------------------------------------------------
COMMENT_OPEN = re.compile(r"--(\[{2,})")
BLANK, LINE = "\udc00", "\udc01"      # what is left of a --[[ ]] comment (surrogates: no source text has them)


# Dates and timestamps (the Kota functions \\70-\\74, the format '@', the runtime): a date is a day number CJD (the julian day number: 0 = -4713.11.24), proleptic Gregorian,
# 0 ... CJD_MAX (9999.12.31). A timestamp counts microseconds: (TS_BASE_DAYS + CJD) * US_PER_DAY + microsecond of the day, so the two ranges never overlap.
TS_BASE_DAYS = 146_097                  # days of 400 Gregorian years: the weekday of a timestamp's day number is that of its CJD
CJD_MAX = 5_373_484                     # 9999.12.31
CJD_CALENDAR = 1524                     # the constant of the day number formula: 1461*(y+4716)/4 + 306001*(m+1)/10000 + d + b - 1524
US_PER_DAY = 86_400_000_000


def ymd2dn(year, month, day):
  """The day number (CJD) of a date of the proleptic Gregorian calendar (the owner's function, without wild months)"""
  y, m = (year - 1, month + 12) if month < 3 else (year, month)
  b = 2 - y // 100 + y // 400
  return 1461 * (y + 4716) // 4 + 306001 * (m + 1) // 10000 + day + b - CJD_CALENDAR


def dn2ymd(dn):
  """(year, month, day) of a day number (CJD; the owner's function; rt_date does the same at run time)"""
  alpha = (4 * (dn - 1) - 7468861) // 146097
  b = dn + 1525 + alpha - alpha // 4
  c = (20 * b - 2442) // 7305
  d = 1461 * c // 4
  e = 10000 * (b - d) // 306001
  day = b - d - 306001 * e // 10000
  month = e - 1 if e < 14 else e - 13
  return (c - 4716 if month > 2 else c - 4715, month, day)


def strip_comments(src, base=0):
  """Take the comments out of the source.
    Comments:  -- to end of line;   # to end of line (a hash followed by a space or the end of the line, but not right after a
               digit: `2#` starts a binary literal; #ff is a hex literal);
               --[[ ... ]]  --[[[ ... ]]]  ...: two or more brackets, up to the first run of as many closing ones; the whole is
               one blank: it is replaced by BLANK, and by LINE for every newline inside, which keeps the line numbers right
               but ends no statement and starts no line."""
  out, i, n = [], 0, len(src)

  def blank(text):
    return re.sub(r"[^\n]", " ", text)

  while i < n:
    c = src[i]
    if c in "\"'":                                  # string: copy as is (comments do not start inside)
      j = i + 1
      while j < n and src[j] != c and src[j] != "\n":
        if src[j] == "^" and j + 1 < n and src[j + 1] != "\n":
          j += 1
        j += 1
      end = j + 1 if j < n and src[j] == c else j
      out.append(src[i:end])
      i = end
    elif src.startswith("--", i):
      m = COMMENT_OPEN.match(src, i)
      if m:
        k = len(m[1])
        end = src.find("]" * k, m.end())
        if end == -1:
          line = src.count("\n", 0, i) + 1 + base
          raise CompileError(f"line {line}: comment '{m[0]}' is never closed")
        end += k
        out.append(BLANK + LINE * src.count("\n", i, end))
      else:
        end = src.find("\n", i)
        end = n if end == -1 else end
        out.append(blank(src[i:end]))
      i = end
    elif c == "#" and src[i + 1:i + 2] in (" ", "\n", "") and not (i > 0 and src[i - 1] in "0123456789"):   # `# comment`
      nl = src.find("\n", i)
      end = n if nl == -1 else nl
      out.append(blank(src[i:end]))
      i = end
    else:
      j = i
      while j < n and src[j] not in "\"'-#":
        j += 1
      if j == i:
        j = i + 1
      out.append(src[i:j])
      i = j
  return "".join(out)


# ----------------------------------------------------------------------------
# Lexer  (produces NEWLINE / INDENT / DEDENT tokens as well)
# ----------------------------------------------------------------------------
KEYWORDS = {"if", "elif", "else", "while", "until", "for", "break", "continue", "print", "exit", "function", "return", "skip", "assert", "case", "when", "delete", "record"}
STMT_KW = {"if", "while", "until", "for", "break", "continue", "print", "exit", "return", "skip", "assert", "case", "delete"}

TOKEN_RE = re.compile(r"""
    (?P<ws>[ \r\udc00]+)              # \udc00: a --[[ ]] comment (BLANK)
  | (?P<cnl>\udc01)                   # a newline inside it (LINE)
  | (?P<nl>\n)
  | (?P<hexstr>\#'[^'\n]*')
  | (?P<hextext>\#"[^"\n]*")
  | (?P<hex>\#(?![\[:{])\w*)
  | (?P<ts>\d{4}\.\d{1,2}\.\d{1,2}@\d{1,2}:\d{1,2}:\d{1,2}(?:\.\d{1,6})?(?!\w|\.\d))   # 2026.10.29@12:34:56.123456, 2026.1.5@7:5:3: a timestamp
  | (?P<date>\d{4}\.\d{1,2}\.\d{1,2}(?!\w|\.\d))   # 2026.10.29, 2026.1.5: the day number (CJD), an int
  | (?P<flt>\d+(?:_\d+)*(?:\.\d+(?:_\d+)*(?:[eE][-+_]?\d+(?:_\d+)*)?|[eE][-+_]?\d+(?:_\d+)*))
  | (?P<num>\d\w*(?:\#(?![\[:{])\w*)?)
  | (?P<id>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?)   # m.x: a name of the module m
  | (?P<op>\#\[|\#\{|\#:|\?!=|\?!|&&=|\|\|=|<<=|>>=|\+\+=|\+>=|<\*=|\*>=|\\=|===|==|!=|<=|>=|~~|&&|\|\||<<|>>|\+\+|\+>|<\*|\*>|\+=|-=|//=|//|\*=|/=|%=|\^=|&=|\|=|~=|\.\.\.|\.\.|\.(?=[A-Za-z_])|::|[-+*/%<>=!(){}\[\];,:&|~^\\?@$])
""", re.X | re.A)

UNICODE_FORMS = {"\u2200": "for", "\u2026": "...", "\u03bb": "\\", "\u2261": "===", "\u2208": "::",
                 "\u2203": "if", "\u2204": "else", "\u2264": "<=", "\u2265": ">=", "\u2260": "!=", "\u203c": "!!",
                 "\u221a": "/", "\u221e": "#inf", "\u03c0": "#pi", "\u03c4": "#tau",
                 "\u2227": "&&", "\u2228": "||", "\u03c9": "while", "\u22a2": "assert", "\u2191": "continue",
                 "\u2193": "break", "\u2190": "return", "\u21d0": "exit", "\u2192": "skip", "\u25ca": "elif",
                 "\u25b8": "case", "\u2022": "when", "\u22a5": "print", "\u00a7": "record"}     # ← ⇐ → ◊ ▸ • ⊥ § and ∀ … λ ≡ ∈ ∃ ∄ ≤ ≥ ≠ ‼ √ ∞ π τ ∧ ∨ ω ⊢ ↑ ↓

SIMPLE_ESC = {"@": "\0", "n": "\n", "t": "\t", "r": "\r", "^": "^", '"': '"', "'": "'"}
HEX = "0123456789abcdefABCDEF"

FLOAT_NAMES = {"#inf": math.inf, "#nan": math.nan, "#pi": math.pi, "#tau": math.tau}

# compound assignment:  x op= e   means   x = x op e
COMPOUND = {"+=": "+", "-=": "-", "*=": "*", "/=": "/", "//=": "//", "%=": "%", "^=": "^", "&=": "&", "|=": "|", "~=": "~",
            "&&=": "&&", "||=": "||", "<<=": "<<", ">>=": ">>", "++=": "++", "+>=": "+>", "<*=": "<*", "*>=": "*>", "\\=": "\\", "?!=": "?!"}
SHIFT_OPS = ("<<", ">>", "+>", "<*", "*>")

# a line ending with one of these is not finished: the statement continues (`!` only as the second half of `c ? a ! b`, see tokenize)
CONT_OPS = {"#:", "++", "//", "+", "-", "*", "/", "%", "~~", "===", "==", "!=", "<", "<=", ">", ">=", "&&", "||", "!", "=", ",",
            "&", "|", "~", "^", "?", "?!", "\\"} | set(COMPOUND) | set(SHIFT_OPS)


FLAG_NAMES = {"i": "CHECK_INIT", "b": "CHECK_BOUNDS", "n": "CHECK_OVERFLOW", "a": "CHECK_ASSERTS", "w": "WARN_UNUSED_VALUE", "r": "ROUND_HALF_UP", "m": "DEBUG_HEAP"}


class PVar(tuple):                      # `%V` (a preprocessor variable): a str literal; `if %V:` keeps or drops the code at compile time
  pass


class Chk(tuple):                       # an arithmetic node written by the user: a result that does not fit is a runtime error (CHECK_OVERFLOW);
  pass                                  # the nodes made by the compiler (steps of loops, indexes) are plain tuples and wrap around



def continues(tok):
  return tok[0] == "op" and tok[1] in CONT_OPS


def lex_string(src, pos, line):
  """-> (bytes, kind, new position); kind 'b' for '...' (byte string), 'u' for "..." (unicode)."""
  q, n = src[pos], len(src)
  kind = "u" if q == '"' else "b"
  i, out = pos + 1, bytearray()
  while True:
    if i >= n or src[i] == "\n":
      raise CompileError(f"line {line}: string is not closed")
    c = src[i]
    if c == q:
      return bytes(out), kind, i + 1
    if c != "^":
      out += c.encode("utf-8")
      i += 1
      continue
    e = src[i + 1:i + 2]
    if e in SIMPLE_ESC and e != "":
      out += SIMPLE_ESC[e].encode()
      i += 2
    elif e in ("u", "U"):
      k = 4 if e == "u" else 6
      digits = src[i + 2:i + 2 + k]
      if len(digits) != k or any(d not in HEX for d in digits):
        raise CompileError(f"line {line}: bad escape ^{e}{digits} (needs {k} hex digits)")
      cp = int(digits, 16)
      if cp > 0x10FFFF or 0xD800 <= cp <= 0xDFFF:
        raise CompileError(f"line {line}: bad unicode escape ^{e}{digits}")
      out += chr(cp).encode("utf-8")
      i += 2 + k
    else:
      digits = src[i + 1:i + 3]
      if len(digits) != 2 or any(d not in HEX for d in digits):
        raise CompileError(f"line {line}: bad escape ^{src[i + 1:i + 2]}")
      v = int(digits, 16)
      out += bytes([v]) if kind == "b" else chr(v).encode("utf-8")
      i += 3


def show_char(c):
  """a character for a message, written with the escapes of the language: ^t ^r ^n ^^ ^' ^" ^xx ^uXXXX ^UXXXXXX"""
  if c in "\t\r\n":
    return "^" + {"\t": "t", "\r": "r", "\n": "n"}[c]
  if c in "^'\"":
    return "^" + c
  o = ord(c)
  if o < 32 or o == 127:
    return "^%02x" % o
  if c.isprintable():
    return c
  return "^u%04x" % o if o < 0x10000 else "^U%06x" % o


def tokenize(src, base=0):                 # base: added to the line numbers (a module, the prelude, see LINE_STEP)
  toks, pos, line, n = [], 0, 1 + base, len(src)
  paren, paren_line, paren_char = 0, 0, "("
  paren_saved = []              # paren state of the enclosing level while inside '{ }'
  stacks = [[]]                 # one indentation stack per open '{'
  brace_lines = []
  at_start, colon_pending = True, False
  sets = []                     # (depth of braces, depth of brackets) of the open `#{`: their `}` closes a set, not a block
  head_end = -1             # where a `print` / `!` / `!!` ends: an output file `>>h` `+>f` `*>f` that follows at once (no blank) belongs to the print
  conds, cond_bang = 0, -1      # `?` of conditionals still without their `!`; the index of the last `!` of a conditional

  def add(kind, val):
    toks.append((kind, val, line))

  while pos < n:
    if at_start:              # measure indentation of a new logical line
      p, col = pos, 0
      while p < n and src[p] in " \r":
        if src[p] == " ":
          col += 1
        p += 1
      while p < n and src[p] in " \r" + BLANK + LINE:        # the indentation ends where a comment starts
        p += 1
      if p < n and src[p] != "\n":
        at_start = False
        if src[p] != "}":
          cur = stacks[-1]
          if not cur:
            cur.append(col)
          elif col > cur[-1]:
            if not colon_pending:
              raise CompileError(f"line {line}: unexpected indentation")
            cur.append(col)
            add("indent", None)
          elif col < cur[-1]:
            popped = False
            while len(cur) > 1 and col < cur[-1]:
              cur.pop()
              add("dedent", None)
              popped = True
            if popped and col > cur[-1]:
              raise CompileError(f"line {line}: inconsistent indentation")
        colon_pending = False

    if head_end == pos and src.startswith((">>", "*>", "+>"), pos):     # print>>h  !*>f ...: the file of the print (with a blank it is the first item)
      toks.append(("op", "P" + src[pos:pos + 2], line))
      pos += 2
      head_end = -1
      continue
    head_end = -1
    if src[pos] in "\"'":
      data, kind, pos = lex_string(src, pos, line)
      toks.append(("str", (data, kind), line))
      continue
    neg = src[pos] == "_" and (src[pos + 1:pos + 2].isdigit() or (src[pos + 1:pos + 2] == "#" and src[pos + 2:pos + 3].isalnum())
                               or (UNICODE_ALIASES and src[pos + 1:pos + 2] in ("\u221e", "\u03c0", "\u03c4")))
    # _5 _0xff _2#101 _#ff _1.5: a number with the minus sign (version 8.0)
    if neg:
      pos += 1
    if UNICODE_ALIASES and src[pos] in UNICODE_FORMS:     # ∀ is `for`, … is `...`, λ is `\`, ≡ is `~~`, ∈ is `::`
      text = UNICODE_FORMS[src[pos]]
      kind = "hex" if text in FLOAT_NAMES else "id" if text.isalpha() else "op"       # ∞ π τ are the float literals #inf #pi #tau
      pos += 1
      if text in ("&&", "||") and src[pos:pos + 1] == "=" and src[pos + 1:pos + 2] != "=":     # `∧=` `∨=` are `&&=` `||=`
        text += "="
        pos += 1
    elif src.startswith("!!", pos) and (not toks or toks[-1][0] in ("nl", "indent", "dedent") or (toks[-1][0] == "op" and toks[-1][1] in (";", ":", "{", "}"))):
      text, kind = "!!", "op"                           # `!!` at the start of a statement: print without separators
      pos += 2
    else:
      m = TOKEN_RE.match(src, pos)
      if not m:
        if src[pos] == "." and src[pos + 1:pos + 2].isdigit():
          raise CompileError(f"line {line}: bad number '.{src[pos + 1]}...' (a float needs digits before the dot: 0.5)")
        raise CompileError(f"line {line}: unexpected character '{show_char(src[pos])}'")
      kind, text = m.lastgroup, m.group()
      pos = m.end()
    ntok = len(toks)
    try:
      if kind == "nl":
        if paren == 0 and not (toks and continues(toks[-1]) and (toks[-1][1] != "!" or cond_bang == len(toks) - 1)):
          if toks and toks[-1][0] != "nl":
            colon_pending = toks[-1][0] == "op" and toks[-1][1] in (":", "::")
            add("nl", None)
          at_start = True
        line += 1
      elif kind == "ws":
        pass
      elif kind == "cnl":
        line += 1
      elif kind == "flt":                                  # 1.5   1.5e-3 (or 1.5e_3)   2e10   (digits may contain '_')
        if pos < n and (src[pos].isalnum() or src[pos] == "_" or (src[pos] == "." and src[pos + 1:pos + 2] != ".")):
          raise CompileError(f"line {line}: bad number '{text}{src[pos]}...'")
        v = float(text.replace("e_", "e-").replace("E_", "E-").replace("_", ""))
        if v == float("inf"):
          raise CompileError(f"line {line}: float literal too large")
        toks.append(("flt", v, line))
      elif kind == "hextext":
        raise CompileError(f"line {line}: a hex string is written with single quotes: #'01 02 ff' (a str of these bytes); there is no hex form of a text")
      elif kind == "hexstr":                               # #'01020304 05ff': the str of these bytes (blanks are ignored)
        body = text[2:-1]
        digits = body.replace(" ", "").replace("\t", "")
        if not re.fullmatch(r"[0-9a-fA-F]*", digits):
          raise CompileError(f"line {line}: bad hex string {text} (only hex digits and blanks: #'01 02 ff')")
        if len(digits) % 2:
          raise CompileError(f"line {line}: bad hex string {text}: an odd number of hex digits (two digits make a byte)")
        toks.append(("str", (bytes.fromhex(digits), "b"), line))
      elif kind == "num" and "#" in text:                  # binary literal 2#0001_1011
        m = re.fullmatch(r"2#([01]+(?:_[01]+)*)", text)
        if not m:
          raise CompileError(f"line {line}: bad binary literal '{text}' (the form is 2#0001_1011, base 2 only)")
        v = int(m.group(1).replace("_", ""), 2)
        if v >= 2 ** 64:
          raise CompileError(f"line {line}: binary literal too large")
        toks.append(("hex", v - 2 ** 64 if v >= 2 ** 63 else v, line))     # (same token kind as #hex: already wrapped)
      elif kind == "num" and text[:2] in ("0x", "0X"):    # hexadecimal literal 0xFF (the same as #FF)
        if not re.fullmatch(r"0[xX][0-9a-fA-F]+(_[0-9a-fA-F]+)*", text):
          raise CompileError(f"line {line}: bad hex literal '{text}' (the form is 0xFF or 0xFF_FF)")
        v = int(text[2:].replace("_", ""), 16)
        if v >= 2 ** 64:
          raise CompileError(f"line {line}: hex literal too large")
        toks.append(("hex", v - 2 ** 64 if v >= 2 ** 63 else v, line))
      elif kind == "num":
        if not re.fullmatch(r"\d+(_\d+)*", text):
          hint = ""
          if "_" in text:
            hint = " ('_' is allowed only between digits)"
          elif re.fullmatch(r"0[bB][01]+", text):
            hint = f" (binary literals are written 2#{text[2:]})"
          raise CompileError(f"line {line}: bad number '{text}'{hint}")
        if pos < n and src[pos] == "." and src[pos + 1:pos + 2] != ".":     # `1.` is wrong, `1..` and `1...` are the bounds of `for`
          raise CompileError(f"line {line}: bad number '{text}.' (a float needs digits after the dot: {text}.0)")
        toks.append(("num", int(text.replace("_", "")), line))
      elif kind == "ts":
        dpart, tpart = text.split("@")
        ymd = tuple(int(x) for x in dpart.split("."))
        if neg:                                        # _4712.01.01@...: the sign of the year, not of the number
          ymd = (-ymd[0],) + ymd[1:]
        if "." in tpart:
          hms_s, frac_s = tpart.split(".")
          us = int(frac_s.ljust(6, "0"))
        else:
          hms_s, us = tpart, 0
        hh, mm, ss = (int(x) for x in hms_s.split(":"))
        dn = ymd2dn(*ymd)
        if dn < 0 or not 1 <= ymd[1] <= 12 or dn2ymd(dn) != ymd or not (0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59):
          raise CompileError(f"line {line}: bad timestamp '{'_' if neg else ''}{text}'")
        tsv = (TS_BASE_DAYS + dn) * US_PER_DAY + ((hh * 60 + mm) * 60 + ss) * 1000000 + us
        toks.append(("hex", tsv, line))
        neg = False
      elif kind == "date":
        ymd = tuple(int(x) for x in text.split("."))
        if neg:
          ymd = (-ymd[0],) + ymd[1:]
        dn = ymd2dn(*ymd)
        if dn < 0 or not 1 <= ymd[1] <= 12 or dn2ymd(dn) != ymd:
          raise CompileError(f"line {line}: there is no date {'_' if neg else ''}{text}")
        toks.append(("hex", dn, line))                 # (a signed int token, as #hex)
        neg = False
      elif kind == "hex" and text in FLOAT_NAMES:          # #inf #nan #pi #tau: float literals
        toks.append(("flt", FLOAT_NAMES[text], line))
      elif kind == "hex":
        if not re.fullmatch(r"#[0-9a-fA-F]+(_[0-9a-fA-F]+)*", text):
          raise CompileError(f"line {line}: bad hex literal '{text}'")
        v = int(text[1:].replace("_", ""), 16)
        if v >= 2 ** 64:
          raise CompileError(f"line {line}: hex literal too large")
        toks.append(("hex", v - 2 ** 64 if v >= 2 ** 63 else v, line))
      elif kind == "id" and text == "print" and src[pos:pos + 1] == "!" and src[pos:pos + 2] != "!=":
        toks.append(("op", "!!", line))                # `print!` (no blank): print without separators, the same as `!!`
        pos += 1
      elif kind == "id":
        toks.append(("kw" if text in KEYWORDS else "id", text, line))
      else:
        if text in ("(", "[", "#[", "#{"):
          paren += 1
          paren_line, paren_char = line, text
          if text == "#{":
            sets.append((len(stacks), paren))
        elif text == "}" and sets and sets[-1] == (len(stacks), paren):
          sets.pop()
          paren -= 1
        elif text in (")", "]"):
          paren -= 1
          if paren < 0:
            raise CompileError(f"line {line}: unmatched '{text}'")
        elif text == "{":
          stacks.append([])
          brace_lines.append(line)
          paren_saved.append((paren, paren_line))     # newlines count again inside { }
          paren = 0
        elif text == "}":
          if len(stacks) == 1:
            raise CompileError(f"line {line}: unmatched '}}'")
          if paren:
            raise CompileError(f"line {paren_line}: '{paren_char}' is never closed")
          paren, paren_line = paren_saved.pop()
          brace_lines.pop()
          for _ in stacks.pop()[1:]:       # close indented blocks still open
            add("dedent", None)
        if text in ("?", "!") and toks:                # after an operand they belong to `c ? a ! b`
          k0, v0, _ = toks[-1]
          if k0 in ("num", "hex", "flt", "str", "id") or (k0 == "op" and v0 in (")", "]", "}")):
            if text == "?":
              conds += 1
            elif conds:
              conds -= 1
              cond_bang = len(toks)
        toks.append(("op", text, line))
    except CompileError as err:
      if neg:                                        # the message names the literal with its underscore
        raise CompileError(str(err).replace("'" + text, "'_" + text, 1))
      raise
    if len(toks) > ntok:                             # the head of a print: `print`, `print!`, `!`, `!!` (at the start of a statement)
      k0, v0, _ = toks[-1]
      before = toks[-2] if len(toks) > 1 else None
      if (k0 == "kw" and v0 == "print") or (k0 == "op" and v0 in ("!", "!!") and (before is None or before[0] in ("nl", "indent", "dedent") or (before[0] == "op" and before[1] in (";", ":", "{", "}")))):
        head_end = pos
    if neg:                                          # negate the number token that was just added
      k, v, ln = toks[ntok]
      if k == "flt":
        v = -v
      elif k == "num":
        v = -v
        if v < INT_MIN:
          raise CompileError(f"line {line}: integer literal too large")
      else:                                          # hex / binary: the value is wrapped to 64 bits
        v = (-v + 2 ** 63) % 2 ** 64 - 2 ** 63
      toks[ntok] = (k, v, ln)

  if paren:
    raise CompileError(f"line {paren_line}: '{paren_char}' is never closed")
  if brace_lines:
    raise CompileError(f"line {brace_lines[-1]}: '{{' is never closed")
  if toks and toks[-1][0] != "nl":
    add("nl", None)
  for _ in stacks[0][1:]:
    add("dedent", None)
  add("eof", None)
  return toks


# ----------------------------------------------------------------------------
# Parser -> AST (tuples)
#   statements (line is always the last element, except where noted):
#     ("assign", name, expr, line, mode[, True if it defines a constant])   ("print", items, line)   ("if", cond, then, else, line)
#     ("while", cond, body, line)  ("exit", e, line)  ("exprstmt", e, line)  ("return", e|None, line)
#     ("loop", init, cond|None, body, step, line)   `for` and `until`: init, then [cond: exit if false], body, step (`continue` goes to the step), again
#     ("fn", Scope)  ("block", stmts)  ("skip",)  ("break",)  ("continue",)
#   expressions:
#     ("num", n) ("flt", x) ("arr", "int"|"float", [items]) ("var", name, line, mode) ("fnlit", Scope) ("call", callee, args, line)
#     ("bin", op, l, r) ("cmp", ops, operands) ("and"/"or", l, r) ("pos"/"neg"/"not"/"bnot"/"rand"/"abs"/"prime"/"sqrt"/"cbrt"/"lo"/"hi", e)
#   mode: None = plain name, "^" = global (^x), "@" = variable of an enclosing function (@x)
# ----------------------------------------------------------------------------
INT_MAX = 2 ** 63 - 1
INT_MIN = -(2 ** 63)
MAX_PARAMS = 20
PRUNE_RUNTIME = not os.environ.get("KOTA_NO_PRUNE")   # leave out the runtime routines that the program cannot reach (Asm.prune); set KOTA_NO_PRUNE=1: every .exe has all of them
MAX_RET = 20                            # values of a `return a, b, c` (the first in rax, the others in the result buffer: MAX_RET - 1 cells)
MAX_MULTI = 20                          # variables in a multiple assignment `a, b = e1, e2`


class SetLine(int):
  """the line of the array of the items of a set literal (the messages say "set")"""


def is_const_name(name):
  """names made of capitals (digits and _ allowed) with at least one letter are constants: MAX_SPEED, X2, _N"""
  name = name.rpartition(".")[2]        # m.MAX: the module's name does not count
  return re.fullmatch(r"[A-Z0-9_]*[A-Z][A-Z0-9_]*", name) is not None


def describe(tok):
  k, v, _ = tok
  if k == "eof":
    return "end of file"
  if k == "nl":
    return "end of line"
  if k == "indent":
    return "unexpected indentation"
  if k == "dedent":
    return "end of indented block"
  if k == "str":
    return "a string"
  return repr(v)


class Scope:
  """The global scope (parent None) or one function.
    slots: global scope -> {name: index in .data}; function -> {name: rbp offset}
    Frame layout of a function:
        [rbp+16] closure pointer, params above it, locals below rbp.
    Variables captured by nested functions live in heap boxes (see `boxed`);
    `free` lists the boxes a function receives through its closure."""

  def __init__(self, name, parent, params=()):
    self.name, self.parent = name, parent
    self.depth = 0 if parent is None else parent.depth + 1
    self.params = list(params)
    self.rest = False                   # the last parameter is `*name`: an array of the rest of the arguments
    n = len(self.params)
    self.slots = {p: 24 + 8 * (n - 1 - i) for i, p in enumerate(self.params)}
    self.nlocals = 0
    self.named_fns = []                 # `fn name ...` definitions directly in this scope
    self.globals_decl, self.nonlocal_decl = set(), set()    # names used as ^x / \x here
    self.body, self.label = None, None
    self.defined = set(self.params)     # used by codegen (use-before-assignment check)
    self.boxed = set()                  # own variables captured by nested functions
    self.free = {}                      # (owner scope, name) -> index in closure
    self.queued = False
    self.consts = {}                    # constants defined in this scope: name -> line
    self.ty, self.checked = None, False  # used by the type checker
    self.ret_value_line = None          # line of the first `return expr` of this function (None: no value is returned: the function is void)
    self.ret_naked_line = None          # line of the first `return` without a value
    self.ret_arity = None               # how many values every `return` of this function gives (None: none yet)
    self.flags = dict(parent.flags) if parent is not None else {}   # the switches of this scope (letters of FLAG_NAMES); a function starts with those of the scope around it
    self.used = {}                      # switch -> the line of the first code of this scope that depends on it (a pragma after it is too late)
    self.local_flags = set()            # the switches that a pragma set in this scope


def is_assert_const(node):
  """True for a literal or fully constant container in `assert expr op const`."""
  k = node[0]
  if k in ("num", "flt", "bstr", "btext", "arr", "nullfn", "nil"):
    return True
  if k == "alit":
    return all(is_assert_const(x) for x in node[1])
  if k == "dlit":
    return all(is_assert_const(a) and is_assert_const(b) for a, b in node[1])
  if k in ("reshape", "mkdict"):
    return is_assert_const(node[1]) and is_assert_const(node[2])
  if k in ("neg", "pos", "mkset"):
    return is_assert_const(node[1])
  return False


ZERO_LITERALS = ("num", "flt", "bstr", "btext", "nullfn")   # the nodes that can be an operand of `#:` (the checker looks at the value: it must be zero)
PURE_KINDS = {"var", "num", "flt", "bstr", "btext", "arr", "alit", "dlit", "nullfn", "nil", "pos", "neg", "not", "bnot", "bin", "and", "cond", "elvis",
              "aeq", "in", "size", "index", "slice", "reshape", "sqrt", "cbrt", "ifloor", "iceil", "fround", "prime", "amp", "range", "mkdict", "mkset"}


def is_pure(node):
  """True if evaluating the expression twice is the same as once: only operations of PURE_KINDS (no call, no random number, no input, no lifted loops)"""
  if isinstance(node, list):
    return all(is_pure(x) for x in node)
  if isinstance(node, tuple):
    if node and isinstance(node[0], str):
      if node[0] not in PURE_KINDS:
        return False
      return all(is_pure(x) for x in node[1:])
    return all(is_pure(x) for x in node)
  return True


def clone_node(node):
  """a copy of an expression with new tuples (the checker keeps its facts by the identity of a node, so every use of an expression needs its own)"""
  if isinstance(node, list):
    return [clone_node(x) for x in node]
  if isinstance(node, tuple):
    return tuple(clone_node(x) for x in node)
  return node


def render_tokens(toks):
  """the source text of some tokens as one line, for the report of a failed assert (the spelling of numbers and the spaces are normalised)"""
  out, prev, prefix = [], None, False
  for k, v, _ in toks:
    if k in ("nl", "indent", "dedent", "eof"):
      return ""                                           # not a simple one-line expression: no text
    if k in ("num", "hex"):
      t = str(v)
    elif k == "flt":
      t = repr(v)
      for name, x in FLOAT_NAMES.items():                 # the named floats keep their names
        if abs(v) == x or (v != v and x != x):
          t = ("_" if math.copysign(1.0, v) < 0 else "") + name
    elif k == "str":
      data, kind = v
      q = "'" if kind == "b" else '"'
      body = "".join(f"^{ord(ch):02x}" if ch in (q, "^") or ord(ch) < 32 else ch for ch in data.decode("utf-8", "replace"))
      t = q + body + q
    else:
      t = v
    operand_before = prev is not None and (prev[0] in ("num", "hex", "flt", "str", "id") or prev[1] in (")", "]", "}"))
    unary = k == "op" and t in ("#:", "-", "!", "~", "?", "\\", "^", "@", "/", "//", "<<", ">>", ">", "&", "~~", "++", "*", "<", "<=", ">=") and not operand_before
    if out and not prefix and t not in (")", "]", "}", ",", ";", ".") and not (t in ("(", "[") and operand_before) and out[-1] != "." and not (out[-1] in ("(", "[", "#[", "#{")):
      out.append(" ")
    out.append(t)
    prefix = unary
    prev = (k, t)
  text = "".join(out)
  return text if len(text) <= 120 else text[:117] + "..."


def split_uncalled(ast):
  """-> (what is compiled, the top-level functions that nothing reaches from the statements of the program and the modules)"""
  fns = {s[1].name: s for s in ast if s[0] == "fn"}
  seen, done, todo = set(), set(), [s for s in ast if s[0] != "fn"]
  while todo:
    x = todo.pop()
    if isinstance(x, Scope):
      if id(x) not in done:
        done.add(id(x))
        todo.append(x.body)
    elif isinstance(x, (tuple, list)):
      todo.extend(x)
    elif isinstance(x, dict):
      todo.extend(x.values())
    elif isinstance(x, str) and x in fns and x not in seen:
      seen.add(x)
      todo.append(fns[x][1])
  dead = [s for s in ast if s[0] == "fn" and s[1].name not in seen]
  return [s for s in ast if not (s[0] == "fn" and s[1].name not in seen)], dead


def copy_function(root, suffix):
  """a copy of a function that the checker has not seen yet: new nodes and new scopes, also of the functions inside it (the checker keeps its facts
  by the identity of a node and of a scope)"""
  memo, ids = {}, {}
  def inside(sc):
    while sc is not None:
      if sc is root:
        return True
      sc = sc.parent
    return False
  def walk(x):
    if isinstance(x, Scope):
      if not inside(x):
        return x
      if x not in memo:
        new = memo[x] = Scope.__new__(Scope)
        if x is not root:
          walk(x.parent)
        for k, v in x.__dict__.items():
          new.__dict__[k] = memo.get(v, v) if k == "parent" else walk(v) if k in ("body", "named_fns") else copy.copy(v)
        new.label = x.label + suffix
      return memo[x]
    if isinstance(x, list):
      return [walk(y) for y in x]
    if isinstance(x, tuple):
      if id(x) not in memo:
        items = [walk(y) for y in x]
        if len(items) == 3 and items[0] == "rest":          # (e[2] is the id of a call node)
          items[2] = ids.get(items[2], items[2])
        new = memo[id(x)] = type(x)(items)
        ids[id(x)] = id(new)
      return memo[id(x)]
    if isinstance(x, dict):
      return {k: walk(v) for k, v in x.items()}
    return x
  return walk(root)


def type_sig(t, seen=()):
  """a key of a fully known type, None if a part of it is not known"""
  t = prune(t)
  if t.kind == "var":
    return None
  if id(t) in seen:
    return "@"
  if t.kind in ("array", "set", "dict", "fn", "tuple"):
    seen = seen + (id(t),)
    parts = [type_sig(x, seen) for x in (t.params or [])]
    if t.kind == "fn":
      parts.append(type_sig(t.ret, seen))
    if None in parts:
      return None
    return f"{t.kind}{'*' if t.rest else ''}({','.join(parts)})"
  return f"{t.kind}{t.ret}" if t.kind == "lib" else f"record {t.ret.name}" if t.kind == "record" else t.kind


MAX_COPIES = 50                           # versions of one function (a recursion that changes the types of its arguments never ends)


class RecDecl:
  """`record Name: a, b`: the fields and (for the Checker) one type for each of them in the whole program"""
  def __init__(self, name, num=-1):
    self.num = num                      # its number in type codes (see type_code)
    self.name, self.fields, self.types, self.ty, self.line = name, [], [], None, 0


NO_RECORD = RecDecl("?")                # the type of a value that is only ever ^0


class Parser:
  def __init__(self, toks):
    self.t = toks
    self.i = 0
    self.global_scope = Scope("<main>", None)
    self.global_scope.flags = {f: globals()[n] for f, n in FLAG_NAMES.items()}     # the switches of the program: the defaults or the command line, then the pragmas
    self.fixed = set()                  # the switches given on the command line: a pragma does not change them
    self.scopes = [self.global_scope]   # all the scopes
    self.scope = self.global_scope
    self.vars = self.global_scope.slots   # name -> index (global variables)
    self.fn_globals = set()             # names assigned as ^x inside some function
    self.ntemp = 0                      # hidden variables of the multiple assignments (%0, %1, ...)
    self.nfuncs = 0
    self.closed_at = -1                 # token index right after a consumed line end / dedent
    # strings 0..24 are used by the runtime
    self.strings = [b"\n", b"runtime error: division by zero\n",
                    b"runtime error: call of an unset function\n",
                    b"runtime error: negative exponent\n",
                    b"runtime error: power of a negative number with a fractional exponent\n",
                    b"runtime error: bad argument of '?'\n",
                    b"runtime error: out of memory\n", b" ",
                    b"runtime error: square root of a negative number\n",
                    b"runtime error: bad number in a string\n",
                    b"runtime error: bad format\n",
                    b"runtime error: array index out of range\n",
                    b"runtime error: bad array size\n",
                    b"runtime error: an empty array cannot be extended\n",
                    b"runtime error: negative repeat count\n",
                    b"runtime error: string index out of range\n",
                    b"runtime error: slice out of range\n",
                    b"runtime error: the assigned array has a different length than the slice or the index array\n",
                    b"runtime error: cannot read the file\n",
                    b"runtime error: bad character code\n",
                    b"runtime error: a byte value must be from 0 to 255\n",
                    b"runtime error: strings of different lengths in a bit operation\n",
                    b"runtime error: arrays of different lengths in an operation\n",
                    b"runtime error: key not found in the dictionary\n",
                    b"runtime error: the float does not fit into an int\n",
                    b"runtime error: bad date or date component in '@'\n",
                    b"runtime error: logarithm of a number that is not above zero\n",
                    b"runtime error: integer overflow\n",
                    b"runtime error: the int is not exact as a float\n",
                    b"runtime error: the number of values is not the number of variables\n",
                    b"runtime error: cannot write the file\n",
                    b"runtime error: bad file handle\n",
                    b"runtime error: too many open files\n",
                    b"runtime error: '*' gives a wrong number of values\n",
                    b"runtime error: the record is ^0 (no record)\n",
]
    self.byte_strings = []              # str literals (bytes), stored in .data as [u64 length][bytes]
    self.text_strings = []              # text literals (lists of code points), stored as [u64 count][u32 ...]
    self.loop_depth = 0
    self.no_in_depth = None             # set while the bounds of `for i=a::` are read: `::` is not the operator "in" there
    self.renames = []                   # names of the loop variables of the list comprehensions being parsed: {name: hidden name}
    self.nblock = 0                     # how many blocks are open in the current scope (a function body is one block)
    self.when_line = None               # the line of `when` while its one-line body is parsed: an `if` there takes `else` / `elif` on that line only
    self.ctx = []                       # open '(' / '{' (innermost last)
    self.del_depth = self.del_all = None   # in the target of 'delete' (delete_stmt)
    self.warnings = []
    self.defines = {}                   # the preprocessor variables (-dV=X): name -> str
    self.dropping = 0                   # > 0: parsing the code of an `if %V:` that is not compiled (what it defines does not exist)
    self.in_library = False             # parsing the source of a library function written in Kota: it may use the internal functions \1 ...
    self.kota_libs = set()              # the numbers of the library functions written in Kota that the program uses
    self.records = {}                   # name -> RecDecl
    self.repr_names = set()             # the entries of REPR_LIB to add (the second pass: see compile_source)
    self.repr_records = {}              # the fields of the records (for the functions of \\30 that print and compare them)
    self.ns = Names(None)               # the names of the file being parsed
    self.modules = {}                   # the loaded modules: name -> (real path, exported names)
    self.loading = []                   # the files whose imports are being loaded: (real path, name)
    self.files = [None]                 # names of the files: 0 is the main one, the modules follow (see LINE_STEP)
    self.cur_dir = os.getcwd()          # the directory of the file being parsed: its modules are found there

  def set_source(self, path):           # the main file (None: the source is not a file: modules are searched in the current directory)
    if path is not None:
      self.cur_dir = os.path.dirname(os.path.abspath(path))
      self.loading.append((os.path.normcase(os.path.realpath(path)), os.path.basename(path).rpartition(".")[0]))

  # -- helpers
  def peek(self):
    return self.t[self.i]

  def next(self):
    tok = self.t[self.i]
    self.i += 1
    return tok

  def is_(self, val):
    k, v, _ = self.peek()
    return k in ("op", "kw") and v == val

  def accept(self, val):
    if self.is_(val):
      self.i += 1
      return True
    return False

  def expect(self, val):
    if not self.accept(val):
      raise CompileError(f"line {self.peek()[2]}: expected {val!r}, found {describe(self.peek())}")

  def err(self, msg):
    raise CompileError(f"line {self.peek()[2]}: {msg}")

  def skip_nl(self):
    while self.peek()[0] == "nl":
      self.i += 1

  def skip_seps(self):                    # blank lines
    while self.peek()[0] == "nl":
      self.i += 1

  def after_stmt(self):                   # one ';' may follow a statement that ended without it: `{..}; x = 1`
    if self.is_(";") and self.t[self.i - 1][:2] != ("op", ";") and self.t[self.i - 1][0] not in ("nl", "indent", "dedent"):
      self.i += 1
      self.closed_at = self.i

  def next_stmt(self):
    s = self.stmt()
    self.after_stmt()
    return s

  def at_end(self):                       # nothing follows (used where an expression is optional)
    k, v, _ = self.peek()
    return (k in ("nl", "eof", "dedent")
            or (k == "op" and v in (";", "}", ")", "]", ","))
            or (k == "op" and v == "!" and self.ctx and self.ctx[-1] == "?")
            or (k == "kw" and v in STMT_KW | {"else", "elif", "when"}))

  def end_stmt(self):
    """A statement ends at a line end, ';', a closing bracket, 'else'/'elif'/'when' or the start of
        another statement (keyword)."""
    if self.i == self.closed_at:        # a nested body (fn literal) already consumed the line end
      return
    if self.accept(";"):
      self.closed_at = self.i
      return
    k, v, _ = self.peek()
    if k == "nl":
      self.i += 1
      self.closed_at = self.i
    elif k in ("eof", "dedent"):
      pass
    elif k == "op" and (v in ("}", "{") or (v in (")", "]", ",") and self.ctx and self.ctx[-1] == "(")
                        or (v == "!" and self.ctx and self.ctx[-1] == "?")):
      pass
    elif k == "kw" and (v in STMT_KW or v in ("else", "elif", "when", "function")):
      pass
    else:
      self.err(f"expected end of statement, found {describe(self.peek())}")

  # -- statements
  def program(self):
    stmts = []
    while True:
      self.skip_seps()
      if self.peek()[0] == "eof":
        return stmts
      stmts.append(self.next_stmt())

  def use(self, f, line):                 # code that depends on the switch f is compiled here: a pragma for f after it is too late
    sc = self.scope
    while sc is not None:
      sc.used.setdefault(f, line)
      if f in sc.local_flags:
        break                               # this scope has its own value
      sc = sc.parent

  def chk(self, node):                    # an arithmetic node written by the user: checked for overflow if the switch t is on
    line = self.t[self.i - 1][2]
    self.use("n", line)
    return Chk(node) if self.scope.flags["n"] else node

  def compound(self, op, cur, v, line):   # the value of  cur op= v
    if op == "?!":
      return ("elvis", cur, v, line)
    self.use("n", line)
    if op in ("&&", "||"):
      return ("and" if op == "&&" else "or", cur, v)
    return Chk(("bin", op, cur, v)) if self.scope.flags["n"] else ("bin", op, cur, v)

  def pragma(self, line):                 # %+x, %-x: the switch x (a letter of FLAG_NAMES) on / off, for the program (at its top level) or for the function it is in
    self.next()                           # %
    k, sign, _ = self.next()
    k2, f, _ = self.peek()
    f = f.rpartition(".")[2] if k2 == "id" else f      # (in a module the letter is renamed like a name)
    if k == "str":
      raise CompileError(f"line {line}: there is no include '%\"file\"' any more: write the file as a module and import it with '< name'")
    if k != "op" or sign not in ("+", "-") or k2 != "id" or f not in FLAG_NAMES:
      raise CompileError(f"line {line}: expected a switch (%+x or %-x, x is one of {' '.join(FLAG_NAMES)}) after '%'")
    self.next()
    if self.nblock != (0 if self.scope.parent is None else 1):
      raise CompileError(f"line {line}: '%{sign}{f}' can only be written directly at the top level of the program or of a function (not inside an 'if', a loop or another block)")
    if f == "m" and self.scope.parent is not None:
      raise CompileError(f"line {line}: '%{sign}m' works on the whole program: it cannot be inside a function")
    self.end_stmt()
    if f in self.fixed:                   # the command line decides
      return ("skip",)
    sc = self.scope
    if f in sc.used:
      raise CompileError(f"line {line}: '%{sign}{f}' is too late: code that depends on this switch was compiled at line {sc.used[f]}")
    sc.flags[f] = sign == "+"
    sc.local_flags.add(f)
    return ("skip",)

  # -- modules (version 82): the header `>a,b` (export) and `<m,*m2` (import) of a file. A module
  #    is only a renaming of its tokens: every name x in the module m is m.x, so the checker and the
  #    code generator know nothing about modules.

  def unit(self):
    """the statements of a program or a module (self.ns): the header, the imported modules, the rest.
        A module is entered into self.modules."""
    stmts, exports = self.header()
    self.t = self.t[:self.i] + self.rename(self.t[self.i:])
    for j in range(self.i, len(self.t) - 1):            # the records of this file are known before any use of them
      if self.t[j][:2] == ("kw", "record") and self.t[j + 1][0] == "id":
        self.records.setdefault(self.t[j + 1][1], RecDecl(self.t[j + 1][1], len(self.records)))
    body = self.program()
    stmts += self.prelude() + body
    prefix = self.ns.prefix + "." if self.ns.prefix else ""
    sc = self.global_scope
    top = set(sc.slots) | set(sc.consts) | {f.name for f in sc.named_fns} | set(self.records)
    for name, line in exports:
      if prefix + name not in top:
        raise CompileError(f"line {line}: '{name}' is exported but not defined at the top level of this file")
    if prefix:
      names = {name for name, _ in exports} or {n[len(prefix):] for n in top if n.startswith(prefix)}
      key, name = self.loading[-1]
      self.modules[name] = (key, names)
    return stmts

  def prelude(self):
    """the statements `name = value` of the prelude for the names that this file uses and does not define"""
    own = self.ns.prefix + "." if self.ns.prefix else ""
    sc = self.global_scope
    top = set(sc.slots) | set(sc.consts) | {f.name for f in sc.named_fns}
    lines = [f"{name} = {value}" for name, value in prelude_names(PRELUDE_TEXT).items() if own + name in self.ns.used and own + name not in top]
    return self.parse_text("\n".join(lines) + "\n", "prelude", self.cur_dir) if lines else []

  def header(self):
    """the exports and imports at the top of a file (pragmas may stand among them) ->
        (the statements of the imported modules, the exported names with their lines)"""
    stmts, exports = [], []
    while True:
      self.skip_seps()
      k, v, line = self.peek()
      k2, v2, _ = self.t[min(self.i + 1, len(self.t) - 1)]
      k3 = self.t[min(self.i + 2, len(self.t) - 1)][0]
      if k == "op" and v == ">" and k2 == "id":                     # >a, b
        self.next()
        cont, first = None, True
        while True:
          exports.append((self.plain_name("after '>'" if first else AFTER_COMMA, line), line))
          first = False
          comma = self.peek()
          if not self.accept(","):
            break
          if self.peek()[2] != comma[2]:
            cont = comma[2]
        self.end_list(cont)
      elif k == "op" and (v == "<*" and self.starts_path(1) or v == "<" and (self.starts_path(1) or v2 == "*" and self.starts_path(2))):
                                                                    # < m, *../n, 'a dir/m': items `path` or `*path`
        star = self.next()[1] == "<*"            # (the lexer makes `<*` of `<*m`: it is `<` and `*m` here)
        star = self.accept("*") or star
        cont, first = None, True
        while True:
          path, name = self.module_path("of a module" if first else AFTER_COMMA, line)
          try:
            stmts += self.load(path, name, star, line)
          except CompileError as e:
            if cont is None:
              raise
            raise CompileError(f"{e} (the comma at the end of the line continues the list)") from None
          first = False
          comma = self.peek()
          if not self.accept(","):
            break
          if self.peek()[2] != comma[2]:
            cont = comma[2]
          star = self.accept("*")
        self.end_list(cont)
      elif k == "op" and v == "%" and k2 == "op" and v2 in ("+", "-"):
        stmts.append(self.next_stmt())
      else:
        return stmts, exports

  def end_list(self, cont):
    """the end of the statement after a list of names; cont: the line of a comma at the end of a line (the list went on in the next one)"""
    try:
      self.end_stmt()
    except CompileError:
      if cont is None:
        raise
      raise CompileError(f"line {cont}: the comma at the end of the line continues the list on the next line") from None

  def plain_name(self, what, line):
    k, v, _ = self.next()
    if k != "id" or "." in v or v == "_":
      raise CompileError(f"line {line}: expected a name {what}")
    return v

  def starts_path(self, n):
    k, v, _ = self.t[min(self.i + n, len(self.t) - 1)]
    return k in ("id", "kw", "str") or k == "op" and v == ".."

  def module_path(self, what, line):
    """the path of an import -> (path without '.ko', name of the module). Names, '..' and '/': `lib/m`, `../m`; other characters
    (blanks) need a string: `'my dir/m'`"""
    if self.peek()[0] == "str":
      data = self.next()[1][0]
      path = data.decode("utf-8", "replace")
      name = path.rsplit("/", 1)[-1]
      if "\\" in path:
        raise CompileError(f"line {line}: the directories of a module path are separated by '/'")
      if not re.fullmatch(r"(?!\d)\w+", name) or name == "_":
        raise CompileError(f"line {line}: the last part of the path '{path}' must be the name of a module")
    else:
      parts = []
      while True:
        k, v, _ = self.peek()
        if k == "op" and v == "..":
          self.next()
          parts.append(v)
        elif k == "kw" and self.t[self.i + 1][1] == "/":
          parts.append(self.next()[1])                      # (a directory may have the name of a keyword)
        else:
          parts.append(self.plain_name(what if not parts else "after '/'", line))
        if not self.accept("/"):
          break
        if self.peek()[2] != line and self.peek()[0] != "eof":
          raise CompileError(f"line {line}: expected a name after '/'")
      path, name = "/".join(parts), parts[-1]
      if name == "..":
        raise CompileError(f"line {line}: the path '{path}' must end with the name of a module")
    k, v, at = self.peek()
    if k not in ("nl", "eof") and v not in (",", ";") and at == line:
      raise CompileError(f"line {line}: a module path is made of names, '..' and '/' (other paths are written as strings: <'my dir/m')")
    return path, name

  def load(self, source, name, star, line):
    """`<path` / `<*path`: parses the file path.ko (once) and makes its exports visible -> its statements
        ([] if it was loaded before)"""
    path = os.path.join(self.cur_dir, source + ".ko")
    key = os.path.normcase(os.path.realpath(path))
    keys = [k for k, _ in self.loading]
    if key in keys:
      chain = " -> ".join([n for _, n in self.loading[keys.index(key):]] + [name])
      raise CompileError(f"line {line}: the modules import each other: {chain}")
    stmts = []
    if name not in self.modules:
      try:
        with open(path, encoding="utf-8") as f:
          text = f.read()
      except (OSError, UnicodeDecodeError) as e:
        raise CompileError(f"line {line}: cannot read the module '{name}' ({source}.ko): {getattr(e, 'strerror', None) or e}") from None
      self.loading.append((key, name))
      main = self.defines.pop("MAIN", None)                       # %MAIN is empty in a module
      try:
        stmts = self.parse_text(text, source + ".ko", os.path.dirname(path), module=name)
      finally:
        if main is not None:
          self.defines["MAIN"] = main
      self.loading.pop()
    elif self.modules[name][0] != key:
      raise CompileError(f"line {line}: two different modules have the name '{name}'")
    if not star:
      self.ns.aliases.add(name)
    else:
      for x in sorted(self.modules[name][1]):
        other = self.ns.star.setdefault(x, f"{name}.{x}")
        if other != f"{name}.{x}":
          raise CompileError(f"line {line}: '{x}' is imported from both '{other.partition('.')[0]}' and '{name}'")
    return stmts

  def rename(self, toks):
    """the tokens of a file with every name replaced by the internal one (self.ns)"""
    ns, out = self.ns, []
    plain = {v for k, v, _ in toks if k == "id" and "." not in v}
    def own(v):                                         # a name of this file (or one that a `<*m` gave)
      ns.used.add(f"{ns.prefix}.{v}" if ns.prefix else v)
      return ns.star[v] if v in ns.star else f"{ns.prefix}.{v}" if ns.prefix else v
    def field(names, line):                             # `.x` or `.x.y` after a value: the names of fields stay as they are
      for i, x in enumerate(names.split(".")):
        if i:
          out.append(("op", ".", line))
        out.append(("id", x, line))
    for tok in toks:
      k, v, line = tok
      if k == "id" and out and out[-1][:2] == ("op", "."):
        field(v, line)
        continue
      if k == "id" and v != "_":
        if "." in v:
          module, _, x = v.partition(".")
          if module not in ns.aliases:
            if module not in plain:
              raise CompileError(f"line {line}: '{v}': no module '{module}' is imported here (write <{module} at the top)")
            out.append(("id", own(module), line))       # r.x: a field of the record in the variable r
            out.append(("op", ".", line))
            field(x, line)
            continue
          if x not in self.modules[module][1]:
            raise CompileError(f"line {line}: the module '{module}' does not export '{x}'")
          v = Qualified(v)
        else:
          v = own(v)
        tok = (k, v, line)
      out.append(tok)
    return out

  def parse_text(self, text, name, directory, library=False, module=None):     # the statements of a text that is another file (a module, the prelude, a library function)
    base = len(self.files) * LINE_STEP
    self.files.append(name)
    toks = tokenize(strip_comments(text.replace("\r\n", "\n"), base), base)
    saved = self.t, self.i, self.closed_at, self.cur_dir, self.in_library, self.ns
    self.t, self.i, self.closed_at, self.cur_dir, self.in_library = toks, 0, -1, directory, library
    try:
      if module:
        self.ns = Names(module)
        return self.unit()
      if not library:                     # the lines of the prelude: the names are those of the file
        self.t = self.rename(toks)
      return self.program()
    finally:
      self.t, self.i, self.closed_at, self.cur_dir, self.in_library, self.ns = saved

  def library(self):                                 # the functions of KOTA_LIB that the program uses (a library function that uses another one: the loop goes on)
    stmts, done = [], set()
    names = set(self.repr_names)                     # the functions of \\30 and those that they call
    while True:
      more = {d for n in names for d in repr_lib(n, self.repr_records)[0]} - names
      if not more:
        break
      names |= more
    for n in sorted(names):
      stmts += self.parse_text(repr_lib(n, self.repr_records)[1], "library \\30", self.cur_dir, True)
    while self.kota_libs - done:
      n = min(self.kota_libs - done)
      done.add(n)
      stmts += self.parse_text(KOTA_LIB[n][1], f"library \\{n}", self.cur_dir, True)
    return stmts

  def brace_block(self, body_of_fn=False):
    self.expect("{")
    self.ctx.append("{")
    self.nblock += 1
    stmts = []
    while True:
      self.skip_seps()
      if self.is_("}") and not stmts and not body_of_fn:     # `function f() {}`: the whole function
        self.err("an empty block {} is not allowed (use 'skip' as an empty statement)")
      if self.accept("}"):
        self.ctx.pop()
        self.nblock -= 1
        return stmts
      if self.peek()[0] == "eof":
        self.err("missing '}'")
      stmts.append(self.next_stmt())

  def body_continues(self):               # in a one-line body: does another statement follow?
    if self.t[self.i - 1][0] in ("nl", "dedent"):
      return False                    # the line (or a nested indented block) is finished
    k, v, _ = self.peek()
    if k == "kw" and v in STMT_KW:
      return True
    return not self.at_end()

  def block(self, allman=True, when=None, body_of_fn=False):          # when: the line of the `when` whose block this is
    self.nblock += 1
    try:
      return self.block_(allman, when, body_of_fn)
    finally:
      self.nblock -= 1

  def block_(self, allman, when, body_of_fn):
    save = self.i
    if allman:
      self.skip_nl()                  # allow '{' on the next line
    outer = self.when_line
    if self.is_("{"):
      self.when_line = None
      stmts = self.brace_block(body_of_fn)
      self.when_line = outer
      return stmts
    self.i = save
    if self.accept(":"):
      if self.peek()[0] != "nl":      # one-line body:  if x: print 1; print 2
        if when is not None:
          self.when_line = when
        stmts = []
        while True:
          stmts.append(self.stmt())
          if not self.body_continues():
            self.when_line = outer
            return stmts
      self.when_line = None
      self.skip_nl()
      if self.peek()[0] != "indent":
        self.err("expected an indented block after ':'")
      self.next()
      stmts = []
      while True:
        self.skip_seps()
        if self.peek()[0] == "dedent":
          self.next()
          self.closed_at = self.i
          self.when_line = outer
          return stmts
        if self.peek()[0] == "eof":
          self.when_line = outer
          return stmts
        stmts.append(self.next_stmt())
    self.err(f"expected '{{' or ':', found {describe(self.peek())}")

  # -- variables and scopes
  def declare(self, name, mode, line):
    """register the target of an assignment"""
    sc = self.scope
    if isinstance(name, Qualified) and mode is None and sc.parent is not None and name not in sc.slots:
      raise CompileError(f"line {line}: inside a function write '^{name}' to assign the variable of the module")
    if mode == "^":
      self.global_scope.slots.setdefault(name, len(self.global_scope.slots))
      if sc.parent is not None:
        self.use_marked(name, mode, line)
        self.fn_globals.add(name)
    elif mode == "@":
      self.use_marked(name, mode, line)
    elif sc.parent is None:
      sc.slots.setdefault(name, len(sc.slots))
    elif name in sc.globals_decl:
      raise CompileError(f"line {line}: '{name}' is used as '^{name}' in '{sc.name}', "
                         f"so it cannot also be a local variable there")
    elif name in sc.nonlocal_decl:
      raise CompileError(f"line {line}: '{name}' is used as '@{name}' in '{sc.name}', "
                         f"so it cannot also be a local variable there")
    elif name not in sc.slots:
      sc.nlocals += 1
      sc.slots[name] = -8 * sc.nlocals

  def use_marked(self, name, mode, line):
    """a ^name or @name written inside a function"""
    sc = self.scope
    if mode == "@":
      if sc.parent is None or sc.parent.parent is None:
        raise CompileError(f"line {line}: '@{name}' needs an enclosing function")
    if sc.parent is None:
      return
    if name in sc.slots:
      raise CompileError(f"line {line}: '{name}' is already local to '{sc.name}', "
                         f"it cannot also be used as '{mode}{name}'")
    (sc.globals_decl if mode == "^" else sc.nonlocal_decl).add(name)

  def define_const(self, name, mode, line):
    sc = self.scope
    if mode is not None and sc.parent is not None:
      raise CompileError(f"line {line}: constant '{name}' cannot be written as {mode}{name} "
                         f"(a constant belongs to the scope where it is defined)")
    if self.nblock != (0 if sc.parent is None else 1):
      raise CompileError(f"line {line}: constant '{name}' can only be defined directly at the top level of the program "
                         f"or of a function (not inside an 'if', a loop or another block)")
    if name in sc.consts:
      raise CompileError(f"line {line}: constant '{name}' is already defined (line {sc.consts[name]})")

  def chain_target(self):
    """another target of `a = b = c = e` ahead: `name =`, `^name =` or `@name =` (a plain `=`, not a compound operator): consume it, return (name, mode, line), else None"""
    last = len(self.t) - 1
    t0, t1, t2 = (self.t[min(self.i + j, last)] for j in range(3))
    def is_eq(t):
      return t[0] == "op" and t[1] == "="
    if t0[0] == "id" and is_eq(t1):
      self.i += 2
      return (t0[1], None, t0[2])
    if t0[0] == "op" and t0[1] in ("^", "@") and t1[0] == "id" and is_eq(t2):
      self.i += 3
      return (t1[1], t0[1], t1[2])
    return None

  def assign(self, name, mode):
    optok = self.next()                     # '=' or a compound operator like '+='
    line, op = optok[2], optok[1]
    targets = [(name, mode, line)]
    while op == "=":                        # a = b = c = e: the value is computed once, c gets it, then b = c, then a = b
      t = self.chain_target()
      if t is None:
        break
      targets.append(t)
    e = self.expr()
    if op == "=" and e[0] in ("index", "slice") and self.is_("="):     # an item or a slice further on in the chain: x = a[0] = e
      return self.chain_rest([("name", n, m, l) for n, m, l in targets], e, line)
    if op != "=":                           # x op= e   ->   x = x op e
      if is_const_name(name):
        raise CompileError(f"line {line}: constant '{name}' cannot be changed")
      cur = ("var", name, line, mode)
      bop = COMPOUND[op]
      e = self.compound(bop, cur, e, line)
    self.end_stmt()
    nodes = []
    for tname, tmode, tline in reversed(targets):          # the last target first
      nodes.append(self.assign_node(tname, tmode, tline, e))
      e = ("var", tname, tline, tmode)                     # the next target (to the left) takes the value from this one
    return nodes[0] if len(nodes) == 1 else ("block", nodes)

  def hidden(self, line):
    name = f"%{self.ntemp}"
    self.ntemp += 1
    self.declare(name, None, line)
    return name

  def loop_target(self):
    """the variable of `for`: name, ^name or @name -> (name, mode, line)"""
    mode = None
    if self.peek()[0] == "op" and self.peek()[1] in ("^", "@"):
      mode = self.next()[1]
    t = self.next()
    if t[0] != "id":
      raise CompileError(f"line {t[2]}: expected a variable name in 'for', found {describe(t)}")
    if is_const_name(t[1]):
      raise CompileError(f"line {t[2]}: constant '{t[1]}' cannot be the variable of 'for'")
    return (t[1], mode, t[2])

  def clauses(self):
    """after the header of a `for` or of a list comprehension: `if c`, `while c`, `until c`, each at most once (a second one is left for the caller, which
        reports it) -> ([("if" or "while", c)...] in the order of the text, until c or None)"""
    tests, until, seen = [], None, set()
    while self.peek()[0] == "kw" and self.peek()[1] in ("if", "while", "until") and self.peek()[1] not in seen:
      word = self.next()[1]
      seen.add(word)
      c = self.expr()
      if word == "until":
        until = c
      else:
        tests.append((word, c))
    return tests, until

  def wrap_clauses(self, body, tests, until, line, init):
    """the body of a `for` with clauses: `if c`: the steps where c is false are skipped (the step and the `until` test of the next ones still run);
        `while c`: the loop ends at the first step where c is false; `until c`: after a step whose body has run (also by `continue`) the loop ends when c is
        true (a hidden flag says that the body has run). -> (the new body, the statements to put in front of the step)"""
    before_step = []
    if until is not None:
      r = self.hidden(line)
      init.append(("assign", r, ("num", 0), line, None))
      body = [("assign", r, ("num", 1), line, None)] + body
      before_step = [("if", ("var", r, line, None), [("assign", r, ("num", 0), line, None), ("if", until, [("break",)], [], line)], [], line)]
    for word, c in reversed(tests):
      body = [("if", c, body, [], line)] if word == "if" else [("if", c, body, [("break",)], line)]
    return body, before_step

  def for_stmt(self, line, comp=False):
    """for {..} | for: .. | for i=a...b | for i=a..b | for s::array | for i,s::array  ->  a ("loop", init, cond, body, step, line) with a hidden counter"""
    def hv(name, line_=line):
      return ("var", name, line_, None)
    def hset(name, e):
      return ("assign", name, e, line, None)
    if not comp and (self.is_("{") or self.is_(":") or self.peek()[0] == "nl"):
      self.loop_depth += 1
      body = self.block()
      self.loop_depth -= 1
      return ("loop", [], None, body, [], line)
    before_step = []
    t1 = self.loop_target()
    if comp and t1[1] is not None:
      raise CompileError(f"line {line}: a variable of a list comprehension has no ^ or @")
    if self.accept("="):                                   # for i=a...b  for i=a..b  for i=a:b   (a or b may be missing: for i=:b  for i=a::)
      lo, dots = None, None
      tok = self.peek()
      if tok[0] == "op" and tok[1] in ("...", "..", ":"):
        dots = self.next()[1]
      elif tok[0] == "op" and tok[1] == "::":
        raise CompileError(f"line {line}: 'for' needs at least one bound")
      else:
        self.no_in_depth = len(self.ctx)                   # in the bounds `::` is the end of `for i=m::`, not the operator `x::c` (inside brackets it is that operator)
        try:
          lo = self.cond()
        finally:
          self.no_in_depth = None
        tok = self.peek()
        if tok[0] == "op" and tok[1] in ("...", "..", ":"):
          dots = self.next()[1]
        elif tok[0] == "op" and tok[1] == "::":            # `for i=m:: body` is `for i=m: : body`: one ':' is the range, the other one starts the body
          dots = ":"
          self.t[self.i] = ("op", ":", tok[2])
        else:
          raise CompileError(f"line {line}: expected '...', '..' or ':' after the first bound of 'for', found {describe(self.peek())}")
      hi = None
      if not (self.is_(":") or self.is_("{") or self.at_end() or (self.peek()[0] == "kw" and self.peek()[1] in ("if", "while", "until"))):
        self.no_in_depth = len(self.ctx)
        try:
          hi = self.cond()
        finally:
          self.no_in_depth = None
      if lo is None and hi is None:
        raise CompileError(f"line {line}: 'for' needs at least one bound")
      c = self.hidden(line)
      init = [hset(c, ("asint", lo, line, "the first bound of 'for'") if lo is not None else ("num", 1 if dots == "..." else 0))]
      cond = None
      if hi is not None:
        h = self.hidden(line)
        init.append(hset(h, ("asint", hi, line, "the end bound of 'for'")))
        cond = ("bin", "<=" if dots == "..." else "<", hv(c), hv(h))
      body = []
      if not comp:
        tests, until = self.clauses()
        self.loop_depth += 1
        body = self.block()
        self.loop_depth -= 1
        body, before_step = self.wrap_clauses(body, tests, until, line, init)
      names = {}
      if comp:
        names[t1[0]] = self.hidden(line)
        t1 = (names[t1[0]], None, t1[2])
        count = None
        if hi is not None:                                 # the number of steps: hi - lo (+ 1 if hi is included); negative means none
          count = ("bin", "-", hv(h), hv(c))
          if dots == "...":
            count = ("bin", "+", count, ("num", 1))
      pre = [self.assign_node(t1[0], t1[1], t1[2], hv(c))]
    else:                                                  # for s::array   for i,s::array
      t2 = None
      if self.accept(","):
        t2 = self.loop_target()
      if not self.accept("::"):
        raise CompileError(f"line {line}: expected '=' or '::' after the variable of 'for', found {describe(self.peek())}")
      if t2 is not None and (t1[0] == t2[0]) and t1[0] != "_":
        raise CompileError(f"line {line}: the two variables of 'for' must be different")
      skip1, skip2 = t1[0] == "_", t2 is not None and t2[0] == "_"      # `_` is a placeholder: nothing is assigned
      arr = self.expr()
      ar, n, c = self.hidden(line), self.hidden(line), self.hidden(line)
      src, pairs = (), []                                    # for k,v::<=d: the dictionary itself is kept besides its sorted keys
      if t2 is not None and arr[0] == "sort":
        s_ = self.hidden(line)
        src, pairs = (hv(s_),), [hset(s_, arr[1])]
        arr = ("sort", hv(s_)) + arr[2:]
      init = pairs + [hset(ar, arr), hset(n, ("size", hv(ar), line, "in 'for' (the loop needs an array, a dictionary or a string after '::')", True)), hset(c, ("num", 0))]
      cond = ("bin", "<", hv(c), hv(n))
      body = []
      if not comp:
        tests, until = self.clauses()
        self.loop_depth += 1
        body = self.block()
        self.loop_depth -= 1
        body, before_step = self.wrap_clauses(body, tests, until, line, init)
      names = {}
      count = hv(n)
      if comp:
        if t2 is not None and t2[1] is not None:
          raise CompileError(f"line {line}: a variable of a list comprehension has no ^ or @")
        for tt in (t1, t2):
          if tt is not None:
            names[tt[0]] = self.hidden(line)
        t1 = (names[t1[0]], None, t1[2])
        if t2 is not None:
          t2 = (names[t2[0]], None, t2[2])
      pre = []
      if t2 is not None and not skip1:                     # for i,x::array: the index; for k,v::dictionary: the key
        pre.append(self.assign_node(t1[0], t1[1], t1[2], ("entry", hv(ar), hv(c), "k", line) + src))
      te, skip = (t2, skip2) if t2 is not None else (t1, skip1)
      if not skip:                                         # the item of the array, the value of the dictionary
        pre.append(self.assign_node(te[0], te[1], te[2], ("entry", hv(ar), hv(c), "v", line) + src))
    step = before_step + [hset(c, ("bin", "+", hv(c), ("num", 1)))]
    if comp:
      return init, cond, pre, step, names, count
    return ("loop", init, cond, pre + body, step, line)

  def find_for(self):
    """after `[`: the index of a `for` of this bracket (not inside other brackets), or None"""
    depth, i = 0, self.i
    while i < len(self.t):
      k, v, _ = self.t[i]
      if k == "op" and v in ("(", "[", "{", "#[", "#{"):
        depth += 1
      elif k == "op" and v in (")", "]", "}"):
        depth -= 1
        if depth < 0:
          return None
      elif k == "kw" and v == "for" and depth == 0:
        return i
      elif k == "eof":
        return None
      i += 1
    return None

  def each_parts(self, src, line):
    """the statements of `for x::src`: -> (init, count, x, condition, step)"""
    ar, n, c, x = (self.hidden(line) for _ in range(4))
    def hv(name):
      return ("var", name, line, None)
    init = [("assign", ar, src, line, None),
            ("assign", n, ("size", hv(ar), line, "in '*' (it needs a set, an array, a dictionary or a string)", True), line, None),
            ("assign", c, ("num", 0), line, None)]
    get = ("assign", x, ("entry", hv(ar), hv(c), "v", line), line, None)
    step = [("assign", c, ("bin", "+", hv(c), ("num", 1)), line, None)]
    return init, hv(n), get, hv(x), ("bin", "<", hv(c), hv(n)), step

  def each_item(self, src, line, body):
    init, _, get, x, cond, step = self.each_parts(src, line)
    return init + [("loop", [], cond, [get, body(x)], step, line)]

  def joined(self, items, line):                      # the array of items and *x, as pieces joined by ++
    pieces = []
    for star, run in itertools.groupby(items, lambda x: x[0] == "scatter"):
      pieces += [self.all_items(x[1], line) for x in run] if star else [("alit", list(run), line)]
    arr = pieces[0]
    for p in pieces[1:]:
      arr = ("bin", "++", arr, p)
    return arr

  def all_items(self, src, line):                     # [*src]
    init, n, get, x, cond, step = self.each_parts(src, line)
    return ("comp", init, n, [("loop", [], cond, [get, ("cpush", x, line)], step, line)], line)

  def comprehension(self, line, j, closer="]", dictmode=False, setmode=False):
    """[e for header clauses] and the fold (v=init; e for header clauses). The clauses after the header: `if c` (only the steps where c is true),
    `while c` (the loop ends at the first step where c is false) and `until c` (the loop ends after the first step where c is true); the `if` and `while`
    are tested in the order of the text before `e`, the `until` after it. The element `e` (and the clauses) come first in the text, but the header
    is read first: the loop variables (and the variable of a fold) are local to the construction (hidden variables, the names are renamed while `e` and
    the clauses are read). ->
    (\"comp\", init, count, [loop], line): the statements of the header, the number of steps (an expression, None with a clause: then the array grows),
    and the loop that adds the value of `e` to a new array with the statement (\"cpush\", e, line);
    (\"fold\", init, [loop], var, line): the loop assigns `e` to the hidden variable; the value of the fold is that variable (the node `var`).
    dictmode (`#[k:v for header clauses]`): a fold whose variable is a new empty dictionary (the node `dnew`: the types come from the items) and whose loop stores the items: `d[k] = v`."""
    start = self.i
    self.ctx.append("(")
    fold = None                                   # (v=init; e for ...): (the name of v, the start of init, the index of `;`)
    if closer == ")":
      depth, k = 0, start + 2
      while k < j:
        tk = self.t[k]
        if tk[0] == "op" and tk[1] in ("(", "[", "{", "#[", "#{"):
          depth += 1
        elif tk[0] == "op" and tk[1] in (")", "]", "}"):
          depth -= 1
        elif tk[0] == "op" and tk[1] == ";" and depth == 0:
          fold = (self.t[start][1], start + 2, k)
          break
        k += 1
      if fold is None:
        raise CompileError(f"line {line}: a fold needs ';' after the start value: (v=start; e for header)")
    self.i = j + 1
    init, cond, pre, step, names, count = self.for_stmt(line, comp=True)
    if cond is None:
      raise CompileError(f"line {line}: {'a fold' if closer == ')' else 'a dictionary comprehension' if dictmode else 'a set comprehension' if setmode else 'a list comprehension'} needs an end: 'for i=a..b', 'for i=a...b', 'for x::array'")
    hname = init_expr = None
    if dictmode or setmode:
      hname = self.hidden(line)
    if fold is not None:
      if fold[0] in names:
        raise CompileError(f"line {line}: the variable '{fold[0]}' of the fold is also a variable of its 'for'")
      after = self.i
      self.i = fold[1]
      init_expr = self.expr()                     # read before the renames: it is computed outside, before the loop
      if self.i != fold[2]:
        raise CompileError(f"line {line}: expected ';' after the start value of a fold, found {describe(self.peek())}")
      self.i = after
      hname = self.hidden(line)
      names[fold[0]] = hname
    self.renames.append(names)
    tests, until = self.clauses()
    self.expect(closer)
    end = self.i
    self.i = start if fold is None else fold[2] + 1
    elem = self.expr()
    if dictmode:
      if not self.accept(":"):
        raise CompileError(f"line {line}: expected ':' after the key of a dictionary comprehension, found {describe(self.peek())}")
      elem = (elem, self.expr())
    if self.i != j:
      raise CompileError(f"line {line}: expected 'for' after the expression of {'a fold' if fold is not None else 'a dictionary comprehension' if dictmode else 'a set comprehension' if setmode else 'a list comprehension'}, found {describe(self.peek())}")
    self.renames.pop()
    self.i = end
    self.ctx.pop()
    if setmode:
      body = [("exprstmt", ("sadd", ("var", hname, line, None), elem, line), line)]
    elif dictmode:
      body = [("exprstmt", ("istore", ("var", hname, line, None), elem[0], elem[1], line), line)]
    else:
      body = [("cpush", elem, line) if fold is None else ("assign", hname, elem, line, None)]
    if until is not None:
      body.append(("if", until, [("break",)], [], line))
    for word, c in reversed(tests):
      body = [("if", c, body, [], line)] if word == "if" else [("if", c, body, [("break",)], line)]
    loop = ("loop", [], cond, pre + body, step, line)
    if setmode:
      return ("fold", [("assign", hname, ("snew", line), line, None)] + init, [loop], ("var", hname, line, None), line)
    if dictmode:
      return ("fold", [("assign", hname, ("dnew", line), line, None)] + init, [loop], ("var", hname, line, None), line)
    if fold is not None:
      return ("fold", [("assign", hname, init_expr, line, None)] + init, [loop], ("var", hname, line, None), line)
    return ("comp", init, count if not tests and until is None else None, [loop], line)

  def multi_targets(self):
    """`a, ^b, @c = ...` ahead (two or more names, each with an optional ^ or @, then a plain `=`): return ([(name, mode, line)...], index after the `=`), else None"""
    last = len(self.t) - 1
    i, targets = self.i, []
    while True:
      mode, star = None, False
      t = self.t[min(i, last)]
      if t[0] == "op" and t[1] == "*":              # *m: takes the values that the other variables leave
        star = True
        i += 1
        t = self.t[min(i, last)]
      if t[0] == "op" and t[1] in ("^", "@"):
        mode = t[1]
        i += 1
        t = self.t[min(i, last)]
      if t[0] != "id":
        return None
      targets.append((t[1], mode, t[2], star))
      t = self.t[min(i + 1, last)]
      i += 2
      if t[0] == "op" and t[1] == ",":
        continue
      if t[0] == "op" and t[1] == "=":
        if len(targets) < 2 and targets[0][3]:
          return None
        return targets, i
      return None

  def multi_assign(self, targets, after):
    """a, b = e1, e2: all the values are computed first (left to right), then the variables are assigned from left to right (a variable
    named twice gets the last value). Made of the ordinary assignments: hidden variables hold the values, `%0`, `%1`, ... (no name can look like that)."""
    line = self.t[after - 1][2]
    self.i = after
    stars = [j for j, t in enumerate(targets) if t[3]]
    if len(stars) > 1:
      raise CompileError(f"line {line}: only one '*' variable in a multiple assignment")
    return self.multi_values([("name", n, m, l) for n, m, l, _ in targets], line, stars[0] if stars else None)

  def multi_values(self, targets, line, star=None):
    """the values of a multiple assignment follow (the targets are ("name", name, mode, line) or ("item", base, index, line)); the indexes of the items are computed before the values"""
    if len(targets) > MAX_MULTI:
      raise CompileError(f"line {line}: too many variables in a multiple assignment (at most {MAX_MULTI})")
    pre = []
    refs = [self.item_ref(t, pre) if t[0] in ("item", "slice", "field") else None for t in targets]
    self.ctx.append("(")                     # as in the arguments of a call: a `,` ends a one-line function body
    exprs = [self.expr()]
    while self.accept(","):
      exprs.append(self.expr())
    self.ctx.pop()
    if star is not None or any(x[0] == "scatter" for x in exprs):
      return self.spread_values(targets, refs, pre, exprs, star, line)
    unpack = len(exprs) == 1 and len(targets) > 1              # a, b, c = f(): the values of a function that returns three values
    if len(exprs) != len(targets) and not unpack:
      raise CompileError(f"line {line}: {len(targets)} variables but {len(exprs)} values in a multiple assignment")
    self.end_stmt()
    nodes, temps = list(pre), []
    array = unpack and exprs[0][0] != "call"                   # a, b, c = [x, y, z]  /  = 1 2 3  /  = s@i..j: the items of an array (its length must be the number of variables)
    if array:
      arr = f"%{self.ntemp}"
      self.ntemp += 1
      self.declare(arr, None, line)
      self.use("b", line)
      nodes.append(("assign", arr, exprs[0], line, None))
      nodes.append(("exprstmt", ("unpackchk", ("var", arr, line, None), len(targets), line), line))
    for j in range(len(targets)):
      name = f"%{self.ntemp}"
      self.ntemp += 1
      self.declare(name, None, line)
      if array:
        e = ("index", ("var", arr, line, None), ("num", j), line)
      elif not unpack:
        e = exprs[j]
      elif j == 0:
        e = ("first", exprs[0], len(targets))              # the call, its first value
      else:
        e = ("rest", j, id(exprs[0]))                      # the value number j, from the result buffer (right after the call)
      nodes.append(("assign", name, e, line, None))
      temps.append(name)
    for t, ref, temp in zip(targets, refs, temps):
      nodes.append(self.store_node(t, ref, ("var", temp, line, None), line))
    return ("block", nodes)

  def spread_values(self, targets, refs, pre, exprs, star, line):
    """a multiple assignment with *x among the values or with a *m variable (the number `star`)"""
    nodes, n = list(pre), len(targets)
    spreads = [j for j, x in enumerate(exprs) if x[0] == "scatter"]
    if len(spreads) > 1:
      raise CompileError(f"line {line}: only one '*' among the values of a multiple assignment")
    self.end_stmt()
    def hold(e):                                # a hidden variable with the value of e
      name = f"%{self.ntemp}"
      self.ntemp += 1
      self.declare(name, None, line)
      nodes.append(("assign", name, e, line, None))
      return ("var", name, line, None)
    def check(arr, count):                      # the length of arr: count, or -m-1: at least m
      nodes.append(("exprstmt", ("unpackchk", arr, count, line, "spread" if spreads else "values"), line))
      self.use("b", line)
    if star is None:                            # a, b, c = x, *y
      j = spreads[0]
      count = n - (len(exprs) - 1)
      if count < 0:
        raise CompileError(f"line {line}: {n} variables but at least {len(exprs) - 1} values in a multiple assignment")
      values = [hold(e) for e in exprs[:j]]
      arr = hold(exprs[j][1])
      check(arr, count)
      values += [("index", arr, ("num", k), line) for k in range(count)]
      values = values[:j] + [hold(e) for e in values[j:]] + [hold(e) for e in exprs[j + 1:]]
    else:
      after = n - star - 1
      if len(exprs) > 1 and not spreads:        # a, *m = 1, 2, 3: each value keeps its type
        if len(exprs) < n - 1:
          raise CompileError(f"line {line}: at least {n - 1} values are needed in a multiple assignment, found {len(exprs)}")
        all_values = [hold(e) for e in exprs]
        middle = all_values[star:len(exprs) - after]
        values = all_values[:star] + [hold(("alit", middle, line) if middle else ("enew", line))] + all_values[len(exprs) - after:]
      else:                                     # a, *m, z = x    (also = 0, *x)
        src = exprs[0] if len(exprs) == 1 else self.joined(exprs, line)
        arr = hold(src[1] if src[0] == "scatter" else src)
        check(arr, -(n - 1) - 1)
        size = hold(("size", arr, line, "", True))
        def back(k):                            # the index of the k-th item from the end
          return ("bin", "-", size, ("num", k))
        values = [hold(("index", arr, ("num", k), line)) for k in range(star)]
        values.append(hold(("slice", arr, ("num", star), back(after) if after else None, line, False)))
        values += [hold(("index", arr, back(after - k), line)) for k in range(after)]
    for t, ref, value in zip(targets, refs, values):
      nodes.append(self.store_node(t, ref, value, line))
    return ("block", nodes)

  def assign_node(self, name, mode, line, e):
    if is_const_name(name):
      if mode == "@":
        raise CompileError(f"line {line}: '@{name}': a constant cannot be an enclosing function's variable")
      self.define_const(name, mode, line)
      self.scope.consts[name] = line
      self.declare(name, mode, line)
      return ("assign", name, e, line, mode, True)
    self.declare(name, mode, line)
    return ("assign", name, e, line, mode)

  def expr_stmt(self):
    line = self.peek()[2]
    e = self.expr()
    fld, (k, v, _) = self.field_under(e), self.peek()
    if fld is not None and k == "op" and (v in COMPOUND or v == "=" and fld is not e):
      return self.field_assignment(e, fld, line)
    if (e[0] in ("index", "slice", "field") and self.peek()[0] == "op" and self.peek()[1] in ("=", ",")) or (e[0] == "var" and self.is_(",")):
      return self.item_assignment(e, line)
    if e[0] == "slice" and self.peek()[0] == "op" and self.peek()[1] in COMPOUND:     # a[i..j] op= v  ->  i' = i; j' = j; a[i'..j'] = a[i'..j'] op v   (the bounds are computed once)
      t = self.target_of(e, line)
      op = COMPOUND[self.next()[1]]
      v = self.expr()
      self.end_stmt()
      pre = []
      ref = self.item_ref(t, pre)
      base, last = self.base_of(t, ref, line)
      cur = ("slice", base, last[0], last[1], line, e[5])
      return ("block", pre + [self.store_node(t, ref, self.compound(op, cur, v, line), line)])
    if e[0] == "code" and self.peek()[0] == "op" and (self.peek()[1] == "=" or self.peek()[1] in COMPOUND):    # s@i = v: characters of a str or a text are changed
      return self.character_assignment(e, line)
    if e[0] == "dget" and self.peek()[0] == "op" and self.peek()[1] in ("=", ","):
      raise CompileError(f"line {line}: an item of a dictionary with a default value cannot be assigned: write d[k] = v")
    if e[0] == "dget" and self.peek()[0] == "op" and self.peek()[1] in COMPOUND:     # d[k;w] op= v  ->  k' = k; d[k'] = d[k';w] op v
      t = self.target_of(("index", e[1], e[2], e[4]), line)
      op = COMPOUND[self.next()[1]]
      v = self.expr()
      self.end_stmt()
      pre = []
      ref = self.item_ref(t, pre)
      cur = ("dget", e[1], ref, e[3], line)
      return ("block", pre + [("exprstmt", ("istore", e[1], ref, self.compound(op, cur, v, line), line), line)])
    if e[0] == "index" and self.peek()[0] == "op" and self.peek()[1] in COMPOUND:     # a[i] op= v  ->  i' = i; a[i'] = a[i'] op v   (the index is computed once)
      t = self.target_of(e, line)
      op = COMPOUND[self.next()[1]]
      v = self.expr()
      self.end_stmt()
      pre = []
      ref = self.item_ref(t, pre)
      base, last = self.base_of(t, ref, line)
      if op == "++":                                     # a[i] ++= x: in place (the item is moved out, appended to, moved back)
        x, root = self.hidden(line), self.split_path(e[1])[0]
        indexes = ref[1] + [ref[2]] if e[1][0] != "var" else [ref]
        def append(cont):
          return [("assign", cont[1], self.compound(op, cont, ("var", x, line, None), line), line, None)]
        return ("block", pre + [("assign", x, v, line, None)] + self.through(root, indexes, append, line, True))
      cur = ("index", base, last, line)
      return ("block", pre + [self.store_node(t, ref, self.compound(op, cur, v, line), line)])
    self.end_stmt()
    if e[0] != "call":
      self.use("w", line)
    if self.scope.flags["w"] and e[0] != "call":               # off by default
      self.warnings.append(f"line {line}: the value of this expression is not used")
    return ("exprstmt", e, line)

  def character_assignment(self, e, line):
    """s@i = v, s@i op= v (the index is computed once) -> ("exprstmt", ("spatch", s, i, v, line), line)"""
    var, index = e[1], e[2]
    if var[0] != "var":
      raise CompileError(f"line {line}: characters are assigned in a variable: s@i = v")
    if is_const_name(var[1]):
      raise CompileError(f"line {line}: constant '{var[1]}' cannot be changed")
    op = self.next()[1]
    v = self.expr()
    self.end_stmt()
    pre = []
    if op != "=":
      index = self.item_ref(("item", var, index, line), pre)
      v = self.compound(COMPOUND[op], ("code", var, index, line), v, line)
    node = ("exprstmt", ("spatch", var, index, v, line), line)
    return ("block", pre + [node]) if pre else node

  def target_of(self, e, line):
    """an assignment target written as an expression: a variable (`x`, `^x`, `@x`) or an item `a[i]` of a variable -> ("name", name, mode, line) or ("item", base, index, line)"""
    if e[0] == "var":
      if is_const_name(e[1]):
        raise CompileError(f"line {line}: constant '{e[1]}' cannot be changed")
      return ("name", e[1], e[3], e[2])
    if e[0] == "field":
      return ("field", e[1], e[2], line)
    if e[0] in ("index", "slice"):
      root = self.split_path(e[1])[0]
      if root[0] == "var":
        if is_const_name(root[1]):
          raise CompileError(f"line {line}: constant '{root[1]}' cannot be changed")
        return ("item", e[1], e[2], e[3]) if e[0] == "index" else ("slice", e[1], e[2], e[3], e[5], e[4])
    if e[0] in ("index", "slice"):
      raise CompileError(f"line {line}: the array or dictionary of an item assignment must be a variable (it is a value: the changed value is stored back into the variable)")
    raise CompileError(f"line {line}: this cannot be assigned")

  def split_path(self, base):
    """m[i][j] -> (m, [(i, line), (j, line)])"""
    path = []
    while base[0] == "index":
      path.append((base[2], base[3]))
      base = base[1]
    return base, path[::-1]

  def base_of(self, t, ref, line):
    """the array of a target with its computed indexes, and the reference of the last level"""
    if t[1][0] == "var":
      return t[1], ref
    base = self.split_path(t[1])[0]
    for i in ref[1]:
      base = ("index", base, i, line)
    return base, ref[2]

  def through(self, root, indexes, inner, line, append=False):     # append: the last item is one that `++=` appends to
    """the statements that change an item of an item: each inner value is moved out into a hidden variable ("take"), `inner` changes the last one,
        then they are moved back ("put"): nothing is copied that no one else holds"""
    nodes, puts, cont = [], [], root
    for i in indexes:
      name = self.hidden(line)
      h = ("var", name, line, None)
      nodes.append(("take", ("assign", name, ("index", cont, i, line), line, None), line, append and i is indexes[-1]))
      puts.append(("put", ("exprstmt", ("istore", cont, i, h, line), line), line))
      cont = h
    return nodes + inner(cont) + puts[::-1]

  def item_ref(self, t, pre):
    """the index of an item target: a number stays, any other expression is computed now into a hidden variable (a node added to `pre`)"""
    def one(x, line):
      if x is None or x[0] == "num":
        return x
      name = self.hidden(line)
      pre.append(("assign", name, x, line, None))
      return ("var", name, line, None)
    if t[0] == "field":                                  # r.f: the record is computed now
      return self.hold(t[1], pre, t[3])
    if t[1][0] != "var":                                 # m[i][j]: the outer indexes first
      path = [one(i, line) for i, line in self.split_path(t[1])[1]]
      root = self.split_path(t[1])[0]
      return ("path", path, self.item_ref((t[0], root) + t[2:], pre))
    if t[0] == "slice":                                  # a slice: both bounds are computed now (lo first)
      return (one(t[2], t[5]), one(t[3], t[5]))
    return one(t[2], t[3])

  def store_node(self, t, ref, e, line):
    if t[0] == "name":
      return self.assign_node(t[1], t[2], t[3], e)
    if t[0] == "field":
      return ("exprstmt", ("setfield", ref, t[2], e, line), line)
    if t[1][0] != "var":                                 # the value is computed before anything is moved out
      name = self.hidden(line)
      value = ("var", name, line, None)
      root = self.split_path(t[1])[0]
      inner = lambda cont: [self.store_node((t[0], cont) + t[2:], ref[2], value, line)]
      return ("block", [("assign", name, e, line, None)] + self.through(root, ref[1], inner, line))
    if t[0] == "slice":
      return ("exprstmt", ("sstore", t[1], ref[0], ref[1], e, line, t[4]), line)
    return ("exprstmt", ("istore", t[1], ref, e, line), line)

  def item_assignment(self, e, line):
    """a[i] = v, a[i] = b[j] = v, a[1], x, a[2] = 7, 8, 9 (the statement started with an item): the indexes are computed first, then the values, then the stores"""
    written = [e]                                          # the targets as they are written
    def through_field(x):
      return self.field_under(x) not in (None, x)
    targets = [None if through_field(e) else self.target_of(e, line)]
    try:
      while self.accept(","):
        x = self.expr()
        written.append(x)
        targets.append(None if through_field(x) else self.target_of(x, line))
    except CompileError:
      if e[0] == "var":                                  # not an assignment of items: the old message
        raise CompileError(f"line {line}: expected end of statement, found ','")
      raise
    if None in targets:
      self.expect("=")
      return self.multi_through_fields(written, targets, line)
    if len(targets) > 1 and not any(t[0] in ("item", "slice", "field") for t in targets) or (len(targets) == 1 and e[0] == "var"):
      raise CompileError(f"line {line}: expected end of statement, found ','")
    self.expect("=")
    if len(targets) > 1:
      return self.multi_values(targets, line)
    return self.chain_rest([targets[0]], self.expr(), line)

  def multi_through_fields(self, written, targets, line):
    """a multiple assignment with items of fields among the targets (r.a[i], x = r.a[j], 1): records and indexes are computed first, then the values
    go into hidden variables as in any multiple assignment, then they are stored one after the other"""
    pre, stores, temps = [], [], []
    for x, t in zip(written, targets):
      temps.append(self.hidden(line))
      value = ("var", temps[-1], line, None)
      if t is None:
        fld = self.field_under(x)
        rec = self.hold(fld[1], pre, line)
        cont = ("var", self.hidden(line), line, None)
        target = self.replace_base(x, fld, cont)
        if target[0] not in ("index", "slice"):
          raise CompileError(f"line {line}: this cannot be assigned in a multiple assignment")
        inner = self.target_of(target, line)
        ref = self.item_ref(inner, pre)
        stores += [("assign", cont[1], ("takefield", rec, fld[2], line), line, None), self.store_node(inner, ref, value, line),
                   ("put", ("exprstmt", ("setfield", rec, fld[2], cont, line), line), line)]
      else:
        ref = self.item_ref(t, pre) if t[0] in ("item", "slice", "field") else None
        stores.append(self.store_node(t, ref, value, line))
    if len(temps) == 1:
      v = self.expr()
      self.end_stmt()
      values = ("assign", temps[0], v, line, None)
    else:
      values = self.multi_values([("name", n, None, line) for n in temps], line)
    return ("block", pre + [values] + stores)

  def chain_rest(self, chain, v, line):
    """a chain of targets (variables or items) after the first `=`: `chain` holds the targets read so far, `v` is the expression read last;
    if `=` follows, `v` was one more target. The indexes are computed first, then the value (once), then the stores, the last target first."""
    while self.is_("=") and v[0] in ("index", "slice", "var", "field"):
      chain.append(self.target_of(v, line))
      self.next()
      v = self.expr()
    self.end_stmt()
    pre = []
    refs = [self.item_ref(t, pre) if t[0] in ("item", "slice", "field") else None for t in chain]
    if len(chain) == 1:
      node = self.store_node(chain[0], refs[0], v, line)
      return node if not pre else ("block", pre + [node])
    tv = self.hidden(line)
    nodes = pre + [("assign", tv, v, line, None)]
    for t, r in reversed(list(zip(chain, refs))):
      nodes.append(self.store_node(t, r, ("var", tv, line, None), line))
    return ("block", nodes)

  def if_stmt(self, line):                # after 'if' / 'elif'
    cond = self.expr()
    const = isinstance(cond, PVar)        # `if %V:` is decided now: the branch that is not taken is parsed, then dropped (what it defines does not exist)
    keep = const and bool(self.byte_strings[cond[1]])
    self.dropping += const and not keep
    try:
      then = self.block()
    finally:
      self.dropping -= const and not keep
    els = []
    save = self.i
    self.skip_nl()
    if self.when_line not in (None, self.peek()[2]):  # an `if` on the line of a `when`: a later `else` is not its own
      self.i = save
    else:
      self.dropping += const and keep
      try:
        if self.accept("elif"):
          els = [self.if_stmt(self.t[self.i - 1][2])]
        elif self.accept("else"):
          els = [self.stmt()] if self.is_("if") else self.block()
        else:
          self.i = save
      finally:
        self.dropping -= const and keep
    if const:
      return ("block", then if keep else els)
    return ("if", cond, then, els, line)

  def range_bounded(self):                  # a value of `when`: an expression, or a range with both bounds
    j = self.i
    e = None
    if self.peek()[:2] not in (("op", ".."), ("op", "...")):
      e = self.cond()
    k, v, _ = self.peek()
    if k != "op" or v not in ("..", "..."):
      return e
    self.next()
    if e is None or self.at_end() or self.is_(":") or self.is_("{"):
      self.i = j
      self.err("a range in 'when' needs both bounds: 'm..n' or 'm...n'")
    return ("range", e, self.cond(), v == "...", self.t[j][2])

  def brace_ahead(self):                    # is '{' next, maybe on a later line?
    j = self.i
    while self.t[j][0] == "nl":
      j += 1
    return self.t[j][:2] == ("op", "{")

  def case_stmt(self, line):                # after 'case'
    """case [e] block, where the block holds `when v,... block` and then maybe `else block`  ->  a chain of
        `if` over a hidden variable that holds e"""
    subject = None
    if not (self.is_(":") or self.brace_ahead()):
      subject = self.expr()
    pre, var = [], None
    if subject is not None:
      name = f"%case{self.ntemp}"
      self.ntemp += 1
      self.declare(name, None, line)
      pre.append(("assign", name, subject, line, None))
      var = ("var", name, line, None)
    clauses, els = [], None

    def item():                             # one `when` or the `else`
      nonlocal els
      k, v, ln = self.peek()
      if els is not None:
        self.err("'else' must be the last in 'case'")
      if k != "kw" or v != "when" and not (v == "else" and clauses):
        if not clauses:
          self.err("'case' needs a 'when'")
        self.err(f"expected 'when' or 'else' in 'case', found {describe(self.peek())}")
      self.next()
      if v == "else":
        els = self.block(when=ln)
        return
      cond = None
      while True:
        value = self.range_bounded() if var is not None else self.expr()
        if value[0] == "range" and var is None:
          self.err("a range in 'when' needs a 'case' value")
        if value[0] == "range":                                # lo..hi  lo...hi:  lo <= x < hi,  lo <= x <= hi
          value = ("cmp", ["<=", "<=" if value[3] else "<"], [value[1], var, value[2]])
        elif var is not None:
          value = ("cmp", ["=="], [var, value], "when")        # the 4th item: not an operation on arrays
        cond = value if cond is None else ("or", cond, value)
        if not self.accept(","):
          break
      clauses.append((cond, self.block(when=ln), ln))

    self.case_block(item)
    if not clauses:
      self.err("'case' needs a 'when'")
    els = els or []
    for cond, body, ln in reversed(clauses):
      els = [("if", cond, body, els, ln, "when")]
    return ("block", pre + els) if pre else els[0]

  def case_block(self, item):               # the block of a `case`: the three forms of block_, of items instead of statements
    if self.brace_ahead():
      self.skip_nl()
      self.next()
      self.ctx.append("{")
      while True:
        self.skip_seps()
        if self.accept("}"):
          self.ctx.pop()
          return
        if self.peek()[0] == "eof":
          self.err("missing '}'")
        item()
        self.after_stmt()
    if not self.accept(":"):
      self.err(f"expected '{{' or ':' after 'case', found {describe(self.peek())}")
    if self.peek()[0] != "nl":              # on one line:  case x: when 1: a else: b
      while True:
        item()
        if self.t[self.i - 1][0] in ("nl", "dedent"):
          return                            # the line (or a nested indented block) is finished
        self.accept(";")
        if self.peek()[:2] not in (("kw", "when"), ("kw", "else")):
          return
    self.skip_nl()
    if self.peek()[0] != "indent":
      self.err("expected an indented block after ':'")
    self.next()
    while True:
      self.skip_seps()
      if self.peek()[0] == "dedent":
        self.next()
        self.closed_at = self.i
        return
      if self.peek()[0] == "eof":
        return
      item()
      self.after_stmt()

  def print_item(self):                   # one item of 'print' (and the report of 'assert'): a string literal (static) or an expression
    save = (self.i, len(self.ctx))
    s = self.string_item()
    if s is not None and not (self.at_end() or self.is_(",")):
      self.i = save[0]                                # 'a' + 'b': not a plain literal, an expression
      del self.ctx[save[1]:]
      s = None
    if s is not None:
      self.strings.append(s)
      return ("str", len(self.strings) - 1)
    return ("expr", self.expr())

  def delete_stmt(self, line):            # after 'delete' or the '/' at the start of a statement: one item, slice or index array of a variable
    self.del_depth, self.del_all = len(self.ctx), None       # a `[]` at the end of the target: see postfix
    e = self.expr()
    self.del_depth, fresh = None, e is self.del_all          # fresh: `x[]`, the variable gets a new empty object
    if e[0] == "dget":
      raise CompileError(f"line {line}: 'delete' takes d[k], without a default value")
    fld = self.field_under(e)
    if fld is not None and fld is not e:                    # delete r.f[i]: in a hidden variable, like an assignment
      self.end_stmt()
      pre = []
      rec = self.hold(fld[1], pre, line)
      cont = ("var", self.hidden(line), line, None)
      target = self.replace_base(e, fld, cont)
      if target[0] not in ("index", "slice") or target[1] is not cont:
        raise CompileError(f"line {line}: 'delete' takes an item or a slice of a field: delete r.f[i]")
      ref = self.item_ref(self.target_of(target, line), pre)
      node = ("index", cont, ref, line) if target[0] == "index" else ("slice", cont, ref[0], ref[1], line, target[5])
      return ("block", pre + [("assign", cont[1], ("takefield", rec, fld[2], line), line, None), ("delete", node, line, False),
                              ("put", ("exprstmt", ("setfield", rec, fld[2], cont, line), line), line)])
    if e[0] not in ("index", "slice"):
      raise CompileError(f"line {line}: 'delete' needs an item or a slice of a variable: delete a[i] (or /a[i])")
    t = self.target_of(e, line)         # the base is a variable or an item of one, not a constant
    self.end_stmt()
    if e[1][0] == "var":
      return ("delete", e, line, fresh)
    pre = []
    ref = self.item_ref(t, pre)
    last = ref[2]
    def delete(cont):
      node = ("index", cont, last, line) if e[0] == "index" else ("slice", cont, last[0], last[1], line, e[5])
      return [("delete", node, line, fresh)]
    return ("block", pre + self.through(self.split_path(e[1])[0], ref[1], delete, line))

  def record_decl(self, line):
    """after `record`: Name {a, b}  Name: a, b  Name: and an indented block of names"""
    k, name, _ = self.next()
    if k != "id":
      raise CompileError(f"line {line}: expected the name of the record after 'record'")
    if self.nblock or self.scope.parent is not None:
      raise CompileError(f"line {line}: a record can only be declared at the top level of a program or a module")
    decl = self.records.setdefault(name, RecDecl(name, len(self.records)))
    short = name.rpartition(".")[2]
    if decl.fields:
      raise CompileError(f"line {line}: the record '{short}' is declared twice")
    decl.line = line
    def field():
      k, v, at = self.next()
      if k != "id":
        raise CompileError(f"line {at}: expected the name of a field of the record '{short}'")
      v = v.rpartition(".")[2]
      if v in decl.fields:
        raise CompileError(f"line {at}: the record '{short}' has two fields '{v}'")
      decl.fields.append(v)
      decl.types.append(Ty("var"))
    def blank():
      return self.peek()[0] in ("nl", "indent", "dedent") or self.peek()[:2] in (("op", ","), ("op", ";"))
    self.skip_nl() if self.peek()[0] == "nl" and self.t[self.i + 1][:2] == ("op", "{") else None
    if self.accept("{"):
      while True:
        while blank():
          self.next()
        if self.accept("}"):
          break
        field()
    else:
      self.expect(":")
      if self.peek()[0] != "nl":                          # record P: x, y
        field()
        while self.accept(","):
          field()
        self.end_stmt()
      else:                                               # record P:  and the names in a block
        self.next()
        while self.peek()[0] == "nl":
          self.next()
        if self.next()[0] != "indent":
          raise CompileError(f"line {line}: expected the fields of the record '{short}' in an indented block")
        while self.peek()[0] not in ("dedent", "eof"):
          if blank():
            self.next()
          else:
            field()
        if self.peek()[0] == "dedent":
          self.next()
    if not decl.fields:
      raise CompileError(f"line {line}: the record '{short}' has no fields")
    decl.ty = Ty("record", [], decl)
    return ("skip",)

  def field_under(self, e):
    """the field access that a target of an assignment goes through (r.a, r.a[i], r.a[i].b[j] -> the last `.`), or None"""
    while e[0] in ("index", "slice", "code", "dget"):
      e = e[1]
    return e if e[0] == "field" else None

  def replace_base(self, e, old, new):
    return new if e is old else (e[0], self.replace_base(e[1], old, new)) + tuple(e[2:])

  def hold(self, value, pre, line):                       # the value is computed now, into a hidden variable
    name = self.hidden(line)
    pre.append(("assign", name, value, line, None))
    return ("var", name, line, None)

  def field_assignment(self, e, fld, line):
    """r.f op= v, r.f[i] = v, r.f[i] op= v, r.f@i = v. The record, the indexes and v are computed first; then the value of the field is moved out into a
    hidden variable (nothing else holds it, so it is not copied), changed there and moved back."""
    op = self.next()[1]
    op = COMPOUND[op] if op != "=" else None
    v = self.expr()
    self.end_stmt()
    obj, name, pre = fld[1], fld[2], []
    rec = self.hold(obj, pre, line)
    if e is fld and op in ("&&", "||", "?!"):             # the right side is computed only if it is needed
      return ("block", pre + [("exprstmt", ("setfield", rec, name, self.compound(op, ("field", rec, name, line), v, line), line), line)])
    cont = ("var", self.hidden(line), line, None)
    take = ("assign", cont[1], ("takefield", rec, name, line), line, None)
    put = ("put", ("exprstmt", ("setfield", rec, name, cont, line), line), line)
    if e is fld:
      value = self.hold(v, pre, line)
      return ("block", pre + [take, ("assign", cont[1], self.compound(op, cont, value, line), line, None), put])
    target = self.replace_base(e, fld, cont)
    if target[0] == "code":
      if target[1] is not cont:
        raise CompileError(f"line {line}: characters are assigned in a variable or a field: s@i = v")
      index = self.item_ref(("item", cont, target[2], line), pre)
      value = self.hold(v, pre, line)
      if op is not None:
        value = self.compound(op, ("code", cont, index, line), value, line)
      node = ("exprstmt", ("spatch", cont, index, value, line), line)
    else:
      dflt = target[3] if target[0] == "dget" else None
      if dflt is not None:
        if op is None:
          raise CompileError(f"line {line}: an item of a dictionary with a default value cannot be assigned: write d[k] = v")
        target = ("index", target[1], target[2], target[4])
      t = self.target_of(target, line)
      ref = self.item_ref(t, pre)
      value = self.hold(v, pre, line)
      if op is None:
        node = self.store_node(t, ref, value, line)
      elif op == "++" and target[0] == "index" and dflt is None:
        root = self.split_path(target[1])[0]
        indexes = ref[1] + [ref[2]] if target[1][0] != "var" else [ref]
        def append(c):
          return [("assign", c[1], self.compound(op, c, value, line), line, None)]
        node = ("block", self.through(root, indexes, append, line, True))
      else:
        base, last = self.base_of(t, ref, line)
        if target[0] == "slice":
          cur = ("slice", base, last[0], last[1], line, target[5])
        elif dflt is not None:
          cur = ("dget", base, last, dflt, line)
        else:
          cur = ("index", base, last, line)
        node = self.store_node(t, ref, self.compound(op, cur, value, line), line)
    return ("block", pre + [take, node, put])

  def stmt(self):
    k, v, line = self.peek()
    if k == "kw" and v == "record":
      self.next()
      return self.record_decl(line)
    if k == "op" and v == ";":
      self.err("';' separates statements: to do nothing use the 'skip' statement")
    if (k == "kw" and v == "delete") or (k == "op" and v == "/"):
      self.next()
      return self.delete_stmt(line)
    if (k == "kw" and v == "function") or (k == "op" and v == "\\"):
      last = len(self.t) - 1
      t1, t2 = self.t[min(self.i + 1, last)], self.t[min(self.i + 2, last)]
      if t1[0] == "id" and (t2[0] == "id" or (t2[0] == "op" and t2[1] == "(")):
        return self.fn_def()                    # function name(params) / function name param
      return self.expr_stmt()                     # a function literal used as a statement
    if k == "kw":
      if v == "skip":
        self.next()
        self.end_stmt()
        return ("skip",)
      if v == "print":
        self.next()
        return self.print_stmt(line)
      if v == "case":
        self.next()
        return self.case_stmt(line)
      if v == "assert":                               # assert condition[, what to report]
        self.next()
        start = self.i
        cond = self.expr()
        text = render_tokens(self.t[start:self.i])
        item = self.print_item() if self.accept(",") else None
        self.end_stmt()
        self.use("a", line)
        if not self.scope.flags["a"]:
          return ("skip",)
        head = f"assertion failed ({localize(f'line {line}', self.files)})"
        self.strings.append((head + (": " if item or text else "")).encode())
        items = [("str", len(self.strings) - 1)]
        if item:
          items.append(item)
        elif text:
          self.strings.append(text.encode())
          items.append(("str", len(self.strings) - 1))
        pre = []
        if not item and (cond[0] == "aeq" or (cond[0] == "bin" and cond[1] in ("==", "!=", "<", "<=", ">", ">="))):
          lc = is_assert_const(cond[2] if cond[0] == "bin" else cond[1])
          rc = is_assert_const(cond[3] if cond[0] == "bin" else cond[2])
          cnode = cond[2 if lc else 3] if cond[0] == "bin" else cond[1 if lc else 2]       # the constant side
          if lc != rc and cnode[0] != "nullfn":                  # (a function cannot be printed)
            val_expr = cond[3 if lc else 2] if cond[0] == "bin" else cond[2 if lc else 1]
            if is_pure(val_expr):                                # the value is computed again only when the assert fails: no hidden variable,
              vnode = clone_node(val_expr)                       # nothing keeps the value (an array that is changed later would be copied)
            else:                                                # a call, a random number ...: it is computed once into a hidden variable
              tmp = f"%{self.ntemp}"
              self.ntemp += 1
              self.declare(tmp, None, line)
              vnode = ("var", tmp, line, None)
              pre.append(("assign", tmp, val_expr, line, None))
              if cond[0] == "bin":
                cond = ("bin", cond[1], cond[2] if lc else vnode, vnode if lc else cond[3])
              else:
                cond = ("aeq", cond[1] if lc else vnode, vnode if lc else cond[2], cond[3])
            self.strings.append(b" (got ")
            items.append(("str", len(self.strings) - 1))
            items.append(("expr", vnode))
            self.strings.append(b")")
            items.append(("str", len(self.strings) - 1))
        # if !condition: print the report, exit 1   (the checker names the 'assert' in its messages: the third item of "not")
        chk_stmt = ("if", ("not", cond, "in 'assert'"), [("print", items, line, "", True, None), ("exit", ("num", 1), line)], [], line)
        return ("block", pre + [chk_stmt]) if pre else chk_stmt
      if v == "if":
        self.next()
        return self.if_stmt(line)
      if v == "while":
        self.next()
        cond = self.expr()
        if cond[0] == "num" and cond[1] != 0:
          self.warnings.append(f"line {line}: 'while {cond[1]}' is an endless loop: write it as 'for:' (leave it with 'break')")
        self.loop_depth += 1
        body = self.block()
        self.loop_depth -= 1
        return ("while", cond, body, line)
      if v == "until":                                # until cond: body    the body runs first, the loop ends when cond is true
        self.next()
        cond = self.expr()
        self.loop_depth += 1
        body = self.block()
        self.loop_depth -= 1
        return ("loop", [], None, body, [("if", ("not", cond, "in 'until'"), [], [("break",)], line)], line)
      if v == "for":
        self.next()
        return self.for_stmt(line)
      if v in ("break", "continue"):
        self.next()
        if not self.loop_depth:
          raise CompileError(f"line {line}: '{v}' outside of a loop")
        self.end_stmt()
        return (v,)
      if v == "exit":                                 # exit rc[, message]
        self.next()
        if self.at_end():
          raise CompileError(f"line {line}: 'exit' needs an exit code: exit rc[, message]")
        e, item = self.expr(), None
        if (not self.ctx or self.ctx[-1] == "{") and self.accept(","):     # (as in `return`)
          item = self.print_item()
        self.end_stmt()
        if item:                                      # the message is printed as by `print`, then the exit
          return ("block", [("print", [item], line, "", True, None), ("exit", e, line)])
        return ("exit", e, line)
      if v == "return":
        self.next()
        return self.return_stmt(line, optional=True)
      self.err(f"unexpected {v!r}")
    if k == "id":
      nk = self.t[self.i + 1]
      m = self.multi_targets() if nk[0] == "op" and nk[1] == "," else None
      if m:
        return self.multi_assign(*m)
      if nk[0] == "op" and (nk[1] == "=" or nk[1] in COMPOUND):
        self.next()
        return self.assign(v, None)
      return self.expr_stmt()
    if k == "op" and v == "%":
      return self.pragma(line)
    if k == "op" and v == ">":
      self.err("an export '>names' is only allowed at the top of a file")
    if k == "op" and v == "!":                              # '!' at the start of a statement is a short 'print'
      self.next()
      return self.print_stmt(line)
    if k == "op" and v == "!!":                             # '!!' (and ‼): print without separators
      self.next()
      return self.print_stmt(line, "")
    if k == "op" and v == "=":                              # '=' is a short 'return'
      self.next()
      return self.return_stmt(line, optional=False)
    if k == "op" and v == "*":                              # *m, z = x
      m = self.multi_targets()
      if m:
        return self.multi_assign(*m)
    if k == "op" and v == "{":                              # a block is a statement like any other
      return ("block", self.brace_block())
    if k == "op" and v in ("^", "@"):
      last = len(self.t) - 1
      t1, t2 = self.t[min(self.i + 1, last)], self.t[min(self.i + 2, last)]
      m = self.multi_targets() if t1[0] == "id" and t2[0] == "op" and t2[1] == "," else None
      if m:
        return self.multi_assign(*m)
      if t1[0] == "id" and t2[0] == "op" and (t2[1] == "=" or t2[1] in COMPOUND):
        self.i += 2
        return self.assign(t1[1], v)
      return self.expr_stmt()
    if k in ("num", "hex", "flt") or (k == "op" and v in ("(", "+", "-", "~", "~~", "?", "|", "/", "<<", ">>", "&", "++", "*", "<", "<=", ">=")) or k == "str":      # ('text' *> name)
      return self.expr_stmt()
    self.err(f"unexpected {describe(self.peek())}")

  def print_stmt(self, line, sep=" "):    # after `print` (`!`): [>>h | +>f | *>f] the items separated by sep; a last item `..` or `...`: no newline
    target = None
    for op, kind in (("P>>", None), ("P+>", "oappend"), ("P*>", "owrite")):     # where to (the lexer makes these tokens when there is no blank before them): a file handle, a file to append to, a file to write
      if self.is_(op):
        self.next()
        e = self.unary()
        target = (kind is not None, e if kind is None else (kind, e, line))
        self.accept(",")
        break
    items, newline = [], True
    if not self.at_end():
      while True:
        k, v, _ = self.peek()
        k2, v2, _ = self.t[min(self.i + 1, len(self.t) - 1)]
        if k == "op" and v in ("..", "...") and (k2 in ("nl", "eof", "dedent") or (k2 == "op" and v2 in (";", "}"))):
          self.next()
          newline = False
          break
        items.append(self.print_item())
        if not self.accept(","):
          break
    self.end_stmt()
    return ("print", items, line, sep, newline, target)

  def return_stmt(self, line, optional):
    if self.scope.parent is None:
      raise CompileError(f"line {line}: 'return' outside of a function")
    if optional and self.at_end():
      e = None
    elif self.at_end():
      raise CompileError(f"line {line}: '=' (return) needs a value")
    else:
      e = self.expr()
      if not self.ctx or self.ctx[-1] == "{":              # return a, b, c  (inside the arguments of a call a `,` ends a one-line body)
        items = [e]
        while self.accept(","):
          items.append(self.expr())
        if len(items) > MAX_RET:
          raise CompileError(f"line {line}: too many values in a 'return' (at most {MAX_RET})")
        if len(items) > 1:
          e = ("tuple", items)
    self.end_stmt()
    sc = self.scope
    if e is not None:                                       # the same number of values on every `return`
      n = len(e[1]) if e[0] == "tuple" else 1
      if sc.ret_arity is not None and sc.ret_arity != n:
        raise CompileError(f"line {line}: 'return' with {n} value{'s' if n != 1 else ''}, but the function returns {sc.ret_arity} "
                           f"value{'s' if sc.ret_arity != 1 else ''} (line {sc.ret_value_line})")
      sc.ret_arity = n
    if e is None:                                           # a function returns a value on all its `return`s or on none (then it is void)
      if sc.ret_value_line is not None:
        raise CompileError(f"line {line}: 'return' without a value, but the function returns a value (line {sc.ret_value_line})")
      sc.ret_naked_line = sc.ret_naked_line or line
    else:
      if sc.ret_naked_line is not None:
        raise CompileError(f"line {line}: 'return' with a value, but the function has a 'return' without a value (line {sc.ret_naked_line})")
      sc.ret_value_line = sc.ret_value_line or line
    return ("return", e, line)

  def string_item(self):
    """a print item that is a string: one '...' / "..." literal, possibly inside parentheses.
        None if the item is not a string."""
    k = self.peek()[0]
    if k == "str":
      return self.next()[1][0]
    if self.is_("("):
      j = self.i
      while self.t[j][0] == "op" and self.t[j][1] == "(":
        j += 1
      if self.t[j][0] != "str":
        return None
      save = (self.i, len(self.ctx))
      self.next()
      self.ctx.append("(")
      data = self.string_item()
      self.ctx.pop()
      if data is None or not self.is_(")"):             # ('8'$x): not only a string inside the parentheses: an expression
        self.i = save[0]
        del self.ctx[save[1]:]
        return None
      self.expect(")")
      return data
    return None

  # -- functions
  def parse_function(self, name, line, literal):
    """after `function`/`\\` (literal) or after `function name` (definition): (params) or one param, then body"""
    params, rest = [], False
    if self.accept("("):
      if not self.accept(")"):
        while True:
          star = self.accept("*")                   # *c: the last parameter, an array of the rest of the arguments
          k, pname, pl = self.next()
          if k != "id":
            raise CompileError(f"line {pl}: expected a parameter name")
          if pname in params:
            raise CompileError(f"line {pl}: duplicate parameter '{pname}'")
          params.append(pname)
          if star:
            rest = True
            if not self.is_(")"):
              raise CompileError(f"line {pl}: the parameter '*{pname}' must be the last one")
          if not self.accept(","):
            break
        self.expect(")")
    elif self.is_("*") and self.t[self.i + 1][0] == "id":     # function *c
      self.next()
      params.append(self.next()[1])
      rest = True
    elif self.peek()[0] == "id":                    # a single parameter needs no parentheses
      params.append(self.next()[1])
    else:
      self.err(f"expected '(' or a parameter name, found {describe(self.peek())}")
    for p in params:
      if is_const_name(p):
        raise CompileError(f"line {line}: parameter '{p}' looks like a constant "
                           f"(names in capitals are constants and cannot be parameters)")
    if len(params) > MAX_PARAMS:
      raise CompileError(f"line {line}: too many parameters (at most {MAX_PARAMS})")
    fn = Scope(name or "<function>", self.scope, params)
    fn.rest = rest
    self.scopes.append(fn)
    fn.line = line
    self.nfuncs += 1
    fn.label = f"fn{self.nfuncs}_{name or 'anon'}"
    saved = (self.scope, self.loop_depth, self.nblock)
    self.scope, self.loop_depth, self.nblock = fn, 0, 0
    if not (self.is_("{") or self.is_(":") or (not literal and self.peek()[0] == "nl")):
      self.err(f"expected '{{' or ':' after the parameters, found {describe(self.peek())}")
    fn.body = self.block(allman=not literal, body_of_fn=True)
    self.scope, self.loop_depth, self.nblock = saved
    return fn

  def fn_def(self):
    _, _, line = self.next()                       # 'function' or '\\'
    _, name, _ = self.next()
    if not self.dropping and any(f.name == name for f in self.scope.named_fns):
      raise CompileError(f"line {line}: function '{name}' is already defined in this scope")
    fn = self.parse_function(name, line, literal=False)
    if not self.dropping:
      self.scope.named_fns.append(fn)
    self.declare(name, None, line)
    return ("fn", fn)

  # -- expressions
  def expr(self):
    return self.rng()

  def rng(self):                                      # ..n  ...n  m..n  m...n: the lowest level (below c ? a ! b), arrays of ints
    tok = self.peek()
    if tok[0] == "op" and tok[1] in ("..", "..."):
      self.next()
      return ("range", None, self.range_end(tok), tok[1] == "...", tok[2])
    e = self.cond()
    tok = self.peek()
    if tok[0] == "op" and tok[1] in ("..", "..."):
      self.next()
      return ("range", e, self.range_end(tok), tok[1] == "...", tok[2])
    return e

  def range_end(self, tok):
    nxt = self.peek()
    if self.at_end() or (nxt[0] == "op" and nxt[1] in (")", "]", ",", "}", ":", "::")):
      raise CompileError(f"line {tok[2]}: a range in an expression needs its end: 'm{tok[1]}n' ('{tok[1]}n')")
    return self.cond()

  def cond(self):                                     # c ? a ! b   x ?! y   (right-associative, lowest level)
    c = self.or_()
    if self.is_("?!"):                                # x, if x is true, else y
      line = self.next()[2]
      return ("elvis", c, self.cond(), line)
    if self.accept("?"):
      self.ctx.append("?")                          # a one-line body in the middle part ends at the `!`
      a = self.expr()
      self.ctx.pop()
      self.expect("!")
      return ("cond", c, a, self.cond())
    return c

  def or_(self):
    l = self.and_()
    while self.accept("||"):
      l = ("or", l, self.and_())
    return l

  def and_(self):
    l = self.eq()
    while self.accept("&&"):
      l = ("and", l, self.eq())
    return l

  def chain(self, ops, operand, first=None):
    """a < b <= c ...  -> one 'cmp' node; a single comparison stays a 'bin' node"""
    if first is None:
      first = operand()
    names, xs = [], [first]
    while self.peek()[0] == "op" and self.peek()[1] in ops:
      names.append(self.next()[1])
      xs.append(operand())
    if not names:
      return first
    if len(names) == 1:
      return self.chk(("bin", names[0], xs[0], xs[1]))
    return ("cmp", names, xs)

  def left(self, ops, operand):                       # left-associative binary level
    l = operand()
    while self.peek()[0] == "op" and self.peek()[1] in ops:
      op = self.next()[1]
      r = operand()
      folded = self.fold_strings(op, l, r)
      l = folded if folded is not None else self.chk(("bin", op, l, r))
    return l

  def fold_strings(self, op, l, r):                    # 'abc' + 'def' is the literal 'abcdef', made now (not by the program); also for texts
    if op == "+" and l[0] == r[0] == "bstr" and not isinstance(l, PVar) and not isinstance(r, PVar):
      self.byte_strings.append(self.byte_strings[l[1]] + self.byte_strings[r[1]])
      return ("bstr", len(self.byte_strings) - 1)
    if op == "+" and l[0] == r[0] == "btext":
      self.text_strings.append(self.text_strings[l[1]] + self.text_strings[r[1]])
      return ("btext", len(self.text_strings) - 1)
    return None

  def eq(self):
    first = self.cmp()
    tok = self.peek()
    if tok[0] == "op" and tok[1] == "===":              # a === b: the arrays (the dictionaries) are the same (the whole values are compared, not item by item)
      self.next()
      return ("aeq", first, self.cmp(), tok[2])
    if tok[0] == "op" and tok[1] == "~~":
      raise CompileError(f"line {tok[2]}: the arrays (the dictionaries) are compared with 'a === b' ('~~' is only the unary rounding '~~x')")
    if tok[0] == "op" and tok[1] == "::" and (self.no_in_depth is None or len(self.ctx) > self.no_in_depth):     # x::c: x is an item of the array c, a substring of the string c, a key of the dictionary c (no chain)
      self.next()
      return ("in", first, self.cmp(), tok[2])
    return self.chain(("==", "!="), self.cmp, first)

  def cmp(self):
    return self.chain(("<", "<=", ">", ">="), self.mk)

  def mk(self):                                         # the level of ++ (append and pair) and // (remove)
    l = self.add()
    while self.peek()[0] == "op" and self.peek()[1] in ("++", "//"):
      op = self.next()[1]
      l = ("bin", op, l, self.add())
    return l

  def add(self):                                      # the additive level: + - ~ (xor) | (or)
    return self.left(("+", "-", "~", "|"), self.mul)

  def mul(self):                                      # the multiplicative level: * / \\ % the shifts and rotations, & (and)
    return self.left(("*", "/", "%", "\\") + SHIFT_OPS + ("&",), self.power)

  def power(self):                                    # a^b^c = a^(b^c); unary operators bind tighter: -2^2 = (-2)^2
    e = self.unary()
    if self.is_("^"):
      self.next()
      return self.chk(("bin", "^", e, self.power()))
    if self.is_("$"):                               # n$x: reshape, the level of ^ (right to left)
      line = self.next()[2]
      return ("reshape", e, self.power(), line)
    if self.is_("@"):                               # s@i: the code of the character number i of a str or a text, s@ii: the array of codes (the level of ^ and $; the prefix @x is a variable)
      line = self.next()[2]
      return ("code", e, self.power(), line)
    if self.is_("#:"):                              # k#:v: an empty dictionary of the types of k and v (they are not computed), right to left
      line = self.next()[2]
      return ("mkdict", e, self.power(), line)
    return e

  def unary(self):
    if self.accept("%"):                            # %V: the preprocessor variable V, a str: its value, '' if it is not defined
      t = self.next()
      if t[0] != "id":
        raise CompileError(f"line {t[2]}: expected the name of a preprocessor variable after '%'")
      self.byte_strings.append(self.defines.get(t[1].rpartition(".")[2], "").encode("utf-8"))
      return PVar(("bstr", len(self.byte_strings) - 1))
    if self.accept("+"):                            # +x: a number as it is
      return ("pos", self.unary())
    if self.accept("-"):
      if self.peek()[0] == "num":                 # fold -5 (also -9223372036854775808)
        n = -self.next()[1]
        if n < INT_MIN:
          self.err("integer literal too large")
        return ("num", n)
      if self.peek()[0] == "flt":                     # fold -1.5
        return ("flt", -self.next()[1])
      return self.chk(("neg", self.unary()))
    if self.accept("!"):
      return ("not", self.unary())
    if self.accept("~"):                            # ~x: bitwise not of an int or a str; the float x rounded, an int
      self.use("r", self.t[self.i - 1][2])
      return ("bnot", self.unary())
    if self.accept("~~"):                           # ~~x: the float x rounded, a float
      self.use("r", self.t[self.i - 1][2])
      return ("fround", self.unary())
    if self.is_("#:"):                              # #:x: an empty set of items of the type of x (x is not computed)
      line = self.next()[2]
      return ("mkset", self.unary(), line)
    if self.accept("?"):                            # a random number
      return ("rand", self.unary())
    if self.accept("|"):                            # |x: the absolute value of a number, the length of a str or a text
      return self.chk(("abs", self.unary()))
    if self.is_("$"):                               # $a: the number of items of an array
      line = self.next()[2]
      return ("size", self.unary(), line)
    if self.accept("::"):                           # ::n: 1 if the int n is prime, else 0
      return ("prime", self.unary())
    if self.is_("*"):                               # *a: the items of the array a as the arguments of a call (for a rest parameter *c)
      line = self.next()[2]
      return ("scatter", self.unary(), line)
    if self.accept("++"):                           # ++s: the float in a str or a text
      self.use("n", self.t[self.i - 1][2])
      return ("pfloat", self.unary())
    if self.accept("&"):                            # &s: the str or text s without the blanks at both ends
      return ("amp", self.unary())
    if self.is_("<"):                               # <x by the type of x: floor of a float (an int), lower case of a str or a text
      line = self.next()[2]
      return ("ifloor", self.unary(), line)
    if self.is_(">"):                               # >x: the ceiling of a float (an int), upper case of a str or a text
      line = self.next()[2]
      return ("iceil", self.unary(), line)
    if self.is_("<="):                              # <=a: a copy of the array a, sorted ascending
      line = self.next()[2]
      return ("sort", self.unary(), "<=", line)
    if self.is_(">="):                              # >=a: a copy of the array a, sorted descending
      line = self.next()[2]
      return ("sort", self.unary(), ">=", line)
    for op, kind in (("<*", "oread"), ("*>", "owrite"), ("+>", "oappend")):     # <*s *>s +>s: open the file s, a handle
      if self.is_(op):
        line = self.next()[2]
        return (kind, self.unary(), line)
    if self.accept("/"):                            # /x: the square root of an int or a float, a float; /s: the words of a str or a text
      return ("sqrt", self.unary())
    if self.accept("//"):                           # //x: the cube root of a number, a float; //s: the lines of a str or a text (between two values `//` removes, see mk)
      return ("cbrt", self.unary())
    if self.accept("<<"):                           # <<x: read the file named x (str, text), floor of a float (a float), 0: a line of stdin, 1: a character, else read all by a handle (int)
      return ("lo", self.unary())
    if self.accept(">>"):                           # >>x: upper case of a str / text, ceiling of a float
      return ("hi", self.unary())
    return self.postfix()

  def postfix(self):                    # calls:  f(x)  f(x)(y)  (\\a: =a)(1)
    e = self.primary()
    while self.is_("(") or self.is_("[") or self.is_("."):
      if self.is_("."):                                # r.f: a field of a record
        line = self.next()[2]
        k, v, _ = self.next()
        if k != "id":
          raise CompileError(f"line {line}: expected the name of a field after '.'")
        e = ("field", e, v, line)
        continue
      if self.is_("["):                               # a[i]  a[idx]: items; a[i..j] a[i...j] a[i:j] a[..] a[:]: slices (of an array or a string)
        line = self.next()[2]
        if self.del_depth == len(self.ctx) and self.is_("]") and not (self.t[self.i + 1][0] == "op" and self.t[self.i + 1][1] in ("[", "(")):
          self.next()                                   # delete x[]
          e = self.del_all = ("slice", e, None, None, line, False)
          continue
        self.ctx.append("(")
        lo, hi, sep = None, None, None
        def is_sep():
          return self.peek()[0] == "op" and self.peek()[1] in ("..", "...", ":")
        if is_sep():
          sep = self.next()[1]
        else:
          lo = self.cond()
          if self.is_(","):
            raise CompileError(f"line {line}: a comma in an index is not supported (the default value of an item of a dictionary is written d[k;w])")
          if self.is_(";"):                               # d[k;w]: the value of the key k of a dictionary, or w if there is no such key
            self.next()
            dflt = self.cond()
            self.expect("]")
            self.ctx.pop()
            e = ("dget", e, lo, dflt, line)
            continue
          if is_sep():
            sep = self.next()[1]
        if sep is None:
          self.expect("]")
          self.ctx.pop()
          self.use("b", line)
          e = ("index", e, lo, line)
          continue
        if sep == "..." and lo is None:
          if self.is_("]"):
            raise CompileError(f"line {line}: '[...]' is not allowed: use '[..]' or '[:]' for all the items")
          raise CompileError(f"line {line}: '[...k]' is not allowed: use '..' ('[..k]' is from the start, '...k' would mean from 1)")
        if not self.is_("]"):
          hi = self.cond()
        elif sep == "...":
          self.warnings.append(f"line {line}: '[m...]' is the same as '[m..]': use the '..' form")
        self.expect("]")
        self.ctx.pop()
        self.use("b", line)
        e = ("slice", e, lo, hi, line, sep == "..." and hi is not None)
        continue
      line = self.next()[2]
      self.ctx.append("(")
      args = []
      if not self.accept(")"):
        while True:
          args.append(self.expr())
          if not self.accept(","):
            break
        self.expect(")")
      self.ctx.pop()
      if len(args) > MAX_PARAMS:
        raise CompileError(f"line {line}: too many arguments (at most {MAX_PARAMS})")
      e = ("call", e, args, line)
    return e

  def primary(self):
    tok = self.next()
    k, v, line = tok
    if k in ("num", "flt", "hex"):
      if k == "num" and v > INT_MAX:
        raise CompileError(f"line {line}: integer literal too large")
      if self.peek()[0] not in ("num", "flt", "hex"):
        return ("flt", v) if k == "flt" else ("num", v)
      items = [v]                                     # a run of number literals is an array: 1 2 _5 #FF   3.0 5.0 6
      while self.peek()[0] in ("num", "flt", "hex"):
        k2, v2, line2 = self.next()
        if k2 == "num" and v2 > INT_MAX:
          raise CompileError(f"line {line2}: integer literal too large")
        items.append(v2)
      if any(isinstance(x, float) for x in items):      # one float makes them all floats
        return ("arr", "float", [float(x) for x in items])
      return ("arr", "int", items)
    if k == "id" and v in self.records:                 # Name(a, b): a new record
      decl = self.records[v]
      if not self.is_("("):
        raise CompileError(f"line {line}: '{v.rpartition('.')[2]}' is a record: create one with {v.rpartition('.')[2]}(...)")
      self.next()
      self.ctx.append("(")
      args = []
      while not self.accept(")"):
        args.append(self.cond())
        if not self.accept(","):
          self.expect(")")
          break
      self.ctx.pop()
      return ("new", decl, args, line)
    if k == "id":
      self.use("i", line)
      for names in reversed(self.renames):
        if v in names:
          return ("var", names[v], line, None)
      return ("var", v, line, None)
    if k == "op" and v == "^" and self.peek()[0] == "num" and self.peek()[1] == 0:     # ^0: no record (nil)
      self.next()
      return ("nil", line)
    if k == "op" and v in ("^", "@"):
      k2, name, _ = self.next()
      if k2 != "id":
        raise CompileError(f"line {line}: expected a variable name after '{v}'")
      self.use_marked(name, v, line)
      self.use("i", line)
      return ("var", name, line, v)
    if k == "op" and v == "\\" and self.peek()[0] == "num" and self.peek()[1] == 0:     # \0: the null function (no function: calling it is an error, as for an unset function)
      self.next()
      return ("nullfn", line)
    if k == "op" and v == "\\" and self.peek()[0] == "num":                  # \10 ... \99: a library function
      n = self.next()[1]
      if n == 100 and self.in_library:                                          # \\100(f): the address of the function f
        self.expect("(")
        e = self.expr()
        self.expect(")")
        return ("fnaddr", e, line)
      if n in KOTA_LIB:                                                         # a function that the compiler adds to the program (see library)
        self.kota_libs.add(n)
        if KOTA_LIB[n][0] is not None:                                          # (None: the versions of LIB call the functions)
          return ("var", KOTA_LIB[n][0], line, None)
      if n not in LIB or (n < 10 and not self.in_library):
        raise CompileError(f"line {line}: there is no library function \\{n}" + ("" if n >= 10 else " (they are \\10 to \\99; \\0 is the null function)"))
      return ("libfn", n, line)
    if (k == "kw" and v == "function") or (k == "op" and v == "\\"):
      return ("fnlit", self.parse_function(None, line, literal=True))
    if k == "str":
      data, kind = v
      if kind == "b":
        self.byte_strings.append(data)
        return ("bstr", len(self.byte_strings) - 1)
      self.text_strings.append([ord(ch) for ch in data.decode("utf-8")])
      return ("btext", len(self.text_strings) - 1)
    if k == "op" and v == "[":                      # [e, e, e]: an array of any expressions; [e for header] [e for header if cond]: a list comprehension
      j = self.find_for()
      if j is not None:
        if self.peek()[0] == "id" and self.t[self.i + 1][0] == "op" and self.t[self.i + 1][1] == "=":
          raise CompileError(f"line {line}: a fold is written with parentheses, (v=start; e for header), not with brackets")
        return self.comprehension(line, j)
      self.ctx.append("(")
      if self.accept("]"):                            # []: an empty array, the type of the items comes from what is done with it
        self.ctx.pop()
        return ("enew", line)
      items = []
      while True:
        items.append(self.expr())
        if not self.accept(","):
          break
      self.expect("]")
      self.ctx.pop()
      if len(items) == 1 and items[0][0] == "scatter":  # [*x]: the array of the items of a set (of an array: a copy)
        return self.all_items(items[0][1], line)
      if any(x[0] == "scatter" for x in items):       # [a, *b, c]: the pieces are joined
        return self.joined(items, line)
      return ("alit", items, line)
    if k == "op" and v == "#[":                     # #[ k:v, k:v ]: a dictionary; #[ k:v for header clauses ]: a dictionary comprehension
      j = self.find_for()
      if j is not None:
        return self.comprehension(line, j, "]", True)
      self.ctx.append("(")
      pairs = []
      if self.accept("]"):
        self.ctx.pop()
        return ("dnew", line)
      while True:
        key = self.expr()
        if not self.accept(":"):
          raise CompileError(f"line {line}: expected ':' after the key of an item of a dictionary, found {describe(self.peek())}")
        pairs.append((key, self.expr()))
        if not self.accept(","):
          break
      self.expect("]")
      self.ctx.pop()
      return ("dlit", pairs, line)
    if k == "op" and v == "#{":                     # #{ e, e, *a }: a set; #{}: an empty set
      j = self.find_for()
      if j is not None:                             # #{ e for header clauses }
        return self.comprehension(line, j, "}", setmode=True)
      self.ctx.append("(")
      items = []
      if not self.accept("}"):
        while True:
          items.append(self.expr())
          if not self.accept(","):
            break
        self.expect("}")
      self.ctx.pop()
      if not items:
        return ("snew", line)
      h = self.hidden(line)
      var = ("var", h, line, None)
      init = [("assign", h, ("snew", line), line, None)]
      def add(item):
        return ("exprstmt", ("sadd", var, item, line), line)
      for star, run in itertools.groupby(items, lambda x: x[0] == "scatter"):
        run = list(run)
        if star:                                      # *a: all the items of an array, a set ... are added
          for x in run:
            init += self.each_item(x[1], line, add)
        elif len(run) == 1:
          init.append(add(run[0]))
        else:                                         # items side by side are typed as in [..]: with a float among them the ints are floats
          init += self.each_item(("alit", run, SetLine(line)), line, add)
      return ("fold", init, [], var, line)
    if k == "op" and v == "(":
      if self.peek()[0] == "id" and self.t[self.i + 1][0] == "op" and self.t[self.i + 1][1] == "=":   # (v=init; e for header): a fold
        j = self.find_for()
        if j is None:
          raise CompileError(f"line {line}: a fold needs 'for': (v=start; e for header)")
        return self.comprehension(line, j, ")")
      self.ctx.append("(")
      e = self.expr()
      self.expect(")")
      self.ctx.pop()
      return e
    raise CompileError(f"line {line}: unexpected {describe(tok)} in expression")


# ----------------------------------------------------------------------------
# Name resolution (shared by the type checker and the code generator)
# ----------------------------------------------------------------------------
class Resolver:
  g = None                                # the global Scope

  def err(self, line, msg):
    raise CompileError(f"line {line}: {msg}")

  def find_enclosing(self, name, sc):
    """innermost enclosing *function* (not the global scope) that owns local `name`"""
    e = sc.parent
    while e is not None and e.parent is not None:
      if name in e.globals_decl:
        return None
      if name in e.slots:
        return e
      e = e.parent
    return None

  def lookup(self, name, sc, line, mode=None, what="variable"):      # what: how the name is used, for the messages
    """-> ("g", name) | ("l", scope, name) own local | ("f", owner, name) variable of an enclosing function"""
    if mode == "^" or (mode is None and sc.parent is not None and name in sc.globals_decl):
      if name not in self.g.slots:
        self.err(line, f"undefined global {what} '{name}'")
      return ("g", name)
    if mode == "@" or (mode is None and name in sc.nonlocal_decl):
      e = self.find_enclosing(name, sc)
      if e is None:
        self.err(line, f"'@{name}': no variable '{name}' in an enclosing function")
      return ("f", e, name)
    if sc.parent is None:
      if name not in sc.slots:
        self.err(line, f"undefined {what} '{name}'")
      return ("g", name)
    if name in sc.slots:
      return ("l", sc, name)
    e = self.find_enclosing(name, sc)
    if e is not None:
      return ("f", e, name)
    if name in self.g.slots:
      return ("g", name)
    self.err(line, f"undefined {what} '{name}'")


# ----------------------------------------------------------------------------
# Static types: int, float and functions.  Every variable, parameter and function result gets a type variable;
# types are found by unification (no annotations needed). A variable keeps the type of its first value (no
# implicit conversion on assignment, in calls or in `return`); a parameter takes its type from the way it is
# used and from the calls of the function.
# Inside operators int and float mix: `+ - * / % ^` give float if either side is float (a number is converted
# to float), comparisons convert both sides to float. As the types of operands may only be known later (a
# parameter, for instance), such operators are kept as constraints and solved after the whole program has been
# seen (Checker.solve); what is still unknown at the end becomes int.
# ----------------------------------------------------------------------------
class Ty:
  def __init__(self, kind, params=None, ret=None):
    self.kind, self.params, self.ret, self.ref = kind, params, ret, None
    self.rest = False                   # a function whose last parameter collects the rest of the arguments (`*c`)


INT = Ty("int")
FLOAT = Ty("float")
STR = Ty("str")
TEXT = Ty("text")
VOID = Ty("void")                       # the result of a function that returns no value: only a call statement may use it
# Library functions \10 ... \99 (no names): {number: (name for the messages, [versions])}; a version is (argument kinds, result kind, how it is made):
#   ("f2", routine): a (float, float) -> float routine (xmm0, xmm1 in, xmm0 out);
#   ("f1", routine): a float -> float routine of the runtime (xmm0 in and out); with a third item the routine returns edx != 0 for a domain error (jump to that label)
#   ("kfn", name): a call of the function `name` written in Kota (KOTA_LIB); a fourth item is the kind of the rest arguments of a version with `*c`
LIB = {
  11: ("sin", [(("float",), "float", ("f1", "rt_fsin"))]),
  12: ("cos", [(("float",), "float", ("f1", "rt_fcos"))]),
  13: ("tan", [(("float",), "float", ("f1", "rt_ftan"))]),
  14: ("atan2", [(("float", "float"), "float", ("f2", "rt_fatan2"))]),         # atan2(y,x)
  15: ("float bits", [(("float",), "int", ("bits",))]),       # the same 8 bytes seen as the other type: no code
  16: ("bits float", [(("int",), "float", ("bits",))]),
  17: ("exp", [(("float",), "float", ("f1", "rt_fexp"))]),
  18: ("log", [(("float",), "float", ("f1", "rt_flog", "rt_badlog"))]),
  4: ("dir open", [(("str",), "int", ("fop", "rt_dir_open")), (("text",), "int", ("fop", "rt_dir_open"))]),   # only for the library functions: a search of a directory (0: none)
  5: ("dir next", [(("int",), "str", ("iop", "rt_dir_next"))]),
  7: ("time zone", [((), "int", ("zop", "rt_tz_minutes"))]),     # only for \\70: the offset of the local time from UTC in minutes (+120, -300 ...), now
  6: ("get env", [(("str",), "str", ("fop", "rt_getenv")), (("text",), "str", ("fop", "rt_getenv"))]),   # only for the library functions: the value of an environment variable, '' if there is none                                                # only for the library functions: the next name of a search ('' at the end)
  1: ("command line", [((), "str", ("cmdline",))]),               # only for the library functions written in Kota (see Parser.in_library)
  80: ("file exists", [(("str",), "int", ("fop", "rt_file_exists")), (("text",), "int", ("fop", "rt_file_exists"))]),
  81: ("is file", [(("str",), "int", ("fop", "rt_is_file")), (("text",), "int", ("fop", "rt_is_file"))]),
  82: ("is dir", [(("str",), "int", ("fop", "rt_is_dir")), (("text",), "int", ("fop", "rt_is_dir"))]),
  83: ("file size", [(("str",), "int", ("fop", "rt_file_size")), (("text",), "int", ("fop", "rt_file_size"))]),
  84: ("file mdate", [(("str",), "int", ("fop", "rt_file_mdate")), (("text",), "int", ("fop", "rt_file_mdate"))]),
  95: ("get env", [(("str",), "str", ("kfn", "kota_lib95_s"), "str"), (("text",), "text", ("kfn", "kota_lib95_t"), "text")]),
  85: ("list dir", [(("str",), "arr_str", ("kfn", "kota_lib85_s")), (("text",), "arr_str", ("kfn", "kota_lib85_t"))]),   # without "." and ".."; written in Kota (see KOTA_LIB)
  86: ("make dir", [(("str",), "int", ("fop", "rt_make_single_dir")), (("text",), "int", ("fop", "rt_make_single_dir"))]),
  87: ("remove dir", [(("str",), "int", ("fop", "rt_remove_dir")), (("text",), "int", ("fop", "rt_remove_dir"))]),
  88: ("delete file", [(("str",), "int", ("fop", "rt_delete_file")), (("text",), "int", ("fop", "rt_delete_file"))]),        # 1: the file is deleted, 0: it is not (no such file, a directory, ...)
  89: ("rename file", [(("str", "str"), "int", ("rename",)), (("text", "text"), "int", ("rename",))]),
  91: ("absolute path", [(("str",), "str", ("fop", "rt_abspath")), (("text",), "str", ("fop", "rt_abspath"))]),
  92: ("split path", [(("str",), "str", ("kfn", "kota_lib92_s")), (("text",), "str", ("kfn", "kota_lib92_t"))]),   # two values: the directory, the name
  93: ("join path", [(("str",), "str", ("kfn", "kota_lib93_s"), "str"), (("text",), "str", ("kfn", "kota_lib93_t"), "text")]),
  94: ("current dir", [((), "str", ("kfn", "kota_lib94")), (("str",), "int", ("fop", "rt_change_dir")), (("text",), "int", ("fop", "rt_change_dir"))]),
  2: ("console set", [(("int",), "int", ("iop", "rt_con_set"))]),        # only for \\61, \\62 (tools/file_rt.asm)
  3: ("console query", [(("int",), "int", ("iop", "rt_con_query"))]),    # only for \\62, \\63
  60: ("console title", [(("str",), "int", ("fop", "rt_con_title")), (("text",), "int", ("fop", "rt_con_title"))]),
  61: ("console colors", [((), "int", ("creset",)), (("str",), "int", ("kfn", "kota_lib61_s1")), (("str", "str"), "int", ("kfn", "kota_lib61_s2")),
                          (("text",), "int", ("kfn", "kota_lib61_t1")), (("text", "text"), "int", ("kfn", "kota_lib61_t2"))]),
  62: ("console cursor", [((), "int", ("kfn", "kota_lib62_get")), (("int", "int"), "int", ("kfn", "kota_lib62_set"))]),
  63: ("console size", [((), "int", ("kfn", "kota_lib63"))]),
  64: ("console clear", [((), "int", ("zop", "rt_con_clear"))]),
  98: ("sleep", [(("int",), "int", ("iop", "rt_sleep"))]),         # milliseconds -> 0 (tools/file_rt.asm)
  96: ("program path", [((), "str", ("zop", "rt_exe_path"))]),
  8: ("start", [(("str",), "int", ("fop", "rt_start")), (("text",), "int", ("fop", "rt_start"))]),       # only for \\99: a command line -> 1 / 0
  9: ("run", [(("str",), "int", ("fop", "rt_run")), (("text",), "int", ("fop", "rt_run"))]),               # only for \\99: a command line -> the exit code, -1
  99: ("start process", [(("str",), "int", ("kfn", "kota_lib99_s1")), (("str", "arr_str"), "int", ("kfn", "kota_lib99_s2")), (("str", "arr_str", "int"), "int", ("kfn", "kota_lib99_s3")), (("text",), "int", ("kfn", "kota_lib99_t1")), (("text", "arr_text"), "int", ("kfn", "kota_lib99_t2")), (("text", "arr_text", "int"), "int", ("kfn", "kota_lib99_t3"))]),
  30: ("repr", [(("any",), "str", ("repr",))]),      # the value as source text: a call of a function of REPR_LIB, chosen by the type
  70: ("time now", [(("int",), "int", ("kfn", "kota_lib70"))]),
  71: ("make date", [(("int", "int", "int"), "int", ("kfn", "kota_lib71"))]),
  72: ("make timestamp", [(("int", "int", "int"), "int", ("kfn", "kota_lib72"), "int")]),
  73: ("parse date", [(("str",), "int", ("kfn", "kota_lib73_s")), (("text",), "int", ("kfn", "kota_lib73_t"))]),
  74: ("parse timestamp", [(("str",), "int", ("kfn", "kota_lib74_s")), (("text",), "int", ("kfn", "kota_lib74_t"))]),
}
LIB_TY = {"int": INT, "float": FLOAT, "str": STR, "text": TEXT, "arr_str": Ty("array", [STR]), "arr_text": Ty("array", [TEXT])}

# Library functions written in Kota: {number: (the name of the function that the compiler adds to the program, its source)}; `\91` is that function
KOTA_LIB = {
  70: ("kota_lib70", """-- \\70(k): 0: the time zone in minutes, 1: the local date (CJD), 2: the local timestamp; now.
function kota_lib70(k):
  if k < 0 || k > 2:
    exit 1, 'runtime error: bad argument of \\70'
  z = \\7()
  if k == 0:
    return z
  t = ?1 + z*60_000_000                           -- ?1 is the timestamp of UTC
  if k == 2:
    return t
  return t \\ 86_400_000_000 - 146_097
"""),
  71: (None, """-- \\71(y,m,d): make a date (CJD) from year, month, day (proleptic Gregorian). A date that does not exist (month 13, 1900.02.29, ...) ends the program.
-- The other functions of dates and timestamps (\\72, \\73, \\74) use this one.
function kota_lib71(y,m,d):
  if y < _4713 || y > 9999 || m < 1 || m > 12 || d < 1 || d > 31:
    exit 1, 'runtime error: bad date'
  yy = y
  mm = m
  if mm < 3:
    yy -= 1
    mm += 12
  b = 2 - yy\\100 + yy\\400
  dn = 1461*(yy+4716)\\4 + 306001*(mm+1)\\10000 + d + b - 1524
  if dn < 0:                                      -- before -4713.11.24
    exit 1, 'runtime error: bad date'
  if dn@1 != y || dn@2 != m || dn@3 != d:         -- the date is made back from the number: the same date?
    exit 1, 'runtime error: bad date'
  return dn
"""),
  72: (None, """-- \\72(y,m,d[,H,M[,S[,ffffff]]]): make a timestamp (-4713.11.24 ... 9999.12.31).
-- (a date that does not exist, 2026.02.30 too, ends the program; \\74 uses this function)
function kota_lib72(y,m,d,*t):
  n = $t
  hh = 0; mm = 0; ss = 0; ff = 0
  if n > 0: hh = t[0]
  if n > 1: mm = t[1]
  if n > 2: ss = t[2]
  if n > 3: ff = t[3]
  if n > 4 || y < _4713 || y > 9999 || m < 1 || m > 12 || d < 1 || d > 31 || hh < 0 || hh > 23 || mm < 0 || mm > 59 || ss < 0 || ss > 59 || ff < 0 || ff > 999999:
    exit 1, 'runtime error: bad timestamp'
  us_per_day = 86_400_000_000
  dn = \\71(y,m,d)
  return (146_097 + dn) * us_per_day + ((hh*60 + mm)*60 + ss)*1_000_000 + ff
"""),
  73: (None, """-- \\73(s): parse date string ('yyyy-mm-dd', 'yyyy/mm/dd', 'yyyy.mm.dd'; '_yyyy...': a year below 0) into CJD.
function kota_lib73_s(s):
  r = ''
  r = s
  p = &s
  sg = 1
  if |p > 0 && p@0 == 95:                         -- '_': the year is below 0
    sg = _1
    p = p[1..]
  n = |p
  if n < 8:
    exit 1, 'runtime error: bad date'
  i = 0
  while i < n && p@i >= 48 && p@i <= 57: i += 1
  if i < 1 || i > 4 || i >= n:
    exit 1, 'runtime error: bad date'
  sep = p@i
  if sep != 45 && sep != 47 && sep != 46:
    exit 1, 'runtime error: bad date'
  y = +p[..i] * sg
  j = i + 1
  while j < n && p@j >= 48 && p@j <= 57: j += 1
  if j <= i + 1 || j - i - 1 > 2 || j >= n || p@j != sep:
    exit 1, 'runtime error: bad date'
  m = +p[i+1..j]
  k = j + 1
  while k < n && p@k >= 48 && p@k <= 57: k += 1
  if k <= j + 1 || k - j - 1 > 2 || k != n:
    exit 1, 'runtime error: bad date'
  d = +p[j+1..k]
  return \\71(y,m,d)
function kota_lib73_t(s):
  r = ""
  r = s
  return kota_lib73_s(''$s)
"""),
  74: (None, """-- \\74(s): parse timestamp string ('yyyy-mm-dd HH:MM[:SS[.ffffff]]', sep '-','/','.', gap ' ','T','@'; '_yyyy...': a year below 0) into a timestamp.
function kota_lib74_s(s):
  r = ''
  r = s
  p = &s
  sg = 1
  if |p > 0 && p@0 == 95:                         -- '_': the year is below 0
    sg = _1
    p = p[1..]
  n = |p
  if n < 8:
    exit 1, 'runtime error: bad timestamp'
  i = 0
  while i < n && p@i >= 48 && p@i <= 57: i += 1
  if i < 1 || i > 4 || i >= n:
    exit 1, 'runtime error: bad timestamp'
  sep = p@i
  if sep != 45 && sep != 47 && sep != 46:
    exit 1, 'runtime error: bad timestamp'
  y = +p[..i] * sg
  j = i + 1
  while j < n && p@j >= 48 && p@j <= 57: j += 1
  if j <= i + 1 || j - i - 1 > 2 || j >= n || p@j != sep:
    exit 1, 'runtime error: bad timestamp'
  m = +p[i+1..j]
  k = j + 1
  while k < n && p@k >= 48 && p@k <= 57: k += 1
  if k <= j + 1 || k - j - 1 > 2:
    exit 1, 'runtime error: bad timestamp'
  d = +p[j+1..k]
  hh = 0; mm = 0; ss = 0; ff = 0
  if k < n:
    c = p@k
    if c != 32 && c != 84 && c != 64 && c != 116:
      exit 1, 'runtime error: bad timestamp'
    pos = k + 1
    while pos < n && p@pos == 32: pos += 1
    e = pos
    while e < n && p@e >= 48 && p@e <= 57: e += 1
    if e <= pos || e - pos > 2 || e >= n || p@e != 58:
      exit 1, 'runtime error: bad timestamp'
    hh = +p[pos..e]
    pos = e + 1; e = pos
    while e < n && p@e >= 48 && p@e <= 57: e += 1
    if e <= pos || e - pos > 2:
      exit 1, 'runtime error: bad timestamp'
    mm = +p[pos..e]
    if e < n:
      if p@e != 58:
        exit 1, 'runtime error: bad timestamp'
      pos = e + 1; e = pos
      while e < n && p@e >= 48 && p@e <= 57: e += 1
      if e <= pos || e - pos > 2:
        exit 1, 'runtime error: bad timestamp'
      ss = +p[pos..e]
      if e < n:
        if p@e != 46:
          exit 1, 'runtime error: bad timestamp'
        pos = e + 1; e = pos
        while e < n && p@e >= 48 && p@e <= 57: e += 1
        flen = e - pos
        if flen < 1 || flen > 6 || e != n:
          exit 1, 'runtime error: bad timestamp'
        ff = +p[pos..e]
        for z=flen..6: ff *= 10
  return \\72(y,m,d,hh,mm,ss,ff)
function kota_lib74_t(s):
  r = ""
  r = s
  return kota_lib74_s(''$s)
"""),
  95: (None, """-- \\95(name[,default]): the value of the environment variable `name` (on Windows the name is case-insensitive: \\95('Path') is \\95('PATH')).
-- A str name gives a str, a text name a text (the default has the same type). A variable that does not exist or is empty gives the default, '' without one.
function kota_lib95_s(name,*d):
  n = ''                                          -- (the types of the two versions are fixed)
  n = name
  if $d > 1:
    exit 1, 'runtime error: \\95 has one or two arguments'
  v = \\6(n)
  if |v == 0 && $d == 1:
    return d[0]
  return v
function kota_lib95_t(name,*d):
  n = ""
  n = name
  if $d > 1:
    exit 1, 'runtime error: \\95 has one or two arguments'
  v = \\6(n)
  if |v == 0 && $d == 1:
    return d[0]
  return ""$v
"""),
  85: (None, """-- \\85 list dir(p): the names in the directory p (without "." and ".."), in the order of the file system, as an array of str (UTF-8); [] if there is no such directory.
-- \\4(p) (only a library function can write it) opens a search and gives it as an int (0: none), \\5(search) gives the next name ('' after the last).
function kota_lib85_s(p):
  r = 0$''
  search = \\4(p)
  n = \\5(search)
  while |n > 0:
    r ++= n
    n = \\5(search)
  =r
function kota_lib85_t(p):
  =kota_lib85_s(''$p)
"""),
  92: (None, r"""-- \92(p): the directory part and the name; / counts as \ and is written as \
function kota_lib92_s(p):
  s = ''
  s = p/'/'/'\'
  n = |s
  i = n-1
  while i >= 0 && s@i != 92: i -= 1
  if i < 0:
    if n >= 2 && s@1 == 58:                       -- 'c:name'
      return s[..2], s[2..]
    return '', s
  d = s[..i]
  while |d > 1 && d@(|d-1) == 92 && !(|d == 3 && d@1 == 58): d = d[..|d-1]
  if |d == 0 || (|d == 2 && d@1 == 58):             -- a root keeps its \
    d = s[..i+1]
  return d, s[i+1..]
function kota_lib92_t(p):
  d,f = kota_lib92_s(''$p)
  return d, f
"""),
  93: (None, r"""-- \93(a,b,...): the parts joined with one \ between them; empty parts are skipped
function kota_join(r,x):
  y = ''
  y = x/'/'/'\'
  if |y == 0: return r
  if |r == 0: return y
  a = ''
  a = r
  while |a > 0 && a@(|a-1) == 92: a = a[..|a-1]
  while |y > 0 && y@0 == 92: y = y[1..]
  return a+'\'+y
function kota_lib93_s(first,*parts):
  r = kota_join('', first)
  for x::parts: r = kota_join(r, x)
  return r
function kota_lib93_t(first,*parts):
  t = ""
  t = first
  r = kota_join('', ''$t)
  for x::parts: r = kota_join(r, ''$x)
  return r
"""),
  61: (None, r"""-- \61(fg[,bg]): the colors of the console; a letter of 'kbgcrmywKBGCRMYW' each (its position is the color of Windows), also '<fg><bg>'
function kota_lib61(fg,bg):
  names = 'kbgcrmywKBGCRMYW'
  if |fg != 1 || |bg != 1 || names%fg < 0 || names%bg < 0:
    exit 1, 'runtime error: bad argument of \61'
  return \2(_1-(names%fg+16*(names%bg)))
function kota_lib61_s2(fg,bg): return kota_lib61(fg,bg)
function kota_lib61_s1(c):
  if |c == 2: return kota_lib61(c[0..1],c[1..2])
  return kota_lib61(c,'k')
function kota_lib61_t2(fg,bg): return kota_lib61(''$fg,''$bg)
function kota_lib61_t1(c): return kota_lib61_s1(''$c)
"""),
  62: (None, r"""-- \62(row,col): move the cursor; \62(): the row and the column (_1,_1: no console)
function kota_lib62_set(row,col):
  if row < 0 || col < 0 || row > 32767 || col > 32767: return 0
  return \2(row*65536+col)
function kota_lib62_get(): return \3(0), \3(1)
"""),
  63: (None, r"""-- \63(): the rows and the columns of the window
function kota_lib63(): return \3(2), \3(3)
"""),
  94: (None, r"""-- \94(): the current directory
function kota_lib94():
  return \91('.')
"""),
  99: (None, r"""-- \99(prog[,args[,wait]]): start a program. The command line is made by the quoting rules that \90 reads back.
function kota_quote(a):
  n = |a
  plain = n > 0
  for i=..n:
    c = a@i
    if c == 32 || c == 34 || (c >= 9 && c <= 13): plain = 0
  if plain: return a
  r = '"'
  nb = 0                                          -- backslashes not written yet
  for i=..n:
    c = a@i
    if c == 92:
      nb += 1
    else:
      if c == 34: nb = 2*nb+1                     -- before a quote they are doubled, and one more for the quote
      for k=..nb: r = r+'\'
      nb = 0
      r = r+a[i..i+1]
  for k=..2*nb: r = r+'\'
  return r+'"'
function kota_spawn(prog,args,wait):
  p = prog/'/'/'\'
  bad = |p == 0
  for i=..|p:
    if p@i == 34 || p@i == 0: bad = 1
  line = '"'+p+'"'
  for a::args:
    for i=..|a:
      if a@i == 0: bad = 1
    line = line+' '+kota_quote(a)
  if bad: return wait ? _1 ! 0
  return wait ? \9(line) ! \8(line)
function kota_lib99_s1(prog):
  p = ''
  p = prog
  return kota_spawn(p, 0$'', 0)
function kota_lib99_s2(prog,args):
  return kota_lib99_s3(prog, args, 0)
function kota_lib99_s3(prog,args,wait):
  p = ''
  p = prog
  a = 0$''
  a = args
  return kota_spawn(p, a, wait)
function kota_lib99_t1(prog):
  t = ""
  t = prog
  return kota_spawn(''$t, 0$'', 0)
function kota_lib99_t2(prog,args):
  return kota_lib99_t3(prog, args, 0)
function kota_lib99_t3(prog,args,wait):
  t = ""
  t = prog
  u = 0$""
  u = args
  a = 0$''
  for x::u: a ++= ''$x
  return kota_spawn(''$t, a, wait)
"""),
  90: ("kota_lib90", """-- \\90(): the arguments of the program: an array of str (UTF-8), the program name is not one of them.
-- \\1() (only a library function can write it) is the command line as the bytes of UTF-16 (little endian); the rules are those of the C runtime of Windows
-- (blanks separate; "..." joins; 2n backslashes and a quote: n backslashes, a quote that starts / ends; 2n+1: n backslashes and a quote).
function kota_lib90():
  raw = \\1()
  n = |raw \\ 2
  u = [raw@(2*i)+256*raw@(2*i+1) for i=..n]
  i = 0
  if n > 0 && u[0] == 34:                         -- the program name: up to the next quote, no escapes
    i = 1
    while i < n && u[i] != 34: i += 1
    i += 1
  else:
    while i < n && u[i] != 32 && u[i] != 9: i += 1
  res = 0$''
  for:
    while i < n && (u[i] == 32 || u[i] == 9): i += 1
    if i >= n: break
    cur = 0$0
    inq = 0
    while i < n && (inq || (u[i] != 32 && u[i] != 9)):
      c = u[i]
      if c == 92:
        nb = 0
        while i < n && u[i] == 92:
          nb += 1
          i += 1
        if i < n && u[i] == 34:
          for q=..nb\\2: cur ++= 92
          if nb % 2 == 1:
            cur ++= 34
            i += 1
        else:
          for q=..nb: cur ++= 92
      elif c == 34:
        if inq && i+1 < n && u[i+1] == 34:
          cur ++= 34
          i += 2
        else:
          inq = 1-inq
          i += 1
      else:
        cur ++= c
        i += 1
    cp = 0$0                                      -- the UTF-16 units -> code points
    k = 0
    m = $cur
    while k < m:
      x = cur[k]
      if x >= 55296 && x < 56320 && k+1 < m && cur[k+1] >= 56320 && cur[k+1] < 57344:
        cp ++= 65536+(x-55296)*1024+(cur[k+1]-56320)
        k += 2
      else:
        cp ++= x
        k += 1
    res ++= 't'$("c"$cp)
  return res
"""),
}


# \\30(x), repr: the Kota functions behind it. Only those that the program needs are added: the checker knows the type of x after the first pass,
# and if a function is missing the program is compiled again with it (see compile_source).
REPR_LIB = {
  "int": ((), r"""function kota_repr_int(n):
  if 0: n = 0                                     -- the type of the parameter, also where no call says it (the same in all of these)
  s = ''+n
  if n < 0: s = '_'+s[1..]
  return s
"""),
  # the bytes of a str that is valid UTF-8 stay as they are (only ASCII controls are escaped); else all bytes >= 127 are escaped
  "str": ((), r"""function kota_repr_sc(c, k, raw):
  if c == '^'' || c == '^^': return '^^'+c
  if k == 10: return '^^n'
  if k == 9: return '^^t'
  if k == 13: return '^^r'
  if k < 32 || k == 127 || (k > 127 && !raw): return '^^'+'02x'$k
  return c
function kota_repr_str(s):
  if 0: s = ''
  t = ""$s                                        -- a byte that is not of UTF-8 is here a surrogate U+DC80 ... U+DCFF
  raw = 1
  for i=..|t: if t@i >= 56320 && t@i < 56576: raw = 0
  return '^''+[kota_repr_sc(s[i], s@i, raw) for i=..|s]/''+'^''
"""),
  "text": (("str",), r"""function kota_repr_tc(c, k):
  if c == "^"" || c == "^^": return "^^"+c
  if k == 10: return "^^n"
  if k == 9: return "^^t"
  if k == 13: return "^^r"
  if k < 32 || (k >= 127 && k < 160): return "^^"+"02x"$k
  return c
function kota_repr_text(t):
  if 0: t = ""
  for i=..|t: if t@i >= 56320 && t@i < 56576: return '""$'+kota_repr_str(''$t)     -- no literal has a surrogate
  return ''$("^""+[kota_repr_tc(t[i], t@i) for i=..|t]/""+"^"")
"""),
  # the shortest digits that are read back as the same float: the exact decimal values of the float and of the middles to its two neighbours
  "float": ((), r"""function kota_repr_big(k, f, n):                  -- the digits of k*f^n
  d = 0$0
  while k > 0: { d ++= k%1000000000; k \= 1000000000 }
  step = f == 2 ? 30 ! 13
  while n > 0:
    j = n < step ? n ! step
    m = f^j
    c = 0
    for i=..$d:
      v = d[i]*m+c
      d[i] = v%1000000000
      c = v\1000000000
    while c > 0: { d ++= c%1000000000; c \= 1000000000 }
    n -= j
  r = ''+d[$d-1]
  i = $d-2
  while i >= 0: { r += '09d'$d[i]; i -= 1 }
  return r
function kota_repr_float(x):
  if 0: x = 0.0
  if x != x: return '#nan'
  if x < 0.0 || ''+x == '-0.0': return '_'+kota_repr_float(-x)
  if x == #inf: return '#inf'
  if x == 0.0: return '0.0'
  m = x
  e = 0
  while m >= 9007199254740992.0: { m /= 2; e += 1 }
  while m < 4503599627370496.0 && e > _1074: { m *= 2; e -= 1 }
  k = ~m                                          -- x = k*2^e
  even = k%2 == 0
  gap = k == 4503599627370496 && e > _1074 ? 1 ! 2
  e -= 2
  f = 2
  n = e
  p = 0                                           -- the values are digits*10^p
  if e < 0: { f = 5; n = -e; p = e }
  v = kota_repr_big(4*k, f, n)
  hi = kota_repr_big(4*k+2, f, n)
  lo = kota_repr_big(4*k-gap, f, n)
  w = |hi+1
  v = '0'*(w-|v)+v
  lo = '0'*(w-|lo)+lo
  hi = '0'*(w-|hi)+hi
  first = 0
  while v@first == 48: first += 1
  cut = first
  r = ''
  for:
    cut += 1
    down = v[0..cut]+'0'*(w-cut)
    i = cut-1
    while down@i == 57: i -= 1
    up = down[0..i]+''+(down@i-47)+'0'*(w-i-1)
    dok = even ? lo <= down && down <= hi ! lo < down && down < hi
    uok = cut < w && (even ? lo <= up && up <= hi ! lo < up && up < hi)     -- (cut = w: `down` is v itself)
    if dok && uok:                                -- both: the nearer one, a tie to the even digit
      rest = v[cut..w]
      half = '5'+'0'*(w-cut-1)
      if rest > half || (rest == half && down@(cut-1)%2 == 1): dok = 0
    if dok: { r = down; break }
    if uok: { r = up; break }
  i = 0
  while r@i == 48: i += 1
  j = w
  while r@(j-1) == 48: j -= 1
  d = r[i..j]
  x10 = w-i-1+p                                   -- the exponent of the first digit
  n = |d
  if x10 < _4 || x10 >= 15:
    s = d[0..1]
    if n > 1: s += '.'+d[1..n]
    return s+'e'+(x10 < 0 ? '-' ! '+')+'02d'$|x10
  if x10 < 0: return '0.'+'0'*(-x10-1)+d
  if n <= x10+1: return d+'0'*(x10+1-n)+'.0'
  return d[0..x10+1]+'.'+d[x10+1..n]
"""),
}
REPR_ZERO = {"int": "0", "float": "0.0", "str": "''", "text": '""'}


def type_rank(t):                     # [][]int: 2; everything that is not an array (a dictionary too) is one value: 0
  t = prune(t)
  return 1 + type_rank(t.params[0]) if t.kind == "array" else 0


def type_depth(t):                    # the levels of containers, dictionaries included (print: the number of newlines)
  t = prune(t)
  return 1 + type_depth(t.params[-1]) if t.kind in ("array", "dict", "set") else 0


def type_nested(t):                   # an array or a dictionary of arrays or dictionaries
  t = prune(t)
  return t.kind in ("array", "dict") and prune(t.params[-1]).kind in ("array", "dict", "set")


def type_full(t):
  t = prune(t)
  return t.kind != "var" and (t.kind not in ("array", "dict", "set") or all(type_full(p) for p in t.params))


def type_default(t):                  # the parts that nothing decided are ints
  t = prune(t)
  if t.kind == "var":
    unify_raw(t, INT)
  elif t.kind in ("array", "dict", "set"):
    for p in t.params:
      type_default(p)


def type_has_fn(t):
  t = prune(t)
  return t.kind in ("fn", "lib", "record") or t.kind in ("array", "dict", "set") and any(type_has_fn(p) for p in t.params)


def has_record(t):
  t = prune(t)
  return t.kind == "record" or t.kind in ("array", "dict", "set") and any(has_record(p) for p in t.params)


def unprintable(t, depth=0):           # a library function; functions deeper than one array or dictionary
  t = prune(t)
  if t.kind == "fn":
    return depth > 1
  return t.kind == "lib" or t.kind in ("array", "dict", "set") and any(unprintable(p, depth + 1) for p in t.params)


def record_layouts(records):           # for the generated functions: "r0" -> [(field, type), ...] (an undecided type is int)
  layouts = {}
  for decl in records:
    for t in decl.types:
      type_default(t)
    layouts[f"r{decl.ty.ret.num}"] = [(f, code_parse(type_code(t).split("_"))) for f, t in zip(decl.fields, decl.types)]
  return layouts


def type_code(t):                     # a part of a name: A_A_int is [][]int, D_str_A_int is a dictionary str -> []int
  t = prune(t)
  if t.kind == "array":
    return "A_" + type_code(t.params[0])
  if t.kind == "set":
    return "T_" + type_code(t.params[0])
  if t.kind == "dict":
    return f"D_{type_code(t.params[0])}_{type_code(t.params[1])}"
  if t.kind == "record":              # (each record type has its own library functions); nil: only ever ^0
    return f"r{t.ret.num}" if t.ret.num >= 0 else "nil"
  return t.kind


def code_parse(words):                # the reverse of type_code: -> (kind, parts...)
  w = words.pop(0)
  if w in ("A", "T"):
    return (w, code_parse(words))
  if w == "D":
    k = code_parse(words)
    return ("D", k, code_parse(words))
  return (w,)


def code_empty(t):                    # the source of an empty value (a zero) of a type
  if t[0] == "T":
    return "#:" + REPR_ZERO[t[1][0]]
  if t[0] == "A":
    x = code_empty(t[1])
    return "0$" + (f"[{x}]" if t[1][0] == "A" else f"({x})" if t[1][0] == "D" else x)
  if t[0] == "D":
    v = code_empty(t[2])
    return code_empty(t[1]) + "#:" + (f"({v})" if t[2][0] == "D" else v)
  return "^0" if is_record_code(t) else "\\0" if t[0] == "fn" else REPR_ZERO[t[0]]       # the empty value of a record is ^0


def is_record_code(t):                # r3: a record type
  return t[0] == "nil" or t[0][0] == "r" and t[0][1:].isdigit()


def code_depth(t):
  return 1 + code_depth(t[-1]) if t[0] in ("A", "D", "T") else int(is_record_code(t))


def code_name(t):
  return "_".join([t[0]] + [code_name(x) for x in t[1:]])


def float_row(items):
  """the body of the print of an array or a set of floats (`items` lists them as strings): the whole numbers lose their .0; if all of them are
  whole (no fraction, exponent, #inf, #nan or -0.0 shows that these are floats), the first one keeps it: 1.0 2 3"""
  return (f"  r = {items}\n  n = $r\n  keep = 0\n"
          "  for i=..n:\n    if !(r[i] >> '.0') || r[i] == '-0.0': keep = -1\n"
          "  for i=..n:\n    if i != keep && r[i] >> '.0' && r[i] != '-0.0': r[i] = r[i][..|r[i]-2]\n"
          "  return r/' '\n")


def set_lib(what, code, t):
  """the functions of the sets: "U!code" union, "I" intersection, "D" difference, "X" symmetric difference, "A" with an item, "M" without it,
  "C" subset, "E" ===, "S" print, "R" repr"""
  s, x = code_empty(t), REPR_ZERO[t[1][0]]
  name = repr_function(f"{what}!{code}")
  if what in "AM":
    op = "++=" if what == "A" else "//="
    return ((), f"function {name}(a, x):\n  if 0: {{ a = {s}; x = {x} }}\n  a {op} x\n  return a\n")
  if what == "S":
    body = {"str": "  return [k for k::a]/' '\n", "text": "  return ''$([k for k::a]/\" \")\n"}.get(t[1][0], "  return [''+k for k::a]/' '\n")
    if t[1][0] == "float":
      body = float_row("[''+k for k::a]")
    return ((), f"function {name}(a):\n  if 0: a = {s}\n{body}")
  if what == "R":
    return ((t[1][0],), f"function {name}(a):\n  if 0: a = {s}\n  if !$a: return '{s.replace("'", "^'")}'\n  return '#{{'+[kota_repr_{t[1][0]}(k) for k::a]/','+'}}'\n")
  body = {"U": "  for k::b: a ++= k\n  return a\n",
          "I": "  r = #{}\n  for k::a:\n    if k::b: r ++= k\n  return r\n",
          "D": "  for k::b: a //= k\n  return a\n",
          "X": "  r = a\n  for k::b:\n    if k::a: r //= k\n    else: r ++= k\n  return r\n",
          "C": "  for k::a:\n    if !(k::b): return 0\n  return 1\n",
          "E": "  if $a != $b: return 0\n  for k::a:\n    if !(k::b): return 0\n  return 1\n"}[what]
  return ((), f"function {name}(a, b):\n  if 0: {{ a = {s}; b = {s} }}\n{body}")


def record_lib(what, code, fields):
  """the functions of a record type: "S!r0" print (the fields separated by a blank), "E!r0" === (the contents). A last field of the same
  record type is a loop, not a recursion, so a long list needs no deep stack"""
  tail = fields[-1][1] == (code,)
  plain = fields[:-1] if tail else fields
  pad = "    " if tail else "  "
  deps, lines = set(), []
  if what == "E":
    for f, t in plain:
      if t[0] in ("int", "float", "str", "text", "fn", "lib"):
        lines.append(f"if a .{f} != b .{f}: return 0")
      else:
        lines.append(f"if !(a .{f} === b .{f}): return 0")
    head = f"function kota_eq_{code}(a, b):\n" + ("  for:\n" if tail else "")
    body = ["if a == b: return 1", "if !a || !b: return 0"] + lines
    body += [f"a = a .{fields[-1][0]}", f"b = b .{fields[-1][0]}"] if tail else ["return 1"]
    return ((), head + "".join(f"{pad}{x}\n" for x in body))
  for i, (f, t) in enumerate(plain):
    x = f"a .{f}"
    if t[0] == "str":
      v = x
    elif t[0] == "text":
      v = f"''${x}"
    elif t[0] in ("int", "float"):
      v = f"''+{x}"
    elif t[0] == "fn":
      v = f"'\\#'+'x'$\\100({x})"
    elif t == ("A", ("fn",)):                      # (inline: the functions of different records may differ in type)
      v = f"['\\#'+'x'$\\100(f) for f::{x}]/' '"
    elif t[0] == "D" and t[2] == ("fn",):
      k = "k" if t[1][0] == "str" else "''$k" if t[1][0] == "text" else "''+k"
      v = f"[{k}+':'+'\\#'+'x'$\\100(f) for k,f::{x}]/' '"
    elif t[0] == "lib":
      v = "'?'"
    else:
      v = f"kota_show_{code_name(t)}({x})"
      deps.add("S!" + code_name(t))
    lines.append(f"s += {v}" if i == 0 else f"s += ' '+{v}" if v[0] != "[" else f"s += ' '\n{pad}s += {v}")
  if tail:
    last = fields[-1][0]
    if plain:
      lines.append("s += ' '")
    lines += [f"a = a .{last}", "if !a: return s+'^^0'"]
  else:
    lines.append("return s")
  head = f"function kota_show_{code}(a):\n  if !a: return '^^0'\n  s = ''\n" + ("  for:\n" if tail else "")
  return (tuple(sorted(deps)), head + "".join(f"{pad}{x}\n" for x in lines))


def nested_lib(name, records=None):
  """the functions for arrays and dictionaries of arrays or dictionaries: "S!code" print, "E!code" ===, "R!code" repr"""
  what, code = name.split("!")
  t = code_parse(code.split("_"))
  if is_record_code(t):
    if code == "nil":
      return ((), "function kota_eq_nil(a, b): return 1\n" if what == "E" else "function kota_show_nil(a): return '^^0'\n")
    return record_lib(what, code, records[code])
  if t[0] == "T":
    return set_lib(what, code, t)
  empty, nested = code_empty(t), t[-1][0] in ("A", "D", "T") or is_record_code(t[-1])
  if what == "E":
    body = ("  if $a != $b: return 0\n" +
            ("  for i=..$a: if !(a[i] === b[i]): return 0\n" if t[0] == "A" else "  for k,v::a: if !(k::b) || !(v === b[k]): return 0\n"))
    return ((), f"function kota_eq_{code}(a, b):\n  if 0: {{ a = {empty}; b = {empty} }}\n{body}  return 1\n")
  head = f"function kota_{'show' if what == 'S' else 'repr_n'}_{code}(a):\n  if 0: a = {empty}\n"
  if what == "R":
    lit = empty.replace("'", "^'")
    seq = "[\\30(x) for x::a]" if t[0] == "A" else "[\\30(k)+':'+\\30(v) for k,v::a]"
    return ((), head + f"  if !$a: return '{lit}'\n  return '{'[' if t[0] == 'A' else '#['}'+{seq}/','+']'\n")
  def conv(x, v):
    return v if x == "str" else f"''${v}" if x == "text" else f"''+{v}"
  sep = "'" + "^n" * (code_depth(t) - 1) + "'" if nested else "' '"
  item = (lambda x: f"kota_show_{code_name(t[-1])}({x})")
  if t[0] == "A":
    if nested:
      body, deps = f"  return [{item('x')} for x::a]/{sep}\n", ("S!" + code_name(t[1]),)
    elif t[1][0] == "float":
      body, deps = float_row("[''+x for x::a]"), ()
    else:
      body, deps = ("  return ''$(a/\" \")\n" if t[1][0] == "text" else "  return a/' '\n"), ()
  else:
    value = item("v") if nested else conv(t[2][0], "v")
    body, deps = f"  return [{conv(t[1][0], 'k')}+':'+{value} for k,v::a]/{sep}\n", ("S!" + code_name(t[2]),) if nested else ()
  return (deps, head + body)


def repr_lib(name, records=None):
  """-> (the names needed by it, its source) of an entry of REPR_LIB; arrays ("[]int") and dictionaries ("str:int") are made here"""
  if "!" in name:
    return nested_lib(name, records)
  if name in REPR_LIB:
    return REPR_LIB[name]
  if name.startswith("[]"):
    t = name[2:]
    empty = "0$" + REPR_ZERO[t]
    if t == "int":                                  # the J form: 1 2 _5 0 (one item: [5], else it would be a scalar)
      return ((t,), f"""function kota_repr_a_{t}(a):
  if 0: a = {empty}
  if !$a: return '{empty.replace("'", "^'")}'
  if $a == 1: return '['+kota_repr_{t}(a[0])+']'
  return [kota_repr_{t}(x) for x::a]/' '
""")
    if t == "float":                                # the J form: 1 7 _9 2.0: the whole numbers lose their .0, except the first one if all are whole (a float must be seen)
      return ((t,), f"""function kota_repr_a_{t}(a):
  if 0: a = {empty}
  if !$a: return '{empty.replace("'", "^'")}'
  r = [kota_repr_{t}(x) for x::a]
  if $a == 1: return '['+r[0]+']'
  n = $a
  seen = 0                                        -- 1: an item is a float for sure (a fraction, an exponent, #inf, #nan, -0.0)
  for i=..n: if |r[i] < 3 || r[i][|r[i]-2..] != '.0' || r[i] == '_0.0': seen = 1
  for i=..n:
    if |r[i] >= 3 && r[i][|r[i]-2..] == '.0' && r[i] != '_0.0' && (seen || i > 0): r[i] = r[i][..|r[i]-2]
  return r/' '
""")
    return ((t,), f"""function kota_repr_a_{t}(a):
  if 0: a = {empty}
  if !$a: return '{empty.replace("'", "^'")}'
  return '['+[kota_repr_{t}(x) for x::a]/','+']'
""")
  k, v = name.split(":")
  empty = f"{REPR_ZERO[k]}#:{REPR_ZERO[v]}"
  return ((k, v), f"""function kota_repr_d_{k}_{v}(d):
  if 0: d = {empty}
  if !$d: return '{empty.replace("'", "^'")}'
  return '#['+[kota_repr_{k}(k)+':'+kota_repr_{v}(v) for k,v::d]/','+']'
""")


def repr_function(name):
  if "!" in name:
    what, code = name.split("!")
    return f"kota_{ {'S': 'show', 'E': 'eq', 'R': 'repr_n', 'U': 'union', 'I': 'inter', 'D': 'diff', 'X': 'symdiff', 'A': 'add', 'M': 'minus', 'C': 'subset'}[what]}_{code}"
  return "kota_repr_" + (name if name in REPR_LIB else "a_" + name[2:] if name.startswith("[]") else "d_" + name.replace(":", "_"))


def lib_versions(n):
  return "; ".join("(" + ",".join(v[0]) + (",*" + v[3] if len(v) > 3 else "") + ")" + v[1] for v in LIB[n][1]).replace("arr_str", "[]str").replace("arr_text", "[]text")


def lib_kind(p, kk):
  """can a value of the type p be a parameter of the kind kk ("int", "str", ..., "arr_str")?"""
  if p.kind == "var":
    return True
  if kk.startswith("arr_"):
    return p.kind == "array" and prune(p.params[0]).kind in ("var", kk[4:])
  return p.kind == kk


def lib_fits(v, pts):
  """can the version v of a library function be called with arguments of the types pts?"""
  k, rest = len(v[0]), v[3] if len(v) > 3 else None
  if rest is None:
    return len(pts) == k and all(lib_kind(p, kk) for p, kk in zip(pts, v[0]))
  if len(pts) < k or not all(lib_kind(p, kk) for p, kk in zip(pts, v[0])):
    return False
  return all(p.kind in ("var", rest) for p in pts[k:])


# The prelude: names of library functions (and others) that every program may use. A line is `names = values`; a name is bound only
# if the program (or the module) uses it and does not define it itself, so the names are not reserved. `-pFILE` takes the text of a
# file instead, `-pOFF` takes none.
PRELUDE = """sin,cos,tan = \\11,\\12,\\13
exp,log = \\17,\\18
"""
PRELUDE_TEXT = PRELUDE


def prelude_names(text):
  """{name: value} of the lines `a,b = x,y` (or `a = x`) of a prelude"""
  names = {}
  for line in text.replace(";", "\n").split("\n"):
    line = line.split("--")[0].strip()
    if not line:
      continue
    lhs, eq, rhs = line.partition("=")
    ns, vs = [x.strip() for x in lhs.split(",")], [x.strip() for x in rhs.split(",")]
    if not eq or len(ns) != len(vs) or not all(re.fullmatch(r"[A-Za-z_]\w*", n) for n in ns):
      raise CompileError(f"the prelude: bad line '{line}' (it must be 'names = values' with the same number of both)")
    names.update(zip(ns, vs))
  return names


AFTER_COMMA = "after the comma"
OPEN_OPS = {"oread": "<*", "owrite": "*>", "oappend": "+>"}
ARITH_OPS = ("+", "-", "*", "%", "^")      # float if either side is float (`/` is always float, `\\` always int)


def prune(t):
  while t.kind == "var" and t.ref is not None:
    t = t.ref
  return t


def show(t, seen=()):
  t = prune(t)
  if t.kind in ("int", "float", "str", "text", "void"):
    return t.kind
  if t.kind == "var":
    return "?"
  if t.kind == "lib":
    return "\\" + str(t.ret)
  if t.kind == "record":
    return "record " + t.ret.name.rpartition(".")[2]
  if t.kind == "array":
    return "[]" + show(t.params[0], seen)
  if t.kind == "set":
    return "{}" + show(t.params[0], seen)
  if t.kind == "dict":
    return "[" + show(t.params[0], seen) + "]" + show(t.params[1], seen)
  if t.kind == "tuple":
    return "(" + ",".join(show(p, seen) for p in t.params) + ")"
  if id(t) in seen:
    return "..."                        # a function type that contains itself
  seen = seen + (id(t),)
  ps = [show(p, seen) for p in t.params]
  if t.rest:
    ps[-1] = "*" + ps[-1]
  s = "(" + ",".join(ps) + ")"
  r = prune(t.ret)
  return s + show(r, seen)                # (int)void: a function without a result; (int)?: the result is not known


class Mismatch(Exception):
  pass


def unify_raw(a, b, seen=None):
  """Types may be recursive (fn(T) -> T with T the same type), so pairs already being compared are skipped."""
  a, b = prune(a), prune(b)
  if a is b:
    return
  if a.kind == "var" or b.kind == "var":
    v, o = (a, b) if a.kind == "var" else (b, a)
    v.ref = o
  elif a.kind != b.kind or (a.kind in ("fn", "tuple") and len(a.params) != len(b.params)) or (a.kind == "fn" and a.rest != b.rest):
    raise Mismatch()
  elif a.kind in ("lib", "record"):
    if a.ret != b.ret:
      raise Mismatch()
  elif a.kind in ("array", "set"):
    unify_raw(a.params[0], b.params[0], seen)
  elif a.kind == "dict":
    unify_raw(a.params[0], b.params[0], seen)
    unify_raw(a.params[1], b.params[1], seen)
  elif a.kind == "tuple":
    for x, y in zip(a.params, b.params):
      unify_raw(x, y, seen)
  elif a.kind == "fn":
    seen = set() if seen is None else seen
    if (id(a), id(b)) in seen:
      return
    seen.add((id(a), id(b)))
    for x, y in zip(a.params, b.params):
      unify_raw(x, y, seen)
    unify_raw(a.ret, b.ret, seen)


FORMAT_RE = re.compile(r"(0)?(\d*)([,_])?(?:\.(\d+))?([duxXbfegstc])?")


def format_error(spec, kind):
  """None if `spec` is a good format for a value of this kind ("int", "float", "str" or "text"); else the reason (compile time check of a literal format)"""
  # blanks and <texts> around a format are copied to the result (rt_format_value)
  spec = re.sub(r"(?: |<[^<>]*>)+$", "", re.sub(r"^(?: |<[^<>]*>)+", "", spec))
  if spec.startswith("@"):
    if re.search("[<>]", re.sub("<[^<>]*>", "", spec)):
      return "'<' and '>' enclose a text and come in pairs"
    return None if kind == "int" else "the format '@' is for a date or a timestamp (an int)"
  m = FORMAT_RE.fullmatch(spec)
  if not m:
    return "the format is [0][width][,|_][.precision][type] with a type d u x X b f e g s t c"
  zero, width, comma, prec, typ = bool(m.group(1)), int(m.group(2) or 0), m.group(3), m.group(4), m.group(5)
  if width > 2000:
    return "the width is at most 2000"
  if prec is not None and int(prec) > 99:
    return "the precision is at most 99"
  if kind == "int" and typ in ("f", "e", "g"):
    kind = "float"
  if typ == "c":                       # c: the character with the code of an int (a str: 0 to 255, a text: any Unicode code point)
    if kind != "int":
      return "the type 'c' is for an int"
    if zero or comma:
      return "a character has no zero flag and no separator (, or _)"
    return None
  if kind in ("str", "text"):
    if typ == "s" and kind == "text":
      return "the type 's' is for a str"
    if typ == "t" and kind == "str":
      return "the type 't' is for a text"
    if typ not in (None, "s", "t"):
      return f"the type '{typ}' is for numbers"
    if zero or comma:
      return "a string has no zero flag and no separator (, or _)"
    return None
  if typ == "s":
    return "the type 's' is for a str"
  if typ == "t":
    return "the type 't' is for a text"
  if kind == "int" and prec is not None:
    return "an int has no precision (use f, e or g to format it as a float)"
  if kind == "float" and typ in ("d", "u", "x", "X", "b"):
    return f"the type '{typ}' is for ints"
  return None


NO_RECORD.ty = Ty("record", [], NO_RECORD)


class Checker(Resolver):
  def __init__(self, gscope):
    self.byte_strings = []              # the literals of the program (the formats that can be checked at compile time)
    self.text_strings = []
    self.g = gscope
    self.env = {}                       # variable key -> Ty
    self.fns = []                       # functions whose body is being checked
    self.types = {}                     # id(expression node) -> Ty   (the code generator reads this)
    self.pending = []                   # constraints whose operand types are not known yet
    self.comp_stack = []                # the array types of the list comprehensions being checked
    self.nelem = 0                      # numbers the hidden variables of the operations on arrays (version 9.5)
    self.normal_ok = set()              # ids of the operations that are scalar after all (see lift_decision)
    self.no_pack = set()                # ids of the calls whose rest arguments are an array already (see packed_call)
    self.repr_names, self.repr_missing = set(), set()     # \\30: the functions of REPR_LIB that are in the program, that are not
    self.print_checks = []              # (type, line) of the arrays that are printed: an array of functions cannot be
    # functions with one copy per types of the arguments (only in the second pass, see compile_parsed)
    self.templates = {}                 # function -> (the untouched copy of it, [its copies])
    self.value_used = set()             # templates that are used as values: the function itself is compiled too
    self.direct = set()                 # ids of the callee nodes of the calls of templates (InitCheck: the copy is called, not the name)
    self.chain = ()                     # (template, copy) of the copies whose bodies are being checked
    self.in_dead = False                # checking the functions that nothing calls

  # -- generic functions
  def template(self, callee, sc):
    if callee[0] != "var" or callee[3] is not None or not self.templates:
      return None
    f = self.named_fn(callee[1], sc)
    return f if f in self.templates else None

  def result_shape(self, f):
    return VOID if f.ret_value_line is None else Ty("tuple", [Ty("var") for _ in range(f.ret_arity)]) if f.ret_arity > 1 else Ty("var")

  def generic_call(self, e, f, ats, sc, line):
    if len(f.params) != len(ats):
      self.err(line, f"wrong number of arguments: the function takes {len(f.params)}, called with {len(ats)}")
    self.direct.add(id(e[1]))
    res = self.result_shape(f)
    if self.in_dead:                    # not compiled: no copy is made
      return res
    c = ("inst", res, f, ats, e, line, self.chain)
    self.constrain(c)
    return res

  def find_copy(self, f, ats):
    key = [type_sig(a) for a in ats]
    if None in key:
      return None
    return next((c for c in self.templates[f][1] if [type_sig(p) for p in c.ty.params] == key), None)

  def instantiate(self, inst, force=False):
    """the call gets its copy of the function; False: the types of the arguments are not known yet (force: the body of a new copy decides them)"""
    _, res, f, ats, e, line, chain = inst
    if not force and any(type_sig(a) is None for a in ats):
      return False
    types = [show(a) for a in ats]
    what = f"'{f.name}' called in line {line} with ({', '.join(t if len(t) <= 40 else t[:37] + '...' for t in types)})"
    copy_ = self.find_copy(f, ats)
    if copy_ is None and force:         # a recursion whose argument types nothing says: the copy that it is in
      copy_ = next((c for g, c in reversed(chain) if g is f), None)
    new = copy_ is None
    if new:
      pristine, copies = self.templates[f]
      if len(copies) >= MAX_COPIES:
        self.err(line, f"more than {MAX_COPIES} versions of '{f.name}' are needed (a recursion that changes the types of its arguments?)")
      copy_ = copy_function(pristine, f"_{len(copies) + 1}")
      copy_.name = f"{f.name}#{len(copies) + 1}"
      copies.append(copy_)              # before its body: a recursive call finds it
      self.g.slots[copy_.name] = len(self.g.slots)
    ct = self.fn_ty(copy_)
    for i, (p, a) in enumerate(zip(ct.params, ats), 1):
      self.unify(p, a, line, f"in argument {i} of the call")
    self.unify(res, ct.ret, line, f"in the result of {what}")
    if new:
      saved, before = self.chain, len(self.pending)
      self.chain = chain + ((f, copy_),)
      try:
        self.check_body(copy_)
      except CompileError as err:
        if " (in '" in str(err):
          raise
        raise CompileError(f"{err} (in {what})") from None
      finally:
        self.chain = saved
      for c in self.pending[before:]:
        self.notes.setdefault(id(c), (c, what))
    callee = ("var", copy_.name, line, None)
    call = ("call", callee, e[2], line)
    self.types[id(callee)], self.types[id(call)] = ct, ct.ret
    self.types[("lifted", id(e))] = call
    return True

  def linked(self, ast):
    """the statements with every template replaced by its copies (and itself, if it is used as a value)"""
    out = []
    for s in ast:
      if s[0] == "fn" and s[1] in self.templates:
        f = s[1]
        copies = self.templates[f][1]
        out += [("fn", c) for c in copies]
        self.g.named_fns.extend(copies)
        if f not in self.value_used:
          self.g.named_fns.remove(f)
          continue
      out.append(s)
    return out

  def named_fn(self, name, sc):
    """the function `name` (defined with `function`) that the name means in the scope sc, else None (a variable)"""
    while sc is not None:
      for f in sc.named_fns:
        if f.name == name:
          return f
      if name in sc.slots or name in sc.params:
        return None
      sc = sc.parent
    return None

  tuple_nodes = frozenset()

  def spread_fits(self, ct):
    """may `*a` fill parameters of a function of the type ct (a type not known yet: decided later)"""
    if ct.kind == "lib":
      return ct.ret != 30 and not any(len(v) > 3 for v in LIB[ct.ret][1])
    return ct.kind == "var" or ct.kind == "fn" and not ct.rest

  def spread_call(self, e, count, sc, line):
    """f(x, *a, y) of a function with `count` parameters: a gives count-2 of them (the length is checked at run time). The node that is made
    holds the values before `*a` and `a` in hidden variables and calls f with the items of a"""
    _, callee, args, _ = e
    stars = [j for j, x in enumerate(args) if x[0] == "scatter"]
    if len(stars) > 1:
      self.err(line, "only one '*a' in a call of a function without a rest parameter '*c'")
    j, n = stars[0], count - (len(args) - 1)
    if n < 0:
      self.err(line, f"wrong number of arguments: the function takes {count}, called with at least {len(args) - 1}")
    init, new = [], []
    def hold(x):
      name = self.hidden_var(sc)
      var = ("var", name, line, None)
      init.append(("assign", name, ("typed", x), line, None))
      return var
    new += [hold(x) for x in args[:j]]
    arr = hold(args[j][1])
    init.append(("exprstmt", ("unpackchk", arr, n, line, "spread"), line))
    new += [("index", arr, ("num", k), line) for k in range(n)]
    new += [("typed", x) for x in args[j + 1:]]
    return ("fold", init, [], ("call", callee, new, line), line)

  def packed_call(self, e, ct, ats, scat, sc, line):
    """a call of a function with a rest parameter `*c`: the arguments from the place of c on become the array c (an argument `*a` stands
        for the items of the array a: one `*a` alone is c itself, else the pieces are joined by `++`; no argument: an empty array); the
        code generator compiles the call that is made here"""
    _, callee, args, _ = e
    fixed = len(ct.params) - 1
    if len(args) < fixed:
      self.err(line, f"wrong number of arguments: the function takes {fixed} and more (the rest is an array), called with {len(args)}")
    if any(scat[:fixed]):
      self.err(line, "'*a' can only stand in the place of the rest parameter '*c'")
    for i, (t, sf) in enumerate(zip(ats[fixed:], scat[fixed:]), fixed + 1):
      if not sf and prune(t).kind == "array":
        self.err(line, f"argument {i} is an array, but the rest parameter takes items: write '*a' to pass the items of an array")
    pieces, items = [], []                  # pieces: the nodes of arrays; items: the arguments that wait to be an array literal
    def flush():
      if items:
        inner = ("alit", [("typed", x) for x in items], line)
        self.expr(inner, sc, line)
        pieces.append(("typed", inner))
        items.clear()
    for a, sf in zip(args[fixed:], scat[fixed:]):
      if sf:
        flush()
        pieces.append(("typed", a[1]))
      else:
        items.append(a)
    flush()
    if not pieces:                          # no argument: an empty array of the type of c
      inner = ("alit", [], line)
      self.types[id(inner)] = ct.params[-1]
      pieces.append(("typed", inner))
    arr = pieces[0]
    if len(pieces) > 1:
      arr = ("bin", "++", pieces[0], pieces[1])
      for piece in pieces[2:]:
        arr = ("bin", "++", arr, piece)
      self.expr(arr, sc, line)
      arr = ("typed", arr)
    new = ("call", ("typed", callee), [("typed", x) for x in args[:fixed]] + [arr], line)
    self.no_pack.add(id(new))
    self.types[("lifted", id(e))] = new
    return self.expr(new, sc, line)

  def format_literal(self, callee):
    """the text of a literal format ('...' or "..."), else None"""
    if callee[0] == "bstr":
      return self.byte_strings[callee[1]].decode("latin-1")
    if callee[0] == "btext":
      return "".join(chr(c) for c in self.text_strings[callee[1]])
    return None

  def unify(self, expected, found, line, what):
    try:
      unify_raw(expected, found)
    except Mismatch:
      self.err(line, f"type mismatch {what}: expected {show(expected)}, found {show(found)}")

  def key(self, r):
    return ("g", r[1]) if r[0] == "g" else (r[1], r[2])

  def var_ty(self, name, sc, line, mode):
    k = self.key(self.lookup(name, sc, line, mode))
    if k not in self.env:
      self.env[k] = Ty("var")
    return self.env[k]

  def fn_ty(self, f):
    if f.ty is None:
      ps = [Ty("var") for _ in f.params]
      ret = VOID if f.ret_value_line is None else Ty("tuple", [Ty("var") for _ in range(f.ret_arity)]) if f.ret_arity > 1 else Ty("var")
      if f.rest:
        ps[-1] = Ty("array", [Ty("var")])
      f.ty = Ty("fn", ps, ret)                           # no `return expr` at all: void; `return a, b`: a tuple of types
      f.ty.rest = f.rest
      for p, t in zip(f.params, ps):
        self.env[(f, p)] = t
    return f.ty

  def check_body(self, f):
    if f.checked:
      return
    f.checked = True
    self.fn_ty(f)
    self.fns.append(f)
    self.stmts(f.body, f)
    self.fns.pop()

  def run(self, ast, dead=(), generic=False, library=()):
    self.notes = {}                     # id(constraint) -> (constraint, the call whose copy made it)
    if generic:
      for s in list(ast) + list(dead):
        if s[0] == "fn" and s[1].params and not s[1].rest and s[1] not in library:
          self.templates[s[1]] = (copy_function(s[1], ""), [])
    self.stmts(ast, self.g)
    if dead:                            # functions that nothing calls: what has definite types is checked, nothing is guessed
      self.solve()
      waiting, prints, self.pending = self.pending, list(self.print_checks), []
      self.in_dead = True
      self.stmts(list(dead), self.g)
      self.solve()
      self.in_dead = False
      self.pending, self.print_checks = waiting, prints
    self.finish()

  # -- numeric constraints
  def need_num(self, t, line, what, strings=False):
    """t must be a number (int or float); with strings=True also a str or a text (`?`, unary + and -); with strings="print" also an array;
    with strings="truth" also a function, an array or a dictionary (a truth value: a function is true, only an unset function is false; an array or a dictionary is true if it is not empty)"""
    t = prune(t)
    if (t.kind in ("fn", "record") and strings not in ("truth", "print")) or (t.kind in ("str", "text") and not strings) or t.kind in ("void", "tuple", "lib") \
       or (t.kind in ("array", "dict", "set") and strings not in ("truth", "print")):
      self.err(line, f"type mismatch {what}: expected a number{' or a string' if strings else ''}, found {show(t)}")
    if t.kind == "var":
      self.pending.append(("num", t, line, what, strings))

  def dict_item_types(self, tkey, tval, line, what):
    """the key (an int, a str or a text) and the value (anything but an array and a dictionary) of an item of a dictionary"""
    for t, is_key in ((tkey, True), (tval, False)):
      if t is None:
        continue
      k = prune(t).kind
      if k == "var":
        self.pending.append(("dtype", t, line, what, is_key))
      else:
        self.constrain(("dtype", t, line, what, is_key))

  # -- sets
  def set_item(self, t, line):            # an item of a set cannot change: an int, a float, a str or a text
    t = prune(t)
    if t.kind == "var":
      self.pending.append(("stype", t, line))
    elif t.kind not in ("int", "float", "str", "text"):
      self.err(line, f"type mismatch: an item of a set must be an int, a float, a str or a text, found {show(t)}")

  def set_call(self, what, e, args, ts, sc, line):
    """the node e is computed by the library function `what` of sets of the type ts"""
    if type_full(ts):
      self.lib_call(what + "!" + type_code(ts), e, args, ("lifted", id(e)), sc, line)
    else:
      self.pending.append(("setlib", what, e, args, ts, sc, line))

  def set_op(self, e, sc, line, ta, tb):
    """a set op b (a is a set): `++ | & // ~` with a set, `++ //` with an item"""
    op, ta, tb = e[1], prune(ta), prune(tb)
    if op == "-":
      self.err(line, "'-' is not defined for sets: items are removed by '//'")
    if tb.kind == "var":                # an item or a set: the calls decide (an item if nothing says)
      self.pending.append(("setop", e, sc, line, ta, tb))
    elif tb.kind == "set":
      self.unify(ta, tb, line, f"in '{op}' (both sets must have items of the same type)")
      self.set_call({"++": "U", "|": "U", "&": "I", "//": "D", "~": "X"}[op], e, [e[2], e[3]], ta, sc, line)
    elif op in ("++", "//"):
      self.unify(ta.params[0], tb, line, f"in right operand of '{op}' (an item of the set, or a set)")
      self.set_call("A" if op == "++" else "M", e, [e[2], e[3]], ta, sc, line)
    else:
      self.err(line, f"type mismatch in right operand of '{op}': expected a set, found {show(tb)}")
    return ta

  def set_inplace(self, st, sc, v, tx):
    """`s ++= x`, `s //= x`, `s |= t`, `s ~= t` of a set variable: the items are added / removed in place"""
    line, op, av = st[3], v[1], v[2]
    if op not in ("++", "|", "//", "~") or op in ("|", "~") and tx.kind != "set":
      return
    def hv(name):
      return ("var", name, line, None)
    def change(x):
      add, drop = ("exprstmt", ("sadd", av, x, line), line), ("exprstmt", ("sdel", av, x, line), line)
      if op == "~":
        return ("if", ("in", x, av, line), [drop], [add], line)
      return drop if op == "//" else add
    if tx.kind == "set":
      t, n, c, x = (self.hidden_var(sc) for _ in range(4))
      stmts = [("assign", t, ("typed", v[3]), line, None), ("assign", n, ("size", hv(t), line, ""), line, None), ("assign", c, ("num", 0), line, None),
               ("loop", [], ("bin", "<", hv(c), hv(n)), [("assign", x, ("entry", hv(t), hv(c), "v", line), line, None), change(hv(x))],
                [("assign", c, ("bin", "+", hv(c), ("num", 1)), line, None)], line)]
    else:
      stmts = [change(("typed", v[3]))]
    self.stmts(stmts, sc)
    self.types[("inplace", id(st))] = stmts

  def unify_raw_safe(self, a, b):
    unify_raw(a, b)

  def lift_size(self, e):                 # the length of the string of a `for`: |s
    new = ("abs", e[1])
    self.types[id(new)] = INT
    self.types[("lifted", id(e))] = new

  def need_array(self, t, line, what):
    """t must be an array (an unknown type becomes array of an unknown type); returns the array type"""
    t = prune(t)
    if t.kind == "var":
      arr = Ty("array", [Ty("var")])
      unify_raw(t, arr)
      return arr
    if t.kind != "array":
      self.err(line, f"type mismatch {what}: expected an array, found {show(t)}")
    return t

  def need_value(self, t, line, what):
    """t is used as a value (assigned, passed, returned): a call of a function without a result (void) is not allowed there"""
    t = prune(t)
    if t.kind in ("void", "tuple"):
      self.err(line, f"type mismatch {what}: expected a value, found {show(t)}")
    if t.kind == "var":
      self.pending.append(("value", t, line, what))

  def string_kind(self, a, b):
    """'str' or 'text' if one of two types is a string type, else None"""
    return a.kind if a.kind in ("str", "text") else b.kind if b.kind in ("str", "text") else None

  def same_string(self, a, b, line, err):
    """both types must be the string type of the other one (an unknown type becomes it); err(t) is the message"""
    kind = self.string_kind(a, b)
    ty = STR if kind == "str" else TEXT
    for t in (a, b):
      if t.kind == "var":
        self.unify(t, ty, line, "")
      elif t.kind != kind:
        self.err(line, err(kind, t))
    return ty

  def constrain(self, c):
    if not self.step(c):
      self.pending.append(c)

  def result(self, res, t, line, op):
    try:
      unify_raw(res, t)
    except Mismatch:
      self.err(line, f"type mismatch in '{op}': the result is {t.kind}, expected {show(res)}")

  def step(self, c):
    """try to settle one constraint; False if its operand types are still unknown"""
    kind = c[0]
    if kind == "inst":                  # a call of a function with one copy per argument types
      return self.instantiate(c)
    if kind == "cat":                   # a ++ b (see expr_): the types decide: two arrays are appended, an item on either side is put at that end, two items make a pair
      _, e, sc, line, ta, tb, res = c
      pa, pb = prune(ta), prune(tb)
      if pa.kind == "set":
        self.result(res, self.set_op(e, sc, line, pa, pb), line, "++")
        return True
      if pa.kind == "var" or pb.kind == "var":      # an unknown side: the calls decide (see finish for the default)
        return False
      self.cat_lift(e, sc, line, res, pa, pb)
      return True
    if kind == "rem":                   # a // b: a comprehension for an array, a function of the library for a set
      _, e, sc, line, ta, tb, res = c
      pa, pb = prune(ta), prune(tb)
      if pa.kind == "set":
        self.set_op(e, sc, line, pa, pb)
        return True
      if pa.kind in ("str", "text"):
        self.err(line, f"'//' removes from an array or a set: the characters of a {pa.kind} are removed by '-'")
      if pa.kind == "var" or pb.kind == "var":
        return False
      self.need_array(pa, line, "in left operand of '//'")
      self.rem_lift(e, sc, line, pa, pb)
      return True
    if kind == "inplace":               # a = a op x with an array a: a loop that changes the items of a (version 9.6)
      _, st, sc = c
      v = st[2]
      ta = prune(self.var_ty(st[1], sc, st[3], st[4]))
      if ta.kind == "set":
        tx = prune(self.types[id(v[3])])
        if tx.kind == "var":
          return False
        self.set_inplace(st, sc, v, tx)
        return True
      if ("lifted", id(v)) not in self.types:
        return v[1] not in ("++", "//") and prune(self.types[id(v)]).kind != "var"   # not an operation on arrays (or not known yet: `++` waits for `cat`)
      ta = prune(self.var_ty(st[1], sc, st[3], st[4]))
      tx = prune(self.types[id(v[3])])
      if v[1] == "//":                                        # a //= x: a new array is assigned
        return True
      if v[1] == "++":                                        # a ++= x: append in place
        if ta.kind == "array":
          self.inplace_cat(st, sc, v, tx.kind == "array" and type_rank(tx) >= type_rank(ta), prune(ta.params[0]).kind if tx.kind in ("int", "float") else None)
        return True
      if ta.kind == "var" or ta.kind == "array" and prune(ta.params[0]).kind == "var":
        return False
      if ta.kind == "array" and prune(ta.params[0]).kind in ("int", "float"):
        if tx.kind == "var" or tx.kind == "array" and prune(tx.params[0]).kind == "var":
          return False
        if prune(tx.params[0] if tx.kind == "array" else tx).kind in ("int", "float"):
          self.inplace(st, sc, v, tx.kind == "array")
      return True
    if kind == "lift":                  # an operation whose operand types were not known (see lift_hook)
      _, e, sc, line, ts, res = c
      d = self.lift_decision(e, [prune(t) for t in ts])
      if d == "wait":
        return False
      self.result_of_lift(e, sc, line, res, d)
      return True
    if kind == "num":
      t = prune(c[1])
      if t.kind == "var":
        return False
      self.need_num(t, c[2], c[3], len(c) > 4 and c[4])
      return True
    if kind == "value":
      t = prune(c[1])
      if t.kind == "var":
        return False
      self.need_value(t, c[2], c[3])
      return True
    if kind == "prime":                 # %x whose type was not known: an int (the result is an int), a str or a text (an array of it)
      _, res, t, line = c
      t = prune(t)
      if t.kind == "var":
        return False
      if t.kind in ("str", "text"):
        self.unify(res, Ty("array", [t]), line, "")
      else:
        self.unify(INT, t, line, "in operand of '%'")
        self.unify(res, INT, line, "")
      return True
    if kind == "abs":                   # |x and +x: int -> int, float -> float, str or text -> int
      _, res, t, line = c[:4]
      op = c[4] if len(c) > 4 else "|"
      t = prune(t)
      if t.kind == "var":
        return False
      if t.kind in ("fn", "record", "void", "array", "dict", "set", "tuple"):
        self.err(line, f"type mismatch in operand of '{op}': expected a number or a string, found {show(t)}")
      self.unify(res, FLOAT if t.kind == "float" else INT, line, "")
      return True
    if kind == "alit":                  # [a, b, c]: all numbers (float if one is a float), or all of one other type
      _, res, ts, line = c
      ts = [prune(t) for t in ts]
      if any(t.kind == "var" for t in ts):
        return False
      first = ts[0]
      if first.kind in ("int", "float"):
        for i, t in enumerate(ts, 1):
          if t.kind not in ("int", "float"):
            self.err(line, f"type mismatch in item {i} of the {'set' if isinstance(line, SetLine) else 'array'}: expected a number, found {show(t)}")
        elem = FLOAT if any(t.kind == "float" for t in ts) else INT
      else:
        for i, t in enumerate(ts, 1):
          self.unify(first, t, line, f"in item {i} of the {'set' if isinstance(line, SetLine) else 'array'}")
        elem = first
      self.unify(res.params[0], elem, line, "in an array")
      return True
    if kind == "index":                 # a[i]: an item of an array, or s[i]: one character, a string of the same type; a[idx] (an array of ints): an array, or a string, of the picked ones
      _, res, t, line, ti = c
      t, ti = prune(t), prune(ti)
      if t.kind == "dict":              # d[k]: the value of the key k
        self.unify(t.params[0], ti, line, "in the key of a dictionary")
        self.unify(res, t.params[1], line, "in indexing")
        return True
      if t.kind == "var" or ti.kind == "var":
        return False
      if t.kind not in ("array", "str", "text"):
        self.err(line, f"type mismatch in indexing: expected an array, a dictionary or a string, found {show(t)}")
      if ti.kind == "array":
        self.unify(INT, ti.params[0], line, "in the index array of an array" if t.kind == "array" else "in the index array of a string")
        self.unify(res, t, line, "in indexing")
      elif t.kind == "array":
        self.unify(res, t.params[0], line, "in indexing")
      else:
        self.unify(res, t, line, "in indexing")
      return True
    if kind == "slice":                 # s[i..j]: s must be a str, a text or an array; the result has its type
      _, res, t, line = c
      t = prune(t)
      if t.kind == "var":
        return False
      if t.kind not in ("str", "text", "array"):
        self.err(line, f"type mismatch in a slice: expected an array, a str or a text, found {show(t)}")
      self.unify(res, t, line, "in a slice")
      return True
    if kind == "bits":                  # a & b, a | b, a ~ b: ints give an int; a str with a str or an int (a byte, 0 to 255) gives a str
      _, res, a, b, line, op = c
      a, b = prune(a), prune(b)
      for t, side in ((a, "left"), (b, "right")):
        if t.kind not in ("var", "int", "str"):
          self.err(line, f"type mismatch in {side} operand of '{op}': expected an int or a str, found {show(t)}")
      if a.kind == "var" or b.kind == "var":
        return False
      self.unify(res, STR if "str" in (a.kind, b.kind) else INT, line, "")
      return True
    if kind == "show":                  # print of a nested array / dictionary: a str made by a library function
      _, v, t, sc, line = c
      t = prune(t)
      if t.kind == "var" or t.kind in ("array", "dict", "set") and not type_full(t):
        return False
      row = t.kind == "array" and prune(t.params[0]).kind == "float"     # floats: only one of the whole numbers keeps its .0
      if (t.kind == "record" or type_nested(t) or t.kind == "set" or row or has_record(t)) and not unprintable(t):
        self.lib_call("S!" + type_code(t), v, [v], ("shown", id(v)), sc, line)
      return True
    if kind == "aeq":                   # a === b: both are arrays of the same type, or both are dictionaries of the same type
      _, ta, tb, line, e, sc = c
      ta, tb = prune(ta), prune(tb)
      for t in (ta, tb):
        if t.kind not in ("var", "array", "dict", "set", "record"):
          self.err(line, f"type mismatch in '===': expected an array, a dictionary, a set or a record, found {show(t)} (=== compares whole arrays and dictionaries; use == for numbers and strings)")
      if ta.kind in ("dict", "set", "record") and tb.kind == "var":
        unify_raw(tb, ta)
      elif tb.kind in ("dict", "set", "record") and ta.kind == "var":
        unify_raw(ta, tb)
      if ta.kind == "var" or tb.kind == "var":
        return False
      self.unify(ta, tb, line, "in '===' (both sides must have the same type)")
      if not type_full(ta):
        return False
      if type_nested(ta) or ta.kind == "set" or has_record(ta):
        self.lib_call("E!" + type_code(ta), e, [e[1], e[2]], ("lifted", id(e)), sc, line)
      return True
    if kind == "isstr":                 # an operand that must be a str or a text
      _, t, line, what = c
      t = prune(t)
      if t.kind == "var":
        return False
      if t.kind not in ("str", "text"):
        self.err(line, f"type mismatch {what}: expected a str or a text, found {show(t)}")
      return True
    if kind == "tofloat":               # ++x: a str or a text is parsed, an int is converted, a float stays
      _, t, line, what = c
      t = prune(t)
      if t.kind == "var":
        return False
      if t.kind not in ("str", "text", "int", "float"):
        self.err(line, f"type mismatch {what}: expected a str, a text, an int or a float, found {show(t)}")
      return True
    if kind == "isfloat":               # an operand that must be a float
      _, t, line, what = c
      t = prune(t)
      if t.kind == "var":
        return False
      if t.kind != "float":
        self.err(line, f"type mismatch {what}: expected a float, found {show(t)}")
      return True
    if kind == "bnot":                  # ~x: a float: rounded, an int; an int (bitwise not) or a str (every byte inverted): the type of x
      _, res, t, line = c
      t = prune(t)
      if t.kind == "var":
        return False
      if t.kind == "float":
        self.unify(res, INT, line, "in '~'")
      elif t.kind == "text":
        self.err(line, "type mismatch in operand of '~': expected a number or a str, found text (a text has no bytes to negate)")
      else:
        self.unify(res, t, line, "in '~'")
      return True
    if kind in ("usqrt", "ucbrt"):      # /x //x: a number: the square or cube root (a float); a str or a text: the words or lines (an array of the same type)
      _, res, t, line = c
      op = "/" if kind == "usqrt" else "//"
      t = prune(t)
      if t.kind == "var":
        return False
      if t.kind in ("int", "float"):
        self.unify(res, FLOAT, line, f"in '{op}'")
      elif t.kind in ("str", "text"):
        self.unify(res, Ty("array", [t]), line, f"in '{op}'")
      else:
        self.err(line, f"type mismatch in operand of '{op}': expected a number or a string, found {show(t)}")
      return True
    if kind == "amp":                   # &s: a str or a text, stripped
      _, res, t, line, e, sc = c
      t = prune(t)
      if t.kind == "var":
        return False
      if t.kind in ("str", "text"):
        self.strip_lift(e, sc, line, res)
      elif t.kind == "int":                             # &i: close the file of the handle i
        self.unify(res, VOID, line, "in '&' (closing a file gives no value)")
      else:
        self.err(line, f"type mismatch in operand of '&': expected a str, a text or an int (a handle), found {show(t)}")
      return True
    if kind == "sort":                  # <=a / >=a: a sorted copy of an array
      _, res, t, line, e, sc = c
      t = prune(t)
      if t.kind == "var":
        return False
      if t.kind in ("array", "dict", "set"):   # a dictionary: its keys are sorted; a set: its items
        item = prune(t.params[0])
        if item.kind == "var":
          return False
        if item.kind not in ("int", "float", "str", "text"):
          self.err(line, f"type mismatch in operand of '{e[2]}': expected an array of numbers or strings, found {show(t)}")
        self.sort_lift(e, sc, line, res, {"dict": "k", "set": "v"}.get(t.kind))
      else:
        self.err(line, f"type mismatch in operand of '{e[2]}': expected an array or a dictionary, found {show(t)}")
      return True
    if kind == "sbin":                  # a / b, a \\ b, a << b, a >> b: numbers, or strings (split / join, count, starts with, ends with)
      _, res, a, b, line, op, e, sc = c
      a, b = prune(a), prune(b)
      S = ("str", "text")
      if op == "/" and a.kind == "array":                # array / sep: join
        if b.kind == "var":
          return False
        if b.kind not in S:
          self.err(line, f"type mismatch in right operand of '/': expected a str or a text (the separator), found {show(b)}")
        elem = prune(a.params[0])
        if elem.kind == "var":
          return False
        if elem.kind in S:
          if elem.kind != b.kind:
            self.err(line, f"type mismatch in right operand of '/': expected {elem.kind} (the separator of an array of {elem.kind}), found {show(b)}")
        elif elem.kind in ("int", "float"):
          self.join_numbers(e, sc, line, b)
        else:
          self.err(line, f"type mismatch in left operand of '/': expected an array of str, text, int or float, found {show(a)}")
        self.unify(res, b, line, "in '/'")
        return True
      if op in ("*>", "+>") and (a.kind in S or b.kind in S):   # s *> f, s +> f: write / append to the file f
        for side, t, what in (("left", a, "the data"), ("right", b, "a file name")):
          if t.kind == "var":
            self.unify(STR, t, line, f"in '{op}'")
          elif t.kind not in S:
            self.err(line, f"type mismatch in {side} operand of '{op}': expected a str or a text ({what}), found {show(t)}")
        self.write_lift(e, sc, line, res, prune(a), prune(b))
        return True
      if op == ">>" and a.kind in S and b.kind == "int":   # s >> h: write to the handle h
        self.hwrite_lift(e, sc, line, res, a)
        return True
      if op == "/" and a.kind in S and b.kind not in S and b.kind != "var":   # s / i: cut or pad
        if b.kind != "int":
          self.err(line, f"type mismatch in right operand of '/': expected a str, a text or an int, found {show(b)}")
        self.cut_lift(e, sc, line, res, a)
        return True
      if (a.kind in S or b.kind in S) and op in ("/", "\\", "<<", ">>"):
        if a.kind == "var":                              # the left side decides what the operation is
          return False
        if a.kind not in S:
          self.err(line, f"type mismatch in left operand of '{op}': expected {'a number' if op in ('/', chr(92)) else 'an int'}, found {show(a)}")
        def bad(k, t):
          return f"type mismatch in {'left' if t is a else 'right'} operand of '{op}': " + \
                 (f"expected str, found {show(t)}" if k == "str" else f"cannot mix text and {show(t)}")
        ty = self.same_string(a, b, line, bad)
        if op == "/":
          self.unify(res, Ty("array", [ty]), line, "in '/'")
        else:
          self.unify(res, INT, line, f"in '{op}'")
          {"\\": self.count_lift, "<<": self.starts_lift, ">>": self.ends_lift}[op](e, sc, line)
        return True
      if op in ("/", "\\"):
        self.need_num(a, line, f"in left operand of '{op}'")
        self.need_num(b, line, f"in right operand of '{op}'")
        self.unify(res, FLOAT if op == "/" else INT, line, f"in '{op}'")
      else:
        self.unify(INT, a, line, f"in left operand of '{op}'")
        self.unify(INT, b, line, f"in right operand of '{op}'")
        self.unify(res, INT, line, f"in '{op}'")
      return True
    if kind in ("lt", "gt"):            # <x, >x: float: the floor, the ceiling (an int); str, text: lower, upper case (the same type)
      _, res, t, line = c
      t = prune(t)
      op = "<" if kind == "lt" else ">"
      if t.kind == "var":
        return False
      if t.kind not in ("float", "str", "text"):
        self.err(line, f"type mismatch in operand of '{op}': expected a float, a str or a text, found {show(t)}")
      self.unify(res, INT if t.kind == "float" else t, line, f"in '{op}'")
      return True
    if kind == "lo":                    # <<x
      _, res, t, line = c
      t = prune(t)
      if t.kind == "var":
        return False
      self.unify(res, STR if t.kind in ("int", "str", "text") else t, line, "in '<<'")
      return True
    if kind == "lohi":                  # >>x: only for a float
      _, t, op, line = c
      t = prune(t)
      if t.kind == "var":
        return False
      if t.kind != "float":
        self.err(line, f"type mismatch in operand of '>>': expected a float, found {show(t)}")
      return True
    if kind == "first":                 # a, b = f(): the type of the call is known: several values (a tuple) or an array of that many items
      _, tf, r0, tup, node, line = c
      t = prune(tf)
      if t.kind == "var":
        return False
      if t.kind == "array":
        self.types[("unpackarr", id(node))] = True
        self.unify(r0, t.params[0], line, "in a multiple assignment")
      else:
        self.unify(tup, tf, line, "in a multiple assignment")
        self.unify(r0, tup.params[0], line, "in a multiple assignment")
      return True
    if kind == "rest":                  # the value number j of that call
      _, tf, rj, j = c
      t = prune(tf)
      if t.kind == "var":
        return False
      self.unify_raw_safe(rj, t.params[0] if t.kind == "array" else t.params[j])
      return True
    if kind == "libcall":               # \NN(args): the version of the library function that has these argument types
      _, res, n, ats, e, line, sc = c
      scat = [a[0] == "scatter" for a in e[2]]
      pts = [prune(t) for t in ats]
      if any(scat):                     # `*a`: the type of its items counts
        pts = [prune(p.params[0]) if sf else p for p, sf in zip(pts, scat)]
      if n == 30:
        return self.repr_call(res, pts, e, sc, line)
      cands = [v for v in LIB[n][1] if lib_fits(v, pts)]
      if not cands:
        self.err(line, f"type mismatch in the call of \\{n} ({LIB[n][0]}): no version for ({','.join(show(p) for p in pts)}); the versions are {lib_versions(n)}")
      if len(cands) > 1:
        return False
      v = cands[0]
      if any(scat) and v[2][0] != "kfn":
        self.err(line, f"'*a' cannot be an argument of \\{n} ({LIB[n][0]})")
      for i, (t, k) in enumerate(zip(pts, v[0]), 1):
        self.unify(t, LIB_TY[k], line, f"in argument {i} of \\{n} ({LIB[n][0]})")
      if v[2][0] == "kfn":              # a function written in Kota with a rest parameter: this call becomes a call of it
        if any(scat[:len(v[0])]):
          self.err(line, f"'*a' cannot be one of the first {len(v[0])} arguments of \\{n} ({LIB[n][0]})")
        for i, t in enumerate(pts[len(v[0]):], len(v[0]) + 1):
          self.unify(t, LIB_TY[v[3]], line, f"in argument {i} of \\{n} ({LIB[n][0]})")
        new = ("call", ("var", v[2][1], line, None), [("scatter", ("typed", x[1]), line) if sf else ("typed", x) for x, sf in zip(e[2], scat)], line)
        self.types[("lifted", id(e))] = new
        self.unify(res, self.expr(new, sc, line), line, f"in \\{n}")
        return True
      self.unify(res, LIB_TY[v[1]], line, f"in \\{n}")
      self.types[("lib", id(e))] = v
      return True
    if kind == "nullfn":                # \0 must become a function
      _, res, line = c
      t = prune(res)
      if t.kind == "var":
        return False
      if t.kind != "fn":
        self.err(line, f"type mismatch in '\\0': the null function must have a function type, found {show(t)} (nothing makes it a function: call it or store a function in it)")
      return True
    if kind == "in":                    # x::c
      _, tx, tc, line, e, sc = c
      t = prune(tc)
      if t.kind == "var":
        return False
      if t.kind == "set":
        tx = prune(tx)
        if tx.kind == "var":
          return False
        if tx.kind == "set":                # s1 :: s2: is s1 a subset of s2
          self.unify(t, tx, line, "in '::' (both sets must have items of the same type)")
          self.set_call("C", e, [e[1], e[2]], t, sc, line)
        else:
          self.unify(t.params[0], tx, line, "in '::' (x::s: x must have the type of the items)")
      elif t.kind == "dict":
        self.unify(t.params[0], tx, line, "in '::' (x::d: x must have the type of the keys)")
      elif t.kind == "array":
        if prune(t.params[0]).kind in ("array", "dict"):
          self.err(line, "'::' on an array of arrays or dictionaries is not implemented yet")
        self.unify(t.params[0], tx, line, "in '::' (x::a: x must have the type of the items)")
      elif t.kind in ("str", "text"):
        self.unify(STR if t.kind == "str" else TEXT, tx, line, f"in '::' (x::s: x must be a {t.kind} too)")
      else:
        self.err(line, f"type mismatch in '::': expected an array, a string, a dictionary or a set after '::', found {show(t)}")
      return True
    if kind == "entry":                 # for k,v::d: the key and the value of a dictionary; for i,x::a: the index and the item of an array (the code generator gets the node `index` for it)
      _, res, tb, node, line = c
      t = prune(tb)
      if t.kind == "var":
        return False
      if len(node) > 5:                 # for k,v::<=x: x a dictionary (the key and its value) or an array (the index and the sorted item)
        src = prune(self.types[id(node[5])])
        if src.kind == "var":
          return False
        if src.kind == "dict":
          key = ("index", node[1], node[2], line)          # the key number i of the sorted keys
          self.types[id(key)] = src.params[0]
          new = key if node[3] == "k" else ("index", node[5], key, line)
          self.unify(res, src.params[0] if node[3] == "k" else src.params[1], line, "in 'for'")
          self.types[id(new)] = res
          self.types[("lifted", id(node))] = new
          return True
      if t.kind == "dict":
        self.unify(res, t.params[0] if node[3] == "k" else t.params[1], line, "in 'for'")
        return True
      if t.kind == "set":               # for e::s: the item; for i,e::s: the number and the item (at run time: the keys of a dictionary)
        if node[3] == "k":
          self.unify(res, INT, line, "in 'for'")
          new = node[2]
        else:
          self.unify(res, t.params[0], line, "in 'for'")
          new = ("entry", node[1], node[2], "k", line)
        self.types[id(new)] = res
        self.types[("lifted", id(node))] = new
        return True
      if t.kind not in ("array", "str", "text"):
        self.err(line, f"type mismatch in 'for': expected an array, a dictionary or a string after '::', found {show(t)}")
      if node[3] == "k":
        self.unify(res, INT, line, "in 'for'")
        new = node[2]
      else:
        self.unify(res, t.params[0] if t.kind == "array" else t, line, "in 'for'")      # the item of a string: a string of one character
        new = ("index", node[1], node[2], line)
      self.types[id(new)] = res
      self.types[("lifted", id(node))] = new
      return True
    if kind == "ustore":                # x[i] = v where nothing was known about x: a dictionary or an array
      _, tb, ti, tv, line = c
      tb = prune(tb)
      if tb.kind == "var":
        return False
      if tb.kind == "dict":
        self.dict_item_types(ti, tv, line, "in an item of a dictionary")
        self.unify(tb.params[0], ti, line, "in the key of a dictionary")
        self.unify(tb.params[1], tv, line, "in assignment to an item of a dictionary")
        return True
      if tb.kind in ("str", "text"):
        self.err(line, "a character of a string cannot be assigned with [ ]: use s@i = code")
      ta = self.need_array(tb, line, "in the assignment to an array item")
      self.index_type(ti, False, line)
      if prune(ti).kind == "int":
        self.unify(ta.params[0], tv, line, "in assignment to an array item")
      else:
        self.constrain(("istore", ta, ti, tv, line))
      return True
    if kind == "sized":                 # $x of a type that was not known: an array or a dictionary (for `for`: also a str or a text)
      _, t, line, what, loop = c
      t = prune(t)
      if t.kind == "var":
        return False
      if loop is not None and t.kind in ("str", "text"):
        self.lift_size(loop)
        return True
      if t.kind not in ("array", "dict", "set"):
        self.err(line, f"type mismatch {what}: expected an array or a dictionary, found {show(t)}")
      return True
    if kind == "dtype":                 # the key (an int, a str or a text) or the value (not an array, not a dictionary) of a dictionary
      _, t, line, what, is_key = c
      t = prune(t)
      if t.kind == "var":
        return False
      bad = ("float", "fn", "record", "array", "dict", "set", "void", "tuple") if is_key else ("void", "tuple")
      if t.kind in bad:
        self.err(line, f"type mismatch {what}: {'a key of a dictionary must be an int, a str or a text' if is_key else 'a value of a dictionary cannot be a value of this kind'}, found {show(t)}")
      return True
    if kind == "isrec":                 # ^0 is a record
      _, t, line = c
      t = prune(t)
      if t.kind == "var":
        if len(self.records) != 1:
          return False
        self.unify(t, self.records[0].ty, line, "")           # (there is only one record)
      elif t.kind != "record":
        self.err(line, f"type mismatch: '^0' is no record, but a value of type {show(t)} is expected here")
      return True
    if kind == "field":                 # r.name (res: the value read or written)
      _, res, t, name, line = c
      t = prune(t)
      having = [d for d in self.records if name in d.fields]
      if t.kind == "var":
        if not having:
          self.err(line, f"no record has a field '{name}'")
        if len(having) > 1:
          return False
        self.unify(t, having[0].ty, line, "")                  # (only one record has this field)
        t = prune(t)
      if t.kind != "record":
        self.err(line, f"type mismatch in '.{name}': only a record has fields, found {show(t)}")
      decl = t.ret
      if decl is NO_RECORD:
        self.err(line, f"nothing says which record '.{name}' belongs to")
      if name not in decl.fields:
        self.err(line, f"the record '{decl.name.rpartition('.')[2]}' has no field '{name}'")
      self.unify(res, decl.types[decl.fields.index(name)], line, f"in field '{name}'")
      return True
    if kind == "spatch":                # s@i = v: i an int or an array of ints, v the code(s); or v a string written from i
      _, ts, ti, tv, line = c
      ts, ti, tv = prune(ts), prune(ti), prune(tv)
      what = "in assignment to a character"
      if ts.kind == "var":
        if tv.kind not in ("str", "text"):
          return False
        self.unify(ts, tv, line, what)
        ts = prune(ts)
      if ts.kind not in ("str", "text"):
        self.err(line, f"type mismatch {what}: '@' changes a str or a text, found {show(ts)}")
      if ti.kind == "var" or tv.kind == "var":
        return False
      if ti.kind == "array":
        self.unify(INT, ti.params[0], line, what)
        if tv.kind == "array":
          self.unify(INT, tv.params[0], line, what)
        else:
          self.unify(INT, tv, line, what)
      elif tv.kind in ("str", "text"):
        self.unify(INT, ti, line, what)
        self.unify(ts, tv, line, what)
      else:
        self.unify(INT, ti, line, what)
        self.unify(INT, tv, line, what)
      return True
    if kind == "istore":                # a[idx] = v, a[i..j] = v: ta the array, ti the type of the index (an int or an array of ints), tv the value (an item, or an array of items)
      _, ta, ti, tv, line = c
      ti, tv = prune(ti), prune(tv)
      if ti.kind == "var":
        return False
      if ti.kind == "int":
        self.unify(ta.params[0], tv, line, "in assignment to an array item")
        return True
      if ti.kind != "array":
        self.err(line, f"type mismatch in the index of an array: expected an int or an array of ints, found {show(ti)}")
      self.unify(INT, ti.params[0], line, "in the index array of an array")
      if tv.kind == "var":
        return False
      if tv.kind == "array" and type_rank(tv) >= type_rank(ta):
        self.unify(ta, tv, line, "in assignment to items of an array")
      else:
        self.unify(ta.params[0], tv, line, "in assignment to items of an array")
      return True
    if kind == "takeidx":               # m[i][j] = v: i is one index
      _, tb, ti, line = c
      tb, ti = prune(tb), prune(ti)
      if tb.kind == "var" or ti.kind == "var":
        return False
      if tb.kind == "array" and ti.kind != "int":
        self.err(line, f"type mismatch in the index of an item that is changed: expected an int, found {show(ti)}")
      return True
    if kind == "del":                   # delete a[i] / d[k]: tb the array or dictionary, ti the type of the index or key
      _, tb, ti, line = c
      tb, ti = prune(tb), prune(ti)
      if tb.kind == "var":              # a parameter: a str / text key makes it a dictionary, an array of indexes an array; else the calls decide
        if ti.kind in ("str", "text"):
          unify_raw(tb, Ty("dict", [Ty("var"), Ty("var")]))
        elif ti.kind == "array":
          unify_raw(tb, Ty("array", [Ty("var")]))
        else:
          return False
        tb = prune(tb)
      if tb.kind == "dict":
        self.unify(tb.params[0], ti, line, "in the key of a dictionary")
        return True
      if tb.kind == "set":
        self.err(line, "an item of a set is removed by s //= e (a set has no indexes)")
      if tb.kind in ("str", "text"):
        self.err(line, "a character of a string cannot be deleted (a string is an immutable value; build a new one)")
      self.need_array(tb, line, "in 'delete'")
      if ti.kind == "var":
        return False
      if ti.kind == "array":
        self.unify(INT, ti.params[0], line, "in the index array of 'delete'")
      elif ti.kind != "int":
        self.err(line, f"type mismatch in the index of 'delete': expected an int or an array of ints, found {show(ti)}")
      return True
    if kind == "code":                  # s@i: the code of a character of a str (a byte) or a text (a code point); s@ii (an array of ints): the array of the codes
      _, res, ts, ti, e, sc, line = c
      ts, ti = prune(ts), prune(ti)
      if ts.kind not in ("var", "str", "text", "int"):    # int: a date, d@k is a component of it
        self.err(line, f"type mismatch in left operand of '@': expected a str, a text or an int (a date), found {show(ts)}")
      if ti.kind not in ("var", "int", "array"):
        self.err(line, f"type mismatch in right operand of '@': expected an int or an array of ints, found {show(ti)}")
      if ts.kind == "var" or ti.kind == "var":
        return False
      if ti.kind == "array":
        self.unify(INT, ti.params[0], line, "in the index array of '@'")
        self.code_lift(e, sc, line, res)
      else:
        self.unify(res, INT, line, "in '@'")
      return True
    if kind == "dollar":                # l$x: l is an int (reshape: an array of x, or x as one value) or a str or a text (a format: the result has the type of l)
      _, res, tl, tx, line = c
      tl = prune(tl)
      if tl.kind == "var":
        return False
      if tl.kind in ("str", "text"):
        at = prune(tx)
        self.need_value(at, line, "in the right operand of '$'")
        if at.kind in ("fn", "record", "array", "dict", "set"):
          self.err(line, f"type mismatch in the right operand of a format: expected a number or a string, found {show(at)}")
        self.unify(res, tl, line, "in a format")
        return True
      self.unify(INT, tl, line, "in the left operand of '$' (the size)")
      self.need_value(tx, line, "in the right operand of '$'")
      r = Ty("array", [Ty("var")])
      self.unify(res, r, line, "in '$'")
      self.constrain(("reshape", r, tx, line))
      return True
    if kind == "reshape":               # n$x: x is an array (the result has its type) or one value (the result is an array of it)
      _, res, t, line = c
      t = prune(t)
      if t.kind == "var":
        return False
      self.unify(res if t.kind == "array" else res.params[0], t, line, "in the right operand of '$'")
      return True
    if kind == "order":                 # numbers (any mix) or two strings of the same kind
      _, a, b, line, op = c
      a, b = prune(a), prune(b)
      if self.string_kind(a, b):
        self.same_string(a, b, line, lambda k, t: f"type mismatch in '{op}': cannot compare {k} and {show(t)}")
        return True
      for side, t in (("left", a), ("right", b)):
        if t.kind in ("fn", "record", "void", "array", "dict", "set", "tuple"):
          self.err(line, f"type mismatch in {side} operand of '{op}': expected a number, found {show(t)}")
      if a.kind == "var" and b.kind == "var":
        return False
      if a.kind == "var" or b.kind == "var":
        self.pending.append(("num", a if a.kind == "var" else b, line, f"in '{op}'", False))
      return True
    if kind == "arith":                 # result = float if one side is float, else int
      _, res, a, b, line, op, e, sc = c
      a, b = prune(a), prune(b)
      S = ("str", "text")
      if op == "+" and self.string_kind(a, b):
        other = b if a.kind in S else a
        if other.kind == "var":                          # a number or a string: the calls decide (a string at the end)
          return False
        if other.kind in ("int", "float"):               # s + n, n + s: the number converted to a string, then concatenated
          self.number_concat(e, sc, line, res, a if a.kind in S else b, a.kind in S)
          return True
        def bad(k, t):
          return f"type mismatch in {'left' if t is a else 'right'} operand of '+': " + \
                 (f"expected str, found {show(t)}" if k == "str" else f"cannot mix text and {show(t)}")
        self.result(res, self.same_string(a, b, line, bad), line, op)
        return True
      if op in ("-", "%") and a.kind in S and b.kind not in S and b.kind != "var":   # s - i: drop; s % i: center
        if b.kind != "int":
          self.err(line, f"type mismatch in right operand of '{op}': expected a str, a text or an int, found {show(b)}")
        (self.drop_lift if op == "-" else self.center_lift)(e, sc, line, res, a)
        return True
      if op in ("-", "%") and (a.kind in S or b.kind in S):   # s1 - s2: the characters of s2 removed from s1; s1 % s2: the position of s2 in s1 (-1: none)
        if a.kind not in S and a.kind != "var" or b.kind not in S and b.kind != "var":
          bad_side, bt = ("left", a) if a.kind not in S and a.kind != "var" else ("right", b)
          self.err(line, f"type mismatch in {bad_side} operand of '{op}': expected a str or a text, found {show(bt)}")
        def bad2(k, t):
          return f"type mismatch in {'left' if t is a else 'right'} operand of '{op}': " + \
                 (f"expected str, found {show(t)}" if k == "str" else f"cannot mix text and {show(t)}")
        ty = self.same_string(a, b, line, bad2)
        if op == "-":
          self.remove_lift(e, sc, line, res, ty)
        else:
          self.find_lift(e, sc, line, res)
        return True
      if op == "*" and (a.kind in ("str", "text") or b.kind in ("str", "text")):     # s * n and n * s: the string repeated n times
        s_, n_ = (a, b) if a.kind in ("str", "text") else (b, a)
        if n_.kind == "var":
          return False
        if n_.kind != "int":
          self.err(line, f"type mismatch in {'right' if n_ is b else 'left'} operand of '*': expected an int (the number of repeats), found {show(n_)}")
        self.result(res, s_, line, op)
        return True
      if a.kind in ("fn", "record", "str", "text", "void", "array", "dict", "set", "tuple"):
        self.err(line, f"type mismatch in left operand of '{op}': expected a number, found {show(a)}")
      if b.kind in ("fn", "record", "str", "text", "void", "array", "dict", "set", "tuple"):
        self.err(line, f"type mismatch in right operand of '{op}': expected a number, found {show(b)}")
      if a.kind == "float" or b.kind == "float":
        self.result(res, FLOAT, line, op)
        for t in (a, b):
          if t.kind == "var":
            self.pending.append(("num", t, line, f"in operand of '{op}'"))
        return True
      if a.kind == "int" and b.kind == "int":
        self.result(res, INT, line, op)
        return True
      return False
    if kind == "eq":                    # two numbers (any mix), two strings of the same kind, or two functions of the same type
      _, a, b, line, what = c
      a, b = prune(a), prune(b)
      if self.string_kind(a, b):
        self.same_string(a, b, line, lambda k, t: f"type mismatch {what}: cannot compare {k} and {show(t)}")
        return True
      for side, t in (("left", a), ("right", b)):
        if t.kind in ("void", "tuple"):
          self.err(line, f"type mismatch {what}: expected a value, found {show(t)}")
        if t.kind == "array":
          self.err(line, f"type mismatch {what}: arrays cannot be compared yet, found {show(t)}")
        if t.kind == "dict":
          self.err(line, f"type mismatch {what}: dictionaries cannot be compared yet, found {show(t)}")
        if t.kind == "set":
          self.err(line, f"type mismatch {what}: sets are compared with ===, found {show(t)}")
      if a.kind in ("fn", "record") or b.kind in ("fn", "record"):
        self.unify(a, b, line, what)
        return True
      if a.kind != "var" and b.kind != "var":
        return True
      if a.kind == "var" and b.kind == "var":
        return False
      self.pending.append(("num", a if a.kind == "var" else b, line, what))
      return True
    if kind == "cond":                  # c ? a ! b : numbers mix like in an operator, functions must agree
      _, res, a, b, line, what = c
      a, b = prune(a), prune(b)
      if a.kind in ("fn", "record", "str", "text", "void", "array", "dict", "set", "tuple") or b.kind in ("fn", "record", "str", "text", "void", "array", "dict", "set", "tuple"):     # (void branches: `c ? f() ! g()` as a statement)
        self.unify(a, b, line, what)
        self.unify(res, a, line, what)
        return True
      if a.kind == "float" or b.kind == "float":
        self.unify(res, FLOAT, line, what)
        for t in (a, b):
          if t.kind == "var":
            self.pending.append(("num", t, line, what))
        return True
      if a.kind == "int" and b.kind == "int":
        self.unify(res, INT, line, what)
        return True
      return False
    if kind == "stype":
      t = prune(c[1])
      if t.kind == "var":
        return False
      self.set_item(t, c[2])
      return True
    if kind == "setop":
      _, e, sc, line, ta, tb = c
      if prune(tb).kind == "var":
        return False
      self.set_op(e, sc, line, ta, tb)
      return True
    if kind == "setlib":
      _, what, e, args, ts, sc, line = c
      if not type_full(ts):
        return False
      self.set_call(what, e, args, ts, sc, line)
      return True
    if kind == "clear":                 # delete x[..]
      _, t, line = c
      t = prune(t)
      if t.kind == "var":
        return False
      if t.kind not in ("dict", "set"):
        self.need_array(t, line, "in 'delete' of a slice")
      return True
    if kind == "spread":                # f(*a): the number of the parameters of f must be known
      _, res, e, ct, sc, line = c
      t = prune(ct)
      if t.kind == "var":
        return False
      if not self.spread_fits(t):
        self.err(line, "'*a' can only stand in the place of the rest parameter '*c'" if t.kind == "fn" else "'*a' cannot be used in this call")
      if t.kind == "fn":
        count = len(t.params)
      else:
        numbers = {len(v[0]) for v in LIB[t.ret][1]}
        if len(numbers) != 1:
          self.err(line, f"'*a' needs a function with one number of parameters, \\{t.ret} has several")
        count = numbers.pop()
      new = self.spread_call(e, count, sc, line)
      if not self.tuple_nodes:
        self.tuple_nodes = set()
      self.tuple_nodes.update((id(new), id(new[3])))        # (the values are those of f(*a) itself: checked where that stands)
      self.unify(res, self.expr(new, sc, line), line, "in the call")
      self.types[("lifted", id(e))] = new
      return True
    raise AssertionError(kind)

  def step_noted(self, c):
    note = self.notes.get(id(c))
    before = len(self.pending)
    try:
      done = self.step(c)
    except CompileError as err:
      if note is None or " (in '" in str(err):
        raise
      raise CompileError(f"{err} (in {note[1]})") from None
    if note is not None:
      for d in self.pending[before:]:
        self.notes.setdefault(id(d), (d, note[1]))
    return done

  def solve(self):
    progress = True
    while progress and self.pending:
      progress = False
      batch, self.pending = self.pending, []
      for c in batch:
        if self.step_noted(c):
          progress = True
        else:
          self.pending.append(c)

  def finish(self):
    """after the whole program: types that were never determined are int"""
    while True:
      self.solve()
      if not self.pending:
        for t, line in self.print_checks:
          t = prune(t)
          if unprintable(t):
            raise CompileError(f"line {line}: type mismatch in 'print': {'an array' if t.kind == 'array' else 'a dictionary'} of arrays or dictionaries of functions cannot be printed")
        for key, t in self.env.items():
          if prune(t).kind == "tuple":
            raise CompileError(f"line {getattr(key[0], 'line', 1) or 1}: the variable '{key[1]}' would hold several values "
                               f"(a function that returns several values can only be used in `a, b = f()` or as a statement)")
        return
      inst = next((c for c in self.pending if c[0] == "inst"), None)
      if inst is not None:                                    # a call whose argument types nothing has said: the body of the function decides
        self.pending = [c for c in self.pending if c is not inst]
        self.instantiate(inst, force=True)
        continue
      cats = [c for c in self.pending if c[0] in ("cat", "rem")]
      if cats:                                                # `a ++ b` with a type that stayed unknown: the default is an array on the left (an append), two items when the left side is an item
        self.pending = [c for c in self.pending if c[0] not in ("cat", "rem")]
        for c in cats:
          _, e, sc, line, ta, tb, res = c
          pa, pb = prune(ta), prune(tb)
          if pb.kind == "var":
            unify_raw(tb, prune(pa.params[0]) if pa.kind in ("array", "set") else INT if pa.kind == "var" else pa)
            pb = prune(tb)
          if pa.kind == "var":
            unify_raw(pa, pb if pb.kind == "array" else Ty("array", [pb]))
          self.step(c)
        continue
      empty = [c[2] for c in self.pending if c[0] == "sort" and prune(c[2]).kind != "var" and not type_full(c[2])]
      if empty:                                               # <=[], <=#{}: nothing says what the items are
        for t in empty:
          type_default(t)
        continue
      lifts = [c for c in self.pending if c[0] == "lift"]
      if lifts:                                               # operand types that stayed unknown: an unknown operand next to an array is one value
        self.pending = [c for c in self.pending if c[0] != "lift"]
        for _, e, sc, line, ts, res in lifts:
          ps = [prune(t) for t in ts]
          d = self.lift_decision(e, [p if p.kind != "var" else INT for p in ps])
          self.result_of_lift(e, sc, line, res, d)
        continue
      reads = [c for c in self.pending if c[0] in ("lt", "gt", "lo") and prune(c[2]).kind == "var"]
      if reads:               # <x, <<x of an unknown type, before the operators that use the result: <<x: an int (a handle) or what the result says; <x: a float
        for c in sorted(reads, key=lambda c: c[0] != "lo"):
          if prune(c[2]).kind == "var":
            r = prune(c[1])
            unify_raw(prune(c[2]), FLOAT if c[0] in ("lt", "gt") else r if r.kind in ("float", "str", "text") else INT)
        continue
      if any(c[0] == "inplace" for c in self.pending):           # never decided: the plain assignment stays
        self.pending = [c for c in self.pending if c[0] != "inplace"]
        continue
      undecided = [c for c in self.pending if c[0] in ("arith", "sbin") and c[5] in ("%", "/", "\\", "<<", ">>") and prune(c[2]).kind == "var" and prune(c[3]).kind in ("str", "text")]
      if undecided:                                           # `a / ','` where nothing says what a is (a function that is never called): stays undecided
        for u in undecided:                                   # (the result is given a type: the code of such a function is never run)
          unify_raw(prune(u[1]), FLOAT if u[5] == "/" else INT)
        self.pending = [c for c in self.pending if not any(c is u for u in undecided)]
        continue
      nils = [c for c in self.pending if c[0] == "isrec" and prune(c[1]).kind == "var"]
      shaped = [(prune(c[1]), prune(c[2])) for c in self.pending if c[0] == "reshape"]
      shaped = [(r, x) for r, x in shaped if r.kind == "array" and any(x is prune(n[1]) for n in nils)]
      if shaped:                                              # 0$^0: ^0 is no array, so it is the item
        for r, x in shaped:
          self.pending = [c for c in self.pending if not (c[0] == "reshape" and prune(c[2]) is x)]
          unify_raw(r.params[0], x)
        continue
      if nils:                                                # only ever ^0 (nothing else will name a record): a record of no particular kind
        for c in nils:
          if prune(c[1]).kind == "var":
            unify_raw(prune(c[1]), NO_RECORD.ty)
        continue
      if all(c[0] == "field" for c in self.pending):
        c = self.pending[0]
        self.err(c[4], f"nothing says which record '.{c[3]}' belongs to")
      for c in self.pending:
        if c[0] in ("index", "slice") and prune(c[2]).kind == "var":       # an index of something unknown: an array (as long as nothing says it is a string)
          unify_raw(prune(c[2]), Ty("array", [Ty("var")]))
          continue
        if c[0] == "in":                                        # x::c where nothing decided what c is: an array
          t = prune(c[2])
          if t.kind == "var":
            unify_raw(t, Ty("array", [Ty("var")]))
          elif t.kind == "set" and prune(c[1]).kind == "var":   # an unknown x in a set: an item
            unify_raw(prune(c[1]), t.params[0])
          continue
        if c[0] == "spread":
          if prune(c[3]).kind == "var":
            self.err(c[5], "'*a': the number of the parameters of the function is not known here")
          continue
        if c[0] == "setop":
          if prune(c[5]).kind == "var":
            unify_raw(prune(c[5]), prune(c[4]).params[0])
          continue
        if c[0] == "setlib":
          type_default(c[4])
          continue
        if c[0] == "clear":
          if prune(c[1]).kind == "var":
            unify_raw(prune(c[1]), Ty("array", [Ty("var")]))
          continue
        if c[0] == "entry":                                     # `for` over something of an unknown type: an array
          unify_raw(prune(c[2]), Ty("array", [Ty("var")]))
          continue
        if c[0] == "ustore":                                    # x[i] = v where nothing decided what x is: an array
          unify_raw(prune(c[1]), Ty("array", [Ty("var")]))
          continue
        if c[0] == "sized":                                     # $x of a type nothing decided: an array
          unify_raw(prune(c[1]), Ty("array", [Ty("var")]))
          continue
        if c[0] in ("arith", "sbin") and c[5] in ("+", "-", "/"):   # `x + 's'`, `x - 's'` with nothing saying what x is: x is a string; an array of an unknown type (`a / ','`): of ints
          pa, pb = prune(c[2]), prune(c[3])
          if pa.kind == "var" and pb.kind in ("str", "text") and c[5] != "/":
            unify_raw(pa, pb)
            continue
          if pa.kind == "array" and prune(pa.params[0]).kind == "var" and c[0] == "sbin":
            unify_raw(prune(pa.params[0]), INT)
            continue
        if c[0] == "bnot":                                      # ~x of an unknown type: the type of the result, else an int
          unify_raw(prune(c[2]), prune(c[1]))
          if prune(c[2]).kind == "var":
            unify_raw(prune(c[2]), INT)
          continue
        if c[0] in ("isstr", "tofloat", "isfloat", "usqrt", "ucbrt", "amp"):  # an operand of an unknown type: a str, a str, a float, an int, a str
          if prune(c[1] if c[0] in ("isstr", "tofloat", "isfloat") else c[2]).kind == "var":      # (another default of this round may have decided it)
            unify_raw(prune(c[1] if c[0] in ("isstr", "tofloat", "isfloat") else c[2]), {"isstr": STR, "tofloat": STR, "isfloat": FLOAT, "usqrt": INT, "ucbrt": INT, "amp": STR}[c[0]])
          continue
        if c[0] == "lohi":                                      # >>x of an unknown type: a float
          unify_raw(prune(c[1]), FLOAT)
          continue
        if c[0] == "first":                                     # a call that nothing decided: several values
          unify_raw(prune(c[1]), c[3])
          continue
        if c[0] == "libcall":                                   # the arguments of a library function that nothing decided: ints (the step then says there is no such version)
          if c[2] == 30 and any(o[0] in ("index", "slice", "in", "entry", "ustore", "sized", "istore", "del") for o in self.pending):
            continue                                            # (\\30 takes any type: what makes the value an array or a string comes first)
          for t in c[3]:
            type_default(t)                                     # (also the items of [], #[] or #{})
          continue
        if c[0] == "nullfn":                                    # \0 that nothing made a function: an int (the step then says so)
          unify_raw(prune(c[1]), INT)
          continue
        if c[0] == "dtype":                                     # the key or the value of a dictionary of an unknown type: an int
          unify_raw(prune(c[1]), INT)
          continue
        if c[0] == "bits":                                      # an operand of & | ~ of an unknown type: an int
          for t in (c[2], c[3]):
            if prune(t).kind == "var":
              unify_raw(prune(t), INT)
          continue
        if c[0] in ("aeq", "show"):
          for t in (c[1:3] if c[0] == "aeq" else c[2:3]):
            if prune(t).kind != "var":
              type_default(t)
        if c[0] == "show":
          if prune(c[2]).kind == "var":
            unify_raw(prune(c[2]), INT)
          continue
        if c[0] == "aeq":                                       # an operand of === of an unknown type: an array of ints
          for t in (c[1], c[2]):
            if prune(t).kind == "var":
              unify_raw(prune(t), Ty("array", [Ty("var")]))
          continue
        if c[0] == "dollar" and prune(c[2]).kind == "var":      # the left operand of $ of an unknown type: an int (reshape)
          unify_raw(prune(c[2]), INT)
          continue
        if c[0] == "index" and prune(c[4]).kind == "var":       # an index of an unknown type: an int
          unify_raw(prune(c[4]), INT)
          continue
        if c[0] == "del":                                       # delete where nothing decided: an array, an int index
          if prune(c[1]).kind == "var":
            unify_raw(prune(c[1]), Ty("array", [Ty("var")]))
          elif prune(c[2]).kind == "var" and prune(c[1]).kind == "array":
            unify_raw(prune(c[2]), INT)
          continue
        if c[0] in ("isrec", "field"):
          continue
        if c[0] == "spatch":
          _, ts, ti, tv, _ = c
          unify_raw(prune(ti), INT) if prune(ti).kind == "var" else None
          if prune(ts).kind == "var":
            unify_raw(prune(ts), STR)
          elif prune(tv).kind == "var":
            unify_raw(prune(tv), INT)
          continue
        if c[0] == "istore":
          if prune(c[2]).kind == "var":
            unify_raw(prune(c[2]), INT)
          elif prune(c[3]).kind == "var":                      # a value of an unknown type, stored into several items: one item
            unify_raw(prune(c[3]), prune(c[1].params[0]))
          continue
        ops = c[1:2] if c[0] in ("num", "value", "stype") else c[1:4] if c[0] in ("arith", "cond", "sbin") else c[2] if c[0] == "alit" else c[2:3] if c[0] in ("reshape", "slice") else c[1:3]
        for t in ops:
          t = prune(t)
          if t.kind == "var":
            unify_raw(t, INT)

  # -- statements
  def stmts(self, lst, sc):
    for s in lst:
      self.stmt(s, sc)

  def stmt(self, s, sc):
    k = s[0]
    if k == "cpush":                    # in a list comprehension: the value is an item of the new array
      te = self.expr(s[1], sc, s[2])
      self.need_value(te, s[2], "in a list comprehension")
      r = Ty("array", [Ty("var")])
      self.constrain(("alit", r, [te], s[2]))
      self.unify(self.comp_stack[-1], r, s[2], "in a list comprehension")
      return
    if k == "assign":
      t = self.expr(s[2], sc, s[3])
      self.need_value(t, s[3], "in 'case'" if s[1].startswith("%case") else f"in assignment to '{s[1]}'")
      r = self.lookup(s[1], sc, s[3], s[4])
      if any(f.name == s[1] for f in (self.g if r[0] == "g" else r[1]).named_fns):
        self.err(s[3], f"'{s[1]}' is a function (defined with 'function') and cannot be assigned")
      self.unify(self.var_ty(s[1], sc, s[3], s[4]), t, s[3],
                 f"in assignment to '{s[1]}'" if not s[1].startswith("%") else "in the step of a fold (it has the type of the start value)")
      v = s[2]
      if v[0] == "bin" and v[2][0] == "var" and v[2][1] == s[1] and v[2][3] == s[4]:     # a = a op x, a op= x: in place when a is an array of numbers
        self.constrain(("inplace", s, sc))
    elif k == "append":                 # a ++= x made by inplace_cat: s = ("append", the variable, the item, line)
      self.expr(s[1], sc, s[3])
      self.expr(s[2], sc, s[3])
    elif k == "print":
      for kind, v in s[1]:
        if kind == "expr":
          tp = self.expr(v, sc, s[2])
          self.need_num(tp, s[2], "in 'print' (only numbers, str, text, arrays, dictionaries, records and functions can be printed)", "print")
          if prune(tp).kind in ("array", "dict", "set"):
            self.print_checks.append((tp, s[2]))
          if prune(tp).kind in ("array", "dict", "set", "record", "var"):
            self.constrain(("show", v, tp, sc, s[2]))
      if s[5] is not None:                                  # print >>h, print +>f, print *>f: the handle of the file
        self.unify(INT, self.expr(s[5][1], sc, s[2]), s[2], "in the file of 'print' (a handle, or a name of a file)")
    elif k == "if":
      self.need_num(self.expr(s[1], sc, s[4]), s[4], "in the condition of 'when'" if len(s) > 5 else "in the condition of 'if'", "truth")
      self.stmts(s[2], sc)
      self.stmts(s[3], sc)
    elif k == "while":
      self.need_num(self.expr(s[1], sc, s[3]), s[3], "in the condition of 'while'", "truth")
      self.stmts(s[2], sc)
    elif k == "loop":
      self.stmts(s[1], sc)
      if s[2] is not None:
        self.expr(s[2], sc, s[5])
      self.stmts(s[3], sc)
      self.stmts(s[4], sc)
    elif k == "exit":
      self.unify(INT, self.expr(s[1], sc, s[2]), s[2], "in 'exit'")
    elif k == "take":
      self.stmts([s[1]], sc)
      node = s[1][2]
      self.constrain(("takeidx", self.types[id(node[1])], self.types[id(node[2])], s[2]))
      if s[3] and prune(self.types[id(node)]).kind != "set":
        self.need_array(self.types[id(node)], s[2], "in the item before '++=' (only an array or a set can be appended to)")
    elif k == "put":
      self.stmts([s[1]], sc)
    elif k == "delete":                 # s = ("delete", index or slice node, line)
      e, line = s[1], s[2]
      tb = prune(self.expr(e[1], sc, line))
      if tb.kind in ("str", "text"):
        self.err(line, "a character of a string cannot be deleted (a string is an immutable value; build a new one)")
      if e[0] == "slice" and e[2] is None and e[3] is None:     # /x[..] /x[:]: everything, of an array, a dictionary or a set
        self.constrain(("clear", tb, line))
      elif e[0] == "slice":
        self.need_array(tb, line, "in 'delete' of a slice")
        for x in e[2:4]:
          if x is not None:
            self.unify(INT, self.expr(x, sc, line), line, "in a bound of a slice")
      else:
        self.constrain(("del", tb, self.expr(e[2], sc, line), line))
    elif k == "exprstmt":
      self.expr(s[1], sc, s[2], True)
    elif k == "block":
      self.stmts(s[1], sc)
    elif k == "return":
      if s[1] is not None:
        t = self.expr(s[1], sc, s[2], s[1][0] == "tuple")
        if s[1][0] != "tuple":
          self.need_value(t, s[2], "in 'return'")
        self.unify(self.fn_ty(self.fns[-1]).ret, t, s[2], "in 'return' (all returns of a function must agree)")
    elif k == "fn":
      f = s[1]
      self.unify(self.var_ty(f.name, sc, f.line, None), self.fn_ty(f), f.line, f"in definition of '{f.name}'")
      if f not in self.templates or self.in_dead:     # (a template: its copies are checked at the calls)
        self.check_body(f)

  # -- expressions
  def index_type(self, ti, is_string, line):
    """the index of a[i] is an int or an array of ints"""
    ti = prune(ti)
    if ti.kind not in ("var", "int", "array"):
      self.err(line, f"type mismatch in the index of {'a string' if is_string else 'an array'}: expected an int or an array of ints, found {show(ti)}")

  def operand(self, e, sc, line, what):
    self.unify(INT, self.expr(e, sc, line), line, f"in {what}")

  def expr(self, e, sc, line, tuple_ok=False):
    if id(e) in self.types:             # a node that was checked already (the operands of an operation that waited, see lift_hook)
      return self.types[id(e)]
    t = self.expr_(e, sc, line)
    self.types[id(e)] = t               # the code generator needs the type of every expression
    if not tuple_ok and prune(t).kind == "tuple" and id(e) not in self.tuple_nodes:
      self.err(line, "a function that returns several values can only be used in `a, b = f()` or as a statement")
    return t

  # -- operations on arrays (version 9.5): `a + 1`, `1 + a`, `a + b`, `-a`, `a < 3` ... apply the scalar operation to every item and give a new array.
  # The checker rewrites such an operation into a list comprehension over hidden variables (`lift`): the code generator then compiles that.
  LIFT_KINDS = ("bin", "cmp", "pos", "neg", "lo", "hi", "sqrt", "cbrt", "rand", "bnot", "prime", "abs", "pfloat", "fround", "amp", "ifloor", "iceil", "oread", "owrite", "oappend")

  def lift_operands(self, e):
    return [e[2], e[3]] if e[0] == "bin" else e[2] if e[0] == "cmp" else [e[1]]

  def lift_decision(self, e, ps):
    """'lift': an operand is an array, the operation goes item by item; 'wait': an operand type is not known yet; 'normal': scalars, or a use of arrays
        that exists already (`array % sep`: join, `s % sep`: split, `%s`: the words)"""
    k = e[0]
    op = e[1] if k == "bin" else e[1][0] if k == "cmp" else None
    if op in ("++", "//"):
      return "normal"
    if k == "bin" and op == "/" and ps[1].kind in ("str", "text") and ps[0].kind in ("str", "text", "array"):   # s1 / s2: split; array / s: join
      return "normal"
    if k in ("sqrt", "cbrt") and ps[0].kind in ("str", "text"):   # /s: the words, //s: the lines
      return "normal"
    var = any(p.kind == "var" for p in ps)
    if k == "bin" and ps[0].kind == "set":
      return "normal"
    if any(p.kind == "array" for p in ps):
      return "wait" if var else "lift"
    if var:                                    # (also == and !=: the result is an array if the operand turns out to be one)
      return "wait"
    return "normal"

  def lift_hook(self, e, sc, line):
    xs = self.lift_operands(e)
    if e[0] == "cmp" and (len(xs) != 2 or len(e) > 3):   # a chain `a < b <= c` and the comparisons of `case` are for scalars only
      return None
    ps = [prune(self.expr(x, sc, line)) for x in xs]
    d = self.lift_decision(e, ps)
    if d == "lift":
      return self.lift(e, sc, line)
    if d == "wait":                              # the types come later (a parameter of a function): the constraint decides
      res = Ty("var")
      self.pending.append(("lift", e, sc, line, [self.types[id(x)] for x in xs], res))
      return res
    return None

  def cat_lift(self, e, sc, line, res, pa, pb):
    """a ++ b as the list comprehension [c < na ? a[c] ! b[c - na] for c in ..na + nb] (b an array), or [c < na ? a[c] ! b for c in ..na + 1] (b an item),
        or, when a is an item, [c < 1 ? a ! b[c - 1] for c in ..1 + nb]: the operands are computed once into hidden variables; the type of the items is
        the same for both sides (an int is not turned into a float)"""
    a_item = pa.kind != "array" or pb.kind == "array" and type_rank(pb) == type_rank(pa) + 1     # a row in front of rows
    b_item = pb.kind != "array" or pa.kind == "array" and type_rank(pa) == type_rank(pb) + 1     # a row behind rows
    prepend = a_item
    pair = a_item and b_item
    conv_pair = pair and ((pa.kind in ("str", "text") and pb.kind in ("int", "float")) or
                          (pb.kind in ("str", "text") and pa.kind in ("int", "float")))
    s1, s2 = ("typed", e[2]), ("typed", e[3])
    conv_item = False                   # an array of str / text ++ a number, a number ++ an array of str / text: the number is converted like `s + n` does
    if not pair:
      arr, one = (pa, pb) if not prepend else (pb, pa)
      conv_item = arr.kind == "array" and prune(arr.params[0]).kind in ("str", "text") and one.kind in ("int", "float")
    if conv_pair or conv_item:
      st = (pa if pa.kind in ("str", "text") else pb) if conv_pair else prune(arr.params[0])
      fmt = self.empty_lit(st.kind)
      if pa.kind in ("int", "float"):
        s1 = ("reshape", fmt, ("typed", e[2]), line)
      if pb.kind in ("int", "float"):
        s2 = ("reshape", fmt, ("typed", e[3]), line)
    if not (conv_pair or conv_item):
      item = pa if prepend else pb if b_item else prune(pb.params[0])
      self.unify(pb if pair else pb.params[0] if prepend else pa.params[0], item, line, "in right operand of '++' (the items of both sides must have the same type)")
      self.need_value(item, line, "in an operand of '++'")
    def hv(name):
      return ("var", name, line, None)
    t1, t2, na, n, c = (self.hidden_var(sc) for _ in range(5))
    if pair:                            # two items: an array of two
      init = [("assign", t1, s1, line, None),
              ("assign", t2, s2, line, None),
              ("assign", na, ("num", 1), line, None), ("assign", n, ("num", 2), line, None), ("assign", c, ("num", 0), line, None)]
      val = ("cond", ("bin", "<", hv(c), hv(na)), hv(t1), hv(t2))
    elif prepend:
      init = [("assign", t1, s1, line, None), ("assign", t2, s2, line, None),
              ("assign", na, ("num", 1), line, None), ("assign", n, ("bin", "+", ("size", hv(t2), line, ""), hv(na)), line, None),
              ("assign", c, ("num", 0), line, None)]
      val = ("cond", ("bin", "<", hv(c), hv(na)), hv(t1), ("index", hv(t2), ("bin", "-", hv(c), hv(na)), line))
    else:
      more = ("num", 1) if b_item else ("size", hv(t2), line, "")
      init = [("assign", t1, s1, line, None), ("assign", t2, s2, line, None),
              ("assign", na, ("size", hv(t1), line, ""), line, None), ("assign", n, ("bin", "+", hv(na), more), line, None),
              ("assign", c, ("num", 0), line, None)]
      second = hv(t2) if b_item else ("index", hv(t2), ("bin", "-", hv(c), hv(na)), line)
      val = ("cond", ("bin", "<", hv(c), hv(na)), ("index", hv(t1), hv(c), line), second)
    loop = ("loop", [], ("bin", "<", hv(c), hv(n)), [("cpush", val, line)],
            [("assign", c, ("bin", "+", hv(c), ("num", 1)), line, None)], line)
    comp = ("comp", init, hv(n), [loop], line)
    self.types[("lifted", id(e))] = comp
    self.result(res, self.expr(comp, sc, line), line, "++")

  def rem_lift(self, e, sc, line, pa, pb):
    """a // b of an array a: [x for x::a if !(x::b)], an item b as [b]"""
    item = prune(pa.params[0])
    if item.kind in ("array", "dict", "set"):
      self.err(line, "'//' on an array of arrays or dictionaries is not implemented yet")
    if pb.kind == "array":
      self.unify(pa, pb, line, "in right operand of '//' (both arrays must have items of the same type)")
      drop = ("typed", e[3])
    else:
      self.unify(item, pb, line, "in right operand of '//' (an item of the array, or an array of items)")
      drop = ("alit", [("typed", e[3])], line)
    def hv(name):
      return ("var", name, line, None)
    a, b, n, c, x = (self.hidden_var(sc) for _ in range(5))
    init = [("assign", a, ("typed", e[2]), line, None), ("assign", b, drop, line, None),
            ("assign", n, ("size", hv(a), line, ""), line, None), ("assign", c, ("num", 0), line, None)]
    body = [("assign", x, ("index", hv(a), hv(c), line), line, None),
            ("if", ("not", ("in", hv(x), hv(b), line)), [("cpush", hv(x), line)], [], line)]
    loop = ("loop", [], ("bin", "<", hv(c), hv(n)), body, [("assign", c, ("bin", "+", hv(c), ("num", 1)), line, None)], line)
    comp = ("comp", init, hv(n), [loop], line)
    self.types[("lifted", id(e))] = comp
    self.expr(comp, sc, line)

  def inplace_cat(self, st, sc, v, x_array, conv=None):
    """`a ++= x` (a = a ++ x): the items are appended to the array of the variable (the statement `append`: a shared array is copied first, a full
        one grows); x an array: one append for each of its items"""
    line = st[3]
    def hv(name):
      return ("var", name, line, None)
    if not x_array:
      item = ("typed", v[3])
      if conv in ("str", "text"):         # an array of str / text ++= a number: the number is converted like `s + n` does
        item = ("reshape", self.empty_lit(conv), item, line)
      stmts = [("append", v[2], item, line)]
    else:
      t, n, c = self.hidden_var(sc), self.hidden_var(sc), self.hidden_var(sc)
      stmts = [("assign", t, ("typed", v[3]), line, None), ("assign", n, ("size", hv(t), line, ""), line, None), ("assign", c, ("num", 0), line, None),
               ("loop", [], ("bin", "<", hv(c), hv(n)), [("append", v[2], ("index", hv(t), hv(c), line), line)],
                [("assign", c, ("bin", "+", hv(c), ("num", 1)), line, None)], line)]
    self.stmts(stmts, sc)
    self.types[("inplace", id(st))] = stmts

  def result_of_lift(self, e, sc, line, res, d):
    if d == "lift":
      t = self.lift(e, sc, line)
    else:
      self.normal_ok.add(id(e))
      t = self.expr_(e, sc, line)
    try:
      unify_raw(res, t)
    except Mismatch:
      self.err(line, f"type mismatch in an operation: the result is {show(t)}, expected {show(res)}")

  def inplace(self, st, sc, v, x_array):
    """the assignment st, `a = a op x` (v is the operation), as a loop that stores into the items of a: a[i] = a[i] op x[i] (or op x); the array
        is not allocated again unless it is shared (an item store copies a shared array first, as everywhere)"""
    line = st[3]
    def hv(name):
      return ("var", name, line, None)
    av = ("var", st[1], line, st[4])
    t, n, c = self.hidden_var(sc), self.hidden_var(sc), self.hidden_var(sc)
    cnt = ("elemlen", ("size", av, line, ""), ("size", hv(t), line, ""), line) if x_array else ("size", av, line, "")
    init = [("assign", t, ("typed", v[3]), line, None), ("assign", n, cnt, line, None), ("assign", c, ("num", 0), line, None)]
    x = ("index", hv(t), hv(c), line) if x_array else hv(t)
    item = type(v)(("bin", v[1], ("index", av, hv(c), line), x) + v[4:])
    loop = ("loop", [], ("bin", "<", hv(c), hv(n)), [("exprstmt", ("istore", av, hv(c), item, line), line)],
            [("assign", c, ("bin", "+", hv(c), ("num", 1)), line, None)], line)
    stmts = init + [loop]
    self.stmts(stmts, sc)
    self.types[("inplace", id(st))] = stmts

  def codes_to_string(self, e, sc, tl):
    """'c'$ii as the join of the list comprehension ['c'$i for i in ii] with the empty string 'c'[0:0] (of the same type)"""
    line = e[3]
    def hv(name):
      return ("var", name, line, None)
    t, n, c = (self.hidden_var(sc) for _ in range(3))
    init = [("assign", t, ("typed", e[2]), line, None), ("assign", n, ("size", hv(t), line, ""), line, None), ("assign", c, ("num", 0), line, None)]
    item = ("reshape", e[1], ("index", hv(t), hv(c), line), line)
    loop = ("loop", [], ("bin", "<", hv(c), hv(n)), [("cpush", item, line)],
            [("assign", c, ("bin", "+", hv(c), ("num", 1)), line, None)], line)
    comp = ("comp", init, hv(n), [loop], line)
    joined = ("bin", "/", comp, ("slice", e[1], ("num", 0), ("num", 0), line, False))
    self.types[("lifted", id(e))] = joined
    self.expr(joined, sc, line)

  def repr_call(self, res, pts, e, sc, line):
    """\\30(x): a call of the function of REPR_LIB for the type of x; False: the type is not known yet"""
    if len(pts) != 1:
      self.err(line, "type mismatch in the call of \\30 (repr): it takes one value")
    t = pts[0]
    scalar = ("int", "float", "str", "text")
    if t.kind == "set":
      if not type_full(t):
        return False
      self.lib_call("R!" + type_code(t), e, [e[2][0]], ("lifted", id(e)), sc, line)
      return True
    if type_nested(t):
      if not type_full(t):
        return False
      if type_has_fn(t):
        self.err(line, "type mismatch in the call of \\\\30 (repr): a function has no literal form")
      self.lib_call("R!" + type_code(t), e, [e[2][0]], ("lifted", id(e)), sc, line)
      return True
    parts = [prune(p) for p in t.params] if t.kind in ("array", "dict") else [t]
    if any(p.kind == "var" for p in parts):
      return False
    if any(p.kind not in scalar for p in parts):
      what = "a function" if any(p.kind in ("fn", "lib") for p in parts) else "a record" if any(p.kind == "record" for p in parts) else show(t)
      self.err(line, f"type mismatch in the call of \\30 (repr): {what} has no literal form")
    name = "[]" + parts[0].kind if t.kind == "array" else parts[0].kind + ":" + parts[1].kind if t.kind == "dict" else t.kind
    if name in self.repr_names:
      call = ("call", ("var", repr_function(name), line, None), [("typed", e[2][0])], line)
      self.types[("lifted", id(e))] = call
      self.expr(call, sc, line)
    else:
      self.repr_missing.add(name)                   # the program is compiled again with it
    return True

  def is_example(self, x):
    """a value that only gives a type: a zero, 0$example, [example], example#:example"""
    if x[0] == "reshape":
      return x[1] == ("num", 0) and self.is_example(x[2])
    if x[0] == "alit":
      return len(x[1]) == 1 and self.is_example(x[1][0])
    if x[0] in ("mkdict", "mkset"):
      return True                                   # (checked on its own)
    return x[0] == "num" and x[1] == 0 or x[0] == "flt" and x[1] == 0 or x[0] == "bstr" and self.byte_strings[x[1]] == b"" \
           or x[0] == "btext" and not self.text_strings[x[1]] or x[0] in ("nullfn", "nil")

  def lib_call(self, name, node, args, key, sc, line):
    """the node is computed by the library function `name` of the arguments: the call is kept in types[key]"""
    if name in self.repr_names:
      call = ("call", ("var", repr_function(name), line, None), [("typed", x) for x in args], line)
      self.types[key] = call
      self.expr(call, sc, line)
    else:
      self.repr_missing.add(name)                   # the program is compiled again with it

  def strip_lift(self, e, sc, line, res):
    """&s as (t = s; n = |t|; i = 0; j = n; while i < n && blank(t@i): i += 1; while j > i && blank(t@(j-1)): j -= 1; t[i..j]),
        the blanks are the ones of rt_is_blank: a node 'sblank' (str) or 'tblank' (text) of the code of the character"""
    def hv(name):
      return ("var", name, line, None)
    t, n, i, j = (self.hidden_var(sc) for _ in range(4))
    test = "tblank" if prune(self.types[id(e[1])]).kind == "text" else "sblank"
    def blank(index):
      return (test, ("code", hv(t), index(), line))
    init = [("assign", t, ("typed", e[1]), line, None), ("assign", n, ("abs", hv(t)), line, None),
            ("assign", i, ("num", 0), line, None), ("assign", j, hv(n), line, None)]
    left = ("loop", [], ("and", ("bin", "<", hv(i), hv(n)), blank(lambda: hv(i))),
            [("assign", i, ("bin", "+", hv(i), ("num", 1)), line, None)], [], line)
    right = ("loop", [], ("and", ("bin", ">", hv(j), hv(i)), blank(lambda: ("bin", "-", hv(j), ("num", 1)))),
             [("assign", j, ("bin", "-", hv(j), ("num", 1)), line, None)], [], line)
    fold = ("fold", init, [left, right], ("slice", hv(t), hv(i), hv(j), line, False), line)
    self.types[("lifted", id(e))] = fold
    self.result(res, self.expr(fold, sc, line), line, "&")

  def sort_lift(self, e, sc, line, res, keys=None):
    """<=a / >=a as a Shell sort (the gaps of Knuth: 1, 4, 13, 40, ...) on a fresh copy of a; <=d / >=d: on a new array of the keys of d"""
    def hv(name):
      return ("var", name, line, None)
    out, n, gap, i, j, tmp = (self.hidden_var(sc) for _ in range(6))
    cmp_op = ">" if e[2] == "<=" else "<"
    jmg = ("bin", "-", hv(j), hv(gap))
    swap = [("assign", tmp, ("index", hv(out), jmg, line), line, None),
            ("exprstmt", ("istore", hv(out), jmg, ("index", hv(out), hv(j), line), line), line),
            ("exprstmt", ("istore", hv(out), hv(j), hv(tmp), line), line),
            ("assign", j, jmg, line, None)]
    inner = ("loop", [], ("and", ("bin", ">=", hv(j), hv(gap)),
                          ("bin", cmp_op, ("index", hv(out), jmg, line), ("index", hv(out), hv(j), line))),
             swap, [], line)
    mid = ("loop", [], ("bin", "<", hv(i), hv(n)),
           [("assign", j, hv(i), line, None), inner, ("assign", i, ("bin", "+", hv(i), ("num", 1)), line, None)],
           [], line)
    outer = ("loop", [], ("bin", ">", hv(gap), ("num", 0)),
             [("assign", i, hv(gap), line, None), mid,
              ("assign", gap, ("bin", "\\", ("bin", "-", hv(gap), ("num", 1)), ("num", 3)), line, None)],   # the gaps of Knuth: ..., 40, 13, 4, 1
             [], line)
    grow = ("loop", [], ("bin", "<", hv(gap), ("bin", "\\", hv(n), ("num", 3))),
            [("assign", gap, ("bin", "+", ("bin", "*", hv(gap), ("num", 3)), ("num", 1)), line, None)], [], line)
    if keys:                                                 # [k for k::d]
      d, m, c, k = (self.hidden_var(sc) for _ in range(4))
      loop = ("loop", [], ("bin", "<", hv(c), hv(m)),
              [("assign", k, ("entry", hv(d), hv(c), keys, line), line, None), ("cpush", hv(k), line)],
              [("assign", c, ("bin", "+", hv(c), ("num", 1)), line, None)], line)
      source = ("comp", [("assign", d, ("typed", e[1]), line, None), ("assign", m, ("size", hv(d), line, ""), line, None),
                         ("assign", c, ("num", 0), line, None)], hv(m), [loop], line)
    else:
      source = ("slice", ("typed", e[1]), None, None, line, False)
    init = [("assign", out, source, line, None),
            ("assign", n, ("size", hv(out), line, ""), line, None),
            ("assign", gap, ("num", 1), line, None), grow]
    fold = ("fold", init, [outer], hv(out), line)
    self.types[("lifted", id(e))] = fold
    self.result(res, self.expr(fold, sc, line), line, e[2])

  # -- operations on strings (version 10.5): each is rewritten into existing nodes over hidden variables; the code generator compiles the rewriting
  def hv_(self, name, line):
    return ("var", name, line, None)

  def empty_lit(self, kind):
    """a node of the empty str / text literal"""
    if kind == "str":
      self.byte_strings.append(b"")
      return ("bstr", len(self.byte_strings) - 1)
    self.text_strings.append([])
    return ("btext", len(self.text_strings) - 1)

  def number_concat(self, e, sc, line, res, st, string_first):
    """s + n and n + s: the int or float is converted as `print` shows it (the empty format) and concatenated"""
    fmt = self.empty_lit(st.kind)
    if string_first:
      new = ("bin", "+", e[2], ("reshape", fmt, e[3], line))
    else:
      new = ("bin", "+", ("reshape", fmt, e[2], line), e[3])
    self.types[("lifted", id(e))] = new
    self.result(res, self.expr(new, sc, line), line, "+")

  def join_numbers(self, e, sc, line, sep):
    """array / sep of ints or floats: the items are converted to strings (the type of the separator), then joined"""
    hv = lambda n: self.hv_(n, line)
    t, n, c = (self.hidden_var(sc) for _ in range(3))
    init = [("assign", t, ("typed", e[2]), line, None), ("assign", n, ("size", hv(t), line, ""), line, None), ("assign", c, ("num", 0), line, None)]
    item = ("reshape", self.empty_lit(sep.kind), ("index", hv(t), hv(c), line), line)
    loop = ("loop", [], ("bin", "<", hv(c), hv(n)), [("cpush", item, line)], [("assign", c, ("bin", "+", hv(c), ("num", 1)), line, None)], line)
    new = ("bin", "/", ("comp", init, hv(n), [loop], line), e[3])
    self.types[("lifted", id(e))] = new
    self.expr(new, sc, line)

  def remove_lift(self, e, sc, line, res, ty):
    """s1 - s2: the characters of s1 that are not in s2 (an item of s1 is a one-character string, `x::s2` tests it), joined again"""
    hv = lambda n: self.hv_(n, line)
    t1, t2, n, c = (self.hidden_var(sc) for _ in range(4))
    init = [("assign", t1, ("typed", e[2]), line, None), ("assign", t2, ("typed", e[3]), line, None),
            ("assign", n, ("abs", hv(t1)), line, None), ("assign", c, ("num", 0), line, None)]
    ch = lambda: ("index", hv(t1), hv(c), line)
    keep = ("if", ("not", ("in", ch(), hv(t2), line)), [("cpush", ch(), line)], [], line)
    loop = ("loop", [], ("bin", "<", hv(c), hv(n)), [keep], [("assign", c, ("bin", "+", hv(c), ("num", 1)), line, None)], line)
    new = ("bin", "/", ("comp", init, hv(n), [loop], line), self.empty_lit(ty.kind))
    self.types[("lifted", id(e))] = new
    self.result(res, self.expr(new, sc, line), line, "-")

  def find_lift(self, e, sc, line, res):
    """s1 % s2: the position of the first s2 in s1, -1 if there is none (0 for an empty s2): the length of the first piece of s1 / s2"""
    hv = lambda n: self.hv_(n, line)
    t1, t2, p = (self.hidden_var(sc) for _ in range(3))
    split = ("fold", [("assign", p, ("bin", "/", hv(t1), hv(t2)), line, None)], [],
             ("cond", ("bin", ">", ("size", hv(p), line, ""), ("num", 1)), ("abs", ("index", hv(p), ("num", 0), line)), ("num", -1)), line)
    body = ("cond", ("bin", "==", ("abs", hv(t2)), ("num", 0)), ("num", 0), split)
    new = ("fold", [("assign", t1, ("typed", e[2]), line, None), ("assign", t2, ("typed", e[3]), line, None)], [], body, line)
    self.types[("lifted", id(e))] = new
    self.result(res, self.expr(new, sc, line), line, "%")

  def blanks(self, kind, count):
    """a node of `count` blanks, a str or a text"""
    if kind == "str":
      self.byte_strings.append(b" ")
      lit = ("bstr", len(self.byte_strings) - 1)
    else:
      self.text_strings.append([32])
      lit = ("btext", len(self.text_strings) - 1)
    return ("bin", "*", lit, count)

  def str_int_lift(self, e, sc, line, res, st, body):
    """a fold for a str / text s and an int i: t = s; k = i; n = |t|; the value is body(t, k, n)"""
    t, k, n = (self.hidden_var(sc) for _ in range(3))
    init = [("assign", t, ("typed", e[2]), line, None), ("assign", k, ("typed", e[3]), line, None),
            ("assign", n, ("abs", self.hv_(t, line)), line, None)]
    new = ("fold", init, [], body(lambda: self.hv_(t, line), lambda: self.hv_(k, line), lambda: self.hv_(n, line)), line)
    self.types[("lifted", id(e))] = new
    self.result(res, self.expr(new, sc, line), line, e[1])

  def utf8(self, operand, kind, line):
    """the str of a str / text operand (checked already)"""
    x = ("typed", operand)
    return ("reshape", self.empty_lit("str"), x, line) if kind.kind == "text" else x

  def write_lift(self, e, sc, line, res, a, b):
    """s *> f, s +> f: the data as a str, the name as a text"""
    name = ("typed", e[3])
    if b.kind == "str":
      name = ("reshape", self.empty_lit("text"), name, line)
    new = ("fwrite", 1 if e[1] == "+>" else 0, self.utf8(e[2], a, line), name, line)
    self.types[("lifted", id(e))] = new
    self.result(res, self.expr(new, sc, line), line, e[1])

  def hwrite_lift(self, e, sc, line, res, a):
    """s >> h: the data as a str"""
    new = ("hwrite", 0, self.utf8(e[2], a, line), ("typed", e[3]), line)
    self.types[("lifted", id(e))] = new
    self.result(res, self.expr(new, sc, line), line, ">>")

  def cut_lift(self, e, sc, line, res, st):
    """s / i: the first |i| characters of s (the last ones if i < 0); a shorter s is filled with blanks at the end (i < 0: at the front)"""
    def body(t, k, n):
      neg = lambda: ("bin", "<", k(), ("num", 0))
      m = lambda: ("cond", neg(), ("bin", "-", ("num", 0), k()), k(), line)
      fill = lambda: self.blanks(st.kind, ("bin", "-", m(), n()))
      cut = ("cond", neg(), ("slice", t(), ("bin", "-", n(), m()), n(), line, False), ("slice", t(), ("num", 0), m(), line, False), line)
      pad = ("cond", neg(), ("bin", "+", fill(), t()), ("bin", "+", t(), fill()), line)
      return ("cond", ("bin", "<=", m(), n()), cut, pad, line)
    self.str_int_lift(e, sc, line, res, st, body)

  def drop_lift(self, e, sc, line, res, st):
    """s - i: s without its first i characters (without the last -i if i < 0)"""
    def body(t, k, n):
      end = ("cond", ("bin", "<=", k(), ("bin", "-", ("num", 0), n())), ("num", 0), ("bin", "+", n(), k()), line)
      start = ("cond", ("bin", ">", k(), n()), n(), k(), line)
      return ("cond", ("bin", "<", k(), ("num", 0)), ("slice", t(), ("num", 0), end, line, False), ("slice", t(), start, n(), line, False), line)
    self.str_int_lift(e, sc, line, res, st, body)

  def center_lift(self, e, sc, line, res, st):
    """s % i: s in the middle of i characters (an odd blank goes to the end); s as it is if it has i characters or more"""
    def body(t, k, n):
      room = lambda: ("bin", "-", k(), n())
      half = lambda: ("bin", "\\", room(), ("num", 2))
      padded = ("bin", "+", ("bin", "+", self.blanks(st.kind, half()), t()), self.blanks(st.kind, ("bin", "-", room(), half())))
      return ("cond", ("bin", "<=", k(), n()), t(), padded, line)
    self.str_int_lift(e, sc, line, res, st, body)

  def count_lift(self, e, sc, line):
    """s1 \\ s2: how many times s2 is in s1 (not overlapping): the number of pieces of s1 / s2 less one (the length of s1 plus one for an empty s2)"""
    hv = lambda n: self.hv_(n, line)
    t1, t2 = (self.hidden_var(sc) for _ in range(2))
    body = ("cond", ("bin", "==", ("abs", hv(t2)), ("num", 0)), ("bin", "+", ("abs", hv(t1)), ("num", 1)),
            ("bin", "-", ("size", ("bin", "/", hv(t1), hv(t2)), line, ""), ("num", 1)))
    new = ("fold", [("assign", t1, ("typed", e[2]), line, None), ("assign", t2, ("typed", e[3]), line, None)], [], body, line)
    self.types[("lifted", id(e))] = new
    self.expr(new, sc, line)

  def starts_lift(self, e, sc, line):
    """s1 << s2: 1 if s1 starts with s2: |s2| <= |s1| && s1[0..|s2|] == s2"""
    hv = lambda n: self.hv_(n, line)
    t1, t2 = (self.hidden_var(sc) for _ in range(2))
    body = ("and", ("bin", "<=", ("abs", hv(t2)), ("abs", hv(t1))),
            ("bin", "==", ("slice", hv(t1), ("num", 0), ("abs", hv(t2)), line, False), hv(t2)))
    new = ("fold", [("assign", t1, ("typed", e[2]), line, None), ("assign", t2, ("typed", e[3]), line, None)], [], body, line)
    self.types[("lifted", id(e))] = new
    self.expr(new, sc, line)

  def ends_lift(self, e, sc, line):
    """s1 >> s2: 1 if s1 ends with s2: |s2| <= |s1| && s1[|s1|-|s2|..] == s2"""
    hv = lambda n: self.hv_(n, line)
    t1, t2 = (self.hidden_var(sc) for _ in range(2))
    body = ("and", ("bin", "<=", ("abs", hv(t2)), ("abs", hv(t1))),
            ("bin", "==", ("slice", hv(t1), ("bin", "-", ("abs", hv(t1)), ("abs", hv(t2))), None, line, False), hv(t2)))
    new = ("fold", [("assign", t1, ("typed", e[2]), line, None), ("assign", t2, ("typed", e[3]), line, None)], [], body, line)
    self.types[("lifted", id(e))] = new
    self.expr(new, sc, line)

  def code_lift(self, e, sc, line, res):
    """s@ii as the list comprehension [s@i for i in ii]: the operands are computed once into hidden variables"""
    def hv(name):
      return ("var", name, line, None)
    t, ix, n, c = (self.hidden_var(sc) for _ in range(4))
    init = [("assign", t, ("typed", e[1]), line, None), ("assign", ix, ("typed", e[2]), line, None),
            ("assign", n, ("size", hv(ix), line, ""), line, None), ("assign", c, ("num", 0), line, None)]
    item = ("code", hv(t), ("index", hv(ix), hv(c), line), line)
    loop = ("loop", [], ("bin", "<", hv(c), hv(n)), [("cpush", item, line)],
            [("assign", c, ("bin", "+", hv(c), ("num", 1)), line, None)], line)
    comp = ("comp", init, hv(n), [loop], line)
    self.types[("lifted", id(e))] = comp
    self.result(res, self.expr(comp, sc, line), line, "@")

  def hidden_var(self, sc):
    name = f"%e{self.nelem}"
    self.nelem += 1
    if sc.parent is None:
      sc.slots.setdefault(name, len(sc.slots))
    else:
      sc.nlocals += 1
      sc.slots[name] = -8 * sc.nlocals
    return name

  def lift(self, e, sc, line):
    """the operation e (an operator with an array operand) as the list comprehension [x[i] op y[i] for i in ..n]: the operands are computed once
        into hidden variables; an operand that is not an array is used for every item; two arrays must have the same length (a runtime error else)"""
    k = e[0]
    xs = self.lift_operands(e)
    def hv(name):
      return ("var", name, line, None)
    names = [self.hidden_var(sc) for _ in xs]
    init = [("assign", n, ("typed", x), line, None) for n, x in zip(names, xs)]
    arrs = [n for n, x in zip(names, xs) if prune(self.types[id(x)]).kind == "array"]
    if len(arrs) == 2:
      cnt = ("elemlen", ("size", hv(arrs[0]), line, ""), ("size", hv(arrs[1]), line, ""), line)
    else:
      cnt = ("size", hv(arrs[0]), line, "")
    n, c = self.hidden_var(sc), self.hidden_var(sc)
    init += [("assign", n, cnt, line, None), ("assign", c, ("num", 0), line, None)]
    its = [("index", hv(nm), hv(c), line) if nm in arrs else hv(nm) for nm in names]
    item = type(e)(("bin", e[1], its[0], its[1]) + e[4:]) if k == "bin" else ("cmp", e[1], its) + e[3:] if k == "cmp" else type(e)((k, its[0]) + e[2:])
    loop = ("loop", [], ("bin", "<", hv(c), hv(n)), [("cpush", item, line)],
            [("assign", c, ("bin", "+", hv(c), ("num", 1)), line, None)], line)
    comp = ("comp", init, hv(n), [loop], line)
    self.types[("lifted", id(e))] = comp         # the code generator compiles this instead of e
    return self.expr(comp, sc, line)

  def expr_(self, e, sc, line):
    k = e[0]
    if k in self.LIFT_KINDS and id(e) not in self.normal_ok:
      r = self.lift_hook(e, sc, line)
      if r is not None:
        return r
    if k == "bin" and e[1] in ("++", "|", "&", "-", "~"):     # a set on the left: an operation of sets (`-`: an error)
      ta = prune(self.expr(e[2], sc, line))
      if ta.kind == "set":
        return self.set_op(e, sc, line, ta, self.expr(e[3], sc, line))
    if k == "snew":                     # #{}: an empty set; the type of the items comes from what is done with it
      t = Ty("var")
      self.set_item(t, e[1])
      return Ty("set", [t])
    if k == "enew":                     # []: an empty array
      return Ty("array", [Ty("var")])
    if k in ("sadd", "sdel"):           # s ++= e, s //= e of a set variable
      ts = prune(self.expr(e[1], sc, e[3]))
      ti = self.expr(e[2], sc, e[3])
      self.unify(ts.params[0], ti, e[3], "in an item of a set (all items of a set have the same type)")
      return VOID
    if k == "bin" and e[1] == "//":     # a // b: the array or set a without the item b, or without the items of b
      ta = self.expr(e[2], sc, line)
      self.constrain(("rem", e, sc, line, ta, self.expr(e[3], sc, line), ta))
      return ta
    if k == "bin" and e[1] == "++":     # a ++ b: append two arrays of the same type or an item, or pair two items (version 9.7)
      ta = self.expr(e[2], sc, line)
      tb = self.expr(e[3], sc, line)
      res = Ty("var")
      self.constrain(("cat", e, sc, line, ta, tb, res))
      return res
    if k == "typed":                    # an operand that was checked already (version 9.5)
      return self.types[id(e[1])]
    if k == "elemlen":                  # the common length of the two arrays of an operation (version 9.5)
      self.expr(e[1], sc, e[3])
      self.expr(e[2], sc, e[3])
      return INT
    if k == "num":
      return INT
    if k == "flt":
      return FLOAT
    if k == "arr":
      return Ty("array", [FLOAT if e[1] == "float" else INT])
    if k == "fold":                     # (v=init; e for header): the value of v after the loop
      self.stmts(e[1], sc)
      self.stmts(e[2], sc)
      return self.expr(e[3], sc, e[4])
    if k == "comp":                     # [e for header]: an array of the values of e
      res = Ty("array", [Ty("var")])
      self.stmts(e[1], sc)
      self.comp_stack.append(res)
      self.stmts(e[3], sc)
      self.comp_stack.pop()
      return res
    if k == "alit":                     # [a, b, c]
      for x in e[1]:
        self.need_value(self.expr(x, sc, e[2]), e[2], "in an array item")
      res = Ty("array", [Ty("var")])
      nulls = [self.types[id(x)] for x in e[1] if x[0] == "nullfn"]      # \0 in an array: a function of the type of the other items
      others = [self.types[id(x)] for x in e[1] if x[0] != "nullfn"]
      for t in nulls:
        self.unify((others or nulls)[0], t, e[2], "in an item of the array")
      self.constrain(("alit", res, [self.types[id(x)] for x in e[1]], e[2]))
      return res
    if k == "dnew":                     # an empty dictionary; the types of the keys and the values come from what is stored later (a dictionary comprehension)
      return Ty("dict", [Ty("var"), Ty("var")])
    if k == "libfn":                    # \NN: a library function; its type says which one (the call picks the version by the types of the arguments)
      return Ty("lib", [], e[1])
    if k == "nullfn":                   # \0: a null function; its type (a function) comes from what is done with it
      res = Ty("var")
      self.constrain(("nullfn", res, e[1]))
      return res
    if k == "mkset":                    # #:x: an empty set; the operand only gives the type of the items: 0 0.0 '' ""
      t = self.expr(e[1], sc, e[2])
      x = e[1]
      if not (x[0] in ("num", "flt") and x[1] == 0 or x[0] == "bstr" and self.byte_strings[x[1]] == b"" or x[0] == "btext" and not self.text_strings[x[1]]):
        allowed = "0, 0.0, '' or \"\""
        self.err(e[2], f"type mismatch in '#:': an operand that only gives the type of the items must be {allowed} (it is not computed)")
      return Ty("set", [t])
    if k == "mkdict":                   # kx#:vx: an empty dictionary; the operands only give the types (they are not computed): keys 0 '' "", values 0 0.0 '' "" \0
      tk_, tv_ = self.expr(e[1], sc, e[3]), self.expr(e[2], sc, e[3])
      line = e[3]
      for x, is_key in ((e[1], True), (e[2], False)):
        ok = (x[0] == "num" and x[1] == 0) or (x[0] == "flt" and x[1] == 0 and not is_key) or (x[0] == "bstr" and self.byte_strings[x[1]] == b"") \
             or (x[0] == "btext" and not self.text_strings[x[1]]) or (x[0] in ("nullfn", "nil") and not is_key)
        if not is_key and x[0] in ("reshape", "mkdict", "mkset", "alit"):
          ok = self.is_example(x)
        if not ok:
          what = "keys" if is_key else "values"
          allowed = "0, '' or \"\"" if is_key else "0, 0.0, '', \"\" or \\0"          # (no backslash inside an f-string expression: Python < 3.12)
          self.err(line, f"type mismatch in '#:': an operand that only gives the type of the {what} must be {allowed} (it is not computed)")
      return Ty("dict", [tk_, tv_])
    if k == "in":                       # x::c: 1 if x is an item of the array c, a substring of the string c, a key of the dictionary c
      tx = self.expr(e[1], sc, e[3])
      tc = self.expr(e[2], sc, e[3])
      self.constrain(("in", tx, tc, e[3], e, sc))
      return INT
    if k == "entry":                    # the key (or the index) and the value (or the item) number i of the array or dictionary of a `for`
      self.expr(e[1], sc, e[4])
      self.expr(e[2], sc, e[4])
      res = Ty("var")
      if len(e) > 5:                    # for k,v::<=x
        self.expr(e[5], sc, e[4])
      self.constrain(("entry", res, self.types[id(e[1])], e, e[4]))
      return res
    if k == "dlit":                     # #[k:v, k:v]
      kt, vt = Ty("var"), Ty("var")
      for i, (key, val) in enumerate(e[1], 1):
        tkey = self.expr(key, sc, e[2])
        tval = self.expr(val, sc, e[2])
        self.dict_item_types(tkey, tval, e[2], f"in item {i} of the dictionary")
        self.unify(kt, tkey, e[2], f"in the key of item {i} of the dictionary")
        self.unify(vt, tval, e[2], f"in the value of item {i} of the dictionary")
      return Ty("dict", [kt, vt])
    if k == "dget":                     # d[k;w]
      tb = prune(self.expr(e[1], sc, e[4]))
      tkey = self.expr(e[2], sc, e[4])
      tw = self.expr(e[3], sc, e[4])
      if tb.kind == "var":
        unify_raw(tb, Ty("dict", [Ty("var"), Ty("var")]))
        tb = prune(tb)
      if tb.kind != "dict":
        self.err(e[4], f"type mismatch in d[k;w]: expected a dictionary, found {show(tb)}")
      self.dict_item_types(tkey, tw, e[4], "in an item of a dictionary")
      self.unify(tb.params[0], tkey, e[4], "in the key of a dictionary")
      self.unify(tb.params[1], tw, e[4], "in the default value of an item of a dictionary")
      return tb.params[1]
    if k == "index":                    # a[i], s[i], a[idx], s[idx], d[k]
      tb = self.expr(e[1], sc, e[3])
      ti = self.expr(e[2], sc, e[3])
      if prune(tb).kind == "var" and prune(ti).kind in ("str", "text"):      # a key that is a string: a dictionary
        unify_raw(prune(tb), Ty("dict", [Ty("var"), Ty("var")]))
      if prune(tb).kind == "dict":
        self.dict_item_types(ti, None, e[3], "in an item of a dictionary")
        self.unify(prune(tb).params[0], ti, e[3], "in the key of a dictionary")
        return prune(tb).params[1]
      self.index_type(ti, prune(tb).kind in ("str", "text"), e[3])
      res = Ty("var")
      self.constrain(("index", res, tb, e[3], ti))
      return res
    if k == "slice":                    # s[i..j], a[i..j]: a string or an array of the same type
      tb = self.expr(e[1], sc, e[4])
      for x in (e[2], e[3]):
        if x is not None:
          self.unify(INT, self.expr(x, sc, e[4]), e[4], "in a bound of a slice")
      res = Ty("var")
      self.constrain(("slice", res, tb, e[4]))
      return res
    if k == "range":                    # ..n  ...n  m..n  m...n: an array of ints
      for x in (e[1], e[2]):
        if x is not None:
          self.unify(INT, self.expr(x, sc, e[4]), e[4], "in a bound of a range")
      return Ty("array", [INT])
    if k == "unpackchk":                # a, b = array: the length of the array must be the number of the variables (e[2])
      ts = self.expr(e[1], sc, e[3])
      if prune(ts).kind == "var":
        self.constrain(("sized", ts, e[3], "in a multiple assignment (the value is an array, or a call that returns several values)", None))
      else:
        if len(e) > 4 and e[4] == "spread" and ts.kind != "var":
          self.err(e[3], f"type mismatch: '*' needs an array, found {show(ts)}")
        self.need_array(ts, e[3], "in '*' (it needs an array)" if len(e) > 4 and e[4] == "spread"
                        else "in a multiple assignment (the value is an array, or a call that returns several values)")
      size = ("size", e[1], e[3], "")
      self.types[id(size)] = INT
      self.types[("unpack", id(e))] = size
      return INT
    if k == "size":                     # $a, $d (and the length of what `for` goes through: the 5th item is True: then a str or a text is the length |s)
      ts = self.expr(e[1], sc, e[2])
      what = e[3] if len(e) > 3 else "in operand of '$' (only an array or a dictionary has a shape)"
      if len(e) > 4 and prune(ts).kind in ("str", "text"):
        self.lift_size(e)
      elif prune(ts).kind == "var":                     # a parameter: an array or a dictionary, the calls decide (an array if nothing says)
        self.constrain(("sized", ts, e[2], what, e if len(e) > 4 else None))
      elif prune(ts).kind not in ("dict", "set"):
        self.need_array(ts, e[2], what)
      return INT
    if k == "asint":                    # (a bound of `for`) must be an int
      self.unify(INT, self.expr(e[1], sc, e[2]), e[2], "in " + e[3])
      return INT
    if k == "code":                     # s@i, s@ii: the code of a character, the array of codes
      ts = self.expr(e[1], sc, e[3])
      ti = self.expr(e[2], sc, e[3])
      res = Ty("var")
      self.constrain(("code", res, ts, ti, e, sc, e[3]))
      return res
    if k == "reshape":                  # n$x: reshape; fmt$x: format (the left operand is a str or a text, the result has its type)
      tl = prune(self.expr(e[1], sc, e[3]))
      tx = self.expr(e[2], sc, e[3])
      if tl.kind in ("str", "text"):
        at = prune(tx)
        self.need_value(at, e[3], "in the right operand of '$'")
        if at.kind == "array":                          # 'c'$ii: the str (the text) of the characters with the codes ii
          if self.format_literal(e[1]) != "c":
            self.err(e[3], f"type mismatch in the right operand of a format: expected a number or a string, found {show(at)} (an array of codes is formatted by 'c' only: 'c'$97 98 is 'ab')")
          self.unify(INT, at.params[0], e[3], "in the codes of 'c'$ii")
          self.codes_to_string(e, sc, tl)
          return tl
        if at.kind in ("fn", "record", "array", "dict", "set"):
          self.err(e[3], f"type mismatch in the right operand of a format: expected a number or a string, found {show(at)}")
        lit = self.format_literal(e[1])
        if lit is not None and at.kind in ("int", "float", "str", "text"):
          why = format_error(lit, at.kind)
          if why:
            self.err(e[3], f"bad format '{lit}' for {'an ' + at.kind if at.kind == 'int' else 'a ' + at.kind}: {why}")
        return tl
      res = Ty("var")
      self.constrain(("dollar", res, tl, tx, e[3]))
      return res
    if k == "new":                      # Name(a, b)
      decl, args, line = e[1], e[2], e[3]
      short = decl.name.rpartition(".")[2]
      if len(args) != len(decl.fields):
        self.err(line, f"the record '{short}' has {len(decl.fields)} fields, {len(args)} values given")
      for name, t, x in zip(decl.fields, decl.types, args):
        tx = self.expr(x, sc, line)
        self.need_value(tx, line, f"in field '{name}'")
        self.unify(t, tx, line, f"in field '{name}' of the record '{short}'")
      return decl.ty
    if k == "nil":                      # ^0: no record, of whatever record type
      t = Ty("var")
      self.constrain(("isrec", t, e[1]))
      return t
    if k in ("field", "takefield"):
      t = self.expr(e[1], sc, e[3])
      res = Ty("var")
      self.constrain(("field", res, t, e[2], e[3]))
      return res
    if k == "setfield":
      t = self.expr(e[1], sc, e[4])
      tv = self.expr(e[3], sc, e[4])
      self.need_value(tv, e[4], "in assignment to a field")
      self.constrain(("field", tv, t, e[2], e[4]))
      return VOID
    if k == "spatch":                   # s@i = v
      ts = self.expr(e[1], sc, e[4])
      ti, tv = self.expr(e[2], sc, e[4]), self.expr(e[3], sc, e[4])
      self.need_value(tv, e[4], "in assignment to a character")
      self.constrain(("spatch", ts, ti, tv, e[4]))
      return VOID
    if k == "istore":                   # a[i] = v, d[k] = v
      _, a_, i_, v_, line = e
      tb = prune(self.expr(a_, sc, line))
      if tb.kind in ("str", "text"):
        self.err(line, "a character of a string cannot be assigned with [ ]: use s@i = code")
      ti = self.expr(i_, sc, line)
      if tb.kind == "var" and prune(ti).kind in ("str", "text"):             # a key that is a string: a dictionary
        unify_raw(tb, Ty("dict", [Ty("var"), Ty("var")]))
        tb = prune(tb)
      if tb.kind == "dict":
        tv = self.expr(v_, sc, line)
        self.need_value(tv, line, "in assignment to an item of a dictionary")
        self.dict_item_types(ti, tv, line, "in an item of a dictionary")
        self.unify(tb.params[0], ti, line, "in the key of a dictionary")
        self.unify(tb.params[1], tv, line, "in assignment to an item of a dictionary")
        return VOID
      if tb.kind == "var":                                                   # a parameter: an array or a dictionary, the calls decide (an array if nothing says)
        tv = self.expr(v_, sc, line)
        self.need_value(tv, line, "in assignment to an array item")
        self.constrain(("ustore", tb, ti, tv, line))
        return VOID
      ta = self.need_array(tb, line, "in the assignment to an array item")
      self.index_type(ti, False, line)
      tv = self.expr(v_, sc, line)
      self.need_value(tv, line, "in assignment to an array item")
      if prune(ti).kind == "int":
        self.unify(ta.params[0], tv, line, "in assignment to an array item")
      else:
        self.constrain(("istore", ta, ti, tv, line))
      return VOID
    if k == "sstore":                   # a[i..j] = v: v is an array of the same type, or one item (set in all of them)
      _, a_, lo_, hi_, v_, line, _incl = e
      tb = prune(self.expr(a_, sc, line))
      if tb.kind in ("str", "text"):
        self.err(line, "a slice of a string cannot be assigned (a string is an immutable value; build a new one)")
      ta = self.need_array(tb, line, "in the assignment to a slice of an array")
      for x in (lo_, hi_):
        if x is not None:
          self.unify(INT, self.expr(x, sc, line), line, "in a bound of a slice")
      tv = self.expr(v_, sc, line)
      self.need_value(tv, line, "in assignment to a slice of an array")
      self.constrain(("istore", ta, Ty("array", [INT]), tv, line))
      return VOID
    if k == "tuple":                    # return a, b, c: only as the operand of `return`
      ts = []
      for x in e[1]:
        t = self.expr(x, sc, line)
        self.need_value(t, line, "in 'return'")
        ts.append(t)
      return Ty("tuple", ts)
    if k == "first":                    # a, b = f(): the call and its first value (the function returns e[2] values)
      tup = Ty("tuple", [Ty("var") for _ in range(e[2])])
      tf = self.expr(e[1], sc, line, True)
      r0 = Ty("var")                    # the call may return several values, or an array (then its items are the values): decided when its type is known
      self.constrain(("first", tf, r0, tup, e, line))
      return r0
    if k == "rest":                     # the value number e[1] of that call (e[2] is the id of the call node)
      rj = Ty("var")
      self.constrain(("rest", self.types[e[2]], rj, e[1]))
      return rj
    if k == "bstr":
      return STR
    if k == "btext":
      return TEXT
    if k == "var":
      f = self.template(e, sc)
      if f is not None and not self.in_dead:          # used as a value: the function itself is compiled too, with the types of that use
        self.value_used.add(f)
        t = self.var_ty(e[1], sc, e[2], e[3])
        self.check_body(f)
        return t
      return self.var_ty(e[1], sc, e[2], e[3])
    if k == "fnlit":
      self.check_body(e[1])
      return self.fn_ty(e[1])
    if k == "call":
      _, callee, args, cl = e
      if callee[0] == "var":
        self.lookup(callee[1], sc, cl, callee[3], "function")          # (an unknown name that is called: an undefined function)
      tmpl = self.template(callee, sc)
      ct = self.fn_ty(tmpl) if tmpl is not None else prune(self.expr(callee, sc, cl))
      if ct.kind == "var" and callee[0] == "var" and callee[3] is None:       # a function defined further on: its type is known (a rest parameter changes the call)
        f = self.named_fn(callee[1], sc)
        if f is not None and f.rest:
          self.unify(ct, self.fn_ty(f), cl, "in call")
          ct = prune(ct)
      scat = [a[0] == "scatter" for a in args]          # `*a`: the items of the array a
      ats = [self.expr(a[1] if sf else a, sc, cl) for a, sf in zip(args, scat)]
      for i, (t, sf) in enumerate(zip(ats, scat), 1):
        if sf:
          self.unify(t, Ty("array", [Ty("var")]), cl, f"in argument {i} of the call ('*a' needs an array)")
        else:
          self.need_value(t, cl, f"in argument {i} of the call")
      if ct.kind in ("str", "text"):
        self.err(cl, f"type mismatch in call: a {ct.kind} is not a function (a format is used as fmt$value)")
      if ct.kind == "dict":
        self.err(cl, "type mismatch in call: a dictionary is not a function (d[k] is the value of the key k)")
      if ct.kind in ("int", "float", "void", "array", "tuple"):
        self.err(cl, f"type mismatch in call: {'an int' if ct.kind == 'int' else 'a void value' if ct.kind == 'void' else 'an array' if ct.kind == 'array' else 'a tuple' if ct.kind == 'tuple' else 'a float'} is not a function")
      if any(scat) and ct.kind == "lib" and ct.ret == 30:
        self.err(cl, "'*a' cannot be used in a call of \\\\30 (it takes one value)")
      if any(scat) and self.spread_fits(ct):
        res = Ty("var")
        self.constrain(("spread", res, e, ct, sc, cl))
        return res
      if ct.kind == "lib":              # the version is picked when the types of the arguments are known (see step "libcall")
        res = STR if ct.ret == 30 else Ty("var")     # (\\30 gives a str whatever it takes)
        self.constrain(("libcall", res, ct.ret, ats, e, cl, sc))
        return res
      if ct.kind == "fn" and ct.rest and id(e) not in self.no_pack:
        return self.packed_call(e, ct, ats, scat, sc, cl)
      if any(scat):
        self.err(cl, "'*a' (the items of an array as arguments) can only stand in a call of a function with a rest parameter '*c'")
      if tmpl is not None:
        return self.generic_call(e, tmpl, ats, sc, cl)
      if ct.kind == "fn":
        if len(ct.params) != len(ats):
          self.err(cl, f"wrong number of arguments: the function takes {len(ct.params)}, "
                       f"called with {len(ats)}")
        for i, (p, a) in enumerate(zip(ct.params, ats), 1):
          self.unify(p, a, cl, f"in argument {i} of the call")
        return ct.ret
      r = Ty("var")
      self.unify(ct, Ty("fn", ats, r), cl, "in call")
      return r
    if k == "bin":
      op = e[1]
      if op in ARITH_OPS:
        ta, tb = self.expr(e[2], sc, line), self.expr(e[3], sc, line)
        res = Ty("var")
        self.constrain(("arith", res, ta, tb, line, op, e, sc))
        return res
      if op in ("==", "!="):
        ta, tb = self.expr(e[2], sc, line), self.expr(e[3], sc, line)
        self.constrain(("eq", ta, tb, line, f"in '{op}' (both sides must have the same type, or both be numbers)"))
      elif op in ("<", "<=", ">", ">="):
        self.constrain(("order", self.expr(e[2], sc, line), self.expr(e[3], sc, line), line, op))
      elif op in ("&", "|", "~"):         # bitwise operators: ints, or strs (byte by byte): the result is a str if one side is a str
        ta, tb = self.expr(e[2], sc, line), self.expr(e[3], sc, line)
        res = Ty("var")
        self.constrain(("bits", res, ta, tb, line, op))
        return res
      else:                             # float division, integer division, shifts: numbers; or strings (split / join, count, starts with, ends with)
        ta, tb = self.expr(e[2], sc, line), self.expr(e[3], sc, line)
        res = Ty("var")
        self.constrain(("sbin", res, ta, tb, line, op, e, sc))
        return res
      return INT
    if k == "aeq":                      # a === b: two arrays of the same type; the result is an int (0 or 1)
      ta, tb = self.expr(e[1], sc, e[3]), self.expr(e[2], sc, e[3])
      self.constrain(("aeq", ta, tb, e[3], e, sc))
      return INT
    if k == "cmp":
      ops, xs = e[1], e[2]
      ts = [self.expr(x, sc, line) for x in xs]
      for op, a, b in zip(ops, ts, ts[1:]):
        if op in ("==", "!="):
          where = "'when' (its value must have the type of the 'case' value, or both be numbers)" if len(e) > 3 else f"'{op}' (both sides must have the same type, or both be numbers)"
          self.constrain(("eq", a, b, line, f"in {where}"))
        else:
          self.constrain(("order", a, b, line, op))
      return INT
    if k == "cond":
      self.need_num(self.expr(e[1], sc, line), line, "in the condition of '?'", "truth")
      ta, tb = self.expr(e[2], sc, line), self.expr(e[3], sc, line)
      res = Ty("var")
      self.constrain(("cond", res, ta, tb, line, "in 'c ? a ! b' (both branches must have the same type, or both be numbers)"))
      return res
    if k == "elvis":                    # x ?! y: the types as in the branches of c ? a ! b, but there must be a value
      what = "in '?!' (both sides must have the same type, or both be numbers)"
      ta = self.expr(e[1], sc, line)
      self.need_num(ta, line, "in the left operand of '?!'", "truth")
      tb = self.expr(e[2], sc, line)
      self.need_value(tb, line, "in the right operand of '?!'")
      res = Ty("var")
      self.constrain(("cond", res, ta, tb, line, what))
      return res
    if k in ("and", "or"):
      sym = '&&' if k == 'and' else '||'
      self.need_num(self.expr(e[1], sc, line), line, f"in left operand of '{sym}'", "truth")
      self.need_num(self.expr(e[2], sc, line), line, f"in right operand of '{sym}'", "truth")
      return INT
    if k == "pos":                      # +x: int -> int, float -> float, str or text -> the int in the string
      res = Ty("var")
      self.constrain(("abs", res, self.expr(e[1], sc, line), line, "+"))
      return res
    if k == "neg":                      # -x: int, float; a str or a text is reversed (bytes / characters)
      t = self.expr(e[1], sc, line)
      self.need_num(t, line, "in operand of '-'", True)
      return t
    if k == "lo":                       # <<x: str, text (the file of that name): the str read; float (floor): a float; int (0 a line, 1 a character, else a handle): the str read
      res = Ty("var")
      t = self.expr(e[1], sc, line)
      self.need_num(t, line, "in operand of '<<'", True)
      self.constrain(("lo", res, t, line))
      return res
    if k == "hi":                       # >>x: the ceiling of a float, a float
      t = self.expr(e[1], sc, line)
      self.need_num(t, line, f"in operand of '{'<<' if k == 'lo' else '>>'}'", True)
      self.constrain(("lohi", t, k, line))
      return t
    if k == "cbrt":                     # //x: the cube root of an int or a float, a float; for a str or a text the lines, an array of the same type
      res = Ty("var")
      self.constrain(("ucbrt", res, self.expr(e[1], sc, line), line))
      return res
    if k == "sqrt":                     # /x: the square root of an int or a float, a float; for a str or a text the words, an array of the same type
      res = Ty("var")
      self.constrain(("usqrt", res, self.expr(e[1], sc, line), line))
      return res
    if k == "pfloat":                   # ++s: the float in a str or a text
      self.constrain(("tofloat", self.expr(e[1], sc, line), line, "in operand of '++'"))
      return FLOAT
    if k == "fround":                   # ~~x: a float rounded (to the nearest whole number, a tie to the even one), a float
      self.constrain(("isfloat", self.expr(e[1], sc, line), line, "in operand of '~~'"))
      return FLOAT
    if k == "ifloor":                   # <x: float: the floor, an int; str / text: lower case, the same type
      res = Ty("var")
      self.constrain(("lt", res, self.expr(e[1], sc, line), e[2]))
      return res
    if k == "iceil":                    # >x: float: the ceiling, an int; str / text: upper case, the same type
      res = Ty("var")
      self.constrain(("gt", res, self.expr(e[1], sc, line), line))
      return res
    if k == "amp":                      # &s: a str or a text stripped (the blanks at both ends removed)
      res = Ty("var")
      self.constrain(("amp", res, self.expr(e[1], sc, line), line, e, sc))
      return res
    if k == "sort":                     # <=a / >=a: a sorted copy of the array a
      res = Ty("var")
      self.constrain(("sort", res, self.expr(e[1], sc, line), e[3], e, sc))
      return res
    if k == "rand":                     # ?x has the type of x: int -> int, float -> float, str -> str, text -> text
      t = self.expr(e[1], sc, line)
      self.need_num(t, line, "in operand of '?'", True)
      return t
    if k == "not":
      self.need_num(self.expr(e[1], sc, line), line, e[2] if len(e) > 2 else "in operand of '!'", "truth")
      return INT
    if k == "bnot":                     # ~x: int (bitwise not) and str (every byte inverted): the type of x; a float: rounded, an int
      t = self.expr(e[1], sc, line)
      self.need_num(t, line, "in operand of '~'", True)
      res = Ty("var")
      self.constrain(("bnot", res, t, line))
      return res
    if k in ("sblank", "tblank"):       # made by strip_lift: is the code of a character a blank (0 or 1)
      self.expr(e[1], sc, line)
      return INT
    if k == "fnaddr":                   # \\100(f), made for the print of a record
      self.expr(e[1], sc, line)
      return INT
    if k == "prime":                    # ::n: 1 if the int n is a prime number, else 0
      self.unify(INT, self.expr(e[1], sc, line), line, "in operand of '::'")
      return INT
    if k == "scatter":                  # *a is only an argument of a call (see packed_call)
      self.err(e[2], "'*a' (the items of an array as arguments) can only stand in a call, in the place of a rest parameter '*c'")
    if k == "readline":                 # <<0: a line of stdin
      return STR
    if k in ("oread", "owrite", "oappend"):     # <*s *>s +>s: a handle
      self.constrain(("isstr", self.expr(e[1], sc, e[2]), e[2], f"in operand of '{OPEN_OPS[k]}' (a file name)"))
      return INT
    if k in ("fwrite", "hwrite"):       # made by write_lift / hwrite_lift: the number of bytes written
      self.expr(e[2], sc, e[-1])
      self.expr(e[3], sc, e[-1])
      return INT
    if k == "abs":                      # |x: int -> int, float -> float, str or text -> int (the length)
      res = Ty("var")
      self.constrain(("abs", res, self.expr(e[1], sc, line), line))
      return res
    raise AssertionError(k)


# ----------------------------------------------------------------------------
# x86-64 code generator
# ----------------------------------------------------------------------------
class Asm:
  def __init__(self):
    self.code = bytearray()
    self.labels = {}
    self.refs = []        # (pos, label)   rel32 to a label
    self.fix = []         # (pos, symbol)  rip-relative rel32 to an IAT/data symbol
    self.static_closures = []   # data symbols (16 bytes each) for closures without captured variables
    self.n = 0

  def emit(self, *parts):
    for p in parts:
      if isinstance(p, int):
        self.code.append(p)
      else:
        self.code.extend(p)

  def new_label(self, hint="L"):
    self.n += 1
    return f"{hint}{self.n}"

  def label(self, name):
    assert name not in self.labels, name
    self.labels[name] = len(self.code)

  def _ref(self, label):
    self.refs.append((len(self.code), label))
    self.code += b"\0\0\0\0"

  def jmp(self, label):
    self.emit(0xE9)
    self._ref(label)

  def jcc(self, cc, label):         # cc: 4=z 5=nz 9=ns ...
    self.emit(0x0F, 0x80 + cc)
    self._ref(label)

  def call(self, label):
    self.emit(0xE8)
    self._ref(label)

  def rip(self, opcode, sym):       # instruction whose last 4 bytes are a rip-relative disp
    self.emit(opcode)
    self.fix.append((len(self.code), sym))
    self.code += b"\0\0\0\0"

  def prune(self, rt_begin):
    """leave out the routines of the runtime (the code from rt_begin on) that nothing calls: a routine is the code from a label `rt_...` (or a label
    that the program code refers to) up to the next one; it is needed when the program or a needed routine refers to one of its labels (call, jmp,
    jcc) or when the routine before it, that needed, does not end with `ret` or `jmp` (it runs on into this one). Removes the bytes, the labels,
    the references and the fixes inside, and moves the positions of what follows."""
    code, labels = self.code, self.labels
    rt_end = len(code)
    outside = {lab for pos, lab in self.refs if pos < rt_begin}
    starts = sorted({pos for name, pos in labels.items() if rt_begin <= pos < rt_end and (name.startswith("rt_") or name in outside)})
    if not starts:
      return
    bounds = starts + [rt_end]
    def chunk_of(pos):                                           # index of the routine that holds the position (-1: before the first one)
      return bisect.bisect_right(starts, pos) - 1
    ends_ref = {pos for pos, lab in self.refs}
    edges = [set() for _ in starts]
    roots = set()
    for pos, lab in self.refs:
      tpos = labels[lab]
      if not rt_begin <= tpos < rt_end:
        continue
      src = chunk_of(pos) if pos >= rt_begin else -1
      (roots.add if src < 0 else edges[src].add)(chunk_of(tpos))
    for i, st in enumerate(starts):
      end = bounds[i + 1]
      last = code[end - 1]
      terminal = (last == 0xC3 and (end - 4) not in ends_ref and (end - 3) not in ends_ref) or (end >= 5 and code[end - 5] == 0xE9 and (end - 4) in ends_ref) or last == 0xCC
      if not terminal and i + 1 < len(starts):
        edges[i].add(i + 1)
    need, todo = set(), list(roots)
    while todo:
      i = todo.pop()
      if i in need:
        continue
      need.add(i)
      todo.extend(edges[i])
    gone = [(starts[i], bounds[i + 1]) for i in range(len(starts)) if i not in need]
    if not gone:
      return
    def moved(pos):                                              # the new position, or None if the byte is removed
      shift = 0
      for lo, hi in gone:
        if pos >= hi:
          shift += hi - lo
        elif pos >= lo:
          return None
      return pos - shift
    new = bytearray()
    prev = 0
    for lo, hi in gone:
      new += code[prev:lo]
      prev = hi
    new += code[prev:]
    self.code = new
    self.labels = {name: moved(pos) for name, pos in labels.items() if moved(pos) is not None}
    self.refs = [(moved(pos), lab) for pos, lab in self.refs if moved(pos) is not None]
    self.fix = [(moved(pos), sym) for pos, sym in self.fix if moved(pos) is not None]
    for pos, lab in self.refs:
      assert lab in self.labels, f"the routine {lab} is needed but was left out"

  def resolve_labels(self):
    for pos, label in self.refs:
      rel = self.labels[label] - (pos + 4)
      self.code[pos:pos + 4] = struct.pack("<i", rel)


FAIL_CC = {"==": 5, "!=": 4, "<": 0x0D, "<=": 0x0F, ">": 0x0E, ">=": 0x0C}   # jump if the comparison is false
PTR_KINDS = ("str", "text", "fn", "array", "dict", "record")                       # values that are reference-counted objects (0 = empty str / text / unset fn)


def code_kind(kind):
  """the kind of a type for the code generator: 'int', 'float', 'str', 'text', 'fn', 'array' or 'dict'. This is the only place that says it: a set is a
  dictionary, a record is like a function (a counted object compared by identity). A kind missed here loses references."""
  kind = {"set": "dict", "record": "fn"}.get(kind, kind)
  return kind if kind in ("float", "fn", "str", "text", "array", "dict") else "int"
CMP_SETCC = {"==": 0x94, "!=": 0x95, "<": 0x9C, "<=": 0x9E, ">": 0x9F, ">=": 0x9D}


# ----------------------------------------------------------------------------
# Variables used before they are assigned: definite assignment analysis.
# For every read of a variable it is decided whether the variable is
#   - assigned on every path that leads to the read: nothing is needed;
#   - assigned on no path: a compile error;
#   - maybe assigned: the variable gets a hidden "assigned" flag, the read checks it (runtime error if not set).
# A variable of another scope (a global read in a function, a variable of the enclosing function) is safe if it is
# assigned at every place where code of its scope can start the function: every call in the top-level code, or every
# call and every exit of the enclosing function. Parameters and `function name` definitions are assigned from the start.
# ----------------------------------------------------------------------------
class InitState:
  __slots__ = ("must","may")

  def __init__(self,must,may):
    self.must,self.may = must,may         # keys assigned on every path / on some path

  def copy(self):
    return InitState(set(self.must),set(self.may))


def join_states(a,b):                     # None = the code is not reachable
  if a is None:
    return b
  if b is None:
    return a
  return InitState(a.must & b.must,a.may | b.may)


class InitCheck(Resolver):
  def __init__(self,gscope):
    self.g = gscope
    self.cur = gscope
    self.scopes = []
    self.seen = set()
    self.ext = set()                      # keys that code of another scope can assign (^x, @x)
    self.calls = {}                       # scope -> the 'must' sets at its call sites
    self.exits = {}                       # scope -> the 'must' sets where it can be left
    self.deferred = []                    # (node, key): reads of variables of another scope
    self.check_reads = set()              # id(var node) of the reads that need a runtime check
    self.flagged = set()                  # keys of the variables that need a hidden flag
    self.direct = set()                   # Checker.direct

  def key_of(self,r):                     # the same keys as Checker.key
    return ("g",r[1]) if r[0] == "g" else (r[1],r[2])

  def owner(self,key):
    return self.g if key[0] == "g" else key[0]

  def ext_own(self):
    return {k for k in self.ext if self.owner(k) is self.cur}

  # -- phase 1: all scopes, and the variables that other scopes assign
  def add_scope(self,f):
    if f not in self.seen:
      self.seen.add(f)
      self.scopes.append(f)
      self.collect(f.body,f)

  def collect(self,stmts,sc):
    for s in stmts:
      k = s[0]
      if k == "assign":
        self.collect_expr(s[2],sc)
        key = self.key_of(self.lookup(s[1],sc,s[3],s[4]))
        if self.owner(key) is not sc:
          self.ext.add(key)
      elif k == "cpush":
        self.collect_expr(s[1],sc)
      elif k == "print":
        for kind,v in s[1]:
          if kind == "expr":
            self.collect_expr(v,sc)
        if s[5] is not None:
          self.collect_expr(s[5][1],sc)
      elif k == "if":
        self.collect_expr(s[1],sc)
        self.collect(s[2],sc)
        self.collect(s[3],sc)
      elif k == "while":
        self.collect_expr(s[1],sc)
        self.collect(s[2],sc)
      elif k == "loop":
        self.collect(s[1],sc)
        if s[2] is not None:
          self.collect_expr(s[2],sc)
        self.collect(s[3],sc)
        self.collect(s[4],sc)
      elif k in ("take", "put"):
        self.collect([s[1]],sc)
      elif k in ("exit","exprstmt","delete"):
        self.collect_expr(s[1],sc)
      elif k == "return":
        if s[1] is not None:
          self.collect_expr(s[1],sc)
      elif k == "block":
        self.collect(s[1],sc)
      elif k == "fn":
        self.add_scope(s[1])

  def collect_expr(self,e,sc):
    if isinstance(e,tuple) and e and isinstance(e[0],str):
      if e[0] == "fnlit":
        self.add_scope(e[1])
        return
      for x in e[1:]:
        if isinstance(x,(tuple,list)):
          self.collect_expr(x,sc)
    elif isinstance(e,list):
      for x in e:
        self.collect_expr(x,sc)

  # -- phase 2: the flow of every scope
  def run(self,ast):
    self.g.body = ast
    self.scopes = [self.g]
    self.seen = {self.g}
    self.collect(ast,self.g)
    for sc in self.scopes:
      self.flow_scope(sc)
    for e,key in self.deferred:           # variables of another scope
      o = self.owner(key)
      if not all(key in m for m in self.calls[o] + self.exits[o]):
        self.check_reads.add(id(e))
        self.flagged.add(key)

  def flow_scope(self,sc):
    self.cur = sc
    self.calls[sc] = []
    self.exits[sc] = []
    must = {(sc,p) for p in sc.params}
    for f in sc.named_fns:                # `function name` definitions exist from the start of the scope
      must.add(("g",f.name) if sc is self.g else (sc,f.name))
    end = self.stmts(sc.body,InitState(must,set(must)))
    if end is not None and sc is not self.g:
      self.exits[sc].append(set(end.must))

  def stmts(self,lst,st):
    for s in lst:
      if st is None:
        return None
      st = self.stmt(s,st)
    return st

  def stmt(self,s,st):
    k = s[0]
    if k == "assign":
      self.expr(s[2],st)
      key = self.key_of(self.lookup(s[1],self.cur,s[3],s[4]))
      st.must.add(key)
      st.may.add(key)
    elif k == "cpush":
      self.expr(s[1],st)
    elif k == "print":
      for kind,v in s[1]:
        if kind == "expr":
          self.expr(v,st)
      if s[5] is not None:
        self.expr(s[5][1],st)
    elif k == "if":
      self.expr(s[1],st)
      st = join_states(self.stmts(s[2],st.copy()),self.stmts(s[3],st.copy()))
    elif k == "while":                    # the body may run again and again, or not at all
      widen = self.assigned_in(s[2])
      if self.has_call(s[1]) or self.has_call(s[2]):
        widen |= self.ext_own()
      head = st.copy()
      head.may |= widen
      self.expr(s[1],head.copy())
      self.stmts(s[2],head.copy())
      st.may |= widen
    elif k == "loop":                     # init; [cond]; body; step: the body and the step may run again and again, the body maybe not at all
      self.stmts(s[1],st)
      widen = self.assigned_in(s[3]) | self.assigned_in(s[4])
      if self.has_call(s[2]) or self.has_call(s[3]) or self.has_call(s[4]):
        widen |= self.ext_own()
      head = st.copy()
      head.may |= widen
      if s[2] is not None:
        self.expr(s[2],head.copy())
      self.stmts(s[3],head.copy())
      self.stmts(s[4],head.copy())
      st.may |= widen
    elif k == "exit":
      self.expr(s[1],st)
      return None
    elif k in ("take", "put"):
      return self.stmt(s[1],st)
    elif k in ("exprstmt", "delete"):
      self.expr(s[1],st)
    elif k == "return":
      if s[1] is not None:
        self.expr(s[1],st)
      if self.cur is not self.g:
        self.exits[self.cur].append(set(st.must))
      return None
    elif k in ("break","continue"):
      return None
    elif k == "block":
      return self.stmts(s[1],st)
    return st

  def assigned_in(self,stmts):            # keys assigned in a list of statements (not in the functions inside it)
    keys = set()
    for s in stmts:
      k = s[0]
      if k == "assign":
        keys.add(self.key_of(self.lookup(s[1],self.cur,s[3],s[4])))
      elif k == "if":
        keys |= self.assigned_in(s[2]) | self.assigned_in(s[3])
      elif k == "while":
        keys |= self.assigned_in(s[2])
      elif k == "loop":
        keys |= self.assigned_in(s[1]) | self.assigned_in(s[3]) | self.assigned_in(s[4])
      elif k == "block":
        keys |= self.assigned_in(s[1])
    return keys

  def has_call(self,x):
    if isinstance(x,tuple):
      return (len(x) > 0 and x[0] == "call") or any(self.has_call(y) for y in x if isinstance(y,(tuple,list)))
    if isinstance(x,list):
      return any(self.has_call(y) for y in x)
    return False

  def expr(self,e,st):
    k = e[0]
    if k in ("num","flt","arr","fnlit","bstr","btext","dnew","snew","enew","nullfn","nil","libfn","readline"):
      return
    if k == "var":
      self.read(e,st)
    elif k == "call":
      self.expr(e[1],st)
      for x in e[2]:
        self.expr(x,st)
      self.calls[self.cur].append(set(st.must))
      st.may |= self.ext_own()            # the called code may assign variables of this scope
    elif k == "bin":
      self.expr(e[2],st)
      self.expr(e[3],st)
    elif k == "cmp":
      for x in e[2]:
        self.expr(x,st)
    elif k == "cond":
      for x in e[1:4]:
        self.expr(x,st)
    elif k in ("and","or","elvis"):
      self.expr(e[1],st)
      self.expr(e[2],st)
    elif k in ("tuple", "alit"):          # return a, b   [a, b]
      for x in e[1]:
        self.expr(x,st)
    elif k in ("index", "reshape", "aeq", "entry", "in", "mkdict", "code", "sadd", "sdel"):
      self.expr(e[1],st)
      self.expr(e[2],st)
    elif k == "dlit":                     # #[k:v, k:v]
      for key, val in e[1]:
        self.expr(key,st)
        self.expr(val,st)
    elif k == "dget":                     # d[k;w]
      for x in e[1:4]:
        self.expr(x,st)
    elif k in ("slice", "sstore"):
      for x in (e[1:4] if k == "slice" else e[1:5]):
        if x is not None:
          self.expr(x,st)
    elif k == "range":
      for x in e[1:3]:
        if x is not None:
          self.expr(x,st)
    elif k in ("istore", "spatch"):
      for x in e[1:4]:
        self.expr(x,st)
    elif k in ("field", "takefield"):
      self.expr(e[1],st)
    elif k == "setfield":
      self.expr(e[1],st)
      self.expr(e[3],st)
    elif k == "new":
      for x in e[2]:
        self.expr(x,st)
    elif k == "fold":                     # (v=init; e for header): the start value and the header, then the loop
      self.stmts(e[1],st)
      self.stmts(e[2],st)
      self.expr(e[3],st)
    elif k == "comp":                     # [e for header]: the header, then the loop
      self.stmts(e[1],st)
      if e[2] is not None:
        self.expr(e[2],st)
      self.stmts(e[3],st)
    elif k == "rest":                     # a value of the call that `first` has already walked
      return
    else:                                 # neg, not, bnot, rand, first
      self.expr(e[1],st)

  def read(self,e,st):
    if id(e) in self.direct:              # the name of a template: a copy of it is called
      return
    name,line,mode = e[1],e[2],e[3]
    key = self.key_of(self.lookup(name,self.cur,line,mode))
    if key in st.must:
      return
    if self.owner(key) is self.cur:
      if key in st.may:
        self.check_reads.add(id(e))
        self.flagged.add(key)
        return
      if self.cur is self.g:
        self.err(line,f"variable '{name}' used before assignment")
      self.err(line,f"variable '{name}' is local to function '{self.cur.name}' and used before "
                    f"assignment (use '^{name}' to refer to the global one)")
    self.deferred.append((e,key))


# ---- BEGIN FLOAT_RT (generated by tools/build_float_rt.py from tools/float_rt.asm; do not edit by hand)
FLOAT_RT = {
  "rt_fmod": bytes.fromhex(
    "66480f7ec666480f7ecf4989f249c1ea3f4989f049c1e8344981e0ff0700004989f949c1e9344981e1ff0700004981f8ff07"
    "00000f84210000004889f248d1e24989fb49d1e34c39da0f871c0000000f8505000000e93f010000c348b8000000000000f8"
    "7f66480f6ec0c34d85c00f852d0000004889f248c1e20c4885d20f880b00000049ffc848d1e2e9ecffffff48c7c101000000"
    "4c29c148d3e6e91a00000048b8ffffffffffff0f004821c648b800000000000010004809c64d85c90f852d0000004889fa48"
    "c1e20c4885d20f880b00000049ffc948d1e2e9ecffffff48c7c1010000004c29c948d3e7e91a00000048b8ffffffffffff0f"
    "004821c748b800000000000010004809c74d39c80f8e200000004889f24829fa0f88090000000f84730000004889d648d1e6"
    "49ffc8e9d7ffffff4889f24829fa0f88090000000f84530000004889d648b800000000000010004839c60f830b00000048d1"
    "e649ffc8e9ecffffff4d85c00f8e0f0000004829c649c1e0344c09c6e90d00000048c7c1010000004c29c148d3ee49c1e23f"
    "4c09d666480f6ec6c34c89d048c1e03f66480f6ec0c3"
  ),
  "rt_fpow": bytes.fromhex(
    "31d266490f7ec166480f7ec84889c148d1e10f851000000048b8000000000000f03f66480f6ec0c3f2480f2cc9f2480f2ad1"
    "660f2ed10f85840000000f8a7e0000004989c84885c90f890300000048f7d94883ec1866c74424107f03d96c2410f20f1104"
    "24d9e8dd04244885c90f8415000000f6c1010f8402000000dcc9d8c848d1e9e9e2ffffffddd84d85c00f891e0000004c89c8"
    "48d1e00f850c000000ddd84883c418ba01000000c3d9e8d9c9def9dd1c24f20f1004244883c41831d2c34c89c84889c148d1"
    "e10f844b0000004885c00f885b0000004883ec1866c74424107f03d96c2410f20f110c24dd0424f20f110424dd0424d9f1d9"
    "c0d9fcdce9d9c9d9f0d9e8dec1d9fdddd9dd1c24f20f1004244883c41831d2c366480f7ec84885c00f8805000000660f57c0"
    "c3ba01000000c3ba02000000c3"
  ),
  "rt_fmt_float": bytes.fromhex(
    "4883ec404989d74889d74889c34889d948d1e148ba000000000000e0ff4839d10f87480200004885db0f8906000000c6072d"
    "48ffc7480fbaf33f48b9000000000000f07f4839cb0f84300200004885db0f843602000066c74424287f03d96c242848891c"
    "2448c74424080a0000004889d848c1e834482dff0300004869c0d104000048c1f80c4989c448c7c10e0000004c29e14989c8"
    "4885c90f890300000048f7d9dd0424d9e8df6c24084885c90f8415000000f6c1010f8402000000dcc9d8c848d1e9e9e2ffff"
    "ffddd84d85c00f8807000000dec9e902000000def9d9fcdf7c24104c8b6c241048b80080c6a47e8d03004939c50f8c080000"
    "0049ffc4e986ffffff48b800407a10f35a00004939c50f8d0800000049ffcce96bffffff49c7c60f00000048c7c10a000000"
    "4983fe010f8e1c0000004c89e831d248f7f14885d20f850b0000004989c549ffcee9daffffff488d7424184c89e84d89f031"
    "d248f7f180c23049ffc8428814064d85c00f85e8ffffff4983fcfc0f8c760000004983fc0e0f8f6c0000004d85e40f884300"
    "00004d8d4c24014d39ce0f8e180000004c89c9f3a4c6072e48ffc74c89f14c29c9f3a4e9de0000004c89f1f3a44c89c94c29"
    "f1b030f3aa66c7072e304883c702e9c100000066c707302e4883c7024c89e148f7d948ffc9b030f3aa4c89f1f3a4e9a10000"
    "00a44983fe010f8e0c000000c6072e48ffc7498d4efff3a4c6076548ffc74c89e04885c00f8808000000c6072be906000000"
    "c6072d48f7d848ffc748c7c16400000031d248f7f14885c00f84070000000430880748ffc74889d048c7c10a00000031d248"
    "f7f10430880748ffc780c230881748ffc7e928000000c7076e616e004883c703e919000000c707696e66004883c703e90a00"
    "0000c707302e30004883c7034889f84c29f84883c440c3"
  ),
  "rt_fsin": bytes.fromhex(
    "4883ec1866c74424107f03d96c2410f20f110424dd0424d9fedfe0f6c4040f850d000000dd1c24f20f1004244883c418c3dd"
    "d84883c41848b8000000000000f87f66480f6ec0c3"
  ),
  "rt_fatan2": bytes.fromhex(
    "4883ec1866c74424107f03d96c2410f20f110424f20f114c2408dd0424dd442408d9f3dd1c24f20f1004244883c418c3"
  ),
  "rt_fcos": bytes.fromhex(
    "4883ec1866c74424107f03d96c2410f20f110424dd0424d9ffdfe0f6c4040f850d000000dd1c24f20f1004244883c418c3dd"
    "d84883c41848b8000000000000f87f66480f6ec0c3"
  ),
  "rt_ftan": bytes.fromhex(
    "4883ec1866c74424107f03d96c2410f20f110424dd0424d9f2dfe0f6c4040f850f000000ddd8dd1c24f20f1004244883c418"
    "c3ddd84883c41848b8000000000000f87f66480f6ec0c3"
  ),
  "rt_fexp": bytes.fromhex(
    "48ba000000000000894066480f6eca660f2ec10f875300000048ba00000000000089c066480f6eca660f2ec80f874a000000"
    "4883ec1866c74424107f03d96c2410f20f110424dd0424d9eadec9d9c0d9fcdce9d9c9d9f0d9e8dec1d9fdddd9dd1c24f20f"
    "1004244883c418c348b8000000000000f07f66480f6ec0c3660f57c0c3"
  ),
  "rt_flog": bytes.fromhex(
    "66480f7ec04889c148d1e148ba000000000000e0ff4839d10f873c0000004885c90f84360000004885c00f882d0000004883"
    "ec1866c74424107f03d96c2410f20f110424d9eddd0424d9f1dd1c24f20f1004244883c41831d2c331d2c3ba01000000c3"
  ),
}
# ---- END FLOAT_RT


# ---- BEGIN TIME_RT (generated by tools/build_float_rt.py from tools/time_rt.asm; do not edit by hand)
TIME_RT = {
  "rt_utf8_to_text": bytes.fromhex(
    "4531c04885c90f84d10100004939d00f83c80100000fb60641bb010000003d800000000f82a20100003dc20000000f828901"
    "00003de00000000f821b0000003df00000000f824e0000003df50000000f82c8000000e9630100004883f9020f8259010000"
    "83e01f440fb64e014589ca4181e2c00000004181fa800000000f853a0100004183e13fc1e0064409c841bb02000000e93301"
    "00004883f9030f821b01000083e00f440fb64e014589ca4181e2c00000004181fa800000000f85fc0000004183e13fc1e006"
    "4409c8440fb64e024589ca4181e2c00000004181fa800000000f85d60000004183e13fc1e0064409c83d000800000f82c100"
    "00003d00d800000f820b0000003d00e000000f82ab00000041bb03000000e9ae0000004883f9040f829600000083e007440f"
    "b64e014589ca4181e2c00000004181fa800000000f85770000004183e13fc1e0064409c8440fb64e024589ca4181e2c00000"
    "004181fa800000000f85510000004183e13fc1e0064409c8440fb64e034589ca4181e2c00000004181fa800000000f852b00"
    "00004183e13fc1e0064409c83d000001000f82160000003d000011000f830b00000041bb04000000e90e0000000fb6060500"
    "dc000041bb010000004289048749ffc04c01de4c29d9e926feffff4c89c0c3"
  ),
  "rt_text_to_utf8": bytes.fromhex(
    "4989f84885c90f84050100008b064883c60448ffc93d800000000f82e70000003d000800000f82b70000003d000001000f82"
    "510000004189c141c1e9124181c9f000000044880f4189c141c1e90c4183e13f4181c98000000044884f014189c141c1e906"
    "4183e13f4181c98000000044884f0283e03f0d800000008847034883c704e97cffffff3d80dc00000f82150000003dffdc00"
    "000f870a000000880748ffc7e95cffffff4189c141c1e90c4181c9e000000044880f4189c141c1e9064183e13f4181c98000"
    "000044884f0183e03f0d800000008847024883c703e921ffffff4189c141c1e9064181c9c000000044880f83e03f0d800000"
    "008847014883c702e9fcfeffff880748ffc7e9f2feffff4889f84c29c0c3"
  ),
  "rt_time_format": bytes.fromhex(
    "4989d44531c04885c90f84f00200004983f8400f83e60200008b0683f83e0f843700000083f83c0f853a0000004883c60448"
    "ffc90f84c50200008b0683f83e0f84160000004983f8400f83b00200004289048749ffc0e9d2ffffff4883c60448ffc9e99f"
    "ffffff4883f9020f825a000000448b4e044183e9314183f9030f874800000083f8790f845200000083f86d0f84b600000083"
    "f8640f84b800000083f8480f84ba00000083f84d0f84bc00000083f8530f84be00000083f8460f84ce00000083f8770f8412"
    "0100004289048749ffc04883c60448ffc9e928ffffff4183f9010f843b0000004183f9030f85d9ffffff450fbf142441bb04"
    "0000004585d20f895a01000041f7da4983f83b0f87ec01000042c704875f00000049ffc0e93d010000410fbf042485c00f89"
    "02000000f7d831d241ba6400000041f7f24189d241bb02000000e915010000450fb7542402e927000000450fb7542406e91c"
    "000000450fb7542408e911000000450fb754240ae906000000450fb754240c4183f9010f8744ffffff458d5901e9d0000000"
    "4183f9020f8731ffffff410fb744240e31d241ba640000004183f9000f841c00000041ba0a0000004183f9010f840c000000"
    "4189c2458d5901e99200000041f7f24189c2458d5901e9830000004183f9020f87e4feffff410fb744240485c00f85050000"
    "00b8070000004183f9000f850e0000004189c241bb01000000e94e000000ffc88d04404189c24589cd41ffc54489c04401e8"
    "83f8400f87d0000000488d05cd0000004c01d031d2440fb614104689148749ffc048ffc24439ea0f82e8ffffff4883c60848"
    "83e902e9a6fdffff4589dd4183fa0a0f82100000004183fd020f830600000041bd020000004183fa640f82100000004183fd"
    "030f830600000041bd030000004181fae80300000f82100000004183fd040f830600000041bd040000004489c04401e883f8"
    "400f873c0000004489d04d89c349c1e3024901fb41ba0a0000004589e931d241f7f283c2304389548bfc41ffc90f85eaffff"
    "ff4d01e84883c6084883e902e907fdffff4c89c0c34d6f6e54756557656454687546726953617453756e"
  ),
  "rt_time_us": (bytes.fromhex(
    "554889e54883ec304883e4f0488d4c2420ff1500000000488b442420b90a00000031d248f7f148b900a0cb6801a0f0024801"
    "c84889ec5dc3"
  ), [(19, 'GetSystemTimePreciseAsFileTime')]),
  "rt_time_text": (bytes.fromhex(
    "554889e54881ec600100004883e4f0488945f8488d4c2420ff1500000000488b45f831c94885c00f8407000000488b08488d"
    "7008488d542420488d7c2430e8000000004885c00f842b000000488945f04889c148c1e1024883c108e800000000488b4df0"
    "488908488d742430488d7808f3a5e90200000031c04889ec5dc3"
  ), [(26, 'GetLocalTime'), (63, 'rt_time_format'), (92, 'rt_alloc')]),
  "rt_time_str": (bytes.fromhex(
    "554889e54881ec600400004883e4f0488945f8488d4c2420ff1500000000488b45f831c94885c00f8419000000488b08488d"
    "7008488d7c2430ba80000000e8000000004889c1488d742430488d542420488dbc2430020000e8000000004885c00f843f00"
    "00004889c1488db42430020000488dbc2430030000e800000000488945f0488d4808e800000000488b4df0488908488db424"
    "30030000488d7808f3a4e90200000031c04889ec5dc3"
  ), [(26, 'GetLocalTime'), (63, 'rt_utf8_to_text'), (89, 'rt_time_format'), (122, 'rt_text_to_utf8'), (135, 'rt_alloc')]),
  "rt_date": (bytes.fromhex(
    "48b90060a92d5ad82c004989c04929c848b9ffdf1b504a6a71064939c80f8605000000e9000000004989d148b90060d71d14"
    "00000031d248f7f14989d04983f9fa0f842c0000004983f9040f84300000004983f9050f84390000004983f9060f844a0000"
    "00482db13a02004c89cae9000000004c89c0b940420f0031d248f7f1c34c89c048b900a493d60000000031d248f7f1c34c89"
    "c0b90087930331d248f7f1b93c00000031d248f7f14889d0c34c89c0b940420f0031d248f7f1b93c00000031d248f7f14889"
    "d0c3"
  ), [(36, 'rt_date_cjd'), (111, 'rt_date_cjd')]),
  "rt_fill_systemtime": (bytes.fromhex(
    "554889e54883ec404883e4f048897df831c948890f48894f0848b90060a92d5ad82c004889c24829ca48b9ffdf1b504a6a71"
    "064839ca0f8609000000488945f0e95800000048b90060d71d1400000031d248f7f1482db13a0200488945f04889d0b9e803"
    "000031d248f7f1b9e803000031d248f7f1488b7df86689570eb93c00000031d248f7f16689570cb93c00000031d248f7f166"
    "89570a66894708488b45f0ba01000000e800000000488b7df8668907488b45f0ba02000000e800000000488b7df866894702"
    "488b45f0ba07000000e80000000083f8070f850200000031c0488b7df866894704488b45f0ba03000000e800000000488b7d"
    "f8668947064889ec5dc3"
  ), [(167, 'rt_date_cjd'), (188, 'rt_date_cjd'), (210, 'rt_date_cjd'), (243, 'rt_date_cjd')]),
  "rt_fmt_datetime_text": (bytes.fromhex(
    "554889e54881eca00100004883e4f048894df84889d0488955e8488d7c2420e800000000488b45f8488b0848ffc90f844e00"
    "0000488d700c488d542420488d7c2430e8000000004885c00f842b000000488945f04889c148c1e1024883c108e800000000"
    "488b4df0488908488d742430488d7808f3a5e90200000031c04889ec5dc3c784244001000079000000c78424440100003400"
    "0000c78424480100002e000000c784244c0100006d000000c784245001000032000000c78424540100002e000000c7842458"
    "01000064000000c784245c01000032000000c784246001000020000000c784246401000048000000c7842468010000320000"
    "00c784246c0100003a000000c78424700100004d000000c784247401000032000000c78424780100003a000000c784247c01"
    "000053000000c784248001000032000000488db42440010000b90800000048b80060a92d5ad82c00483945e80f82dafeffff"
    "b911000000e9d0feffff"
  ), [(32, 'rt_fill_systemtime'), (67, 'rt_time_format'), (96, 'rt_alloc')]),
  "rt_fmt_datetime_str": (bytes.fromhex(
    "554889e54881ec600400004883e4f048894df84889d0488955e8488d7c2420e800000000488b45f8488b0848ffc90f847c00"
    "0000488d7009488d7c2430ba80000000e8000000004889c1488d742430488d542420488dbc2430020000e8000000004885c0"
    "0f843f0000004889c1488db42430020000488dbc2430030000e800000000488945f0488d4808e800000000488b4df0488908"
    "488db42430030000488d7808f3a4e90200000031c04889ec5dc3c744243079000000c744243434000000c74424382e000000"
    "c744243c6d000000c744244032000000c74424442e000000c744244864000000c744244c32000000c744245020000000c744"
    "245448000000c744245832000000c744245c3a000000c74424604d000000c744246432000000c74424683a000000c744246c"
    "53000000c744247032000000b90800000048b80060a92d5ad82c00483945e80f82f9feffffb911000000e9effeffff"
  ), [(32, 'rt_fill_systemtime'), (67, 'rt_utf8_to_text'), (93, 'rt_time_format'), (126, 'rt_text_to_utf8'), (139, 'rt_alloc')]),
  "rt_tz_minutes": (bytes.fromhex(
    "554889e54883ec404883e4f0488d4c2420ff1500000000488d4c2420488d542428ff1500000000488b442428482b44242048"
    "9948c7c10046c32348f7f94889ec5dc3"
  ), [(19, 'GetSystemTimePreciseAsFileTime'), (35, 'FileTimeToLocalFileTime')]),
}
# ---- END TIME_RT


# ---- BEGIN INT_RT (generated by tools/build_float_rt.py from tools/int_rt.asm; do not edit by hand)
INT_RT = {
  "rt_isprime": bytes.fromhex(
    "4883f8420f8d210000004883f8020f8c86000000488d48fe48ba2b8a22288822080a48d3ea89d083e001c3a8010f84670000"
    "004989c031d2b90300000048f7f14885d20f845100000041b9050000004c89c8490fafc10f80380000004c39c00f8f2f0000"
    "004c89c031d249f7f14885d20f8424000000498d49024c89c031d248f7f14885d20f840f0000004983c106e9bbffffffb801"
    "000000c331c0c3"
  ),
  "rt_upper_str": bytes.fromhex(
    "4885c90f84230000000fb6068d509f83fa190f870300000083e820880748ffc648ffc748ffc90f85ddffffffc3"
  ),
  "rt_upper_text": bytes.fromhex(
    "488d05730000004989c04885c90f84660000008b0683f8610f82480000004d89c1418b1185d20f843a00000039d00f822900"
    "0000413b41040f871f0000004189c24129d2458b590c41ffcb4585da0f850900000041034108e9090000004983c110e9bbff"
    "ffff89074883c6044883c70448ffc90f859affffffc3610000007a000000e0ffffff01000000b5000000b5000000e7020000"
    "01000000e0000000f6000000e0ffffff01000000f8000000fe000000e0ffffff01000000ff000000ff000000790000000100"
    "0000010100002f010000ffffffff02000000310100003101000018ffffff010000003301000037010000ffffffff02000000"
    "3a01000048010000ffffffff020000004b01000077010000ffffffff020000007a0100007e010000ffffffff020000007f01"
    "00007f010000d4feffff01000000ac030000ac030000daffffff01000000ad030000af030000dbffffff01000000b1030000"
    "c1030000e0ffffff01000000c2030000c2030000e1ffffff01000000c3030000cb030000e0ffffff01000000cc030000cc03"
    "0000c0ffffff01000000cd030000ce030000c1ffffff01000000300400004f040000e0ffffff01000000500400005f040000"
    "b0ffffff010000006104000081040000ffffffff020000008b040000bf040000ffffffff02000000c2040000ce040000ffff"
    "ffff02000000cf040000cf040000f1ffffff01000000d10400002f050000ffffffff02000000000000000000000000000000"
    "00000000"
  ),
  "rt_reverse_str": bytes.fromhex(
    "4885c90f84190000004801ce48ffce8a06880748ffce48ffc748ffc90f85edffffffc3"
  ),
  "rt_reverse_text": bytes.fromhex(
    "4885c90f841a000000488d748efc8b0689074883ee044883c70448ffc90f85ebffffffc3"
  ),
  "rt_lower_str": bytes.fromhex(
    "4885c90f84230000000fb6068d50bf83fa190f870300000083c020880748ffc648ffc748ffc90f85ddffffffc3"
  ),
  "rt_lower_text": bytes.fromhex(
    "488d05730000004989c04885c90f84660000008b0683f8410f82480000004d89c1418b1185d20f843a00000039d00f822900"
    "0000413b41040f871f0000004189c24129d2458b590c41ffcb4585da0f850900000041034108e9090000004983c110e9bbff"
    "ffff89074883c6044883c70448ffc90f859affffffc3410000005a0000002000000001000000c0000000d600000020000000"
    "01000000d8000000de0000002000000001000000000100002e01000001000000020000003201000036010000010000000200"
    "0000390100004701000001000000020000004a010000760100000100000002000000780100007801000087ffffff01000000"
    "790100007d010000010000000200000086030000860300002600000001000000880300008a03000025000000010000008c03"
    "00008c03000040000000010000008e0300008f0300003f0000000100000091030000a10300002000000001000000a3030000"
    "ab0300002000000001000000000400000f0400005000000001000000100400002f0400002000000001000000600400008004"
    "000001000000020000008a040000be0400000100000002000000c0040000c00400000f00000001000000c1040000cd040000"
    "0100000002000000d00400002e050000010000000200000000000000000000000000000000000000"
  ),
  "rt_parse_int": (bytes.fromhex(
    "4531c94531d24531db31ff4885c90f84c10200004183f8010f85080000000fb606e9020000008b06e8000000000f850b0000"
    "004c01c648ffc9e9cdffffff83f82b0f841d00000083f82d0f840e00000083f85f0f8405000000e90c00000041b901000000"
    "4c01c648ffc94885c90f846d0100004183f8010f85080000000fb606e9020000008b0683f8230f84630000004883f9020f82"
    "460100004183f8010f85090000000fb65601e9030000008b560483f8300f851700000083fa780f842b00000083fa580f8422"
    "000000e91001000083f8320f850701000083fa230f85fe00000041ba01000000e9170000004c01c648ffc941ba040000004c"
    "01c648ffc9e90c0000004c01c648ffc94c01c648ffc94183c9024885c90f844a0100004183f8010f85080000000fb606e902"
    "0000008b068d50d083fa090f86230000008d50bf83fa050f870800000083c20ae90f0000008d509f83fa050f875f00000083"
    "c20a4183fa010f850900000083fa020f834900000041bb01000000524889fa4183fa040f850900000048c1ea3ce904000000"
    "48c1ea3f4885d25a0f85370100004183fa040f850900000048c1e704e9030000004801ff4801d7e91900000083f85f0f85a2"
    "0000004183fb010f850601000041bb020000004c01c648ffc9e934ffffff4885c90f847e0000004183f8010f85080000000f"
    "b606e9020000008b068d50d083fa090f873a00000048b8cccccccccccccc0c4839c70f87b90000000f820900000083fa080f"
    "87aa000000488d3cbf4801ff4801d741bb0100000049ffc2e91900000083f85f0f851b0000004183fb010f857f00000041bb"
    "020000004c01c648ffc9e979ffffff4183fb010f85640000004885c90f842a0000004183f8010f85080000000fb606e90200"
    "00008b06e8000000000f853c0000004c01c648ffc9e9cdffffff4889f841f7c1010000000f840800000048f7d8e916000000"
    "41f7c1020000000f85090000004885c00f880300000031d2c331c0ba01000000c3"
  ), [(41, 'rt_is_blank'), (655, 'rt_is_blank')]),
  "rt_parse_float": (bytes.fromhex(
    "534154415541564531c94531db4531ed31db31ff4885c90f844c0300004183f8010f85080000000fb606e9020000008b06e8"
    "000000000f850b0000004c01c648ffc9e9cdffffff83f82b0f841d00000083f82d0f840e00000083f85f0f8405000000e90c"
    "00000041b9010000004c01c648ffc94885c90f84b90100004183f8010f85080000000fb606e9020000008b068d50d083fa09"
    "0f874500000048b800008a5d784563014839c70f831b000000488d3cbf4801ff4801d74585ed0f841400000048ffcbe90c00"
    "00004585ed0f850300000048ffc341bb01000000e95f00000083f85f0f85150000004183fb010f857502000041bb02000000"
    "e94100000083f82e0f85210000004585ed0f85580200004183fb010f854e02000041bd010000004531dbe91700000083f865"
    "0f841900000083f8450f8410000000e9f50000004c01c648ffc9e928ffffff4183fb010f85140200004c01c648ffc94531e4"
    "4531f64531db4885c90f84fc0100004183f8010f85080000000fb606e9020000008b0683f82b0f841d00000083f82d0f840e"
    "00000083f85f0f8405000000e90c00000041be010000004c01c648ffc94885c90f84630000004183f8010f85080000000fb6"
    "06e9020000008b068d50d083fa090f871f0000004181fc102700000f8307000000456be40a4101d441bb01000000e9190000"
    "0083f85f0f851b0000004183fb010f856101000041bb020000004c01c648ffc9e994ffffff4183fb010f85460100004585f6"
    "0f840300000041f7dc4d63e44c01e34183fb010f852a0100004885c90f842a0000004183f8010f85080000000fb606e90200"
    "00008b06e8000000000f85020100004c01c648ffc9e9cdffffff4885ff0f84d4000000f2480f2ac748b80000000000002440"
    "66480f6ed048b8000000000000f03f66480f6ec84885db0f84880000000f88420000004881fb900100000f8faf0000004889"
    "d94883fb160f8f16000000f20f59ca48ffc90f85f3fffffff20f59c1e952000000f20f59c248ffc90f85f3ffffffe9400000"
    "004889d948f7d94881f9900100000f8f4d0000004883f9160f8f16000000f20f59ca48ffc90f85f3fffffff20f5ec1e90d00"
    "0000f20f5ec248ffc90f85f3ffffff66480f7ec04889c148d1e148c1e93581f9ff0700000f841f000000e90200000031c045"
    "85c90f8405000000480fbaf83f31d2415e415d415c5bc331c0ba01000000415e415d415c5bc3"
  ), [(50, 'rt_is_blank'), (605, 'rt_is_blank')]),
  "rt_fmt_spec": bytes.fromhex(
    "48c7070000000048c747080000000048c747100000000048c74718ffffffff48c74720000000004885c90f84c10100004183"
    "f8010f85080000000fb606e9020000008b0683f8300f850d00000048c707010000004c01c648ffc94885c90f848e01000041"
    "83f8010f85080000000fb606e9020000008b068d50d083fa090f87270000004c8b4f084d6bc90a4901d14981f9d00700000f"
    "87590100004c894f084c01c648ffc9e9b0ffffff83f82c0f840900000083f85f0f8527000000488947104c01c648ffc94885"
    "c90f84220100004183f8010f85080000000fb606e9020000008b0683f82e0f858a0000004c01c648ffc948c7471800000000"
    "4531db4885c90f844a0000004183f8010f85080000000fb606e9020000008b068d50d083fa090f872a0000004c8b4f184d6b"
    "c90a4901d14983f9630f87b90000004c894f1841bb010000004c01c648ffc9e9adffffff4585db0f849b0000004885c90f84"
    "8f0000004183f8010f85080000000fb606e9020000008b0683f8640f845f00000083f8750f845600000083f8780f844d0000"
    "0083f8580f844400000083f8620f843b00000083f8660f843200000083f8650f842900000083f8670f842000000083f8730f"
    "841700000083f8740f840e00000083f8630f8405000000e916000000488947204c01c648ffc94885c90f850300000031c0c3"
    "b801000000c3"
  ),
  "rt_fmt_str": bytes.fromhex(
    "48833e000f858300000048837e10000f8578000000488b4e204885c90f840a0000004883f9730f8561000000488b4e184883"
    "f9ff0f840c0000004839ca0f8e030000004889ca4c8b5e084889c64989d14d0fafca4c89c9f3a44929d30f8e280000004983"
    "fa010f850b000000c6072048ffc7e90a000000c707200000004883c70449ffcb0f85d8ffffff31c0c3b801000000c3"
  ),
  "rt_fmt_num": bytes.fromhex(
    "4881ec800500004989e749897f384889c349c7472000000000488b4e2049894f284183f9010f844e0100004883f9660f843a"
    "0100004883f9650f84300100004883f9670f84260100004883f9730f849307000048837e18ff0f858807000041b80a000000"
    "41b9570000004883f9780f850b00000041b810000000e92b0000004883f9580f851100000041b81000000041b937000000e9"
    "100000004883f9620f850600000041b8020000004889d84885c90f840a0000004883f9640f85140000004885c00f890b0000"
    "0048f7d849c74720010000004d8d57604531db31d249f7f083fa0a0f82080000004401cae90300000083c2304388141a49ff"
    "c34885c00f85d7ffffff41b9030000004183f80a0f840600000041b9040000004d8d97c00000004c89d948ffc9410fb6440f"
    "6041880249ffc24885c90f842e00000048837e10000f841b0000004889c831d249f7f14885d20f850a000000488b46104188"
    "0249ffc248ffc9e9bdffffffe9dc040000f2480f2ac366480f7ec3498b4f284885c90f84230000004883f9660f8419000000"
    "4883f9650f840f0000004883f9670f8405000000e93d0600004889d848c1e83f49894720480fbaf33f48b8000000000000f0"
    "7f4839c30f87b80000000f84df000000488b46184883f8ff0f851e000000b8060000004883f9650f840f0000004883f9660f"
    "8405000000b80f000000498947304531e44531ed4885db0f840b00000041be0f000000e8fb050000498b4f284883f9660f84"
    "220000004883f9650f84270000004d8b77304d85f60f852100000041be01000000e9160000004d89e649ffc64d037730e907"
    "0000004d8b773049ffc6e871060000498b4f284883f9660f84610000004883f9650f842f010000e9b501000049c747200000"
    "000048c706000000004d8d97c000000041c6026e41c642016141c642026e4983c203e99a03000048c706000000004d8d97c0"
    "00000041c6026941c642016e41c64202664983c203e9750300004d8d97c00000004d89e04d85c00f89030000004531c0e804"
    "05000041880249ffc24d85c00f8e2b00000048837e10000f84200000004c89c031d2b90300000048f7f14885d20f850a0000"
    "00488b461041880249ffc249ffc80f89b8ffffff4d8b4f304d85c90f840a03000041c6022e49ffc249c7c0ffffffff49c747"
    "1000000000488b4e104885c90f842a000000498b47104885c00f841d00000031d2b90300000048f7f14885d20f850a000000"
    "488b461041880249ffc249ff4710e85e04000041880249ffc249ffc849ffc90f85aeffffffe99d0200004d8d97c00000004d"
    "89e0e83804000041880249ffc24d8b4f304d85c90f842002000041c6022e49ffc24d89e049c7471000000000488b4e104885"
    "c90f842a000000498b47104885c00f841d00000031d2b90300000048f7f14885d20f850a000000488b461041880249ffc249"
    "ff471049ffc8e8d003000041880249ffc249ffc90f85aeffffffe9b70100004d89f14983f9010f8e1400000043807c0f3f30"
    "0f850800000049ffc9e9e2ffffff4983fcfc0f8c030100004d39f40f8dfa0000004d8d97c00000004d89e04d85c00f890300"
    "00004531c0e86d03000041880249ffc24d85c00f8e2b00000048837e10000f84200000004c89c031d2b90300000048f7f148"
    "85d20f850a000000488b461041880249ffc249ffc80f89b8ffffff4d89e34d29cb49ffc34d85db0f896d00000041c6022e49"
    "ffc249c7c0ffffffff49c7471000000000488b4e104885c90f842a000000498b47104885c00f841d00000031d2b903000000"
    "48f7f14885d20f850a000000488b461041880249ffc249ff4710e8c202000041880249ffc249ffc84d39d80f8daeffffffe9"
    "0101000049837f28000f85f600000041c6022e41c64201304983c202e9e40000004d8d97c00000004d89e0e87f0200004188"
    "0249ffc24983f9010f8e6a00000041c6022e49ffc24d89e04d89cb49ffcb49c7471000000000488b4e104885c90f842a0000"
    "00498b47104885c00f841d00000031d2b90300000048f7f14885d20f850a000000488b461041880249ffc249ff471049ffc8"
    "e81402000041880249ffc249ffcb0f85aeffffff41c6026549ffc24c89e0b12b4885c00f890500000048f7d8b12d41880a49"
    "ffc241b8640000004c39c00f821000000031d249f7f0043041880249ffc24889d031d241b80a00000049f7f0043041880249"
    "ffc280c23041881249ffc2498d87c00000004929c24c8b5e08498b4f204c89d04801c84929c30f89030000004531db48833e"
    "000f852c0000004d85db0f840f000000c6072048ffc749ffcb0f85f1ffffff4885c90f842f010000c6072d48ffc7e9240100"
    "004885c90f8406000000c6072d48ffc74d85db0f840c01000048837e10000f8514000000c6073048ffc749ffcb0f85f1ffff"
    "ffe9ed00000041b803000000498b47284883f8780f84140000004883f8580f840a0000004883f8620f850600000041b80400"
    "00004531c931c9488b56104c39d10f8d3a000000410fb6840fc000000083f82e0f842800000083f8650f850b00000049837f"
    "28780f851400000048ffc14839d00f84c5ffffff49ffc1e9bdffffff4d89d54929cd4d85c90f84640000004c89c94889c848"
    "ffc831d249f7f04801c84c01e849034720483b46080f8d0800000048ffc1e9d9ffffff4889c848ffc84c39c80f8c2b000000"
    "c6073048ffc74989c431d249f7f04c89e04885d20f8509000000488b5610881748ffc748ffc8e9ccffffff498db7c0000000"
    "4c89d1f3a44889f8492b473831d24881c480050000c331c0ba010000004881c480050000c34c89e04c29c00f88100000004c"
    "39f00f8d07000000410fb6440740c3b830000000c36641c747187f0341d96f1849891f49c747080a0000004889d848c1e834"
    "482dff0300004869c0d104000048c1f80c4989c44c89f148ffc94c29e14989c84885c90f890300000048f7d941dd07d9e841"
    "df6f084885c90f8415000000f6c1010f8402000000dcc9d8c848d1e9e9e2ffffffddd84d85c00f8807000000dec9e9020000"
    "00def9d9fc41df7f104d8b6f10488d15110100004a8b04f24939c50f8c0800000049ffc4e987ffffff4a8b44f2f84939c50f"
    "8d0800000049ffcce971ffffffc34983fe000f8f390000000f84040000004531f6c34c89e848b900407a10f35a000031d248"
    "f7f14883f8050f820f00000041c647403149ffc441be01000000c34531f6c34983fe110f8e0600000041be110000004983fe"
    "0f0f8f5200000048c7c10f0000004c29f10f843a000000488d1571000000488b44caf8486bc0054c01e84c8b04ca31d249f7"
    "f0488d15550000004a3b04f20f82280000004a8b44f2f849ffc4e91b0000004c89e8e91300000031c04885db0f8408000000"
    "e880feffff4c89e84c89f131d241b80a00000049f7f080c23048ffc94188540f404885c90f85e1ffffffc301000000000000"
    "000a000000000000006400000000000000e8030000000000001027000000000000a08601000000000040420f000000000080"
    "9698000000000000e1f5050000000000ca9a3b0000000000e40b540200000000e87648170000000010a5d4e800000000a072"
    "4e1809000000407a10f35a00000080c6a47e8d03000000c16ff286230000008a5d78456301000064a7b3b6e00d"
  ),
  "rt_arr_slot": bytes.fromhex(
    "4885c00f8421000000488b104885c90f89030000004801d14839d10f8309000000488b4010488d04c8c331c0c3"
  ),
  "rt_arr_slot_nc": bytes.fromhex(
    "488b104885c90f89030000004801d1488b4010488d04c8c3"
  ),
  "rt_arr_fill": bytes.fromhex(
    "488b084885c90f844b0000004c8b0a488b7210488b78104531d24531db4a8b14de4a8914d74585c00f840e0000004885d20f"
    "8405000000488342f80849ffc249ffc34d39cb0f82030000004531db4939ca0f82c6ffffffc3"
  ),
  "rt_arr_fill1": bytes.fromhex(
    "488b084885c90f8435000000488b78104585c00f84150000004885d20f840c0000004c8d0ccd000000004c014af84531d24a"
    "8914d749ffc24939ca0f82f0ffffffc3"
  ),
  "rt_str_repeat": bytes.fromhex(
    "4c8b0a4d0fafc84c8d5a08488d78084989ca4c89de4c89c9f3a449ffca0f85efffffffc3"
  ),
  "rt_slice_range": bytes.fromhex(
    "4885c90f890b0000004801c10f890200000031c94839c10f8e030000004889c14885d20f890b0000004801c20f8902000000"
    "31d24839c20f8e030000004889c24829ca0f890200000031d24889d0c3"
  ),
  "rt_str_copy": bytes.fromhex(
    "4989ca4d0fafd0488d72084c01d6488d78084c89c9490fafc8f3a4c3"
  ),
  "rt_arr_iota": bytes.fromhex(
    "488b084885c90f841a000000488b78104531d24a8914d748ffc249ffc24939ca0f82edffffffc3"
  ),
  "rt_arr_part": bytes.fromhex(
    "4c8b084d85c90f843a000000488b7210488d34ce488b78104531d24a8b14d64a8914d74585c00f840e0000004885d20f8405"
    "000000488342f80849ffc24d39ca0f82d5ffffffc3"
  ),
  "rt_slice_wr": bytes.fromhex(
    "41f7c0010000000f84080000004889c2e92a00000041f7c0020000000f841100000048ffc20f85080000004889c2e90c0000"
    "004885d20f89030000004801c24885c90f89030000004801c14531c94839c10f87180000004839c20f870f0000004889d048"
    "29c80f890200000031c0c341b901000000c3"
  ),
  "rt_arr_gather": bytes.fromhex(
    "488b084885c90f846f000000488b78104c8b5e104531e44531ed4885d20f84070000004c8b224c8b6a104531d24b8b04d348"
    "85c00f89030000004c01e04585c90f84090000004c39e00f832f000000498b54c5004a8914d74585c00f840e0000004885d2"
    "0f8405000000488342f80849ffc24939ca0f82b2ffffff31c0c3b801000000c3"
  ),
  "rt_str_gather": bytes.fromhex(
    "488b084885c90f8471000000488d78084c8b5e104531e44531ed4885d20f84070000004c8b224c8d6a084531d24b8b04d348"
    "85c00f89030000004c01e04585c90f84090000004c39e00f83310000004183f8040f840f000000410fb654050042881417e9"
    "09000000418b5485004289149749ffc24939ca0f82b0ffffff31c0c3b801000000c3"
  ),
  "rt_arr_put": bytes.fromhex(
    "4885f60f84df000000488b1e4885db0f84d30000004885c00f84cd0000004c8b5e104c8b204c8b68104989d64531ff4585d2"
    "0f84090000004c8b7a10e92200000041f7c0010000000f84150000004885d20f840c000000488d0cdd0000000048014af831"
    "f64d85c90f8404000000498b711031ff498b04fb4885c00f89030000004c01e041f7c0020000000f84090000004c39e00f83"
    "510000004c89f24585d20f841f000000498b14ff41f7c0010000000f840e0000004885d20f8405000000488342f8084d85c9"
    "0f8409000000498b4cc50048890cfe498954c50048ffc74839df0f828cffffff31c0c3b801000000c3"
  ),
  "rt_split_word": (bytes.fromhex(
    "4885c90f84640000004183f8010f85080000000fb606e9020000008b06e8000000000f850b0000004c01c648ffc9e9cdffff"
    "ff4989f231d24c01c648ffc948ffc24885c90f841f0000004183f8010f85080000000fb606e9020000008b06e8000000000f"
    "85cfffffff4c89d0c331c0c3"
  ), [(30, 'rt_is_blank'), (95, 'rt_is_blank')]),
  "rt_str_bits_fill": bytes.fromhex(
    "4c8b18488d78084531d24c89d04983f8010f850200000031c00fb61c064c89d04983f9010f850200000031c00fb6040283f9"
    "010f840d0000000f820e00000031d8e90900000009d8e90200000021d84288041749ffc24d39da0f82abffffffc3"
  ),
  "rt_sep_next": bytes.fromhex(
    "4989f231d24d85c90f8516000000ba010000004c01c648ffc94531db4885c9410f95c3c34c39c90f823a0000004c89c8490f"
    "afc05657514889c1f3a6595f5e0f840e0000004c01c648ffc948ffc2e9d1ffffff4c89c8490fafc04801c64c29c941bb0100"
    "0000c34801ca4889c8490fafc04801c631c94531dbc3"
  ),
  "rt_join_len": bytes.fromhex(
    "31c94885c00f84540000004c8b084d85c90f84480000004c8b50104531db4885d20f84030000004c8b1a4c89c848ffc8490f"
    "afc30f80290000004889c1498b024983c2084885c00f84090000004803080f800d00000049ffc90f85deffffff4889c8c348"
    "b80000000000000040c3"
  ),
  "rt_join_fill": bytes.fromhex(
    "4c8b084c8b50104531db4885d20f840b0000004c8b1a4d0fafd84883c208498b324983c2084885f60f840d000000488b0e49"
    "0fafc84883c608f3a449ffc90f840d0000004889d64c89d9f3a4e9cdffffffc3"
  ),
  "rt_is_blank": bytes.fromhex(
    "83f8200f848e00000083f8090f828100000083f80d0f867c0000004183f8040f856e0000003d850000000f84670000003da0"
    "0000000f845c0000003d801600000f84510000003d002000000f82420000003d0a2000000f863b0000003d282000000f8430"
    "0000003d292000000f84250000003d2f2000000f841a0000003d5f2000000f840f0000003d003000000f84040000004585c0"
    "c339c0c3"
  ),
  "rt_date_cjd": (bytes.fromhex(
    "483d2cfe51000f87320000004883fa070f842d0000004883fa010f84320000004883fa020f84280000004883fa030f841e00"
    "00004883fafd0f8414000000e80000000031d2b90700000048f7f1488d4201c34989d04805fdfa1c004989c148ffc84989c2"
    "488d0485c3088eff31d2b9b13a020048f7f14989c348c1e8024929c34b8d841af60500004989c2486bc014482d8a09000031"
    "d2b9891c000048f7f14989c34869c0b505000048c1e8024929c24969c21027000031d2b951ab040048f7f14983f8030f8518"
    "0000004869c051ab040031d2b91027000048f7f14929c24c89d0c34883e8014883f80d0f82040000004883e80c4983f8020f"
    "84680000004981eb6c1200004883f8020f87040000004983c3014c89d84983f8010f8507000000482d50140000c34d8d936b"
    "1200004d69c2b505000049c1e8024981e847040000498d43ff31d2b96400000048f7f14983c0024929c048c1e8024901c04c"
    "89c84c29c04883c001c3"
  ), [(63, 'rt_baddate')]),
  "rt_format_value": (bytes.fromhex(
    "4885c90f8400000000554889e54881ec900000004883e4f048894df8488955f04c8945e84c894de0488b394531d24531db49"
    "39fa0f83760000004c89d04585c90f850a0000000fb6740108e9040000008b74810883fe200f844b00000083fe3c0f854a00"
    "000048ffc04839f80f833e0000004585c90f850a0000000fb6740108e9040000008b74810883fe3c0f841e00000083fe3e0f"
    "85cbffffff4c8d50014983c302e989ffffff49ffc2e981ffffff31d24c39d70f8676000000488d47ff4585c90f850a000000"
    "0fb6740108e9040000008b74810883fe200f844a00000083fe3e0f854900000048ffc84c39d00f8c3d0000004585c90f850a"
    "0000000fb6740108e9040000008b74810883fe3e0f841d00000083fe3c0f85cbffffff4889c74883c202e989ffffff48ffcf"
    "e981ffffff4c8955d848897dd04c895d9848895590488b014829f84c09d00f850d000000488b55f04889ec5de90000000048"
    "89f84c29d0488945c848c745c0000000004885c00f84490000004889c14585c90f840400000048c1e1024883c108e8000000"
    "00488945c0488b4dc8488908488d7808488b75d848837de0000f840800000048c1e60248c1e102480375f84883c608f3a448"
    "8b4dc0488b55f04c8b45e84c8b4de0e800000000488945b8488b45c0e80000000031c0488b4db84885c90f8403000000488b"
    "01488945b0480345d8482b4598488b4df8480301482b45d0482b4590488945a848c745a0000000004885c00f841b01000048"
    "89c148837de0000f840400000048c1e1024883c108e800000000488945a0488b4da8488908488d780848c7c000000000483b"
    "45d80f8353000000488b4df84c8b4de04585c90f850a0000000fb6740108e9040000008b74810848ffc083fe3c0f84cbffff"
    "ff83fe3e0f84c2ffffff4585c90f850b00000040883748ffc7e9aeffffff89374883c704e9a3ffffff488b4db04885c90f84"
    "1900000048837de0000f840400000048c1e102488b75b84883c608f3a4488b4df8488b11488b45d04839d00f835300000048"
    "8b4df84c8b4de04585c90f850a0000000fb6740108e9040000008b74810848ffc083fe3c0f84ccffffff83fe3e0f84c3ffff"
    "ff4585c90f850b00000040883748ffc7e9afffffff89374883c704e9a4ffffff488b45b8e800000000488b45a04889ec5dc3"
  ), [(5, 'rt_format_core'), (345, 'rt_format_core'), (397, 'rt_alloc'), (466, 'rt_format_core'), (479, 'rt_release'), (572, 'rt_alloc'), (837, 'rt_release')]),
  "rt_replace": (bytes.fromhex(
    "554889e54881ec800000004883e4f0488945f8488955f048894de84c8945e04885d20f847401000048833a000f846a010000"
    "4c8b0a4d0fafc84c894dd84531c94885c00f84070000004c8b084d0fafc84c894dd04531c94885c90f84070000004c8b094d"
    "0fafc84c894dc84531d24531db488b45d04c29d0483b45d80f8c32000000488b75f84a8d741608488b7df04883c708488b4d"
    "d8f3a60f850c00000049ffc34c0355d8e9c6ffffff4c0355e0e9bdffffff488b45c8482b45d8490fafc3480345d04885c00f"
    "84c800000048b900000000100000004839c80f8700000000488945c0488d4808e800000000488945b8488b4dc031d248837d"
    "e0040f850400000048c1e9024889084c8d40084531d24c3b55d00f8372000000488b45d04c29d0483b45d80f8c4300000048"
    "8b75f84a8d741608488b7df04883c708488b4dd8f3a60f8526000000488b4dc84885c90f8410000000488b75e84883c6084c"
    "89c7f3a44989f84c0355d8e9a2ffffff488b75f84a8d7416084c89c7488b4de0f3a44989f84c0355e0e984ffffff488b45b8"
    "e93200000031c0e92b0000004c8b45e0e800000000488945b8488b55e84c8b45e0e800000000488945c0488b45b8e8000000"
    "00488b45c04889ec5dc3"
  ), [(220, 'rt_nomem'), (233, 'rt_alloc'), (417, 'rt_split_sep'), (434, 'rt_join'), (447, 'rt_release')]),
  "rt_del_range": (bytes.fromhex(
    "4839d10f8d5c000000534154415541564889c34989cc4989d54585c00f841c0000004d89e6488b43104a8b04f0e800000000"
    "49ffc64d39ee0f8ce7ffffff5657488b43104a8d34e84a8d3ce0488b0b4c29e9fcf348a55f5e4d29e54c292b415e415d415c"
    "5bc3"
  ), [(46, 'rt_release')]),
  "rt_del_many": (bytes.fromhex(
    "5341544155415641574889c34989d44589c54531c94885db0f84030000004c8b0b4531d24885f60f84070000004c8b164c8b"
    "5e104d85d20f844500000049ffca4b8b04d34885c00f89030000004c01c84c39c80f8312000000498b4c241048c704c10100"
    "0000e9c9ffffff41f7c5020000000f84bcffffffb801000000e95f0000004885db0f84540000004531f64531ff4c3b330f83"
    "42000000488b43104a8b04f0498b4c24104a833cf1000f8510000000488b4b104a8904f949ffc7e91200000041f7c5010000"
    "000f8405000000e80000000049ffc6e9b5ffffff4c893b31c0415f415e415d415c5bc3"
  ), [(208, 'rt_release')]),
}
# ---- END INT_RT


# ---- BEGIN DICT_RT (generated by tools/build_float_rt.py from tools/dict_rt.asm; do not edit by hand)
DICT_RT = {
  "rt_dict_hash": bytes.fromhex(
    "85d20f851c0000004889f048b9157c4a7fb979379e480fafc14889c148c1e9204831c8c348b825232284e49cf2cb48b9b301"
    "0000000100004885f60f844e0000004c8b064c8d4e0883fa020f841f0000004d85c00f8435000000410fb6114831d0480faf"
    "c149ffc149ffc8e9e1ffffff4d85c00f8416000000418b114831d0480fafc14983c10449ffc8e9e1ffffff4889c148c1e920"
    "4831c8c3"
  ),
  "rt_dict_keyeq": bytes.fromhex(
    "4839fe0f845400000085d20f845200000031c94885f60f8403000000488b0e4531c04885ff0f84030000004c8b074c39c10f"
    "852c0000004885c90f841d00000083fa020f850400000048c1e1024883c6084883c708f3a60f8506000000b801000000c331"
    "c0c3"
  ),
  "rt_dict_find": (bytes.fromhex(
    "53415441554889fb4989f48b5320e800000000488b4b1848ffc94821c84989c5488b43104a8b04e84885c00f843500000048"
    "ffc8488b13488b521050488b3cc24c89e68b5320e80000000085c0580f8519000000488b4b1848ffc949ffc54921cde9baff"
    "ffff48c7c0ffffffff4d89ea4989db415d415c5bc3"
  ), [(15, 'rt_dict_hash'), (71, 'rt_dict_keyeq')]),
  "rt_dict_get": (bytes.fromhex(
    "e8000000004885c00f8812000000498b4b08488b4910488b04c1ba01000000c331c031d2c3"
  ), [(1, 'rt_dict_find')]),
  "rt_dict_newarr": (bytes.fromhex(
    "53415489cb4989d4488d0cd518000000e800000000b90c00000085db0f8405000000b90d000000488948f848c70000000000"
    "4c896008488d501848895010415c5bc3"
  ), [(17, 'rt_alloc')]),
  "rt_dict_new": (bytes.fromhex(
    "534154415589cb4189d4b928000000e8000000004989c549c745f80e00000049895d2049c7451810000000b980000000e800"
    "0000004989451031c985db0f95c1ba08000000e800000000498945004489e1ba08000000e800000000498945084c89e8415d"
    "415c5bc3"
  ), [(16, 'rt_alloc'), (49, 'rt_alloc'), (70, 'rt_dict_newarr'), (87, 'rt_dict_newarr')]),
  "rt_dict_rehash": (bytes.fromhex(
    "5341544155415641574889fb488b4b1848d1e14989cc48c1e103e8000000004989c54531f64c8b3b4d8b3f4d39fe0f834300"
    "0000488b03488b40104a8b34f08b5320e800000000498d4c24ff4821c849837cc500000f840b00000048ffc04821c8e9e9ff"
    "ffff498d5601498954c50049ffc6e9b4ffffff488b43104c896b104c896318e800000000415f415e415d415c5bc3"
  ), [(27, 'rt_alloc'), (67, 'rt_dict_hash'), (132, 'rt_release')]),
  "rt_dict_set": (bytes.fromhex(
    "5341544155415641574889fb4989f44989d5e8000000004885c00f883f000000488b4b08488b51104c8d34c2498b064d892e"
    "488b49f883e10783f9050f8505000000e80000000048837b20000f84ba0000004c89e0e800000000e9ad0000004d89d7488b"
    "03488b0048ffc04801c0483b43180f86160000004889dfe8000000004889df4c89e6e8000000004d89d7488b03488b08483b"
    "48080f82140000004531c048837b2000410f95c0e800000000488903488b034c8b30488b50104e8924f2498d4e0148890848"
    "8b4308488b08483b48080f82190000004c8b40f84183e0074183f805410f94c0e80000000048894308488b4308488b50104e"
    "892cf2498d4e01488908488b43104a890cf8415f415e415d415c5bc3"
  ), [(19, 'rt_dict_find'), (67, 'rt_release'), (86, 'rt_release'), (124, 'rt_dict_rehash'), (135, 'rt_dict_find'), (171, 'rt_comp_grow'), (233, 'rt_comp_grow')]),
  "rt_dict_copyarr": (bytes.fromhex(
    "5341544889c3488b5308488b4bf883e10783f9050f94c10fb6c94189cce800000000488b0b488908488b7310488b781031d2"
    "4839ca0f83270000004c8b04d64c8904d74585e40f840e0000004d85c00f8405000000498340f80848ffc2e9d0ffffff415c"
    "5bc3"
  ), [(30, 'rt_dict_newarr')]),
  "rt_dict_copy": (bytes.fromhex(
    "5341544889fbb928000000e8000000004989c449c74424f80e000000488b43204989442420488b431849894424184889c148"
    "c1e103e80000000049894424104889c7488b7310488b4b18f348a5488b03e80000000049890424488b4308e8000000004989"
    "4424084c89e0415c5bc3"
  ), [(12, 'rt_alloc'), (54, 'rt_alloc'), (81, 'rt_dict_copyarr'), (94, 'rt_dict_copyarr')]),
  "rt_print_dict": (bytes.fromhex(
    "554889e54883ec504883e4f0488945f8488955f04c8945e848c745e000000000488b45f8488b4de0488b10483b0a0f836300"
    "00004885c90f8412000000c645d820488d4dd8ba01000000e800000000488b45f8488b4de0488b10488b5210488b04caff55"
    "f0c645d83a488d4dd8ba01000000e800000000488b45f8488b4de0488b5008488b5210488b04caff55e848ff45e0e989ffff"
    "ff4889ec5dc3"
  ), [(75, 'rt_print_str'), (115, 'rt_print_str')]),
  "rt_dict_eq": (bytes.fromhex(
    "5341544155415641574889c34989d44589c54183fd010f84090000004c39e30f84dc000000488b03488b00498b1424488b12"
    "4839d00f85d00000004989c74531f64d39fe0f83b7000000488b03488b40104a8b34f04c89e7e8000000004885c00f88a500"
    "0000498b4c2408488b4910488b14c1488b4b08488b49104a8b34f14183fd010f84220000004183fd020f84370000004183fd"
    "030f84470000004839d60f8565000000e94e00000066480f6ec666480f6eca660f2ec10f854c0000000f8a46000000e92f00"
    "00004889d7ba01000000e80000000085c00f842c000000e9150000004889d7ba02000000e80000000085c00f841200000049"
    "ffc6e940ffffffb801000000e90200000031c0415f415e415d415c5bc3"
  ), [(89, 'rt_dict_find'), (211, 'rt_dict_keyeq'), (237, 'rt_dict_keyeq')]),
  "rt_in_arr": (bytes.fromhex(
    "4885c00f84bc000000534154415541564889c34989d44589c54531f64183fd020f835e0000004183fd010f841f0000004c3b"
    "330f8382000000488b43104e3924f00f846a00000049ffc6e9e1ffffff66490f6ec44c3b330f835e000000488b4310f3420f"
    "7e0cf0660f2ec10f850b0000000f8a05000000e93500000049ffc6e9d0ffffff4c3b330f832e000000488b43104a8b3cf04c"
    "89e6418d55ffe80000000085c00f850800000049ffc6e9d3ffffffb801000000e90200000031c0415e415d415c5bc331c0c3"
  ), [(157, 'rt_dict_keyeq')]),
  "rt_in_str": bytes.fromhex(
    "31c94885c00f8403000000488b084531c94885d20f84030000004c8b0a4d85c90f84590000004939c90f87560000004989ca"
    "4d29ca49ffc241bb010000004183f8020f850600000041bb040000004c8d4208488d40084d0fafcb4d85d20f842200000048"
    "89c64c89c74c89c9f3a60f840b0000004c01d849ffcae9dbffffffb801000000c331c0c3"
  ),
  "rt_dict_del": (bytes.fromhex(
    "31c04885ff0f84070100005341544155415641574889fbe8000000004885c00f88e20000004989c448837b20000f84100000"
    "00488b03488b40104a8b04e0e800000000488b4308488b48f883e10783f9050f850d000000488b40104a8b04e0e800000000"
    "488b13e874000000488b5308e86b000000488b4b18488b7b1031c0fcf348ab4c8b63184c8b6b104531f64c8b3b4d8b3f4d39"
    "fe0f8360000000488b03488b40104a8b34f08b5320e800000000498d4c24ff4821c849837cc500000f840b00000048ffc048"
    "21c8e9e9ffffff498d5601498954c50049ffc6e9b4ffffff488b42104a8d3ce0488d7708488b0a48ffc948890a4c29e1fcf3"
    "48a5c3b801000000e90200000031c0415f415e415d415c5bc3"
  ), [(24, 'rt_dict_find'), (63, 'rt_release'), (96, 'rt_release'), (172, 'rt_dict_hash')]),
}
# ---- END DICT_RT
# ---- BEGIN FILE_RT (generated by tools/build_float_rt.py from tools/file_rt.asm; do not edit by hand)
FILE_RT = {
  "rt_to_utf16": bytes.fromhex(
    "4885c00f8487000000488b084885c90f847b0000004881f9e80300000f876e000000488d70084c8d87d00700004c39c70f87"
    "5a0000008b064883c6043d000001000f822e0000002d0000010089c2c1e80a0500d800006689074883c70281e2ff03000081"
    "c200dc00006689174883c702e9070000006689074883c70248ffc90f85a8ffffff31c0668907b801000000c331c0c3"
  ),
  "rt_create": (bytes.fromhex(
    "554889e54881ec800800004883e4f0488955f84c8945f0488d7c2440e80000000085c00f8438000000488d4c2440488b55f8"
    "41b8030000004531c9488b45f0488944242048c74424288000000048c744243000000000ff1500000000e90700000048c7c0"
    "ffffffff4889ec5dc3"
  ), [(29, 'rt_to_utf16'), (88, 'CreateFileW')]),
  "rt_path_attrs": (bytes.fromhex(
    "554889e54881ec800800004883e4f0488d7c2440e80000000085c00f841b000000488d4c2440ff150000000083f8ff0f8407"
    "00000089c0e90700000048c7c0ffffffff4889ec5dc3"
  ), [(21, 'rt_to_utf16'), (40, 'GetFileAttributesW')]),
  "rt_file_exists": (bytes.fromhex(
    "e8000000004883f8ff0f95c00fb6c0c3"
  ), [(1, 'rt_path_attrs')]),
  "rt_is_file": (bytes.fromhex(
    "e8000000004883f8ff0f8409000000a8100f94c00fb6c0c331c0c3"
  ), [(1, 'rt_path_attrs')]),
  "rt_is_dir": (bytes.fromhex(
    "e8000000004883f8ff0f8409000000a8100f95c00fb6c0c331c0c3"
  ), [(1, 'rt_path_attrs')]),
  "rt_file_size": (bytes.fromhex(
    "554889e54881ec800800004883e4f0488d7c2440e80000000085c00f8448000000488d4c244031d24c8d842430080000ff15"
    "0000000085c00f842b000000f7842430080000100000000f851a0000008b84244c08000048c1e0208b8c24500800004809c8"
    "e90700000048c7c0ffffffff4889ec5dc3"
  ), [(21, 'rt_to_utf16'), (50, 'GetFileAttributesExW')]),
  "rt_file_mdate": (bytes.fromhex(
    "554889e54881ec800800004883e4f0488d7c2440e80000000085c00f84b6000000488d4c244031d24c8d842430080000ff15"
    "0000000085c00f8499000000488b8424440800004889842458080000488d8c2458080000488d542420ff150000000085c00f"
    "846e00000031c9488d5424204c8d442430ff150000000085c00f8454000000488d4c2430488d942460080000ff1500000000"
    "85c00f8439000000488b84245808000031d2b91027000048f7f1488b8424600800004801d0b90a00000031d248f7f148b900"
    "a0cb6801a0f0024801c8e90700000048c7c0ffffffff4889ec5dc3"
  ), [(21, 'rt_to_utf16'), (50, 'GetFileAttributesExW'), (93, 'FileTimeToSystemTime'), (119, 'SystemTimeToTzSpecificLocalTime'), (146, 'SystemTimeToFileTime')]),
  "rt_make_single_dir": (bytes.fromhex(
    "554889e54881ec800800004883e4f0488d7c2440e80000000085c00f841a000000488d4c244031d2ff150000000085c00f95"
    "c00fb6c0e90200000031c04889ec5dc3"
  ), [(21, 'rt_to_utf16'), (42, 'CreateDirectoryW')]),
  "rt_remove_dir": (bytes.fromhex(
    "554889e54881ec800800004883e4f0488d7c2440e80000000085c00f8418000000488d4c2440ff150000000085c00f95c00f"
    "b6c0e90200000031c04889ec5dc3"
  ), [(21, 'rt_to_utf16'), (40, 'RemoveDirectoryW')]),
  "rt_delete_file": (bytes.fromhex(
    "554889e54881ec800800004883e4f0488d7c2440e80000000085c00f8418000000488d4c2440ff150000000085c00f95c00f"
    "b6c0e90200000031c04889ec5dc3"
  ), [(21, 'rt_to_utf16'), (40, 'DeleteFileW')]),
  "rt_rename_file": (bytes.fromhex(
    "554889e54881ec601000004883e4f0488955f8488d7c2440e80000000085c00f8439000000488b45f8488dbc2440080000e8"
    "0000000085c00f8420000000488d4c2440488d942440080000ff150000000085c00f95c00fb6c0e90200000031c04889ec5d"
    "c3"
  ), [(25, 'rt_to_utf16'), (50, 'rt_to_utf16'), (77, 'MoveFileW')]),
  "rt_dir_open": (bytes.fromhex(
    "554889e54881ec800800004883e4f0488d7c2440e80000000085c00f84990000000fb747fe83f85c0f841200000083f82f0f"
    "840900000066c7075c004883c70266c7072a0066c747020000ff15000000004889c1ba0800000041b860020000ff15000000"
    "004885c00f844c000000488945f8488d4c2440488d5008ff1500000000488b55f84883f8ff0f841600000048890248c78258"
    "020000010000004889d0e917000000ff15000000004889c131d24c8b45f8ff150000000031c04889ec5dc3"
  ), [(21, 'rt_to_utf16'), (77, 'GetProcessHeap'), (97, 'HeapAlloc'), (125, 'FindFirstFileW'), (167, 'GetProcessHeap'), (182, 'HeapFree')]),
  "rt_utf16_to_str": (bytes.fromhex(
    "554889e54883ec404883e4f0488975f04531d24889f70fb70785c00f84730000004883c7023d800000000f82490000003d00"
    "0800000f82470000003d00d800000f82450000003d00dc00000f833a0000000fb71781fa00dc00000f822b00000081fa00e0"
    "00000f831f0000004883c7024983c204e99dffffff4983c201e994ffffff4983c202e98bffffff4983c203e982ffffff4d85"
    "d20f84390100004c8955e8498d4a08e8000000004c8b55e84c8910488945e0488d7808488b75f00fb70685c00f8405010000"
    "4883c6023d800000000f82980000003d000800000f82980000003d00d800000f82ae0000003d00dc00000f83a30000000fb7"
    "1681fa00dc00000f829400000081fa00e000000f83880000004883c6022d00d80000c1e00a81ea00dc000001d00500000100"
    "89c2c1ea1281caf0000000881789c2c1ea0c83e23f81ca8000000088570189c2c1ea0683e23f81ca8000000088570283e03f"
    "0d800000008847034883c704e94effffff88074883c701e943ffffff89c2c1ea0681cac0000000881783e03f0d8000000088"
    "47014883c702e922ffffff89c2c1ea0c81cae0000000881789c2c1ea0683e23f81ca8000000088570183e03f0d8000000088"
    "47024883c703e9f0feffff488b45e0e90200000031c04889ec5dc3"
  ), [(166, 'rt_alloc')]),
  "rt_getenv": (bytes.fromhex(
    "554889e54881ec800800004883e4f0488d7c2440e80000000085c00f8484000000488d4c244031d24531c0ff150000000085"
    "c00f846c00000089c0488945f8ff15000000004889c1ba080000004c8b45f849d1e0ff15000000004885c00f844200000048"
    "8945f0488d4c2440488b55f04c8b45f8ff1500000000488b75f0e800000000488945e8ff15000000004889c131d24c8b45f0"
    "ff1500000000488b45e8e90200000031c04889ec5dc3"
  ), [(21, 'rt_to_utf16'), (45, 'GetEnvironmentVariableW'), (65, 'GetProcessHeap'), (86, 'HeapAlloc'), (118, 'GetEnvironmentVariableW'), (127, 'rt_utf16_to_str'), (137, 'GetProcessHeap'), (152, 'HeapFree')]),
  "rt_dir_next": (bytes.fromhex(
    "554889e54881ec800000004883e4f0488945f84885c00f8498000000488b45f84883b858020000000f851a000000488b0848"
    "8d5008ff150000000085c00f844f000000e90b00000048c7805802000000000000488b45f8488d70340fb70683f82e0f8521"
    "0000000fb7460285c00f84a9ffffff83f82e0f850c0000000fb7460485c00f8494ffffffe800000000e924000000488b45f8"
    "488b08ff1500000000ff15000000004889c131d24c8b45f8ff150000000031c04889ec5dc3"
  ), [(55, 'FindNextFileW'), (137, 'rt_utf16_to_str'), (155, 'FindClose'), (161, 'GetProcessHeap'), (176, 'HeapFree')]),
  "rt_abspath": (bytes.fromhex(
    "554889e54881ec800800004883e4f0488d7c2440e80000000085c00f848a000000488d4c244031d24531c04531c9ff150000"
    "000085c00f846f00000089c0488945f8ff15000000004889c1ba080000004c8b45f849d1e0ff15000000004885c00f844500"
    "0000488945f0488d4c2440488b55f84c8b45f04531c9ff1500000000488b75f0e800000000488945e8ff15000000004889c1"
    "31d24c8b45f0ff1500000000488b45e8e90200000031c04889ec5dc3"
  ), [(21, 'rt_to_utf16'), (48, 'GetFullPathNameW'), (68, 'GetProcessHeap'), (89, 'HeapAlloc'), (124, 'GetFullPathNameW'), (133, 'rt_utf16_to_str'), (143, 'GetProcessHeap'), (158, 'HeapFree')]),
  "rt_change_dir": (bytes.fromhex(
    "554889e54881ec800800004883e4f0488d7c2440e80000000085c00f841d000000488d4c2440ff150000000085c00f840a00"
    "0000b801000000e90200000031c04889ec5dc3"
  ), [(21, 'rt_to_utf16'), (40, 'SetCurrentDirectoryW')]),
  "rt_exe_path": (bytes.fromhex(
    "554889e54883ec404883e4f0ff15000000004889c1ba0800000041b800000100ff15000000004885c00f8440000000488945"
    "f831c94889c241b8ff7f0000ff1500000000488b75f8e800000000488945f0ff15000000004889c131d24c8b45f8ff150000"
    "0000488b45f0e90200000031c04889ec5dc3"
  ), [(14, 'GetProcessHeap'), (34, 'HeapAlloc'), (64, 'GetModuleFileNameW'), (73, 'rt_utf16_to_str'), (83, 'GetProcessHeap'), (98, 'HeapFree')]),
  "rt_start": (bytes.fromhex(
    "31d2e900000000"
  ), [(3, 'rt_process')]),
  "rt_run": (bytes.fromhex(
    "ba01000000e900000000"
  ), [(6, 'rt_process')]),
  "rt_process": (bytes.fromhex(
    "554889e54881ec400100004883e4f0488945f8488955f048c745e80000000048c7c0ffffffff4885d20f850200000031c048"
    "8945e048837df8000f84bd010000ff15000000004889c1ba0800000041b800000100ff15000000004885c00f849a01000048"
    "8945e84889c74c8d80fcff0000488b75f8488b0e4883c6084c39c70f83630100008b064883c6043d000001000f8224000000"
    "2d0000010089c2c1e80a0500d800006689074883c70281e2ff03000081c200dc000089d06689074883c70248ffc90f85b2ff"
    "ffff488d7c246031c0b910000000f348abc744246068000000c784249c00000000010000b9f6ffffffff1500000000488984"
    "24b0000000b9f5ffffffff150000000048898424b8000000b9f4ffffffff150000000048898424c000000031c9488b55e845"
    "31c04531c948c74424200100000048c74424280000000048c74424300000000048c744243800000000488d44246048894424"
    "40488d8424c80000004889442448ff150000000085c00f846e00000048c745e00100000048837df0000f843f000000488b8c"
    "24c8000000baffffffffff1500000000c78424e000000000000000488b8c24c8000000488d9424e0000000ff15000000008b"
    "8424e0000000488945e0488b8c24c8000000ff1500000000488b8c24d0000000ff1500000000ff15000000004889c131d24c"
    "8b45e8ff1500000000488b45e04889ec5dc3"
  ), [(66, 'GetProcessHeap'), (86, 'HeapAlloc'), (243, 'GetStdHandle'), (262, 'GetStdHandle'), (281, 'GetStdHandle'), (366, 'CreateProcessW'), (412, 'WaitForSingleObject'), (445, 'GetExitCodeProcess'), (470, 'CloseHandle'), (484, 'CloseHandle'), (490, 'GetProcessHeap'), (505, 'HeapFree')]),
  "rt_con_title": (bytes.fromhex(
    "554889e54881ec800800004883e4f0488d7c244066c70700004885c00f8417000000488338000f840d000000e80000000085"
    "c00f8413000000488d4c2440ff150000000085c00f95c00fb6c04889ec5dc3"
  ), [(45, 'rt_to_utf16'), (64, 'SetConsoleTitleW')]),
  "rt_con_query": (bytes.fromhex(
    "554889e54883ec604883e4f0488945f8b9f5ffffffff15000000004889c1488d542430ff150000000085c00f847e00000048"
    "8b45f84883f8010f842f0000004883f8020f84360000004883f8030f843f0000004883f8040f84480000000fbf4424360fbf"
    "4c243c29c8e9480000000fbf4424340fbf4c243a29c8e9370000000fbf4424400fbf4c243c29c8ffc0e9240000000fbf4424"
    "3e0fbf4c243a29c8ffc0e9110000000fb7442438e90700000048c7c0ffffffff4889ec5dc3"
  ), [(23, 'GetStdHandle'), (37, 'GetConsoleScreenBufferInfo')]),
  "rt_con_set": (bytes.fromhex(
    "554889e54883ec604883e4f0488945f8b9f5ffffffff1500000000488945f048837df8000f8d15000000488b55f848f7d248"
    "89c1ff1500000000e9380000004889c1488d542430ff150000000085c00f8422000000488b45f889c2c1e8100fb74c243c01"
    "c8c1e0100fb7d209c2488b4df0ff150000000085c00f95c00fb6c04889ec5dc3"
  ), [(23, 'GetStdHandle'), (54, 'SetConsoleTextAttribute'), (73, 'GetConsoleScreenBufferInfo'), (115, 'SetConsoleCursorPosition')]),
  "rt_con_clear": (bytes.fromhex(
    "554889e54883ec704883e4f0b9f5ffffffff1500000000488945f84889c1488d542430ff150000000085c00f847b0000000f"
    "bf4424400fbf4c243c29c8ffc00fbf5424300fafc28945f00fb744243cc1e0108945e8488b4df8ba20000000448b45f0448b"
    "4de8488d45e04889442420ff1500000000488b4df80fb7542438448b45f0448b4de8488d45e04889442420ff150000000048"
    "8b4df88b55e8ff1500000000b801000000e90200000031c04889ec5dc3"
  ), [(19, 'GetStdHandle'), (37, 'GetConsoleScreenBufferInfo'), (113, 'FillConsoleOutputCharacterW'), (145, 'FillConsoleOutputAttribute'), (158, 'SetConsoleCursorPosition')]),
  "rt_sleep": (bytes.fromhex(
    "554889e54883e4f04883ec2031c94885c00f8811000000b9feffffff4839c80f87030000004889c1ff150000000031c04889"
    "ec5dc3"
  ), [(42, 'Sleep')]),
  "rt_getch": (bytes.fromhex(
    "ba01000000e900000000"
  ), [(6, 'rt_key')]),
  "rt_kbhit": (bytes.fromhex(
    "31d2e900000000"
  ), [(3, 'rt_key')]),
  "rt_key": (bytes.fromhex(
    "554889e54881ec800000004883e4f0488955e0b9f6ffffffff1500000000488945f84889c1488d55f0ff150000000085c00f"
    "8473010000488b4df8488d55c841b8010000004c8d4de848c745e80000000048837de0000f840b000000ff1500000000e906"
    "000000ff150000000085c00f8497010000837de8000f848d01000066837dc8010f85f00000000fb745d60fb755d2837dcc00"
    "0f851100000083fa120f85d500000085c00f84cd00000085c00f846b0000008945b889c181e100fc000081f900d800000f85"
    "a000000048837de0000f8495000000488b4df8488d55c841b8010000004c8d4de8ff150000000085c00f847500000066837d"
    "c8010f85d5ffffff837dcc000f84cbffffff0fb745d685c00f84bfffffff8945bae94c000000488d35ec0000000fb60685c0"
    "0f84480000004883c60139d00f84140000000fb6064883c60185c00f85f1ffffffe9d5ffffff488d7db80fb6066689074883"
    "c6014883c70285c00f85eaffffff488d75b8e800000000e99400000048837de0000f85b2feffff488b4df8488d55c841b801"
    "0000004c8d4de8ff150000000085c00f8467000000e98dfeffff48837de0000f8457000000488b4df8488d55c841b8010000"
    "004c8d4de848c745e80000000048c744242000000000ff150000000085c00f8426000000837de8000f841c000000b9100000"
    "00e80000000048c700010000008a55c8885008e90200000031c04889ec5dc3256c6566740026757000277269676874002864"
    "6f776e0024686f6d650023656e6400217067757000227067646e002d696e73002e64656c0070663100716632007266330073"
    "663400746635007566360076663700776638007866390079663130007a663131007b6631320000"
  ), [(26, 'GetStdHandle'), (43, 'GetConsoleMode'), (94, 'ReadConsoleInputW'), (105, 'PeekConsoleInputW'), (235, 'ReadConsoleInputW'), (369, 'rt_utf16_to_str'), (409, 'ReadConsoleInputW'), (474, 'ReadFile'), (502, 'rt_alloc')]),
}
# ---- END FILE_RT


class CodeGen(Resolver):
  def __init__(self, gscope, strings, byte_strings, text_strings, fn_globals, types, env, init, console=False):
    self.console = console
    self.init_any = getattr(gscope, "init_any", CHECK_INIT)           # is the init check on anywhere (see the pragmas): then the variables keep their hidden flags
    self.check_reads = init.check_reads if self.init_any else set()  # reads that check the hidden flag of a variable
    self.flagged = init.flagged if self.init_any else set()          # variables that have a hidden flag
    self.uninit_stubs = {}
    self.types = types                  # id(expression node) -> Ty, from the Checker
    self.env = env                      # variable key -> Ty, from the Checker (the kinds of the variables: which ones hold objects)
    self.exit_label = None              # where `return` jumps to in the function being generated
    self.a = Asm()
    self.g = gscope
    self.scope = gscope
    self.strings = strings
    self.strings_b = byte_strings
    self.strings_t = text_strings
    self.fn_globals = fn_globals
    self.loops = []
    self.queue = []                     # functions still to be generated

  # -- analysis: which variables are captured by nested functions?
  def capture(self, name, sc, line, mode=None):
    r = self.lookup(name, sc, line, mode)
    if r[0] == "f":
      owner = r[1]
      owner.boxed.add(name)
      x = sc
      while x is not owner:                           # every function in between passes the box on
        x.free.setdefault((owner, name), len(x.free))
        x = x.parent

  def analyze(self, stmts, sc):
    for s in stmts:
      k = s[0]
      if k == "assign":
        self.a_expr(s[2], sc)
        self.capture(s[1], sc, s[3], s[4])
      elif k == "cpush":
        self.a_expr(s[1], sc)
      elif k == "print":
        for kind, v in s[1]:
          if kind == "expr":
            self.a_expr(v, sc)
        if s[5] is not None:
          self.a_expr(s[5][1], sc)
      elif k == "if":
        self.a_expr(s[1], sc)
        self.analyze(s[2], sc)
        self.analyze(s[3], sc)
      elif k == "while":
        self.a_expr(s[1], sc)
        self.analyze(s[2], sc)
      elif k == "loop":
        self.analyze(s[1], sc)
        if s[2] is not None:
          self.a_expr(s[2], sc)
        self.analyze(s[3], sc)
        self.analyze(s[4], sc)
      elif k in ("take", "put"):
        self.analyze([s[1]], sc)
      elif k in ("exit", "exprstmt", "delete"):
        self.a_expr(s[1], sc)
      elif k == "return":
        if s[1] is not None:
          self.a_expr(s[1], sc)
      elif k == "block":
        self.analyze(s[1], sc)
      elif k == "fn":
        self.analyze(s[1].body, s[1])

  def a_expr(self, e, sc):
    k = e[0]
    if k == "var":
      self.capture(e[1], sc, e[2], e[3])
    elif k == "call":
      self.a_expr(e[1], sc)
      for arg in e[2]:
        self.a_expr(arg, sc)
    elif k == "bin":
      self.a_expr(e[2], sc)
      self.a_expr(e[3], sc)
    elif k in ("and", "or", "elvis"):
      self.a_expr(e[1], sc)
      self.a_expr(e[2], sc)
    elif k == "cmp":
      for x in e[2]:
        self.a_expr(x, sc)
    elif k == "cond":
      for x in e[1:]:
        self.a_expr(x, sc)
    elif k in ("pos", "neg", "mkset", "not", "bnot", "rand", "abs", "prime", "scatter", "sqrt", "cbrt", "lo", "hi", "first", "size", "asint", "fnaddr", "oread", "owrite", "oappend", "pfloat", "fround", "amp", "ifloor", "iceil", "sblank", "tblank"):
      self.a_expr(e[1], sc)
    elif k in ("tuple", "alit"):
      for x in e[1]:
        self.a_expr(x, sc)
    elif k in ("index", "reshape", "aeq", "entry", "in", "mkdict", "code", "sadd", "sdel"):
      self.a_expr(e[1], sc)
      self.a_expr(e[2], sc)
    elif k == "dlit":
      for key, val in e[1]:
        self.a_expr(key, sc)
        self.a_expr(val, sc)
    elif k == "dget":
      for x in e[1:4]:
        self.a_expr(x, sc)
    elif k == "fold":
      self.analyze(e[1], sc)
      self.analyze(e[2], sc)
      self.a_expr(e[3], sc)
    elif k == "comp":
      self.analyze(e[1], sc)
      if e[2] is not None:
        self.a_expr(e[2], sc)
      self.analyze(e[3], sc)
    elif k in ("slice", "sstore"):
      for x in (e[1:4] if k == "slice" else e[1:5]):
        if x is not None:
          self.a_expr(x, sc)
    elif k == "range":
      for x in e[1:3]:
        if x is not None:
          self.a_expr(x, sc)
    elif k in ("istore", "spatch"):
      for x in e[1:4]:
        self.a_expr(x, sc)
    elif k in ("field", "takefield"):
      self.a_expr(e[1], sc)
    elif k == "setfield":
      self.a_expr(e[1], sc)
      self.a_expr(e[3], sc)
    elif k == "new":
      for x in e[2]:
        self.a_expr(x, sc)
    elif k == "fnlit":
      self.analyze(e[1].body, e[1])

  # -- variable access
  def free_box(self, owner, name):                         # rdx = box pointer of a captured variable
    a, i = self.a, self.scope.free[(owner, name)]
    a.emit(0x48, 0x8B, 0x55, 0x10)                       # mov rdx,[rbp+16]   (closure)
    a.emit(0x48, 0x8B, 0x92, struct.pack("<i", 16 + 8 * i))   # mov rdx,[rdx+16+8i]

  # -- hidden "assigned" flags of the variables that InitCheck could not prove assigned at every read
  def key_of(self,r):
    return ("g",r[1]) if r[0] == "g" else (r[1],r[2])

  def alloc_flags(self):
    for key in sorted(self.flagged,key=lambda k: ("" if k[0] == "g" else k[0].label,k[1])):
      name = key[1]
      if key[0] == "g":                                  # a global: one more data slot
        self.g.slots["?init:" + name] = len(self.g.slots)
      elif name not in key[0].boxed:                     # a local: one more frame slot (a captured variable keeps its flag in its box)
        key[0].nlocals += 1
        key[0].slots["?init:" + name] = -8 * key[0].nlocals

  def stub_label(self,name):                             # where a failed check jumps to
    if name not in self.uninit_stubs:
      self.strings.append(f"runtime error: variable '{name}' is not initialized\n".encode())
      self.uninit_stubs[name] = (self.a.new_label("uninit"),len(self.strings) - 1)
    return self.uninit_stubs[name][0]

  def emit_uninit_stubs(self):
    a = self.a
    for name,(label,idx) in self.uninit_stubs.items():
      a.label(label)
      a.rip([0x48,0x8D,0x0D],f"str:{idx}")               # lea rcx,[message]
      a.emit(0xBA,struct.pack("<I",len(self.strings[idx])))   # mov edx,length
      a.call("rt_print_str")
      a.emit(0xB9,1,0,0,0)                               # mov ecx,1
      self.exit_process()

  def flag_test(self,name):                              # rax = the flag
    a = self.a
    a.emit(0x48,0x85,0xC0)                               # test rax,rax
    a.jcc(4,self.stub_label(name))                       # jz: the variable was never assigned

  def var_load(self, name, line, mode=None, check=False):
    a, sc = self.a, self.scope
    r = self.lookup(name,sc,line,mode)
    check = check and self.scope.flags["i"]
    if r[0] == "g":
      if check:
        a.rip([0x48,0x8B,0x05],"var:?init:" + name)      # mov rax,[flag]
        self.flag_test(name)
      a.rip([0x48,0x8B,0x05],"var:" + name)              # mov rax,[var]
    elif r[0] == "l":
      off = sc.slots[name]
      if name in sc.boxed:
        a.emit(0x48,0x8B,0x95,struct.pack("<i",off))     # mov rdx,[rbp+off]  (box)
        if check:
          a.emit(0x48,0x8B,0x42,0x08)                    # mov rax,[rdx+8]    (flag)
          self.flag_test(name)
        a.emit(0x48,0x8B,0x02)                           # mov rax,[rdx]
      else:
        if check:
          a.emit(0x48,0x8B,0x85,struct.pack("<i",sc.slots["?init:" + name]))   # mov rax,[rbp+flag]
          self.flag_test(name)
        a.emit(0x48,0x8B,0x85,struct.pack("<i",off))     # mov rax,[rbp+off]
    else:
      self.free_box(r[1],name)
      if check:
        a.emit(0x48,0x8B,0x42,0x08)                      # mov rax,[rdx+8]    (flag)
        self.flag_test(name)
      a.emit(0x48,0x8B,0x02)                             # mov rax,[rdx]

  def append_string(self, s, v):
    """s = s + x (s += x) of a str or a text: in place when only the variable holds the string, else a new one as for any +"""
    a, kind = self.a, self.tk(v)
    self.expr(v[2])
    a.emit(0x50)                                         # push rax   (left)
    self.expr(v[3])
    a.emit(0x50)                                         # push rax   (right)
    slow, done = a.new_label("append_new"), a.new_label("append_done")
    self.var_load(s[1], s[3], s[4], False)
    a.emit(0x48, 0x3B, 0x44, 0x24, 0x08)                 # cmp rax,[rsp+8]   (computing x may have changed s)
    a.jcc(5, slow)
    a.emit(0x48, 0x85, 0xC0)                             # test rax,rax
    a.jcc(4, slow)
    a.emit(0x48, 0x83, 0x78, 0xF8, 0x10)                 # cmp qword [rax-8],16   (two holders: the variable and `left`)
    a.jcc(5, slow)
    a.emit(0x48, 0x8B, 0x14, 0x24)                       # mov rdx,[rsp]
    a.emit(0x41, 0xB8, struct.pack("<I", 4 if kind == "text" else 1))   # mov r8d,size
    a.call("rt_sm_append")
    a.emit(0x48, 0x83, 0x68, 0xF8, 0x08)                 # sub qword [rax-8],8   (`left` is gone)
    self.var_store(s[1], s[3], s[4], None)               # (it may have moved: stored without a release)
    self.release_slot(0)
    a.emit(0x48, 0x83, 0xC4, 0x10)                       # add rsp,16
    a.jmp(done)
    a.label(slow)
    a.emit(0x48, 0x8B, 0x0C, 0x24)                       # mov rcx,[rsp]
    a.emit(0x48, 0x8B, 0x44, 0x24, 0x08)                 # mov rax,[rsp+8]
    a.call("rt_textcat" if kind == "text" else "rt_strcat")
    a.emit(0x50)                                         # push rax
    self.release_slot(8)
    self.release_slot(16)
    a.emit(0x58)                                         # pop rax
    a.emit(0x48, 0x83, 0xC4, 0x10)                       # add rsp,16
    self.var_store(s[1], s[3], s[4], kind)
    a.label(done)

  def var_store(self, name, line, mode=None, kind=None):   # value in rax (an owned reference when kind is an object kind)
    a, sc = self.a, self.scope
    if kind in PTR_KINDS:                                  # the variable gives up its old value: release it (0 if never assigned)
      a.emit(0x50)                                         # push rax   (the new value)
      self.var_load(name, line, mode, False)
      self.release()
      a.emit(0x58)                                         # pop rax
    r = self.lookup(name,sc,line,mode)
    flag = self.init_any and self.key_of(r) in self.flagged
    if r[0] == "g":
      a.rip([0x48,0x89,0x05],"var:" + name)              # mov [var],rax
      if flag:
        a.emit(0xB9,1,0,0,0)                             # mov ecx,1
        a.rip([0x48,0x89,0x0D],"var:?init:" + name)      # mov [flag],rcx
    elif r[0] == "l":
      off = sc.slots[name]
      if name in sc.boxed:
        a.emit(0x48,0x8B,0x95,struct.pack("<i",off))     # mov rdx,[rbp+off]
        a.emit(0x48,0x89,0x02)                           # mov [rdx],rax
        if flag:
          a.emit(0x48,0xC7,0x42,0x08,struct.pack("<I",1))   # mov qword [rdx+8],1
      else:
        a.emit(0x48,0x89,0x85,struct.pack("<i",off))     # mov [rbp+off],rax
        if flag:
          a.emit(0x48,0xC7,0x85,struct.pack("<i",sc.slots["?init:" + name]),struct.pack("<I",1))   # mov qword [rbp+flag],1
    else:
      self.free_box(r[1],name)
      a.emit(0x48,0x89,0x02)                             # mov [rdx],rax
      if flag:
        a.emit(0x48,0xC7,0x42,0x08,struct.pack("<I",1))  # mov qword [rdx+8],1

  # -- closures and functions
  def make_closure(self, f):
    """rax = pointer to a closure object [code, nparams, captured box pointers...]"""
    a, P = self.a, self.scope
    if not f.queued:
      f.queued = True
      self.queue.append(f)
    n = len(f.params)
    a.emit(0x48, 0x8D, 0x05)                             # lea rax,[rip+function]
    a._ref(f.label)
    if not f.free:                                       # nothing captured: one static object
      sym = "clo:" + f.label
      if sym not in a.static_closures:
        a.static_closures.append(sym)
      a.rip([0x48, 0x8D, 0x15], sym)                   # lea rdx,[closure]
      a.emit(0x48, 0x89, 0x02)                         # mov [rdx],rax
      a.emit(0x48, 0xC7, 0x42, 0x08, struct.pack("<I", n))   # mov qword [rdx+8],n
      a.emit(0x48, 0x89, 0xD0)                         # mov rax,rdx
      return
    a.emit(0xB9, struct.pack("<I", 16 + 8 * len(f.free)))      # mov ecx,size
    a.call("rt_alloc")                                   # rax = zeroed heap block (clobbers rcx,rdx,...)
    a.emit(0x48, 0x8D, 0x15)                             # lea rdx,[rip+function]
    a._ref(f.label)
    a.emit(0x48, 0x89, 0x10)                             # mov [rax],rdx
    a.emit(0x48, 0xC7, 0x40, 0xF8, struct.pack("<I", 8 | 1))   # mov qword [rax-8],8|1   (count 1, kind 1: closure)
    a.emit(0x48, 0xC7, 0x40, 0x08, struct.pack("<I", len(f.free)))   # mov qword [rax+8],number of boxes   (rt_free_obj releases them)
    for (owner, name), i in sorted(f.free.items(), key=lambda kv: kv[1]):
      if owner is P:
        a.emit(0x48, 0x8B, 0x95, struct.pack("<i", P.slots[name]))   # mov rdx,[rbp+off] (box)
      else:
        self.free_box(owner, name)                   # box received by P's own closure
      a.emit(0x48, 0x89, 0x90, struct.pack("<i", 16 + 8 * i))   # mov [rax+16+8i],rdx
      a.emit(0x48, 0x83, 0x42, 0xF8, 0x08)             # add qword [rdx-8],8   (the closure holds one reference of the box)

  def hoist(self, sc):
    """create the closures of all `fn name` definitions of a scope on entry"""
    for f in sc.named_fns:
      self.make_closure(f)
      self.var_store(f.name, 0, None, "fn")

  def epilogue(self):
    n = len(self.scope.params)
    self.a.emit(0x48, 0x89, 0xEC, 0x5D, 0xC2, struct.pack("<H", 8 * (n + 1)))  # leave; ret 8*(n+1)

  def gen_function(self, f):
    a = self.a
    self.scope, self.loops = f, []
    a.label(f.label)
    self.exit_label = a.new_label("fn_exit")
    a.emit(0x55, 0x48, 0x89, 0xE5)                       # push rbp; mov rbp,rsp
    for _ in range(f.nlocals):
      a.emit(0x6A, 0x00)                               # push 0  (zeroed local)
    for name, off in f.slots.items():                    # move captured variables into heap boxes
      if name in f.boxed:
        a.emit(0xB9, struct.pack("<I", 16 if (f, name) in self.flagged else 8))
        a.call("rt_alloc")
        a.emit(0x48, 0xC7, 0x40, 0xF8, struct.pack("<I", 8 | (3 if self.var_kind(f, name) in PTR_KINDS else 2)))   # header: kind 3 = box of an object, 2 = box of a plain value
        if name in f.params:
          a.emit(0x48, 0x8B, 0x95, struct.pack("<i", off))   # mov rdx,[rbp+off]
          a.emit(0x48, 0x89, 0x10)                           # mov [rax],rdx
        a.emit(0x48, 0x89, 0x85, struct.pack("<i", off))       # mov [rbp+off],rax
    self.hoist(f)
    self.stmts(f.body)
    a.emit(0x31, 0xC0)                                   # xor eax,eax  (default result 0)
    a.label(self.exit_label)                             # every `return` comes here with the (owned) result in rax
    a.emit(0x50)                                         # push rax
    for name, off in f.slots.items():                    # release everything the frame owns: boxes, parameters and locals that hold objects
      if name.startswith("?init:"):
        continue
      if name in f.boxed or self.var_kind(f, name) in PTR_KINDS:
        a.emit(0x48, 0x8B, 0x85, struct.pack("<i", off))   # mov rax,[rbp+off]
        self.release()
    a.emit(0x48, 0x8B, 0x45, 0x10)                       # mov rax,[rbp+16]   (the closure that was called)
    self.release()
    a.emit(0x58)                                         # pop rax
    self.epilogue()

  # -- types in the generated code: values are always 64 bits; a float is the bit pattern of a double
  def field_kind(self, decl, i):
    return code_kind(prune(decl.types[i]).kind)

  def record_layout(self, decl):
    """-> (the offset of each field, the number of objects): the objects first, those that are records last (the last one is released without
    recursion, see rt_free_obj, so a long list does not need a deep stack)"""
    def rank(i):
      return 2 if self.field_kind(decl, i) not in PTR_KINDS else 1 if prune(decl.types[i]).kind == "record" else 0
    order = sorted(range(len(decl.fields)), key=rank)
    off = [0] * len(order)
    for pos, i in enumerate(order):
      off[i] = 16 + 8 * pos
    return off, sum(rank(i) < 2 for i in order)

  def tk(self, e):
    """'int', 'float', 'str', 'text' or 'fn' (a type that was never determined counts as int)"""
    return code_kind(prune(self.types.get(id(e), INT)).kind)

  def var_kind(self, owner, name):
    """the kind of a variable (see tk) from the type the Checker found"""
    return code_kind(prune(self.env.get((owner, name), INT)).kind)

  def new_array(self, n, objects):
    """rax = a new array of n items (n is known at compile time): the length and capacity are n, the items are inside; clobbers rcx, rdx"""
    a = self.a
    a.emit(0xB9, struct.pack("<I", 24 + 8 * n))          # mov ecx,24+8n
    a.call("rt_alloc")
    a.emit(0x48, 0xC7, 0x40, 0xF8, struct.pack("<I", 8 | (5 if objects else 4)))   # mov qword [rax-8],count 1 | kind (4 plain items, 5 objects)
    a.emit(0x48, 0xC7, 0x00, struct.pack("<I", n))       # mov qword [rax],n       length
    a.emit(0x48, 0xC7, 0x40, 0x08, struct.pack("<I", n)) # mov qword [rax+8],n     capacity (in items)
    a.emit(0x48, 0x8D, 0x50, 0x18)                       # lea rdx,[rax+24]
    a.emit(0x48, 0x89, 0x50, 0x10)                       # mov [rax+16],rdx        data pointer: the items inside

  def new_array_n(self, objects):
    """rcx = n (at run time, 0 .. 2^40): rax = a new array of length n; the items are not set; clobbers rcx, rdx"""
    a = self.a
    a.emit(0x51)                                         # push rcx   (n)
    a.emit(0x48, 0x8D, 0x0C, 0xCD, struct.pack("<I", 24))   # lea rcx,[rcx*8+24]
    a.call("rt_alloc")
    a.emit(0x59)                                         # pop rcx
    a.emit(0x48, 0xC7, 0x40, 0xF8, struct.pack("<I", 8 | (5 if objects else 4)))   # mov qword [rax-8],8 | kind
    a.emit(0x48, 0x89, 0x08)                             # mov [rax],rcx
    a.emit(0x48, 0x89, 0x48, 0x08)                       # mov [rax+8],rcx
    a.emit(0x48, 0x8D, 0x50, 0x18)                       # lea rdx,[rax+24]
    a.emit(0x48, 0x89, 0x50, 0x10)                       # mov [rax+16],rdx

  def array_slot(self, off):
    """rcx = index, the array is at [rsp+off] (off None: it is in rax already): rax = the address of the item (negative index: from the end); out of range is a runtime error (CHECK_BOUNDS)"""
    a = self.a
    if off is not None:
      a.emit(0x48, 0x8B, 0x44, 0x24, off)                # mov rax,[rsp+off]
    if self.scope.flags["b"]:
      a.call("rt_arr_slot")
      a.emit(0x48, 0x85, 0xC0)                           # test rax,rax
      a.jcc(4, "rt_badindex")
    else:
      a.call("rt_arr_slot_nc")

  def len_of_slot(self, off):
    """rcx = the length of the array or string at [rsp+off] (0 if it is unset); clobbers rax"""
    a = self.a
    a.emit(0x48, 0x8B, 0x44, 0x24, off)                  # mov rax,[rsp+off]
    a.emit(0x31, 0xC9)                                   # xor ecx,ecx
    a.emit(0x48, 0x85, 0xC0)                             # test rax,rax
    a.emit(0x74, 0x03)                                   # jz +3
    a.emit(0x48, 0x8B, 0x08)                             # mov rcx,[rax]

  def incl_end(self):
    """rax = the end of a slice written with '...': the exclusive end (-1, the last item, is the end of the array)"""
    a = self.a
    a.emit(0x48, 0xFF, 0xC0)                             # inc rax
    a.emit(0x75, 0x0A)                                   # jnz +10
    a.emit(0x48, 0xB8, struct.pack("<q", (1 << 63) - 1)) # mov rax,the largest int

  def cow_array(self, base, objs):
    """the array of the variable `base` is changed: if someone else holds it, the variable gets its own copy first"""
    a = self.a
    self.var_load(base[1], base[2], base[3], id(base) in self.check_reads)   # rax = the array (not a new reference; 0 if never set)
    done = a.new_label("cow_done")
    a.emit(0x48, 0x85, 0xC0)                             # test rax,rax
    a.jcc(4, done)
    a.emit(0x48, 0x83, 0x78, 0xF8, 0x0F)                 # cmp qword [rax-8],15   (count 1 is 8 + kind; more references, or a constant array, is above)
    a.jcc(6, done)                                       # jbe: only this variable holds it: change it in place
    a.emit(0x50)                                         # push rax   (the old array)
    a.emit(0x48, 0x8B, 0x08)                             # mov rcx,[rax]
    self.new_array_n(objs)
    a.emit(0x48, 0x8B, 0x14, 0x24)                       # mov rdx,[rsp]
    a.emit(0x41, 0xB8, struct.pack("<I", 1 if objs else 0))   # mov r8d,objects
    a.call("rt_arr_fill")                                # the copy (rax)
    a.emit(0x48, 0x83, 0xC4, 0x08)                       # add rsp,8   (the variable still holds the old array: var_store releases it)
    self.var_store(base[1], base[2], base[3], "array")
    a.label(done)

  def put_items(self, base, val_is_array):
    """a[idx] = v: [rsp] = the value (an array of items, or one item), [rsp+8] = the array of indexes (both owned); both are released"""
    a = self.a
    objs = self.elem_kind(base) in PTR_KINDS
    if val_is_array:
      self.len_of_slot(0)                                # rcx = the length of the values
      a.emit(0x49, 0x89, 0xCA)                           # mov r10,rcx
      self.len_of_slot(8)                                # rcx = the count of indexes
      a.emit(0x49, 0x39, 0xCA)                           # cmp r10,rcx
      a.jcc(5, "rt_badlen")                              # jne
    self.cow_array(base, objs)
    self.var_load(base[1], base[2], base[3], False)      # rax = the array of the variable
    flags = (1 if objs else 0) | (2 if self.scope.flags["b"] else 0)
    if objs:
      a.emit(0x50)                                       # push rax   (the target)
      self.len_of_slot(16)                               # rcx = the count of indexes
      self.new_array_n(True)                             # rax = the array for the replaced items
      a.emit(0x50)                                       # push rax   (old)
      a.emit(0x49, 0x89, 0xC1)                           # mov r9,rax
      a.emit(0x48, 0x8B, 0x44, 0x24, 0x08)               # mov rax,[rsp+8]   (the target)
      a.emit(0x48, 0x8B, 0x74, 0x24, 0x18)               # mov rsi,[rsp+24]   (the indexes)
      a.emit(0x48, 0x8B, 0x54, 0x24, 0x10)               # mov rdx,[rsp+16]   (the value)
    else:
      a.emit(0x45, 0x31, 0xC9)                           # xor r9d,r9d
      a.emit(0x48, 0x8B, 0x74, 0x24, 0x08)               # mov rsi,[rsp+8]   (the indexes)
      a.emit(0x48, 0x8B, 0x14, 0x24)                     # mov rdx,[rsp]   (the value)
    a.emit(0x41, 0xBA, struct.pack("<I", 1 if val_is_array else 0))   # mov r10d,value is an array
    a.emit(0x41, 0xB8, struct.pack("<I", flags))         # mov r8d,flags
    a.call("rt_arr_put")
    a.emit(0x85, 0xC0)                                   # test eax,eax
    a.jcc(5, "rt_badindex")                              # jne
    if objs:
      a.emit(0x58)                                       # pop rax   (old)
      self.release()                                     # the replaced items
      a.emit(0x48, 0x83, 0xC4, 0x08)                     # add rsp,8   (the target)
    if val_is_array or objs:
      self.release_slot(0)                               # the value
    self.release_slot(8)                                 # the indexes
    a.emit(0x48, 0x83, 0xC4, 0x10)                       # add rsp,16

  def delete(self, e, fresh=False):
    """delete a[i], a[idx], a[i..j], d[k] (e is the index or slice node): the array or dictionary of the variable is changed in place
    (a shared one is copied first), the items after the deleted ones move down"""
    a = self.a
    base = e[1]
    check = id(base) in self.check_reads
    if fresh and self.tk(base) == "array":              # /a[]: the old array is released (a[..] keeps its memory)
      self.new_array(0, self.elem_kind(base) in PTR_KINDS)
      self.var_store(base[1], base[2], base[3], "array")
      return
    if self.tk(base) == "dict" and e[0] == "slice":       # /d[..] /s[..]: a new empty one
      kk, vk = self.dict_kinds(base)
      a.emit(0xB9, struct.pack("<I", kk))                # mov ecx,key kind
      a.emit(0xBA, struct.pack("<I", 1 if vk in PTR_KINDS else 0))   # mov edx,values are objects
      a.call("rt_dict_new")
      self.var_store(base[1], base[2], base[3], "dict")
      return
    if self.tk(base) == "dict":
      self.expr(e[2])
      a.emit(0x50)                                       # push rax   (the key)
      self.cow_dict(base)
      self.var_load(base[1], base[2], base[3], check)    # rax = the dictionary of the variable
      a.emit(0x48, 0x89, 0xC7)                           # mov rdi,rax
      a.emit(0x48, 0x8B, 0x34, 0x24)                     # mov rsi,[rsp]   (the key)
      a.call("rt_dict_del")
      a.emit(0x85, 0xC0)                                 # test eax,eax
      a.jcc(4, "rt_nokey")
      if self.tk(e[2]) in PTR_KINDS:
        self.release_slot(0)
      a.emit(0x48, 0x83, 0xC4, 0x08)                     # add rsp,8
      return
    objs = self.elem_kind(base) in PTR_KINDS
    objects = struct.pack("<I", 1 if objs else 0)
    if e[0] == "slice":
      for x in (e[2], e[3]):
        if x is not None:
          self.expr(x)
        else:
          a.emit(0x31, 0xC0)                             # xor eax,eax
        a.emit(0x50)                                     # push lo, push hi
      self.var_load(base[1], base[2], base[3], check)
      a.emit(0x48, 0x85, 0xC0, 0x74, 0x03, 0x48, 0x8B, 0x00)   # test rax,rax; jz +3; mov rax,[rax]   (the length)
      a.emit(0x48, 0x8B, 0x4C, 0x24, 0x08)               # mov rcx,[rsp+8]   (lo)
      a.emit(0x48, 0x8B, 0x14, 0x24)                     # mov rdx,[rsp]   (hi)
      a.emit(0x41, 0xB8, struct.pack("<I", (1 if e[3] is None else 0) | (2 if e[5] else 0)))   # mov r8d,flags
      a.call("rt_slice_wr")                              # rcx = start, rax = count (the bounds of a slice assignment)
      a.emit(0x45, 0x85, 0xC9)                           # test r9d,r9d
      a.jcc(5, "rt_badslice")
      a.emit(0x48, 0x83, 0xC4, 0x10)                     # add rsp,16
      a.emit(0x51, 0x50)                                 # push rcx (start), push rax (count)
      self.cow_array(base, objs)
      self.var_load(base[1], base[2], base[3], False)
      a.emit(0x5A, 0x59)                                 # pop rdx, pop rcx
      a.emit(0x48, 0x01, 0xCA)                           # add rdx,rcx   (end)
      a.emit(0x41, 0xB8, objects)                        # mov r8d,objects
      a.call("rt_del_range")
      return
    self.expr(e[2])
    a.emit(0x50)                                         # push rax   (the index, or the array of indexes)
    self.cow_array(base, objs)
    if self.tk(e[2]) == "array":
      self.var_load(base[1], base[2], base[3], check)
      a.emit(0x31, 0xC9, 0x48, 0x85, 0xC0, 0x74, 0x03, 0x48, 0x8B, 0x08)   # xor ecx,ecx; test rax,rax; jz +3; mov rcx,[rax]
      self.new_array_n(False)                            # rax = the marks, one for each item (zeros)
      a.emit(0x50)                                       # push rax
      self.var_load(base[1], base[2], base[3], False)    # rax = the array
      a.emit(0x48, 0x8B, 0x14, 0x24)                     # mov rdx,[rsp]   (the marks)
      a.emit(0x48, 0x8B, 0x74, 0x24, 0x08)               # mov rsi,[rsp+8]   (the indexes)
      a.emit(0x41, 0xB8, struct.pack("<I", (1 if objs else 0) | (2 if self.scope.flags["b"] else 0)))   # mov r8d,flags
      a.call("rt_del_many")
      a.emit(0x85, 0xC0)                                 # test eax,eax
      a.jcc(5, "rt_badindex")
      self.release_slot(0)                               # the marks
      self.release_slot(8)                               # the indexes
      a.emit(0x48, 0x83, 0xC4, 0x10)                     # add rsp,16
      return
    self.var_load(base[1], base[2], base[3], check)      # rax = the array
    a.emit(0x59)                                         # pop rcx   (the index)
    a.emit(0x31, 0xD2, 0x48, 0x85, 0xC0, 0x74, 0x03, 0x48, 0x8B, 0x10)   # xor edx,edx; test rax,rax; jz +3; mov rdx,[rax]   (the length)
    a.emit(0x48, 0x85, 0xC9, 0x79, 0x03, 0x48, 0x01, 0xD1)   # test rcx,rcx; jns +3; add rcx,rdx   (negative: from the end)
    a.emit(0x48, 0x39, 0xD1)                             # cmp rcx,rdx
    done = a.new_label("del_done")
    a.jcc(3, "rt_badindex" if self.scope.flags["b"] else done)   # jae: not an index of the array
    a.emit(0x48, 0x8D, 0x51, 0x01)                       # lea rdx,[rcx+1]
    a.emit(0x41, 0xB8, objects)                          # mov r8d,objects
    a.call("rt_del_range")
    a.label(done)

  def is_items(self, base, value):
    """a[idx] = v: is v an array of items (else one item for all)"""
    tv = prune(self.types[id(value)])
    return tv.kind == "array" and type_rank(tv) >= type_rank(self.types[id(base)])

  def item_address(self, cont, off):
    """rax = the address of the item of the array / dictionary of the variable `cont`; the index or key is at [rsp+off]"""
    a = self.a
    self.var_load(cont[1], cont[2], cont[3], id(cont) in self.check_reads)
    if self.tk(cont) == "dict":
      a.emit(0x48, 0x89, 0xC7)                           # mov rdi,rax
      a.emit(0x48, 0x8B, 0x74, 0x24, off)                # mov rsi,[rsp+off]
      a.call("rt_dict_find")
      a.emit(0x48, 0x85, 0xC0)                           # test rax,rax
      a.jcc(8, "rt_nokey")                               # js
      a.emit(0x50)                                       # push rax   (the number of the entry)
      self.var_load(cont[1], cont[2], cont[3], False)
      a.emit(0x59)                                       # pop rcx
      a.emit(0x48, 0x8B, 0x40, 0x08)                     # mov rax,[rax+8]   (the values)
      a.emit(0x48, 0x8B, 0x40, 0x10)                     # mov rax,[rax+16]
      a.emit(0x48, 0x8D, 0x04, 0xC8)                     # lea rax,[rax+rcx*8]
    else:
      a.emit(0x48, 0x8B, 0x4C, 0x24, off)                # mov rcx,[rsp+off]
      self.array_slot(None)

  def own_copy(self, cont, kind):
    if self.tk(cont) == "dict":
      self.cow_dict(cont)
    else:
      self.cow_array(cont, kind in PTR_KINDS)

  def take(self, st):
    """h = m[i], moved: the item of the array stays empty until the `put`"""
    a = self.a
    _, name, node, line, mode = st
    cont, index, kind = node[1], node[2], self.tk(node)
    self.expr(index)
    a.emit(0x50)                                         # push rax
    self.own_copy(cont, kind)
    self.item_address(cont, 0)
    a.emit(0x48, 0x89, 0xC2, 0x48, 0x8B, 0x02)           # mov rdx,rax; mov rax,[rdx]
    if kind in PTR_KINDS:
      a.emit(0x48, 0xC7, 0x02, 0, 0, 0, 0)               # mov qword [rdx],0
    self.var_store(name, line, mode, kind)
    if self.tk(index) in PTR_KINDS:
      self.release_slot(0)
    a.emit(0x48, 0x83, 0xC4, 0x08)                       # add rsp,8

  def put(self, st):
    """m[i] = h or r.f = h, moved back: h is empty after it (else the next change of the item or the field would copy it)"""
    a = self.a
    if st[0] == "setfield":
      h = st[3]
      self.expr(st)
      a.emit(0x31, 0xC0)                                 # xor eax,eax
      self.var_store(h[1], h[2], h[3], self.tk(h))
      return
    _, cont, index, h, line = st
    kind = self.tk(h)
    self.expr(index)
    a.emit(0x50)                                         # push rax
    self.expr(h)                                         # (one more reference)
    a.emit(0x50)                                         # push rax
    self.own_copy(cont, kind)
    self.item_address(cont, 8)
    a.emit(0x59)                                         # pop rcx
    a.emit(0x48, 0x89, 0x08)                             # mov [rax],rcx
    a.emit(0x31, 0xC0)                                   # xor eax,eax
    self.var_store(h[1], h[2], h[3], kind)               # h gives up its reference
    if self.tk(index) in PTR_KINDS:
      self.release_slot(0)
    a.emit(0x48, 0x83, 0xC4, 0x08)                       # add rsp,8

  def zero_key(self, e):
    """rax = an item of a set: the float -0.0 becomes 0.0 (they are equal)"""
    if self.tk(e) == "float":
      self.a.emit(0x48, 0x89, 0xC1, 0x48, 0x01, 0xC9, 0x75, 0x02, 0x31, 0xC0)   # mov rcx,rax; add rcx,rcx; jnz +2; xor eax,eax

  def elem_kind(self, e):
    t = prune(self.types.get(id(e), INT))
    if t.kind != "array":
      return "int"
    return code_kind(prune(t.params[0]).kind)

  def round_rax(self, mode):
    """rax = a float: rax = the float rounded: 'near' (the nearest whole number, a tie to the even one; ROUND_HALF_UP: a tie up), 'floor' or 'ceil'"""
    a = self.a
    a.emit(0x66, 0x48, 0x0F, 0x6E, 0xC0)                 # movq xmm0,rax
    if mode == "near" and self.scope.flags["r"]:                 # floor(x), plus 1 when x - floor(x) >= 0.5
      a.emit(0x66, 0x0F, 0x3A, 0x0B, 0xC8, 0x09)         # roundsd xmm1,xmm0,9    xmm1 = floor(x)
      a.emit(0x66, 0x0F, 0x28, 0xD1)                     # movapd xmm2,xmm1
      a.emit(0xF2, 0x0F, 0x5C, 0xD0)                     # subsd xmm2,xmm0        floor(x) - x
      a.emit(0xF2, 0x0F, 0x58, 0xD2)                     # addsd xmm2,xmm2        twice that
      a.emit(0x66, 0x0F, 0x3A, 0x0B, 0xD2, 0x0A)         # roundsd xmm2,xmm2,10   ceil: -1 for a rest of 0.5 or more, else -0.0 (-2 when x - floor(x) rounds to 1: a tiny negative x)
      a.emit(0x48, 0xB8, struct.pack("<Q", 0xBFF0000000000000))   # mov rax,-1.0
      a.emit(0x66, 0x48, 0x0F, 0x6E, 0xE0)               # movq xmm4,rax
      a.emit(0xF2, 0x0F, 0x5F, 0xD4)                     # maxsd xmm2,xmm4        not below -1
      a.emit(0x66, 0x0F, 0x57, 0xDB)                     # xorpd xmm3,xmm3
      a.emit(0xF2, 0x0F, 0x5D, 0xD3)                     # minsd xmm2,xmm3
      a.emit(0xF2, 0x0F, 0x5C, 0xCA)                     # subsd xmm1,xmm2        floor(x) + 1, or floor(x)
      a.emit(0x66, 0x48, 0x0F, 0x7E, 0xC8)               # movq rax,xmm1
    else:
      a.emit(0x66, 0x0F, 0x3A, 0x0B, 0xC0, {"near": 0, "floor": 9, "ceil": 10}[mode])   # roundsd xmm0,xmm0,mode
      a.emit(0x66, 0x48, 0x0F, 0x7E, 0xC0)               # movq rax,xmm0

  def float_to_int_rax(self):
    """rax = a whole float: rax = the int; a nan, an inf or a number outside of -2^63 ... 2^63-1 is the runtime error rt_badf2i"""
    a = self.a
    a.emit(0x66, 0x48, 0x0F, 0x6E, 0xC0)                 # movq xmm0,rax
    a.emit(0x48, 0xB8, struct.pack("<Q", 0x43E0000000000000))   # mov rax,2^63 (a double)
    a.emit(0x66, 0x48, 0x0F, 0x6E, 0xC8)                 # movq xmm1,rax
    a.emit(0x66, 0x0F, 0x2E, 0xC1)                       # ucomisd xmm0,xmm1
    a.jcc(0xA, "rt_badf2i")                              # jp: nan
    a.jcc(3, "rt_badf2i")                                # jae: x >= 2^63
    a.emit(0x48, 0xB8, struct.pack("<Q", 0xC3E0000000000000))   # mov rax,-2^63 (a double)
    a.emit(0x66, 0x48, 0x0F, 0x6E, 0xC8)                 # movq xmm1,rax
    a.emit(0x66, 0x0F, 0x2E, 0xC8)                       # ucomisd xmm1,xmm0
    a.jcc(7, "rt_badf2i")                                # ja: -2^63 > x
    a.emit(0xF2, 0x48, 0x0F, 0x2C, 0xC0)                 # cvttsd2si rax,xmm0

  def dict_kinds(self, e):
    """e is a dictionary expression: (the kind of the keys: 0 int, 1 str, 2 text; the kind of the values: int, float, str, text or fn)"""
    t = prune(self.types.get(id(e), INT))
    if t.kind not in ("dict", "set"):
      return 0, "int"
    kk, vk = prune(t.params[0]).kind, prune(t.params[1]).kind if t.kind == "dict" else "int"
    return {"str": 1, "text": 2}.get(kk, 0), code_kind(vk)

  def cow_dict(self, base):
    """the dictionary of the variable `base` is changed: if someone else holds it, the variable gets its own copy first"""
    a = self.a
    self.var_load(base[1], base[2], base[3], id(base) in self.check_reads)   # rax = the dictionary (not a new reference; 0 if never set)
    done = a.new_label("cow_done")
    a.emit(0x48, 0x85, 0xC0)                             # test rax,rax
    a.jcc(4, done)
    a.emit(0x48, 0x83, 0x78, 0xF8, 0x0F)                 # cmp qword [rax-8],15   (count 1 is 8 + kind 6: more references is above)
    a.jcc(6, done)                                       # jbe: only this variable holds it: change it in place
    a.emit(0x48, 0x89, 0xC7)                             # mov rdi,rax
    a.call("rt_dict_copy")                               # the copy (rax)
    self.var_store(base[1], base[2], base[3], "dict")    # the variable gives up the old dictionary
    a.label(done)

  # -- reference counting: every expression that yields an object (str, text, fn, array) yields one OWNED reference in rax.
  # A variable read adds one (incref); whoever takes the value either stores it (the variable gives up its old value) or releases it.
  def incref(self):
    """rax = object or 0: one more reference"""
    self.a.emit(0x48, 0x85, 0xC0, 0x74, 0x05, 0x48, 0x83, 0x40, 0xF8, 0x08)   # test rax,rax; jz +5; add qword [rax-8],8

  def release(self, keep=False):
    """drop one reference of the object in rax (clobbers the registers; with keep=True rax is kept: the old pointer, not to be dereferenced)"""
    self.a.call("rt_release_keep" if keep else "rt_release")

  def release_slot(self, off):
    """release the object at [rsp+off]"""
    self.a.emit(0x48, 0x8B, 0x44, 0x24, off)               # mov rax,[rsp+off]
    self.release()

  def ovf(self, e):                                        # after an int operation the flags tell an overflow: a runtime error, for a node written by the user
    if isinstance(e, Chk):
      self.a.jcc(0, "rt_overflow")                         # jo

  def parse_string(self, kind, routine):
    """rax = an owned str / text: rax = the int (rt_parse_int) or the float bits (rt_parse_float) in it; a bad string is a runtime error; the string is released"""
    a = self.a
    a.emit(0x50)                                           # push rax   (the string)
    a.emit(0x31, 0xC9)                                     # xor ecx,ecx   (empty string: no characters)
    a.emit(0x48, 0x85, 0xC0)                               # test rax,rax
    a.emit(0x74, 0x0D)                                     # jz +13   (to the call: with no characters the routine reports "bad" before it reads anything)
    a.emit(0x48, 0x8B, 0x08)                               # mov rcx,[rax]    number of characters
    a.emit(0x48, 0x8D, 0x70, 0x08)                         # lea rsi,[rax+8]  the characters
    a.emit(0x41, 0xB8, struct.pack("<I", 4 if kind == "text" else 1))   # mov r8d,size of a character
    a.call(routine)                                        # rax = value, rdx = 0 ok / 1 bad
    a.emit(0x52)                                           # push rdx   (the status)
    a.emit(0x50)                                           # push rax   (the value)
    self.release_slot(16)                                  # the string
    a.emit(0x58)                                           # pop rax
    a.emit(0x5A)                                           # pop rdx
    a.emit(0x48, 0x83, 0xC4, 0x08)                         # add rsp,8
    a.emit(0x48, 0x85, 0xD2)                               # test rdx,rdx
    a.jcc(5, "rt_badnum")                                  # jnz: runtime error

  def str_unary(self, label):
    """rax = an owned str / text; call a routine that makes a new object from it, release the source"""
    a = self.a
    a.emit(0x50)                                           # push rax   (source)
    a.call(label)
    a.emit(0x50)                                           # push rax   (result)
    self.release_slot(8)
    a.emit(0x58)                                           # pop rax
    a.emit(0x48, 0x83, 0xC4, 0x08)                         # add rsp,8

  def load_xmm(self, xmm, reg, kind):
    """xmm := the number in the general register reg (0 = rax, 1 = rcx, 2 = rdx); an int is converted to float"""
    modrm = 0xC0 | (xmm << 3) | reg
    if kind == "float":
      self.a.emit(0x66, 0x48, 0x0F, 0x6E, modrm)       # movq xmm,reg
    else:
      self.a.emit(0xF2, 0x48, 0x0F, 0x2A, modrm)       # cvtsi2sd xmm,reg

  def test_rax(self, kind):
    """set ZF when the value in rax is false: 0 (for a float: +0.0 or -0.0); an object in rax is released (it is a temporary)"""
    if kind == "dict":                                 # true when there are entries (the length of the array of keys; an unset dictionary counts as empty)
      a = self.a
      a.emit(0x50)                                     # push rax   (the dictionary: released below)
      a.emit(0x48, 0x85, 0xC0)                         # test rax,rax
      a.emit(0x74, 0x06)                               # jz  +6
      a.emit(0x48, 0x8B, 0x00)                         # mov rax,[rax]   (the array of keys)
      a.emit(0x48, 0x8B, 0x00)                         # mov rax,[rax]   (its length)
      a.emit(0x50)                                     # push rax
      self.release_slot(8)
      a.emit(0x58)                                     # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x08)                   # add rsp,8
    elif kind == "array":                              # true when the length is not 0 (an unset array counts as empty)
      a = self.a
      a.emit(0x50)                                     # push rax   (the array: released below)
      a.emit(0x48, 0x85, 0xC0)                         # test rax,rax
      a.emit(0x74, 0x03)                               # jz  +3
      a.emit(0x48, 0x8B, 0x00)                         # mov rax,[rax]   (the length)
      a.emit(0x50)                                     # push rax
      self.release_slot(8)
      a.emit(0x58)                                     # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x08)                   # add rsp,8
    elif kind in PTR_KINDS:
      self.release(keep=True)                          # the pointer stays in rax: an empty str or an unset fn is 0, every other object is true
    if kind == "float":
      self.a.emit(0x48, 0x89, 0xC1, 0x48, 0xD1, 0xE1)  # mov rcx,rax; shl rcx,1   (drops the sign bit)
    else:
      self.a.emit(0x48, 0x85, 0xC0)                    # test rax,rax

  def fcmp_false(self, op, lab):
    """xmm0 = left, xmm1 = right: jump to lab if `left op right` is false (a comparison with nan is false, except !=)"""
    a = self.a
    if op in ("<", "<="):
      a.emit(0x66, 0x0F, 0x2E, 0xC8)                   # ucomisd xmm1,xmm0
      a.jcc(6 if op == "<" else 2, lab)                # jbe / jb
    elif op in (">", ">="):
      a.emit(0x66, 0x0F, 0x2E, 0xC1)                   # ucomisd xmm0,xmm1
      a.jcc(6 if op == ">" else 2, lab)
    elif op == "==":
      a.emit(0x66, 0x0F, 0x2E, 0xC1)
      a.jcc(5, lab)                                    # jne
      a.jcc(0xA, lab)                                  # jp  (unordered)
    else:                                              # "!="
      ok = a.new_label("fne_ok")
      a.emit(0x66, 0x0F, 0x2E, 0xC1)
      a.jcc(0xA, ok)                                   # unordered: not equal
      a.jcc(4, lab)                                    # equal: false
      a.label(ok)

  def mov_rax_imm(self, n):
    a = self.a
    if -2 ** 31 <= n < 2 ** 31:
      a.emit(0x48, 0xC7, 0xC0, struct.pack("<i", n))
    else:
      a.emit(0x48, 0xB8, struct.pack("<q", n))

  def is_replace(self, e):
    """is e, a "/", of the form (s / a) / b with s, a and b all str or all text? (s an array would be a join, then a split)"""
    x = e[2]
    if not (x[0] == "bin" and x[1] == "/"):
      return False
    t = self.tk(e[3])
    return t in ("str", "text") and self.tk(x[2]) == t and self.tk(x[3]) == t

  def expr(self, e):
    lifted = self.types.get(("lifted", id(e)))           # an operation on arrays: the checker made a list comprehension of it (version 9.5)
    if lifted is not None:
      return self.expr(lifted)
    a, k = self.a, e[0]
    if k == "typed":                                     # an operand that the checker saw already
      self.expr(e[1])
    elif k == "elemlen":                                 # the length of two arrays that an operation needs to be the same
      self.expr(e[1])
      a.emit(0x50)                                       # push rax
      self.expr(e[2])
      a.emit(0x59)                                       # pop rcx
      a.emit(0x48, 0x39, 0xC8)                           # cmp rax,rcx
      a.jcc(5, "rt_badelemlen")                          # jne
    elif k == "num":
      self.mov_rax_imm(e[1])
    elif k == "flt":
      self.mov_rax_imm(struct.unpack("<q", struct.pack("<d", e[1]))[0])
    elif k in ("bstr", "btext"):                         # address of the static object; the empty string is 0
      data = (self.strings_b if k == "bstr" else self.strings_t)[e[1]]
      if data:
        a.rip([0x48, 0x8D, 0x05], f"{k}:{e[1]}")         # lea rax,[object]
      else:
        a.emit(0x31, 0xC0)                               # xor eax,eax
    elif k == "first":                                   # a, b = f(): the call; its first value is in rax, the others in the result buffer
      self.expr(e[1])
      if ("unpackarr", id(e)) in self.types:             # the call gave an array of e[2] items: the items go where the values of a call would be
        n, obj = e[2], self.tk(e) in PTR_KINDS
        a.emit(0x50)                                     # push rax   (the array)
        a.emit(0x48, 0x8B, 0x10)                         # mov rdx,[rax]   (its length)
        a.emit(0x48, 0x83, 0xFA, n)                      # cmp rdx,N
        a.jcc(5, "rt_badunpack")                         # jne
        for j in list(range(1, n)) + [0]:
          a.emit(0x48, 0x8B, 0x14, 0x24)                 # mov rdx,[rsp]
          a.emit(0x48, 0x8B, 0x52, 0x10)                 # mov rdx,[rdx+16]   (the data)
          a.emit(0x48, 0x8B, 0x82, struct.pack("<i", 8 * j))   # mov rax,[rdx+8j]
          if obj:
            self.incref()
          if j:
            a.rip([0x48, 0x89, 0x05], f"ret:{j - 1}")    # mov [ret:j-1],rax
        a.emit(0x50)                                     # push rax   (the first item)
        self.release_slot(8)                             # the array
        a.emit(0x58)                                     # pop rax
        a.emit(0x48, 0x83, 0xC4, 0x08)                   # add rsp,8
    elif k == "rest":                                    # the value number e[1]: from the result buffer (nothing has run since the call)
      a.rip([0x48, 0x8B, 0x05], f"ret:{e[1] - 1}")       # mov rax,[ret:j-1]
    elif k == "arr":                                     # 1 2 3: a new array object with the items inside (one reference)
      items, n = e[2], len(e[2])
      a.emit(0xB9, struct.pack("<I", 24 + 8 * n))      # mov ecx,24+8n
      a.call("rt_alloc")
      a.emit(0x48, 0xC7, 0x40, 0xF8, struct.pack("<I", 8 | 4))   # mov qword [rax-8],8|4   (count 1, kind 4: items are plain)
      a.emit(0x48, 0xC7, 0x00, struct.pack("<I", n))   # mov qword [rax],n       length
      a.emit(0x48, 0xC7, 0x40, 0x08, struct.pack("<I", n))   # mov qword [rax+8],n   capacity (in items)
      a.emit(0x48, 0x8D, 0x50, 0x18)                   # lea rdx,[rax+24]
      a.emit(0x48, 0x89, 0x50, 0x10)                   # mov [rax+16],rdx        data pointer: the items inside
      for i, v in enumerate(items):
        bits = struct.unpack("<q", struct.pack("<d", v))[0] if e[1] == "float" else v
        a.emit(0x48, 0xBA, struct.pack("<q", bits))    # mov rdx,item
        a.emit(0x48, 0x89, 0x90, struct.pack("<i", 24 + 8 * i))   # mov [rax+24+8i],rdx
    elif k == "enew":                                    # []
      self.new_array(0, self.elem_kind(e) in PTR_KINDS)
    elif k == "sdel":                                    # s //= e: remove the item if it is there
      base = e[1]
      self.expr(e[2])
      self.zero_key(e[2])
      a.emit(0x50)                                       # push rax   (the item)
      self.cow_dict(base)
      self.var_load(base[1], base[2], base[3], False)
      a.emit(0x48, 0x89, 0xC7)                           # mov rdi,rax
      a.emit(0x48, 0x8B, 0x34, 0x24)                     # mov rsi,[rsp]
      a.call("rt_dict_del")
      if self.tk(e[2]) in PTR_KINDS:
        self.release_slot(0)
      a.emit(0x48, 0x83, 0xC4, 0x08)                     # add rsp,8
    elif k == "dnew" or k == "mkdict" or k == "snew" or k == "mkset":                   # an empty dictionary (for `#:` the operands only give the types: they are not computed)
      kk, vk = self.dict_kinds(e)
      a.emit(0xB9, struct.pack("<I", kk))                # mov ecx,key kind
      a.emit(0xBA, struct.pack("<I", 1 if vk in PTR_KINDS else 0))   # mov edx,values are objects
      a.call("rt_dict_new")
    elif k == "nullfn" or k == "libfn":                  # \0: the null function; \NN: a library function (a name for it: only its type matters, calls do not use the value)
      a.emit(0x31, 0xC0)                                 # xor eax,eax
    elif k == "in":                                      # x::c: an item of the array, a substring of the string, a key of the dictionary: 0 or 1
      ck, xk = self.tk(e[2]), self.tk(e[1])
      self.expr(e[1])
      if ck == "dict":
        self.zero_key(e[1])
      a.emit(0x50)                                       # push rax   (x)
      self.expr(e[2])
      a.emit(0x50)                                       # push rax   (c)
      if ck == "dict":
        a.emit(0x48, 0x8B, 0x3C, 0x24)                   # mov rdi,[rsp]
        a.emit(0x48, 0x8B, 0x74, 0x24, 0x08)             # mov rsi,[rsp+8]
        a.call("rt_dict_find")                           # rax = number of the entry or -1
        a.emit(0x48, 0xF7, 0xD0)                         # not rax
        a.emit(0x48, 0xC1, 0xE8, 0x3F)                   # shr rax,63
      else:
        a.emit(0x48, 0x8B, 0x04, 0x24)                   # mov rax,[rsp]
        a.emit(0x48, 0x8B, 0x54, 0x24, 0x08)             # mov rdx,[rsp+8]
        if ck == "array":
          kind = {"int": 0, "float": 1, "str": 2, "text": 3, "fn": 0}[self.elem_kind(e[2])]
        else:
          kind = 1 if ck == "str" else 2
        a.emit(0x41, 0xB8, struct.pack("<I", kind))      # mov r8d,kind
        a.call("rt_in_arr" if ck == "array" else "rt_in_str")
      a.emit(0x50)                                       # push rax   (the result)
      self.release_slot(8)                               # c
      if xk in PTR_KINDS:
        self.release_slot(16)                            # x
      a.emit(0x58)                                       # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x10)                     # add rsp,16
    elif k == "entry":                                   # for k,v::d: the key (e[3] "k") or the value ("v") number i of the dictionary d (an array gets the node `index` from the checker)
      kk, vk = self.dict_kinds(e[1])
      is_obj = (kk != 0) if e[3] == "k" else vk in PTR_KINDS
      self.expr(e[1])
      a.emit(0x50)                                       # push rax   (the dictionary)
      self.expr(e[2])                                    # rax = i
      a.emit(0x48, 0x8B, 0x14, 0x24)                     # mov rdx,[rsp]
      if e[3] == "k":
        a.emit(0x48, 0x8B, 0x12)                         # mov rdx,[rdx]      (the array of keys)
      else:
        a.emit(0x48, 0x8B, 0x52, 0x08)                   # mov rdx,[rdx+8]    (the array of values)
      a.emit(0x48, 0x8B, 0x52, 0x10)                     # mov rdx,[rdx+16]   (its data)
      a.emit(0x48, 0x8B, 0x04, 0xC2)                     # mov rax,[rdx+rax*8]
      if is_obj:
        self.incref()
      a.emit(0x50)                                       # push rax   (the item)
      self.release_slot(8)                               # the dictionary
      a.emit(0x58)                                       # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x08)                     # add rsp,8
    elif k == "dlit":                                    # #[k:v, ...]: a new dictionary, the items are computed (owned) and stored in the order of writing
      kk, vk = self.dict_kinds(e)
      a.emit(0xB9, struct.pack("<I", kk))                # mov ecx,key kind
      a.emit(0xBA, struct.pack("<I", 1 if vk in PTR_KINDS else 0))   # mov edx,values are objects
      a.call("rt_dict_new")
      a.emit(0x50)                                       # push rax   (the dictionary)
      for key, val in e[1]:
        self.expr(key)
        a.emit(0x50)                                     # push rax   (the key)
        self.expr(val)
        a.emit(0x50)                                     # push rax   (the value)
        a.emit(0x48, 0x8B, 0x14, 0x24)                   # mov rdx,[rsp]
        a.emit(0x48, 0x8B, 0x74, 0x24, 0x08)             # mov rsi,[rsp+8]
        a.emit(0x48, 0x8B, 0x7C, 0x24, 0x10)             # mov rdi,[rsp+16]
        a.call("rt_dict_set")                            # (it takes the key and the value)
        a.emit(0x48, 0x83, 0xC4, 0x10)                   # add rsp,16
      a.emit(0x58)                                       # pop rax
    elif k == "dget" or (k == "index" and self.tk(e[1]) == "dict"):   # d[k;w] / d[k]: the value of the key (one more reference when it is an object); without the key: w / a runtime error
      kk, vk = self.dict_kinds(e[1])
      dflt = k == "dget"
      self.expr(e[1])
      a.emit(0x50)                                       # push rax   (the dictionary)
      self.expr(e[2])
      a.emit(0x50)                                       # push rax   (the key)
      if dflt:
        self.expr(e[3])
        a.emit(0x50)                                     # push rax   (the default)
      up = 8 if dflt else 0                              # the offset of the key
      a.emit(0x48, 0x8B, 0x7C, 0x24, up + 8)             # mov rdi,[rsp+up+8]   (the dictionary)
      a.emit(0x48, 0x8B, 0x74, 0x24, up)                 # mov rsi,[rsp+up]   (the key)
      a.call("rt_dict_get")                              # rax = the value, edx = found
      a.emit(0x85, 0xD2)                                 # test edx,edx
      if dflt:
        use_default, got = a.new_label("dg_default"), a.new_label("dg_got")
        a.jcc(4, use_default)                            # jz
      else:
        a.jcc(4, "rt_nokey")                             # jz: no such key
      if vk in PTR_KINDS:
        self.incref()
      if dflt:
        if vk in PTR_KINDS:                              # the default is not used: released
          a.emit(0x50)                                   # push rax
          self.release_slot(8)
          a.emit(0x58)                                   # pop rax
        a.jmp(got)
        a.label(use_default)
        a.emit(0x48, 0x8B, 0x04, 0x24)                   # mov rax,[rsp]   (the default: owned, it becomes the result)
        a.label(got)
      a.emit(0x50)                                       # push rax   (the result)
      if kk:                                             # str / text keys are objects
        self.release_slot(up + 8)
      self.release_slot(up + 16)                         # the dictionary
      a.emit(0x58)                                       # pop rax
      a.emit(0x48, 0x83, 0xC4, up + 16)                  # add rsp,16 (+8)
    elif k == "sadd" or k == "istore" and self.tk(e[1]) == "dict":      # s ++= e (the value is 0); d[k] = v: the dictionary is a value: if someone else holds it, the variable gets its own copy first
      base = e[1]
      self.expr(e[2])
      if k == "sadd":
        self.zero_key(e[2])
      a.emit(0x50)                                       # push rax   (the key)
      if k == "sadd":
        a.emit(0x31, 0xC0)                               # xor eax,eax
      else:
        self.expr(e[3])
      a.emit(0x50)                                       # push rax   (the value)
      self.cow_dict(base)
      self.var_load(base[1], base[2], base[3], False)    # rax = the dictionary of the variable
      a.emit(0x48, 0x89, 0xC7)                           # mov rdi,rax
      a.emit(0x48, 0x8B, 0x74, 0x24, 0x08)               # mov rsi,[rsp+8]   (the key)
      a.emit(0x48, 0x8B, 0x14, 0x24)                     # mov rdx,[rsp]   (the value)
      a.call("rt_dict_set")                              # (it takes the key and the value)
      a.emit(0x48, 0x83, 0xC4, 0x10)                     # add rsp,16
    elif k == "size" and self.tk(e[1]) == "dict":        # $d: the number of entries (0 for an unset one); the dictionary is released
      self.expr(e[1])
      a.emit(0x50)                                       # push rax
      a.emit(0x48, 0x85, 0xC0)                           # test rax,rax
      a.emit(0x74, 0x06)                                 # jz +6
      a.emit(0x48, 0x8B, 0x00)                           # mov rax,[rax]   (the array of keys)
      a.emit(0x48, 0x8B, 0x00)                           # mov rax,[rax]   (its length)
      a.emit(0x48, 0x87, 0x04, 0x24)                     # xchg rax,[rsp]   (rax = the dictionary, [rsp] = the number)
      self.release()
      a.emit(0x58)                                       # pop rax
    elif k == "alit":                                    # [a, b, c]: the items are computed (owned), pushed, then moved into a new array
      items, n = e[1], len(e[1])
      ek = self.elem_kind(e)
      for x in items:
        self.expr(x)
        if ek == "float" and self.tk(x) == "int":
          self.load_xmm(0, 0, "int")                     # cvtsi2sd xmm0,rax
          a.emit(0x66, 0x48, 0x0F, 0x7E, 0xC0)           # movq rax,xmm0
        a.emit(0x50)                                     # push rax
      self.new_array(n, ek in PTR_KINDS)
      for i in range(n - 1, -1, -1):
        a.emit(0x5A)                                     # pop rdx
        a.emit(0x48, 0x89, 0x90, struct.pack("<i", 24 + 8 * i))   # mov [rax+24+8i],rdx
    elif k == "aeq":                                     # a === b: 1 if the arrays have the same length and the same items (floats as numbers, strings by content); dictionaries: the same pairs
      isdict = self.tk(e[1]) == "dict"
      kind = self.dict_kinds(e[1])[1] if isdict else self.elem_kind(e[1])
      self.expr(e[1])
      a.emit(0x50)                                       # push rax   (a)
      self.expr(e[2])
      a.emit(0x50)                                       # push rax   (b)
      a.emit(0x48, 0x8B, 0x14, 0x24)                     # mov rdx,[rsp]
      a.emit(0x48, 0x8B, 0x44, 0x24, 0x08)               # mov rax,[rsp+8]
      a.emit(0x41, 0xB8, struct.pack("<I", {"int": 0, "float": 1, "str": 2, "text": 3, "fn": 4}[kind]))   # mov r8d,kind of the items
      a.call("rt_dict_eq" if isdict else "rt_arr_eq")
      a.emit(0x50)                                       # push rax   (result)
      self.release_slot(8)                               # b
      self.release_slot(16)                              # a
      a.emit(0x58)                                       # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x10)                     # add rsp,16
    elif k == "fold":                                    # (v=init; e for header): the loop assigns to the hidden variable; the value is the variable
      self.stmts(e[1])
      self.stmts(e[2])
      self.expr(e[3])
    elif k == "comp":                                    # [e for header]: a new array that the loop fills (cpush); the array is held in a slot of the stack
      objs = self.elem_kind(e) in PTR_KINDS
      self.stmts(e[1])                                   # the header: the bounds, the array
      if e[2] is not None:                               # no `if`: the number of steps is the size of the result (it is made once)
        self.expr(e[2])
        a.emit(0x48, 0x85, 0xC0)                         # test rax,rax
        a.emit(0x79, 0x02)                               # jns +2
        a.emit(0x31, 0xC0)                               # xor eax,eax   (a negative count: no steps)
        a.emit(0x48, 0xB9, struct.pack("<q", 1 << 40))   # mov rcx,2^40
        a.emit(0x48, 0x39, 0xC8)                         # cmp rax,rcx
        a.jcc(7, "rt_nomem")                             # ja
        a.emit(0x48, 0x89, 0xC1)                         # mov rcx,rax
      else:                                              # with an `if` the size is not known: it grows
        a.emit(0xB9, struct.pack("<I", 8))               # mov ecx,8   (the first capacity)
      self.new_array_n(objs)
      a.emit(0x48, 0xC7, 0x00, 0, 0, 0, 0)               # mov qword [rax],0   (nothing in it yet; cpush adds the items)
      a.emit(0x50)                                       # push rax
      self.stmts(e[3])
      a.emit(0x58)                                       # pop rax
    elif k == "range":                                   # ..n  ...n  m..n  m...n: a new int array
      if e[1] is not None:
        self.expr(e[1])
      else:
        a.emit(0xB8, struct.pack("<I", 1 if e[3] else 0))   # mov eax,the default start
      a.emit(0x50)                                       # push rax   (lo)
      self.expr(e[2])
      a.emit(0x48, 0x89, 0xC1)                           # mov rcx,rax   (hi)
      a.emit(0x5A)                                       # pop rdx   (lo)
      a.emit(0x48, 0x29, 0xD1)                           # sub rcx,rdx
      a.jcc(0, "rt_nomem")                               # jo
      if e[3]:
        a.emit(0x48, 0xFF, 0xC1)                         # inc rcx   (the end is included)
        a.jcc(0, "rt_nomem")
      a.emit(0x48, 0x85, 0xC9)                           # test rcx,rcx
      a.emit(0x79, 0x02)                                 # jns +2
      a.emit(0x31, 0xC9)                                 # xor ecx,ecx   (nothing)
      a.emit(0x48, 0xB8, struct.pack("<q", 1 << 40))     # mov rax,2^40
      a.emit(0x48, 0x39, 0xC1)                           # cmp rcx,rax
      a.jcc(7, "rt_nomem")                               # ja
      a.emit(0x52)                                       # push rdx   (start)
      self.new_array_n(False)
      a.emit(0x5A)                                       # pop rdx
      a.call("rt_arr_iota")
    elif k == "slice" and self.tk(e[1]) == "array":      # a[i..j]: a new array (like a string: negative from the end, cut to the array, empty if nothing is left)
      objs = self.elem_kind(e[1]) in PTR_KINDS
      self.expr(e[1])
      a.emit(0x50)                                       # push rax   (the array)
      if e[2] is not None:
        self.expr(e[2])
      else:
        a.emit(0x31, 0xC0)                               # xor eax,eax
      a.emit(0x50)                                       # push rax   (lo)
      if e[3] is not None:
        self.expr(e[3])
        if e[5]:
          self.incl_end()
      else:
        a.emit(0x48, 0xB8, struct.pack("<q", (1 << 63) - 1))   # mov rax,the largest int
      a.emit(0x50)                                       # push rax   (hi)
      self.len_of_slot(16)                               # rcx = the length of the array
      a.emit(0x48, 0x89, 0xC8)                           # mov rax,rcx
      a.emit(0x48, 0x8B, 0x4C, 0x24, 0x08)               # mov rcx,[rsp+8]   (lo)
      a.emit(0x48, 0x8B, 0x14, 0x24)                     # mov rdx,[rsp]   (hi)
      a.call("rt_slice_range")                           # rcx = start, rax = count
      a.emit(0x51)                                       # push rcx   (start)
      a.emit(0x48, 0x89, 0xC1)                           # mov rcx,rax   (count)
      self.new_array_n(objs)
      a.emit(0x59)                                       # pop rcx   (start)
      a.emit(0x48, 0x8B, 0x54, 0x24, 0x10)               # mov rdx,[rsp+16]   (the array)
      a.emit(0x41, 0xB8, struct.pack("<I", 1 if objs else 0))   # mov r8d,objects
      a.call("rt_arr_part")
      a.emit(0x50)                                       # push rax   (result)
      self.release_slot(24)                              # the array
      a.emit(0x58)                                       # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x18)                     # add rsp,24
    elif k == "index" and self.tk(e[2]) == "array":      # a[idx], s[idx]: a new array (a new string) of the picked items
      kind = self.tk(e[1])
      objs = kind == "array" and self.elem_kind(e[1]) in PTR_KINDS
      csize = 4 if kind == "text" else 1
      chk = 1 if self.scope.flags["b"] else 0
      self.expr(e[1])
      a.emit(0x50)                                       # push rax   (the source)
      self.expr(e[2])
      a.emit(0x50)                                       # push rax   (the indexes)
      self.len_of_slot(0)                                # rcx = the count of indexes
      if kind == "array":
        self.new_array_n(objs)
        a.emit(0x50)                                     # push rax   (result)
        a.emit(0x48, 0x8B, 0x74, 0x24, 0x08)             # mov rsi,[rsp+8]   (the indexes)
        a.emit(0x48, 0x8B, 0x54, 0x24, 0x10)             # mov rdx,[rsp+16]   (the source)
        a.emit(0x41, 0xB8, struct.pack("<I", 1 if objs else 0))   # mov r8d,objects
        a.emit(0x41, 0xB9, struct.pack("<I", chk))       # mov r9d,check
        a.call("rt_arr_gather")
        a.emit(0x85, 0xC0)                               # test eax,eax
        a.jcc(5, "rt_badindex")                          # jne
        a.emit(0x58)                                     # pop rax   (result)
      else:
        empty, done = a.new_label("sg_empty"), a.new_label("sg_done")
        a.emit(0x48, 0x85, 0xC9)                         # test rcx,rcx
        a.jcc(4, empty)
        a.emit(0x51)                                     # push rcx   (count)
        if kind == "text":
          a.emit(0x48, 0x8D, 0x0C, 0x8D, struct.pack("<I", 8))   # lea rcx,[rcx*4+8]
        else:
          a.emit(0x48, 0x8D, 0x49, 0x08)                 # lea rcx,[rcx+8]
        a.call("rt_alloc")
        a.emit(0x59)                                     # pop rcx
        a.emit(0x48, 0x89, 0x08)                         # mov [rax],rcx   (length)
        a.emit(0x50)                                     # push rax   (result)
        a.emit(0x48, 0x8B, 0x74, 0x24, 0x08)             # mov rsi,[rsp+8]   (the indexes)
        a.emit(0x48, 0x8B, 0x54, 0x24, 0x10)             # mov rdx,[rsp+16]   (the source)
        a.emit(0x41, 0xB8, struct.pack("<I", csize))     # mov r8d,size
        a.emit(0x41, 0xB9, struct.pack("<I", chk))       # mov r9d,check
        a.call("rt_str_gather")
        a.emit(0x85, 0xC0)                               # test eax,eax
        a.jcc(5, "rt_badstrindex")
        a.emit(0x58)                                     # pop rax   (result)
        a.jmp(done)
        a.label(empty)
        a.emit(0x31, 0xC0)                               # xor eax,eax   (the empty string)
        a.label(done)
      a.emit(0x50)                                       # push rax   (result)
      self.release_slot(8)                               # the indexes
      self.release_slot(16)                              # the source
      a.emit(0x58)                                       # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x10)                     # add rsp,16
    elif k == "code":                                    # s@i: the code of the character number i (a byte of a str, a code point of a text); s@ii is made a loop by the checker
      kind = self.tk(e[1])
      self.expr(e[1])
      a.emit(0x50)                                       # push rax   (the string or the date)
      self.expr(e[2])
      if kind == "int":                                  # d@k: a component of a date
        a.emit(0x48, 0x89, 0xC2, 0x58)                   # mov rdx,rax; pop rax
        a.call("rt_date")
      else:
        a.emit(0x48, 0x89, 0xC1)                         # mov rcx,rax   (the index)
        a.emit(0x48, 0x8B, 0x14, 0x24)                     # mov rdx,[rsp]
        a.emit(0x31, 0xC0)                                 # xor eax,eax
        a.emit(0x48, 0x85, 0xD2)                           # test rdx,rdx
        a.emit(0x74, 0x03)                                 # jz +3
        a.emit(0x48, 0x8B, 0x02)                           # mov rax,[rdx]   (the length)
        a.emit(0x48, 0x85, 0xC9)                           # test rcx,rcx
        a.emit(0x79, 0x03)                                 # jns +3
        a.emit(0x48, 0x01, 0xC1)                           # add rcx,rax   (from the end)
        if self.scope.flags["b"]:
          a.emit(0x48, 0x39, 0xC1)                         # cmp rcx,rax
          a.jcc(3, "rt_badstrindex")                       # jae
        if kind == "text":
          a.emit(0x8B, 0x44, 0x8A, 0x08)                   # mov eax,[rdx+rcx*4+8]
        else:
          a.emit(0x0F, 0xB6, 0x44, 0x0A, 0x08)             # movzx eax,byte [rdx+rcx+8]
        a.emit(0x50)                                       # push rax   (result)
        self.release_slot(8)                               # the string
        a.emit(0x58)                                       # pop rax
        a.emit(0x48, 0x83, 0xC4, 0x08)                     # add rsp,8
    elif k == "index" and self.tk(e[1]) in ("str", "text"):   # s[i]: a new string of one character
      kind = self.tk(e[1])
      csize = 4 if kind == "text" else 1
      self.expr(e[1])
      a.emit(0x50)                                       # push rax   (the string)
      self.expr(e[2])
      a.emit(0x48, 0x89, 0xC1)                           # mov rcx,rax   (the index)
      a.emit(0x48, 0x8B, 0x14, 0x24)                     # mov rdx,[rsp]
      a.emit(0x31, 0xC0)                                 # xor eax,eax
      a.emit(0x48, 0x85, 0xD2)                           # test rdx,rdx
      a.emit(0x74, 0x03)                                 # jz +3
      a.emit(0x48, 0x8B, 0x02)                           # mov rax,[rdx]   (the length)
      a.emit(0x48, 0x85, 0xC9)                           # test rcx,rcx
      a.emit(0x79, 0x03)                                 # jns +3
      a.emit(0x48, 0x01, 0xC1)                           # add rcx,rax   (from the end)
      if self.scope.flags["b"]:
        a.emit(0x48, 0x39, 0xC1)                         # cmp rcx,rax
        a.jcc(3, "rt_badstrindex")                       # jae
      a.emit(0x51)                                       # push rcx   (the index)
      a.emit(0xB9, struct.pack("<I", 8 + csize))         # mov ecx,8+size
      a.call("rt_alloc")
      a.emit(0x48, 0xC7, 0x00, struct.pack("<I", 1))     # mov qword [rax],1   (length)
      a.emit(0x59)                                       # pop rcx
      a.emit(0x48, 0x8B, 0x14, 0x24)                     # mov rdx,[rsp]
      a.emit(0x41, 0xB9, struct.pack("<I", 1))           # mov r9d,1
      a.emit(0x41, 0xB8, struct.pack("<I", csize))       # mov r8d,size
      a.call("rt_str_copy")
      a.emit(0x50)                                       # push rax   (result)
      self.release_slot(8)                               # the string
      a.emit(0x58)                                       # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x08)                     # add rsp,8
    elif k == "slice":                                   # s[i..j]: a new string (like Python: negative from the end, cut to the string, empty if nothing is left)
      kind = self.tk(e[1])
      csize = 4 if kind == "text" else 1
      self.expr(e[1])
      a.emit(0x50)                                       # push rax   (the string)
      if e[2] is not None:
        self.expr(e[2])
      else:
        a.emit(0x31, 0xC0)                               # xor eax,eax
      a.emit(0x50)                                       # push rax   (lo)
      if e[3] is not None:
        self.expr(e[3])
        if e[5]:
          self.incl_end()
      else:
        a.emit(0x48, 0xB8, struct.pack("<q", (1 << 63) - 1))   # mov rax,the largest int
      a.emit(0x50)                                       # push rax   (hi)
      empty, done = a.new_label("sl_empty"), a.new_label("sl_done")
      a.emit(0x48, 0x8B, 0x54, 0x24, 0x10)               # mov rdx,[rsp+16]   (the string)
      a.emit(0x31, 0xC0)                                 # xor eax,eax
      a.emit(0x48, 0x85, 0xD2)                           # test rdx,rdx
      a.emit(0x74, 0x03)                                 # jz +3
      a.emit(0x48, 0x8B, 0x02)                           # mov rax,[rdx]   (the length)
      a.emit(0x48, 0x8B, 0x4C, 0x24, 0x08)               # mov rcx,[rsp+8]   (lo)
      a.emit(0x48, 0x8B, 0x14, 0x24)                     # mov rdx,[rsp]   (hi)
      a.call("rt_slice_range")                           # rcx = start, rax = count
      a.emit(0x48, 0x85, 0xC0)                           # test rax,rax
      a.jcc(4, empty)
      a.emit(0x51)                                       # push rcx   (start)
      a.emit(0x50)                                       # push rax   (count)
      if kind == "text":
        a.emit(0x48, 0x8D, 0x0C, 0x85, struct.pack("<I", 8))   # lea rcx,[rax*4+8]
      else:
        a.emit(0x48, 0x8D, 0x48, 0x08)                   # lea rcx,[rax+8]
      a.call("rt_alloc")
      a.emit(0x41, 0x59)                                 # pop r9   (count)
      a.emit(0x4C, 0x89, 0x08)                           # mov [rax],r9   (length)
      a.emit(0x59)                                       # pop rcx   (start)
      a.emit(0x48, 0x8B, 0x54, 0x24, 0x10)               # mov rdx,[rsp+16]   (the string)
      a.emit(0x41, 0xB8, struct.pack("<I", csize))       # mov r8d,size
      a.call("rt_str_copy")
      a.jmp(done)
      a.label(empty)
      a.emit(0x31, 0xC0)                                 # xor eax,eax   (the empty string)
      a.label(done)
      a.emit(0x50)                                       # push rax   (result)
      self.release_slot(24)                              # the string
      a.emit(0x58)                                       # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x18)                     # add rsp,24
    elif k == "index":                                   # a[i]: the item (one more reference when it is an object); the array is released
      self.expr(e[1])
      a.emit(0x50)                                       # push rax   (the array)
      self.expr(e[2])
      a.emit(0x48, 0x89, 0xC1)                           # mov rcx,rax   (the index)
      self.array_slot(0)
      a.emit(0x48, 0x8B, 0x00)                           # mov rax,[rax]
      if self.tk(e) in PTR_KINDS:
        self.incref()
      a.emit(0x50)                                       # push rax   (the item)
      self.release_slot(8)                               # the array
      a.emit(0x58)                                       # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x08)                     # add rsp,8
    elif k == "new":                                     # a record: laid out like a closure [0, count of objects, the objects..., the numbers...]
      decl, args = e[1], e[2]
      off, objects = self.record_layout(decl)
      for x in args:
        self.expr(x)
        a.emit(0x50)                                     # push rax
      a.emit(0xB9, struct.pack("<I", 16 + 8 * len(args)))          # mov ecx,size
      a.call("rt_alloc")
      a.emit(0x48, 0xC7, 0x40, 0xF8, struct.pack("<I", 9))         # mov qword [rax-8],9   (held once, kind 1: the objects are released)
      a.emit(0x48, 0xC7, 0x00, struct.pack("<I", 0))               # mov qword [rax],0
      a.emit(0x48, 0xC7, 0x40, 0x08, struct.pack("<I", objects))   # mov qword [rax+8],count of objects
      for i in reversed(range(len(args))):
        a.emit(0x59)                                     # pop rcx
        a.emit(0x48, 0x89, 0x88, struct.pack("<I", off[i]))        # mov [rax+off],rcx
    elif k == "nil":
      a.emit(0x31, 0xC0)                                 # xor eax,eax
    elif k in ("field", "takefield"):                    # r.f; takefield moves the value out (see field_assignment)
      decl = prune(self.types[id(e[1])]).ret
      i = decl.fields.index(e[2])
      off = self.record_layout(decl)[0][i]
      self.expr(e[1])
      a.emit(0x48, 0x85, 0xC0)                           # test rax,rax
      a.jcc(4, "rt_badnil")
      a.emit(0x48, 0x8B, 0x88, struct.pack("<I", off))   # mov rcx,[rax+off]
      if k == "takefield":
        a.emit(0x48, 0xC7, 0x80, struct.pack("<I", off), struct.pack("<I", 0))     # mov qword [rax+off],0
      elif self.field_kind(decl, i) in PTR_KINDS:
        keep = a.new_label("field_empty")
        a.emit(0x48, 0x85, 0xC9)                         # test rcx,rcx
        a.jcc(4, keep)
        a.emit(0x48, 0x83, 0x41, 0xF8, 0x08)             # add qword [rcx-8],8   (the caller holds it too)
        a.label(keep)
      a.emit(0x51)                                       # push rcx
      a.call("rt_release")                               # the record
      a.emit(0x58)                                       # pop rax
    elif k == "setfield":                                # r.f = v
      decl = prune(self.types[id(e[1])]).ret
      i = decl.fields.index(e[2])
      off = self.record_layout(decl)[0][i]
      self.expr(e[1])
      a.emit(0x50)                                       # push rax   (the record)
      self.expr(e[3])
      a.emit(0x48, 0x89, 0xC1)                           # mov rcx,rax
      a.emit(0x48, 0x8B, 0x04, 0x24)                     # mov rax,[rsp]
      a.emit(0x48, 0x85, 0xC0)                           # test rax,rax
      a.jcc(4, "rt_badnil")
      a.emit(0x48, 0x8B, 0x90, struct.pack("<I", off))   # mov rdx,[rax+off]   (the old value)
      a.emit(0x48, 0x89, 0x88, struct.pack("<I", off))   # mov [rax+off],rcx
      if self.field_kind(decl, i) in PTR_KINDS:
        a.emit(0x48, 0x89, 0xD0)                         # mov rax,rdx
        a.call("rt_release")
      a.emit(0x58)                                       # pop rax
      a.call("rt_release")
      a.emit(0x31, 0xC0)                                 # xor eax,eax
    elif k == "spatch":                                  # s@i = v: the string is a value: if someone else holds it, the variable gets its own copy first
      base, size = e[1], 4 if self.tk(e[1]) == "text" else 1
      self.expr(e[2])
      a.emit(0x50)                                       # push rax   (the index or indexes)
      self.expr(e[3])
      a.emit(0x50)                                       # push rax   (the value)
      self.var_load(base[1], base[2], base[3], id(base) in self.check_reads)
      own = a.new_label("own_done")
      a.emit(0x48, 0x85, 0xC0)                           # test rax,rax
      a.jcc(4, own)
      a.emit(0x48, 0x83, 0x78, 0xF8, 0x0F)               # cmp qword [rax-8],15   (only this variable holds it; a literal is above)
      a.jcc(6, own)
      a.emit(0x41, 0xB8, struct.pack("<I", size))        # mov r8d,size
      a.call("rt_sm_own")
      self.var_store(base[1], base[2], base[3], self.tk(e[1]))   # (releases the shared one)
      a.label(own)
      self.var_load(base[1], base[2], base[3], False)
      a.emit(0x48, 0x8B, 0x4C, 0x24, 0x08)               # mov rcx,[rsp+8]
      a.emit(0x48, 0x8B, 0x14, 0x24)                     # mov rdx,[rsp]
      a.emit(0x41, 0xB8, struct.pack("<I", size))        # mov r8d,size
      ti, tv = self.tk(e[2]), self.tk(e[3])
      if ti == "array":
        a.emit(0x41, 0xB9, struct.pack("<I", 0 if tv == "array" else 1))   # mov r9d,one code for all
        a.call("rt_sm_putn")
      else:
        a.call("rt_sm_putrun" if tv in ("str", "text") else "rt_sm_put")
      if tv in PTR_KINDS:
        self.release_slot(0)
      if ti in PTR_KINDS:
        self.release_slot(8)
      a.emit(0x48, 0x83, 0xC4, 0x10)                     # add rsp,16
      a.emit(0x31, 0xC0)                                 # xor eax,eax
    elif k == "istore" and self.tk(e[2]) == "array":     # a[idx] = v: v is an array of items, or one item for all
      self.expr(e[2])
      a.emit(0x50)                                       # push rax   (the indexes)
      self.expr(e[3])
      a.emit(0x50)                                       # push rax   (the value)
      self.put_items(e[1], self.is_items(e[1], e[3]))
    elif k == "sstore":                                  # a[i..j] = v: through an array of the indexes (a slice outside of the array is an error)
      base = e[1]
      if e[2] is not None:
        self.expr(e[2])
      else:
        a.emit(0x31, 0xC0)                               # xor eax,eax
      a.emit(0x50)                                       # push rax   (lo)
      if e[3] is not None:
        self.expr(e[3])
      else:
        a.emit(0x31, 0xC0)                               # xor eax,eax
      a.emit(0x50)                                       # push rax   (hi)
      self.expr(e[4])
      a.emit(0x50)                                       # push rax   (the value)
      self.var_load(base[1], base[2], base[3], id(base) in self.check_reads)   # rax = the array (not a new reference)
      a.emit(0x48, 0x85, 0xC0)                           # test rax,rax
      a.emit(0x74, 0x03)                                 # jz +3
      a.emit(0x48, 0x8B, 0x00)                           # mov rax,[rax]   (the length)
      a.emit(0x48, 0x8B, 0x4C, 0x24, 0x10)               # mov rcx,[rsp+16]   (lo)
      a.emit(0x48, 0x8B, 0x54, 0x24, 0x08)               # mov rdx,[rsp+8]   (hi)
      a.emit(0x41, 0xB8, struct.pack("<I", (1 if e[3] is None else 0) | (2 if e[6] else 0)))   # mov r8d,flags
      a.call("rt_slice_wr")                              # rcx = start, rax = count
      a.emit(0x45, 0x85, 0xC9)                           # test r9d,r9d
      a.jcc(5, "rt_badslice")                            # jne
      a.emit(0x51)                                       # push rcx   (start)
      a.emit(0x48, 0x89, 0xC1)                           # mov rcx,rax   (count)
      self.new_array_n(False)
      a.emit(0x5A)                                       # pop rdx
      a.call("rt_arr_iota")                              # rax = the indexes
      a.emit(0x48, 0x8B, 0x14, 0x24)                     # mov rdx,[rsp]   (the value)
      a.emit(0x48, 0x89, 0x54, 0x24, 0x08)               # mov [rsp+8],rdx
      a.emit(0x48, 0x89, 0x44, 0x24, 0x10)               # mov [rsp+16],rax
      a.emit(0x48, 0x83, 0xC4, 0x08)                     # add rsp,8   ([rsp] = the value, [rsp+8] = the indexes)
      self.put_items(base, self.is_items(base, e[4]))
    elif k == "istore":                                  # a[i] = v: the array is a value: if someone else holds it, the variable gets its own copy first
      base = e[1]
      self.expr(e[2])
      a.emit(0x50)                                       # push rax   (the index)
      self.expr(e[3])
      a.emit(0x50)                                       # push rax   (the value)
      objs = self.tk(e[3]) in PTR_KINDS
      self.var_load(base[1], base[2], base[3], id(base) in self.check_reads)   # rax = the array (not a new reference; 0 if never set)
      done = a.new_label("cow_done")
      a.emit(0x48, 0x85, 0xC0)                           # test rax,rax
      a.jcc(4, done)
      a.emit(0x48, 0x83, 0x78, 0xF8, 0x0F)               # cmp qword [rax-8],15   (count 1 is 8 + kind; more references, or a constant array, is above)
      a.jcc(6, done)                                     # jbe: only this variable holds it: change it in place
      a.emit(0x50)                                       # push rax   (the old array)
      a.emit(0x48, 0x8B, 0x08)                           # mov rcx,[rax]
      self.new_array_n(objs)
      a.emit(0x48, 0x8B, 0x14, 0x24)                     # mov rdx,[rsp]
      a.emit(0x41, 0xB8, struct.pack("<I", 1 if objs else 0))   # mov r8d,objects
      a.call("rt_arr_fill")                              # the copy (rax)
      a.emit(0x48, 0x83, 0xC4, 0x08)                     # add rsp,8   (the variable still holds the old array: var_store releases it)
      self.var_store(base[1], base[2], base[3], "array")
      a.label(done)
      self.var_load(base[1], base[2], base[3], False)    # rax = the array of the variable
      a.emit(0x48, 0x8B, 0x4C, 0x24, 0x08)               # mov rcx,[rsp+8]   (the index)
      self.array_slot(None)
      if objs:
        a.emit(0x50)                                     # push rax   (the address of the item)
        a.emit(0x48, 0x8B, 0x00)                         # mov rax,[rax]   (the old item)
        self.release()
        a.emit(0x58)                                     # pop rax
      a.emit(0x48, 0x8B, 0x14, 0x24)                     # mov rdx,[rsp]
      a.emit(0x48, 0x89, 0x10)                           # mov [rax],rdx
      a.emit(0x48, 0x83, 0xC4, 0x10)                     # add rsp,16   (value, index)
    elif k == "asint":                                   # a bound of `for`: only the type check matters
      self.expr(e[1])
    elif k == "size":                                    # $a: the length of the array (0 for an unset one); the array is released
      self.expr(e[1])
      a.emit(0x50)                                       # push rax
      a.emit(0x48, 0x85, 0xC0)                           # test rax,rax
      a.emit(0x74, 0x03)                                 # jz +3
      a.emit(0x48, 0x8B, 0x00)                           # mov rax,[rax]
      a.emit(0x48, 0x87, 0x04, 0x24)                     # xchg rax,[rsp]   (rax = the array, [rsp] = the length)
      self.release()
      a.emit(0x58)                                       # pop rax
    elif k == "reshape" and self.tk(e[1]) in ("str", "text"):   # fmt$x: format the value x (version 9.1; 8.5: fmt(x)); the result has the type of fmt
      fk, arg = self.tk(e[1]), e[2]
      ak = self.tk(arg)
      self.expr(e[1])
      a.emit(0x50)                                     # push rax   (the format, owned)
      self.expr(arg)
      a.emit(0x50)                                     # push rax   (the value; an owned object if it is a string)
      if ak in ("str", "text") and ak != fk:           # the string is converted to the type of the format (UTF-8 <-> code points), a new object
        a.emit(0x48, 0x8B, 0x04, 0x24)                 # mov rax,[rsp]
        a.emit(0x50)                                   # push rax   (the old one)
        a.call("rt_text_to_str" if ak == "text" else "rt_str_to_text")
        a.emit(0x48, 0x89, 0x44, 0x24, 0x08)           # mov [rsp+8],rax
        a.emit(0x58)                                   # pop rax
        self.release()
      a.emit(0x48, 0x8B, 0x4C, 0x24, 0x08)             # mov rcx,[rsp+8]     the format
      a.emit(0x48, 0x8B, 0x14, 0x24)                   # mov rdx,[rsp]       the value
      a.emit(0x41, 0xB8, struct.pack("<I", {"int": 0, "float": 1, "str": 2, "text": 3}[ak]))   # mov r8d,kind of the value (the type letters s and t are checked against it)
      a.emit(0x41, 0xB9, struct.pack("<I", 1 if fk == "text" else 0))            # mov r9d,0 str / 1 text
      a.call("rt_format_value")                        # rax = a new object, or 0
      a.emit(0x50)                                     # push rax   (the result)
      self.release_slot(16)                            # the format
      if ak in ("str", "text"):
        self.release_slot(8)                           # the string
      a.emit(0x58)                                     # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x10)                   # add rsp,16
    elif k == "reshape":                                 # n$x: a new array of n items taken from x (an array: in a cycle) or n copies of x (one value)
      xe = e[2]
      ek = self.elem_kind(e)
      objs = ek in PTR_KINDS
      single = prune(self.types[id(xe)]).kind != "array"
      self.expr(e[1])
      a.emit(0x50)                                       # push rax   (n)
      self.expr(xe)
      a.emit(0x50)                                       # push rax   (x: the source array, or the value)
      a.emit(0x48, 0x8B, 0x4C, 0x24, 0x08)               # mov rcx,[rsp+8]   (n)
      a.emit(0x48, 0x85, 0xC9)                           # test rcx,rcx
      a.jcc(8, "rt_badsize")                             # js: negative size
      ok = a.new_label("rs_ok")
      if not single:
        a.jcc(4, ok)                                     # jz: nothing to copy
        a.emit(0x48, 0x8B, 0x14, 0x24)                   # mov rdx,[rsp]
        a.emit(0x48, 0x85, 0xD2)                         # test rdx,rdx
        a.jcc(4, "rt_emptyext")                          # an empty source cannot fill anything
        a.emit(0x48, 0x83, 0x3A, 0x00)                   # cmp qword [rdx],0
        a.jcc(4, "rt_emptyext")
      a.emit(0x48, 0xB8, struct.pack("<q", 1 << 40))     # mov rax,2^40
      a.emit(0x48, 0x39, 0xC1)                           # cmp rcx,rax
      a.jcc(7, "rt_nomem")                               # ja: far too big
      a.label(ok)
      self.new_array_n(objs)                             # rcx = n: rax = a new array of length n (items not set)
      a.emit(0x48, 0x8B, 0x14, 0x24)                     # mov rdx,[rsp]
      a.emit(0x41, 0xB8, struct.pack("<I", 1 if objs else 0))   # mov r8d,objects
      a.call("rt_arr_fill1" if single else "rt_arr_fill")
      if not single or objs:                             # the source array, or our own reference to the value (the copies have their own)
        a.emit(0x50)                                     # push rax   (the new array)
        self.release_slot(8)
        a.emit(0x58)                                     # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x10)                     # add rsp,16   (x, n)
    elif k == "var":
      self.var_load(e[1], e[2], e[3], id(e) in self.check_reads)
      if self.tk(e) in PTR_KINDS:
        self.incref()
    elif k == "fnlit":
      self.make_closure(e[1])
    elif k == "unpackchk":                               # a, b = array: its length must be e[2]
      self.expr(self.types[("unpack", id(e))])           # rax = the length
      bad = "rt_badspread" if len(e) > 4 and e[4] == "spread" else "rt_badunpack"
      count = e[2] if e[2] >= 0 else -e[2] - 1
      a.emit(0x48, 0x3D, struct.pack("<i", count))       # cmp rax,N
      a.jcc(5 if e[2] >= 0 else 0xC, bad)                # jne (at least N: jl)
    elif k == "call" and ("lib", id(e)) in self.types:   # a library function: no call, the code of the version
      v = self.types[("lib", id(e))]
      if v[2][0] == "bits":                          # \\15, \\16: the value stays as it is, only its type changes
        self.expr(e[2][0])
      elif v[2][0] == "cmdline":                     # \90(): the command line as the bytes of UTF-16
        a.call("rt_cmdline")
      elif v[2][0] == "creset":                        # \\61(): the colors that the program found
        a.call("rt_con_restore")
      elif v[2][0] == "zop":                           # \\7(): no argument, an int (rt_tz_minutes)
        a.call(v[2][1])
      elif v[2][0] == "iop":                           # \\5(search): an int -> a new str (rt_dir_next)
        self.expr(e[2][0])
        a.call(v[2][1])
      elif v[2][0] == "fop":                           # \\4, \\80-\\84, \\86-\\88: 1-path file op -> int
        self.expr(e[2][0])
        a.emit(0x50)                                   # push rax   (the name, owned)
        converted = self.tk(e[2][0]) == "str"
        if converted:
          a.call("rt_str_to_text")
          a.emit(0x50)                                 # push rax   (the converted name)
        a.call(v[2][1])
        a.emit(0x50)                                   # push rax   (result)
        self.release_slot(8)
        if converted:
          self.release_slot(16)
        a.emit(0x58)                                   # pop rax
        a.emit(0x48, 0x83, 0xC4, 0x10 if converted else 0x08)   # add rsp,..
      elif v[2][0] == "rename":                        # \\89(f, f2): MoveFileW -> 1 / 0
        conv = self.tk(e[2][0]) == "str"
        self.expr(e[2][0])
        a.emit(0x50)                                   # push rax   (src, owned)
        if conv:
          a.call("rt_str_to_text")
          a.emit(0x50)                                 # push rax   (src text)
        self.expr(e[2][1])
        a.emit(0x50)                                   # push rax   (dst, owned)
        if conv:
          a.call("rt_str_to_text")
          a.emit(0x50)                                 # push rax   (dst text)
        if conv:
          # stack: [rsp+0]=dst_t, [rsp+8]=dst, [rsp+16]=src_t, [rsp+24]=src
          a.emit(0x48, 0x8B, 0x54, 0x24, 0x00)         # mov rdx, [rsp]     (dst_t)
          a.emit(0x48, 0x8B, 0x44, 0x24, 0x10)         # mov rax, [rsp+16]  (src_t)
        else:
          # stack: [rsp+0]=dst, [rsp+8]=src
          a.emit(0x48, 0x8B, 0x54, 0x24, 0x00)         # mov rdx, [rsp]     (dst)
          a.emit(0x48, 0x8B, 0x44, 0x24, 0x08)         # mov rax, [rsp+8]   (src)
        a.call("rt_rename_file")
        a.emit(0x50)                                   # push rax   (result)
        self.release_slot(8)
        self.release_slot(16)
        if conv:
          self.release_slot(24)
          self.release_slot(32)
        a.emit(0x58)                                   # pop rax
        a.emit(0x48, 0x83, 0xC4, 0x20 if conv else 0x10)   # add rsp,..
      elif v[2][0] == "f2":                            # a float routine of two floats: xmm0, xmm1 -> xmm0
        self.expr(e[2][0])
        a.emit(0x50)                                   # push rax
        self.expr(e[2][1])
        a.emit(0x66, 0x48, 0x0F, 0x6E, 0xC8)           # movq xmm1,rax
        a.emit(0x58)                                   # pop rax
        a.emit(0x66, 0x48, 0x0F, 0x6E, 0xC0)           # movq xmm0,rax
        a.call(v[2][1])
        a.emit(0x66, 0x48, 0x0F, 0x7E, 0xC0)           # movq rax,xmm0
      else:                                            # a float routine: xmm0 -> xmm0
        self.expr(e[2][0])
        a.emit(0x66, 0x48, 0x0F, 0x6E, 0xC0)           # movq xmm0,rax
        a.call(v[2][1])
        if len(v[2]) > 2:                              # edx != 0: the argument is not in the domain
          a.emit(0x85, 0xD2)                           # test edx,edx
          a.jcc(5, v[2][2])                            # jne
        a.emit(0x66, 0x48, 0x0F, 0x7E, 0xC0)           # movq rax,xmm0
    elif k == "call":
      _, callee, args, line = e
      for arg in args:
        self.expr(arg)
        a.emit(0x50)                                 # push rax
      self.expr(callee)                                # rax = closure pointer
      a.emit(0x48, 0x85, 0xC0)                         # test rax,rax
      a.jcc(4, "rt_notfn")
      a.emit(0x50)                                     # push rax  (hidden last argument)
      a.emit(0xFF, 0x10)                               # call [rax]
    elif k == "pos":                                     # +x: a number as it is; a str / text: the int in the string
      self.expr(e[1])
      if self.tk(e[1]) in ("str", "text"):
        self.parse_string(self.tk(e[1]), "rt_parse_int")
    elif k in ("ifloor", "iceil") and self.tk(e[1]) in ("str", "text"):      # <s, >s: lower / upper case (a new string)
      self.expr(e[1])
      self.str_unary("rt_" + self.tk(e[1]) + ("lower" if k == "ifloor" else "upper"))
    elif k in ("lo", "hi") and self.tk(e[1]) != "int" and not (k == "lo" and self.tk(e[1]) in ("str", "text")):   # <<x, >>x by the type of x
      self.expr(e[1])
      tx = self.tk(e[1])
      if tx in ("str", "text"):                          # lower / upper case (a new string)
        self.str_unary("rt_" + tx + ("lower" if k == "lo" else "upper"))
      else:                                              # float: roundsd (SSE4.1) rounds down / up; keeps nan, inf, -0.0
        a.emit(0x66, 0x48, 0x0F, 0x6E, 0xC0)             # movq xmm0,rax
        a.emit(0x66, 0x0F, 0x3A, 0x0B, 0xC0, 0x09 if k == "lo" else 0x0A)   # roundsd xmm0,xmm0,9 (floor) / 10 (ceil)
        a.emit(0x66, 0x48, 0x0F, 0x7E, 0xC0)             # movq rax,xmm0
    elif k == "pfloat":                                  # ++s: the float in the string; ++n: the int as a float; ++x: the float
      self.expr(e[1])
      tx = self.tk(e[1])
      if tx == "int":
        a.emit(0xF2, 0x48, 0x0F, 0x2A, 0xC0)             # cvtsi2sd xmm0,rax
        if self.scope.flags["n"]:
          a.emit(0xF2, 0x48, 0x0F, 0x2C, 0xD0)           # cvttsd2si rdx,xmm0   (back: 2^63 gives the smallest int)
          a.emit(0x48, 0x39, 0xC2)                       # cmp rdx,rax
          a.jcc(5, "rt_inexact")                         # jne
        a.emit(0x66, 0x48, 0x0F, 0x7E, 0xC0)             # movq rax,xmm0
      elif tx != "float":
        self.parse_string(tx, "rt_parse_float")
    elif k == "sqrt" and self.tk(e[1]) in ("int", "float"):   # /x: sqrtsd; a negative argument (not -0.0, not nan) is a runtime error
      self.expr(e[1])
      if self.tk(e[1]) == "float":
        a.emit(0x66, 0x48, 0x0F, 0x6E, 0xC0)             # movq xmm0,rax
      else:
        a.emit(0xF2, 0x48, 0x0F, 0x2A, 0xC0)             # cvtsi2sd xmm0,rax
      a.emit(0x0F, 0x57, 0xC9)                           # xorps xmm1,xmm1
      a.emit(0x66, 0x0F, 0x2E, 0xC8)                     # ucomisd xmm1,xmm0   (0 > x ?)
      a.jcc(7, "rt_badsqrt")                             # ja
      a.emit(0xF2, 0x0F, 0x51, 0xC0)                     # sqrtsd xmm0,xmm0
      a.emit(0x66, 0x48, 0x0F, 0x7E, 0xC0)               # movq rax,xmm0
    elif k == "cbrt" and self.tk(e[1]) in ("int", "float"):   # //x: the cube root of any number (Newton's method from a guess made of the exponent)
      self.expr(e[1])
      if self.tk(e[1]) == "float":
        a.emit(0x66, 0x48, 0x0F, 0x6E, 0xC0)             # movq xmm0,rax
      else:
        a.emit(0xF2, 0x48, 0x0F, 0x2A, 0xC0)             # cvtsi2sd xmm0,rax
      L_cb_done, L_cb_normal, L_cb_newton, L_cb_positive = (a.new_label(n) for n in ("cb_done", "cb_normal", "cb_newton", "cb_positive"))
      a.emit(0x66, 0x48, 0x0F, 0x7E, 0xC0)                 # movq rax, xmm0
      a.emit(0x48, 0x89, 0xC2)                             # mov rdx, rax
      a.emit(0x48, 0x0F, 0xBA, 0xF0, 0x3F)                 # btr rax, 63
      a.emit(0x48, 0x85, 0xC0)                             # test rax, rax
      a.jcc(4, L_cb_done)
      a.emit(0x48, 0xB9, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xF0, 0x7F) # movabs rcx, 0x7FF0000000000000
      a.emit(0x48, 0x39, 0xC8)                             # cmp rax, rcx
      a.jcc(3, L_cb_done)
      a.emit(0x49, 0xB9, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xF0, 0x3F) # movabs r9, 0x3FF0000000000000
      a.emit(0x48, 0xB9, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x10, 0x00) # movabs rcx, 0x0010000000000000
      a.emit(0x48, 0x39, 0xC8)                             # cmp rax, rcx
      a.jcc(3, L_cb_normal)
      a.emit(0x66, 0x48, 0x0F, 0x6E, 0xC0)                 # movq xmm0, rax
      a.emit(0x48, 0xB9, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x50, 0x43) # movabs rcx, 0x4350000000000000
      a.emit(0x66, 0x48, 0x0F, 0x6E, 0xC9)                 # movq xmm1, rcx
      a.emit(0xF2, 0x0F, 0x59, 0xC1)                       # mulsd xmm0, xmm1
      a.emit(0x66, 0x48, 0x0F, 0x7E, 0xC0)                 # movq rax, xmm0
      a.emit(0x49, 0xB9, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xD0, 0x3E) # movabs r9, 0x3ED0000000000000
      a.label(L_cb_normal)
      a.emit(0x66, 0x48, 0x0F, 0x6E, 0xD0)                 # movq xmm2, rax
      a.emit(0x52)                                         # push rdx
      a.emit(0x31, 0xD2)                                   # xor edx, edx
      a.emit(0xB9, 0x03, 0x00, 0x00, 0x00)                 # mov ecx, 3
      a.emit(0x48, 0xF7, 0xF1)                             # div rcx
      a.emit(0x5A)                                         # pop rdx
      a.emit(0x48, 0xB9, 0xCE, 0xA1, 0x2D, 0x78, 0x93, 0x78, 0x9F, 0x2A) # movabs rcx, 0x2A9F7893782DA1CE
      a.emit(0x48, 0x01, 0xC8)                             # add rax, rcx
      a.emit(0x66, 0x48, 0x0F, 0x6E, 0xC8)                 # movq xmm1, rax
      a.emit(0x48, 0xB9, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x08, 0x40) # movabs rcx, 0x4008000000000000
      a.emit(0x66, 0x48, 0x0F, 0x6E, 0xD9)                 # movq xmm3, rcx
      a.emit(0xB9, 0x06, 0x00, 0x00, 0x00)                 # mov ecx, 6
      a.label(L_cb_newton)
      a.emit(0xF2, 0x0F, 0x10, 0xE1)                       # movsd xmm4, xmm1
      a.emit(0xF2, 0x0F, 0x59, 0xE4)                       # mulsd xmm4, xmm4
      a.emit(0xF2, 0x0F, 0x10, 0xEA)                       # movsd xmm5, xmm2
      a.emit(0xF2, 0x0F, 0x5E, 0xEC)                       # divsd xmm5, xmm4
      a.emit(0xF2, 0x0F, 0x10, 0xE1)                       # movsd xmm4, xmm1
      a.emit(0xF2, 0x0F, 0x5C, 0xE5)                       # subsd xmm4, xmm5
      a.emit(0xF2, 0x0F, 0x5E, 0xE3)                       # divsd xmm4, xmm3
      a.emit(0xF2, 0x0F, 0x5C, 0xCC)                       # subsd xmm1, xmm4
      a.emit(0xFF, 0xC9)                                   # dec ecx
      a.jcc(5, L_cb_newton)
      a.emit(0x66, 0x49, 0x0F, 0x6E, 0xC1)                 # movq xmm0, r9
      a.emit(0xF2, 0x0F, 0x59, 0xC8)                       # mulsd xmm1, xmm0
      a.emit(0x66, 0x48, 0x0F, 0x7E, 0xC8)                 # movq rax, xmm1
      a.emit(0x48, 0x85, 0xD2)                             # test rdx, rdx
      a.jcc(9, L_cb_positive)
      a.emit(0x48, 0x0F, 0xBA, 0xE8, 0x3F)                 # bts rax, 63
      a.label(L_cb_positive)
      a.emit(0x66, 0x48, 0x0F, 0x6E, 0xC0)                 # movq xmm0, rax
      a.label(L_cb_done)
      a.emit(0x66, 0x48, 0x0F, 0x7E, 0xC0)               # movq rax,xmm0
    elif k == "neg":
      self.expr(e[1])
      tx = self.tk(e[1])
      if tx in ("str", "text"):                          # -s: the string reversed (a new string)
        self.str_unary("rt_strrev" if tx == "str" else "rt_textrev")
      elif tx == "float":
        a.emit(0x48, 0x0F, 0xBA, 0xF8, 0x3F)           # btc rax,63   (flip the sign bit)
      else:
        a.emit(0x48, 0xF7, 0xD8)                       # neg rax
        self.ovf(e)                                    # the smallest int has no negative
    elif k == "bnot" and self.tk(e[1]) == "str":         # ~s: every byte inverted (a new str)
      self.expr(e[1])
      a.emit(0x50)                                       # push rax   (the string, owned)
      a.emit(0xBA, struct.pack("<I", 255))               # mov edx,255   (xor with a byte of ones)
      a.emit(0x41, 0xB8, struct.pack("<I", 2))           # mov r8d,2     (b is an int)
      a.emit(0x41, 0xB9, struct.pack("<I", 2))           # mov r9d,2     (xor)
      a.call("rt_str_bits")
      a.emit(0x50)                                       # push rax   (result)
      self.release_slot(8)
      a.emit(0x58)                                       # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x08)                     # add rsp,8
    elif k == "bin" and e[1] in ("&", "|", "~") and "str" in (self.tk(e[2]), self.tk(e[3])):   # a & b, a | b, a ~ b with strs: byte by byte (a new str); an int is one byte
      tl, tr = self.tk(e[2]), self.tk(e[3])
      self.expr(e[2])
      a.emit(0x50)                                       # push rax   (a)
      self.expr(e[3])
      a.emit(0x50)                                       # push rax   (b)
      a.emit(0x48, 0x8B, 0x14, 0x24)                     # mov rdx,[rsp]
      a.emit(0x48, 0x8B, 0x44, 0x24, 0x08)               # mov rax,[rsp+8]
      a.emit(0x41, 0xB8, struct.pack("<I", (1 if tl == "int" else 0) | (2 if tr == "int" else 0)))   # mov r8d,flags: which side is an int
      a.emit(0x41, 0xB9, struct.pack("<I", {"&": 0, "|": 1, "~": 2}[e[1]]))                          # mov r9d,operation
      a.call("rt_str_bits")
      a.emit(0x50)                                       # push rax   (result)
      if tr == "str":
        self.release_slot(8)                             # b
      if tl == "str":
        self.release_slot(16)                            # a
      a.emit(0x58)                                       # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x10)                     # add rsp,16
    elif k == "bnot" and self.tk(e[1]) != "float":       # ~n: bitwise not
      self.expr(e[1])
      a.emit(0x48, 0xF7, 0xD0)                           # not rax
    elif k == "fround":                                  # ~~x: a float rounded (to the nearest whole number, a tie to the even one), a float
      self.expr(e[1])
      self.round_rax("near")
    elif k in ("bnot", "ifloor", "iceil") and self.tk(e[1]) == "float":   # ~x, <x, >x of a float: rounded, floor, ceiling, as an int (a runtime error if it does not fit)
      self.expr(e[1])
      self.round_rax({"bnot": "near", "ifloor": "floor", "iceil": "ceil"}[k])
      self.float_to_int_rax()
    elif k in ("sqrt", "cbrt") and self.tk(e[1]) in ("str", "text"):   # /s: the words of s (blanks and control characters separate them), //s: its lines
      self.expr(e[1])
      a.emit(0x50)                                       # push rax   (the string, owned)
      a.emit(0x41, 0xB8, struct.pack("<I", 4 if self.tk(e[1]) == "text" else 1))   # mov r8d,size of a character
      a.call("rt_split" if k == "sqrt" else "rt_lines")
      a.emit(0x50)                                       # push rax   (result)
      self.release_slot(8)
      a.emit(0x58)                                       # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x08)                     # add rsp,8
    elif (k == "lo" and self.tk(e[1]) in ("str", "text")) or k in OPEN_OPS:   # <<s: the content of the file s; <*s *>s +>s: open it (a handle)
      self.expr(e[1])
      a.emit(0x50)                                       # push rax   (the name, owned)
      converted = self.tk(e[1]) == "str"
      if converted:
        a.call("rt_str_to_text")                         # a text (the file name is code points)
        a.emit(0x50)                                     # push rax   (the converted name)
      if k == "lo":
        a.call("rt_read_file")
      else:
        a.emit(0xB9, struct.pack("<I", ("oread", "owrite", "oappend").index(k)))     # mov ecx,kind
        a.call("rt_open")
      a.emit(0x50)                                       # push rax   (result)
      self.release_slot(8)
      if converted:
        self.release_slot(16)
      a.emit(0x58)                                       # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x10 if converted else 0x08)   # add rsp,..
    elif k == "fwrite":                                  # data *> name, data +> name
      self.expr(e[2])
      a.emit(0x50)                                       # push rax   (the data, owned)
      self.expr(e[3])
      a.emit(0x50)                                       # push rax   (the name, owned)
      a.emit(0x48, 0x8B, 0x4C, 0x24, 0x08)               # mov rcx,[rsp+8]
      a.emit(0xBA, struct.pack("<I", e[1]))              # mov edx,append
      a.call("rt_write_file")
      a.emit(0x50)                                       # push rax   (the count)
      self.release_slot(8)
      self.release_slot(16)
      a.emit(0x58)                                       # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x10)                     # add rsp,16
    elif k == "hwrite":                                  # data >> handle
      self.expr(e[2])
      a.emit(0x50)                                       # push rax   (the data, owned)
      self.expr(e[3])
      a.emit(0x48, 0x89, 0xC1)                           # mov rcx,rax
      a.emit(0x48, 0x8B, 0x04, 0x24)                     # mov rax,[rsp]
      a.call("rt_hwrite")
      a.emit(0x50)                                       # push rax   (the count)
      self.release_slot(8)
      a.emit(0x58)                                       # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x08)                     # add rsp,8
    elif k == "lo" and self.tk(e[1]) == "int":           # <<i: 0 a line of stdin, 1 a character of stdin, else all of the file of the handle i
      self.expr(e[1])
      a.call("rt_ioread")
    elif k == "amp":                                     # &i: close the handle (&s of a str is rewritten by the checker)
      self.expr(e[1])
      a.call("rt_close")
    elif k in ("sblank", "tblank"):                      # the code of a character -> 1 if it is a blank, else 0
      self.expr(e[1])
      a.emit(0x41, 0xB8, 1 if k == "sblank" else 4, 0, 0, 0)   # mov r8d,size of a character
      a.call("rt_is_blank")                            # ZF = 1 for a blank
      a.emit(0x0F, 0x94, 0xC0, 0x0F, 0xB6, 0xC0)       # sete al; movzx eax,al
    elif k == "fnaddr":                                  # the address of the code of a function (0: no function)
      self.expr(e[1])
      a.emit(0x50)                                       # push rax   (the function: released below)
      a.emit(0x48, 0x85, 0xC0)                           # test rax,rax
      a.emit(0x74, 0x03)                                 # jz  +3
      a.emit(0x48, 0x8B, 0x00)                           # mov rax,[rax]
      a.emit(0x50)                                       # push rax
      self.release_slot(8)
      a.emit(0x58)                                       # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x08)                     # add rsp,8
    elif k == "prime":                                   # *n
      self.expr(e[1])
      a.call("rt_isprime")                               # rax = 1 if n is prime, else 0
    elif k == "abs":                                     # |x
      self.expr(e[1])
      tx = self.tk(e[1])
      if tx == "float":
        a.emit(0x48, 0x0F, 0xBA, 0xF0, 0x3F)           # btr rax,63   (clear the sign bit)
      elif tx in ("str", "text"):                        # the length is the first word of the object; the empty string is 0
        a.emit(0x50)                                   # push rax   (the string: released below)
        a.emit(0x48, 0x85, 0xC0)                       # test rax,rax
        a.emit(0x74, 0x03)                             # jz  +3
        a.emit(0x48, 0x8B, 0x00)                       # mov rax,[rax]
        a.emit(0x50)                                   # push rax   (the length)
        self.release_slot(8)
        a.emit(0x58)                                   # pop rax
        a.emit(0x48, 0x83, 0xC4, 0x08)                 # add rsp,8
      else:
        a.emit(0x48, 0x89, 0xC1)                       # mov rcx,rax
        a.emit(0x48, 0xC1, 0xF9, 0x3F)                 # sar rcx,63   (all ones if negative)
        a.emit(0x48, 0x31, 0xC8)                       # xor rax,rcx
        a.emit(0x48, 0x29, 0xC8)                       # sub rax,rcx
        self.ovf(e)                                    # |the smallest int|
    elif k == "rand":                                    # ?x
      self.expr(e[1])
      tx = self.tk(e[1])
      if tx in ("str", "text"):
        self.str_unary("rt_time_str" if tx == "str" else "rt_time_text")
      else:
        a.call("rt_rand_float" if tx == "float" else "rt_rand_int")
    elif k == "cmp":                                     # chained comparison: a < b <= c
      ops, xs = e[1], e[2]
      tys = [self.tk(x) for x in xs]
      lf, le = a.new_label("ch_f"), a.new_label("ch_e")
      self.expr(xs[0])
      a.emit(0x50)                                     # push rax  (previous operand)
      if tys[0] in PTR_KINDS:                          # objects (str, text, fn): every operand is an owned temporary, released when it is no longer needed
        for i, op in enumerate(ops):
          self.expr(xs[i + 1])
          a.emit(0x50)                                 # push rax  (this operand)   [rsp] = this, [rsp+8] = previous
          if tys[i] in ("str", "text"):
            a.emit(0x48, 0x89, 0xC1)                   # mov rcx,rax   (this)
            a.emit(0x48, 0x8B, 0x44, 0x24, 0x08)       # mov rax,[rsp+8]   (previous)
            a.call("rt_textcmp" if tys[i] == "text" else "rt_strcmp")   # rax = -1, 0 or 1
            a.emit(0x48, 0x83, 0xF8, 0x00)             # cmp rax,0
          else:
            a.emit(0x48, 0x8B, 0x44, 0x24, 0x08)       # mov rax,[rsp+8]
            a.emit(0x48, 0x3B, 0x04, 0x24)             # cmp rax,[rsp]
          a.emit(0x0F, CMP_SETCC[op], 0xC0, 0x0F, 0xB6, 0xC0)   # setcc al; movzx eax,al   (does the link hold?)
          a.emit(0x50)                                 # push rax
          self.release_slot(16)                        # the previous operand is not needed any more
          a.emit(0x58)                                 # pop rax   (the link)
          a.emit(0x59)                                 # pop rcx   (this operand)
          a.emit(0x48, 0x89, 0x0C, 0x24)               # mov [rsp],rcx   (it is the next "previous")
          a.emit(0x48, 0x85, 0xC0)                     # test rax,rax
          a.jcc(4, lf)                                 # stop at the first false link
        a.emit(0x48, 0x8B, 0x04, 0x24)                 # mov rax,[rsp]   (the last operand)
        self.release()
        a.emit(0xB8, 1, 0, 0, 0)                       # mov eax,1
        a.jmp(le)
        a.label(lf)
        a.emit(0x48, 0x8B, 0x04, 0x24)                 # mov rax,[rsp]   (the operand of the false link)
        self.release()
        a.emit(0x31, 0xC0)                             # xor eax,eax
        a.label(le)
        a.emit(0x48, 0x83, 0xC4, 0x08)                 # add rsp,8
        return
      for i, op in enumerate(ops):
        self.expr(xs[i + 1])                         # each operand is evaluated once
        a.emit(0x48, 0x89, 0xC2)                     # mov rdx,rax
        a.emit(0x48, 0x8B, 0x0C, 0x24)               # mov rcx,[rsp]
        if tys[i] == tys[i + 1] and tys[i] in ("str", "text"):
          a.emit(0x48, 0x89, 0x14, 0x24)             # mov [rsp],rdx   (the helper clobbers rdx; this operand is the next "previous")
          a.emit(0x48, 0x89, 0xC8)                   # mov rax,rcx     (previous string)
          a.emit(0x48, 0x89, 0xD1)                   # mov rcx,rdx     (this string)
          a.call("rt_textcmp" if tys[i] == "text" else "rt_strcmp")   # rax = -1, 0 or 1
          a.emit(0x48, 0x83, 0xF8, 0x00)             # cmp rax,0
          a.jcc(FAIL_CC[op], lf)
        elif "float" in (tys[i], tys[i + 1]):
          self.load_xmm(0, 1, tys[i])                  # previous operand (rcx) -> xmm0
          self.load_xmm(1, 2, tys[i + 1])              # this operand (rdx) -> xmm1
          self.fcmp_false(op, lf)
        else:
          a.emit(0x48, 0x39, 0xD1)                   # cmp rcx,rdx
          a.jcc(FAIL_CC[op], lf)                     # stop at the first false link
        if i < len(ops) - 1 and not (tys[i] == tys[i + 1] and tys[i] in ("str", "text")):
          a.emit(0x48, 0x89, 0x14, 0x24)           # mov [rsp],rdx
      a.emit(0xB8, 1, 0, 0, 0)                         # mov eax,1
      a.jmp(le)
      a.label(lf)
      a.emit(0x31, 0xC0)                               # xor eax,eax
      a.label(le)
      a.emit(0x48, 0x83, 0xC4, 0x08)                   # add rsp,8
    elif k == "cond":                                    # c ? a ! b
      lel, len_ = a.new_label("cd_else"), a.new_label("cd_end")
      tres = self.tk(e)
      self.expr(e[1])
      self.test_rax(self.tk(e[1]))
      a.jcc(4, lel)
      for branch, lab in ((e[2], len_), (e[3], None)):
        self.expr(branch)
        if tres == "float" and self.tk(branch) == "int":
          a.emit(0xF2, 0x48, 0x0F, 0x2A, 0xC0)         # cvtsi2sd xmm0,rax   (an int branch becomes float)
          a.emit(0x66, 0x48, 0x0F, 0x7E, 0xC0)         # movq rax,xmm0
        if lab is not None:
          a.jmp(lab)
          a.label(lel)
      a.label(len_)
    elif k == "elvis":                                   # x ?! y: x is computed once and kept if it is true
      no, end = a.new_label("el_no"), a.new_label("el_end")
      kind, tres = self.tk(e[1]), self.tk(e)
      self.expr(e[1])
      a.emit(0x50)                                       # push rax   (x)
      if kind in ("array", "dict"):                      # true when not empty; an object is not 0 even when it is
        a.emit(0x48, 0x85, 0xC0)                         # test rax,rax
        a.jcc(4, no)
        if kind == "dict":
          a.emit(0x48, 0x8B, 0x00)                       # mov rax,[rax]   (the array of keys)
        a.emit(0x48, 0x8B, 0x00)                         # mov rax,[rax]   (the length)
      if kind == "float":
        a.emit(0x48, 0x89, 0xC1, 0x48, 0xD1, 0xE1)       # mov rcx,rax; shl rcx,1   (drops the sign bit)
      else:
        a.emit(0x48, 0x85, 0xC0)                         # test rax,rax
      a.jcc(4, no)
      a.emit(0x58)                                       # pop rax
      if tres == "float" and kind == "int":
        a.emit(0xF2, 0x48, 0x0F, 0x2A, 0xC0, 0x66, 0x48, 0x0F, 0x7E, 0xC0)  # cvtsi2sd xmm0,rax; movq rax,xmm0
      a.jmp(end)
      a.label(no)
      a.emit(0x58)                                       # pop rax
      if kind in PTR_KINDS:
        self.release()                                   # x is not the result
      self.expr(e[2])
      if tres == "float" and self.tk(e[2]) == "int":
        a.emit(0xF2, 0x48, 0x0F, 0x2A, 0xC0, 0x66, 0x48, 0x0F, 0x7E, 0xC0)
      a.label(end)
    elif k == "not":
      self.expr(e[1])
      self.test_rax(self.tk(e[1]))
      a.emit(0x0F, 0x94, 0xC0, 0x0F, 0xB6, 0xC0)       # sete al; movzx eax,al
    elif k == "and":
      lf, le = a.new_label("and_f"), a.new_label("and_e")
      self.expr(e[1])
      self.test_rax(self.tk(e[1]))
      a.jcc(4, lf)
      self.expr(e[2])
      self.test_rax(self.tk(e[2]))
      a.emit(0x0F, 0x95, 0xC0, 0x0F, 0xB6, 0xC0)       # setne al; movzx eax,al
      a.jmp(le)
      a.label(lf)
      a.emit(0x31, 0xC0)                               # xor eax,eax
      a.label(le)
    elif k == "or":
      lt, le = a.new_label("or_t"), a.new_label("or_e")
      self.expr(e[1])
      self.test_rax(self.tk(e[1]))
      a.jcc(5, lt)
      self.expr(e[2])
      self.test_rax(self.tk(e[2]))
      a.emit(0x0F, 0x95, 0xC0, 0x0F, 0xB6, 0xC0)
      a.jmp(le)
      a.label(lt)
      a.emit(0xB8, 1, 0, 0, 0)                         # mov eax,1
      a.label(le)
    elif k == "bin" and e[1] in ("/", "\\") and e[3] == ("num", 1) and self.tk(e[2]) in ("int", "float"):
      self.expr(e[2])                                    # x/1: an int becomes a float; x\1: a float becomes an int (floor); otherwise nothing to do
      if e[1] == "/" and self.tk(e[2]) == "int":
        a.emit(0xF2, 0x48, 0x0F, 0x2A, 0xC0)             # cvtsi2sd xmm0,rax
        a.emit(0x66, 0x48, 0x0F, 0x7E, 0xC0)             # movq rax,xmm0
      elif e[1] == "\\" and self.tk(e[2]) == "float":
        a.emit(0x66, 0x48, 0x0F, 0x6E, 0xC0)             # movq xmm0,rax
        a.emit(0x66, 0x0F, 0x3A, 0x0B, 0xC0, 0x09)       # roundsd xmm0,xmm0,9   (floor)
        a.emit(0xF2, 0x48, 0x0F, 0x2D, 0xC0)             # cvtsd2si rax,xmm0     (nan and out of range: the smallest int, as `\` always did)
        # (a float divided by 1 and an int divided by 1 with `\` are the value itself)
    elif k == "bin" and e[1] == "*" and (self.tk(e[2]) in ("str", "text") or self.tk(e[3]) in ("str", "text")):   # s * n, n * s: a new string
      left_is_str = self.tk(e[2]) in ("str", "text")
      kind = self.tk(e[2] if left_is_str else e[3])
      s_off, n_off = (8, 0) if left_is_str else (0, 8)
      self.expr(e[2])
      a.emit(0x50)                                     # push rax
      self.expr(e[3])
      a.emit(0x50)                                     # push rax
      zero, done = a.new_label("rep_zero"), a.new_label("rep_done")
      a.emit(0x48, 0x8B, 0x4C, 0x24, n_off)            # mov rcx,[rsp+n]
      a.emit(0x48, 0x85, 0xC9)                         # test rcx,rcx
      a.jcc(8, "rt_badrepeat")                         # js: a negative count
      a.emit(0x48, 0x8B, 0x54, 0x24, s_off)            # mov rdx,[rsp+s]
      a.jcc(4, zero)                                   # jz: no repeats
      a.emit(0x48, 0x85, 0xD2)                         # test rdx,rdx
      a.jcc(4, zero)                                   # an empty string stays empty
      a.emit(0x48, 0x8B, 0x02)                         # mov rax,[rdx]   (length)
      a.emit(0x48, 0x0F, 0xAF, 0xC1)                   # imul rax,rcx
      a.jcc(0, "rt_nomem")                             # jo
      a.emit(0x49, 0xB8, struct.pack("<q", 1 << 36))   # mov r8,2^36
      a.emit(0x4C, 0x39, 0xC0)                         # cmp rax,r8
      a.jcc(7, "rt_nomem")                             # ja: far too long
      a.emit(0x50)                                     # push rax   (the length)
      if kind == "text":
        a.emit(0x48, 0x8D, 0x0C, 0x85, struct.pack("<I", 8))   # lea rcx,[rax*4+8]
      else:
        a.emit(0x48, 0x8D, 0x48, 0x08)                 # lea rcx,[rax+8]
      a.call("rt_alloc")
      a.emit(0x5A)                                     # pop rdx
      a.emit(0x48, 0x89, 0x10)                         # mov [rax],rdx   (length)
      a.emit(0x48, 0x8B, 0x54, 0x24, s_off)            # mov rdx,[rsp+s]
      a.emit(0x48, 0x8B, 0x4C, 0x24, n_off)            # mov rcx,[rsp+n]
      a.emit(0x41, 0xB8, struct.pack("<I", 4 if kind == "text" else 1))   # mov r8d,bytes of a character
      a.call("rt_str_repeat")
      a.jmp(done)
      a.label(zero)
      a.emit(0x31, 0xC0)                               # xor eax,eax   (the empty string)
      a.label(done)
      a.emit(0x50)                                     # push rax   (result)
      self.release_slot(s_off + 8)                     # the string operand
      a.emit(0x58)                                     # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x10)                   # add rsp,16
    elif k == "bin" and e[1] == "/" and self.is_replace(e):   # s / a / b: one routine instead of a split and a join
      for x in (e[2][2], e[2][3], e[3]):
        self.expr(x)
        a.emit(0x50)                                     # push rax   (s, then a, then b)
      a.emit(0x48, 0x8B, 0x0C, 0x24)                     # mov rcx,[rsp]      (b)
      a.emit(0x48, 0x8B, 0x54, 0x24, 0x08)               # mov rdx,[rsp+8]    (a)
      a.emit(0x48, 0x8B, 0x44, 0x24, 0x10)               # mov rax,[rsp+16]   (s)
      a.emit(0x41, 0xB8, struct.pack("<I", 4 if self.tk(e[3]) == "text" else 1))   # mov r8d,size of a character
      a.call("rt_replace")
      a.emit(0x50)                                       # push rax   (result)
      for off in (8, 16, 24):
        self.release_slot(off)
      a.emit(0x58)                                       # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x18)                     # add rsp,24
    elif k == "bin" and e[1] == "/" and self.tk(e[2]) in ("str", "text", "array"):   # array / sep: join into a string; s / sep: split into an array (both operands are owned temporaries)
      join = self.tk(e[2]) == "array"
      self.expr(e[2])
      a.emit(0x50)                                     # push rax   (left)
      self.expr(e[3])
      a.emit(0x50)                                     # push rax   (right: the separator)
      a.emit(0x48, 0x89, 0xC2)                         # mov rdx,rax
      a.emit(0x48, 0x8B, 0x44, 0x24, 0x08)             # mov rax,[rsp+8]
      a.emit(0x41, 0xB8, struct.pack("<I", 4 if self.tk(e[3]) == "text" else 1))   # mov r8d,size of a character
      a.call("rt_join" if join else "rt_split_sep")    # rax = the new string / the new array
      a.emit(0x50)                                     # push rax   (result)
      self.release_slot(8)                             # right
      self.release_slot(16)                            # left
      a.emit(0x58)                                     # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x10)                   # add rsp,16
    elif k == "bin" and self.tk(e[2]) in PTR_KINDS:      # str / text: + and comparisons; fn: == and !=   (both operands are owned temporaries)
      op, tl = e[1], self.tk(e[2])
      self.expr(e[2])
      a.emit(0x50)                                     # push rax   (left)
      self.expr(e[3])
      a.emit(0x50)                                     # push rax   (right)
      a.emit(0x48, 0x89, 0xC1)                         # mov rcx,rax
      a.emit(0x48, 0x8B, 0x44, 0x24, 0x08)             # mov rax,[rsp+8]
      if op == "+":
        a.call("rt_textcat" if tl == "text" else "rt_strcat")   # a new string: [length][contents]; empty = 0
      elif tl in ("str", "text"):
        a.call("rt_textcmp" if tl == "text" else "rt_strcmp")   # rax = -1, 0 or 1
        a.emit(0x48, 0x83, 0xF8, 0x00)                 # cmp rax,0
        a.emit(0x0F, CMP_SETCC[op], 0xC0, 0x0F, 0xB6, 0xC0)    # setcc al; movzx eax,al
      else:
        a.emit(0x48, 0x39, 0xC8)                       # cmp rax,rcx
        a.emit(0x0F, CMP_SETCC[op], 0xC0, 0x0F, 0xB6, 0xC0)
      a.emit(0x50)                                     # push rax   (result)
      self.release_slot(8)                             # right
      self.release_slot(16)                            # left
      a.emit(0x58)                                     # pop rax
      a.emit(0x48, 0x83, 0xC4, 0x10)                   # add rsp,16
    elif k == "bin":
      op = e[1]
      self.expr(e[2])
      a.emit(0x50)                                     # push rax
      self.expr(e[3])
      a.emit(0x48, 0x89, 0xC1)                         # mov rcx,rax
      a.emit(0x58)                                     # pop rax
      tl, tr = self.tk(e[2]), self.tk(e[3])
      if op == "+" and tl == tr and tl in ("str", "text"):
        a.call("rt_textcat" if tl == "text" else "rt_strcat")   # a new string: [length][contents]; empty = 0
      elif op in CMP_SETCC and tl == tr and tl in ("str", "text"):
        a.call("rt_textcmp" if tl == "text" else "rt_strcmp")   # rax = -1, 0 or 1
        a.emit(0x48, 0x83, 0xF8, 0x00)               # cmp rax,0
        a.emit(0x0F, CMP_SETCC[op], 0xC0, 0x0F, 0xB6, 0xC0)  # setcc al; movzx eax,al
      elif (op in ARITH_OPS or op == "/") and self.tk(e) == "float":   # float arithmetic; an int operand is converted
        self.load_xmm(0, 0, tl)                      # left  (rax) -> xmm0
        self.load_xmm(1, 1, tr)                      # right (rcx) -> xmm1
        if op in ("+", "-", "*"):
          a.emit(0xF2, 0x0F, {"+": 0x58, "-": 0x5C, "*": 0x59}[op], 0xC1)   # addsd / subsd / mulsd xmm0,xmm1
        elif op in ("/", "%"):
          if tr == "float":
            a.emit(0x48, 0x89, 0xCA, 0x48, 0xD1, 0xE2)   # mov rdx,rcx; shl rdx,1   (+0.0 and -0.0)
          else:
            a.emit(0x48, 0x85, 0xC9)                 # test rcx,rcx
          a.jcc(4, "rt_divzero")
          if op == "/":
            a.emit(0xF2, 0x0F, 0x5E, 0xC1)           # divsd xmm0,xmm1
          else:
            a.call("rt_fmodfloor")                   # the remainder has the sign of the divisor
        else:                                        # power
          ok = a.new_label("fp_ok")
          a.call("rt_fpow")
          a.emit(0x85, 0xD2)                         # test edx,edx
          a.jcc(4, ok)
          a.emit(0x83, 0xFA, 0x01)                   # cmp edx,1
          a.jcc(4, "rt_divzero")
          a.jmp("rt_badpow")
          a.label(ok)
        a.emit(0x66, 0x48, 0x0F, 0x7E, 0xC0)         # movq rax,xmm0
      elif op == "\\" and "float" in (tl, tr):         # integer division of floats: floor(a / b) = (a - fmod(a, b)) / b, one less if the remainder was floored
        self.load_xmm(0, 0, tl)
        self.load_xmm(1, 1, tr)
        if tr == "float":
          a.emit(0x48, 0x89, 0xCA, 0x48, 0xD1, 0xE2)     # mov rdx,rcx; shl rdx,1   (+0.0 and -0.0)
        else:
          a.emit(0x48, 0x85, 0xC9)                     # test rcx,rcx
        a.jcc(4, "rt_divzero")
        a.emit(0x66, 0x0F, 0x28, 0xD0)                 # movapd xmm2,xmm0   (a)
        a.call("rt_fmodfloor")                         # xmm4 = fmod(a, b), edx = 1 if the floored remainder differs; xmm1, xmm2 are kept
        a.emit(0xF2, 0x0F, 0x5C, 0xD4)                 # subsd xmm2,xmm4
        a.emit(0xF2, 0x0F, 0x5E, 0xD1)                 # divsd xmm2,xmm1    (the quotient toward zero; a - fmod may be rounded, so it can be 13276.999999999998)
        a.emit(0xF2, 0x48, 0x0F, 0x2D, 0xC2)           # cvtsd2si rax,xmm2  (round to the nearest integer, not toward zero)
        a.emit(0x48, 0x29, 0xD0)                       # sub rax,rdx        (floor)
      elif op in CMP_SETCC and "float" in (tl, tr):    # comparison with a float: both sides as float, exactly
        lf, le = a.new_label("fc_f"), a.new_label("fc_e")
        self.load_xmm(0, 0, tl)
        self.load_xmm(1, 1, tr)
        self.fcmp_false(op, lf)
        a.emit(0xB8, 1, 0, 0, 0)                     # mov eax,1
        a.jmp(le)
        a.label(lf)
        a.emit(0x31, 0xC0)                           # xor eax,eax
        a.label(le)
      elif op == "+":
        a.emit(0x48, 0x01, 0xC8)                     # add rax,rcx
        self.ovf(e)
      elif op == "-":
        a.emit(0x48, 0x29, 0xC8)                     # sub rax,rcx
        self.ovf(e)
      elif op == "*":
        a.emit(0x48, 0x0F, 0xAF, 0xC1)               # imul rax,rcx
        self.ovf(e)
      elif op == "&":
        a.emit(0x48, 0x21, 0xC8)                     # and rax,rcx
      elif op == "|":
        a.emit(0x48, 0x09, 0xC8)                     # or rax,rcx
      elif op == "~":
        a.emit(0x48, 0x31, 0xC8)                     # xor rax,rcx
      elif op == "^":                                  # power by repeated squaring
        lp, sk, dn = a.new_label("pw_l"), a.new_label("pw_s"), a.new_label("pw_d")
        a.emit(0x48, 0x85, 0xC9)                     # test rcx,rcx
        a.jcc(8, "rt_negexp")                        # js
        a.emit(0x48, 0xC7, 0xC2, 1, 0, 0, 0)         # mov rdx,1   (result)
        a.label(lp)
        a.emit(0x48, 0x85, 0xC9)                     # test rcx,rcx
        a.jcc(4, dn)                                 # exponent 0
        a.emit(0xF6, 0xC1, 0x01)                     # test cl,1
        a.jcc(4, sk)
        a.emit(0x48, 0x0F, 0xAF, 0xD0)               # imul rdx,rax
        self.ovf(e)
        a.label(sk)
        a.emit(0x48, 0xD1, 0xE9)                     # shr rcx,1
        a.jcc(4, dn)                                 # the exponent is exhausted: no more squaring (it could overflow without need)
        a.emit(0x48, 0x0F, 0xAF, 0xC0)               # imul rax,rax
        self.ovf(e)
        a.jmp(lp)
        a.label(dn)
        a.emit(0x48, 0x89, 0xD0)                     # mov rax,rdx
      elif op in ("<<", ">>", "+>"):                   # shifts; a negative count shifts the other way
        big, neg, nbig, end = (a.new_label(n) for n in ("sh_big", "sh_neg", "sh_nbig", "sh_end"))
        a.emit(0x48, 0x85, 0xC9)                     # test rcx,rcx
        a.jcc(8, neg)                                # js
        a.emit(0x48, 0x83, 0xF9, 0x3F)               # cmp rcx,63
        a.jcc(7, big)                                # ja  (unsigned compare: 64 or more shifts everything out)
        a.emit(0x48, 0xD3, {"<<": 0xE0, ">>": 0xE8, "+>": 0xF8}[op])   # shl / shr / sar rax,cl
        a.jmp(end)
        a.label(big)
        if op == "+>":
          a.emit(0x48, 0xC1, 0xF8, 0x3F)             # sar rax,63   (all sign bits)
        else:
          a.emit(0x31, 0xC0)                         # xor eax,eax
        a.jmp(end)
        a.label(neg)
        a.emit(0x48, 0xF7, 0xD9)                     # neg rcx      (|count|; the smallest int stays huge)
        a.emit(0x48, 0x83, 0xF9, 0x3F)               # cmp rcx,63
        a.jcc(7, nbig)
        a.emit(0x48, 0xD3, {"<<": 0xE8, ">>": 0xE0, "+>": 0xE0}[op])   # the opposite shift: shr / shl / shl rax,cl
        a.jmp(end)
        a.label(nbig)
        a.emit(0x31, 0xC0)                           # xor eax,eax
        a.label(end)
      elif op in ("<*", "*>"):                         # rotate; the count is taken modulo 64 by the hardware
        a.emit(0x48, 0xD3, 0xC0 if op == "<*" else 0xC8)   # rol / ror rax,cl
      elif op in ("\\", "%"):
        a.emit(0x48, 0x85, 0xC9)                     # test rcx,rcx
        a.jcc(4, "rt_divzero")
        dv, dend = a.new_label("dv_n"), a.new_label("dv_e")
        a.emit(0x48, 0x83, 0xF9, 0xFF)               # cmp rcx,-1   (idiv traps for the smallest int / -1)
        a.jcc(5, dv)                                 # jne
        if op == "\\":
          a.emit(0x48, 0xF7, 0xD8)                   # neg rax
          self.ovf(e)
        else:
          a.emit(0x31, 0xC0)                         # xor eax,eax   (the remainder is 0)
        a.jmp(dend)
        a.label(dv)
        a.emit(0x48, 0x99, 0x48, 0xF7, 0xF9)         # cqo; idiv rcx   (rax = quotient toward zero, rdx = remainder with the sign of the dividend)
        lf = a.new_label("fl_ok")                    # floor: if the remainder is not 0 and has the other sign than the divisor,
        a.emit(0x48, 0x85, 0xD2)                     # the quotient is one less and the remainder is bigger by the divisor
        a.jcc(4, lf)                                 # test rdx,rdx; jz
        a.emit(0x49, 0x89, 0xD0)                     # mov r8,rdx
        a.emit(0x49, 0x31, 0xC8)                     # xor r8,rcx   (the sign bit tells whether the signs differ)
        a.jcc(9, lf)                                 # jns
        if op == "\\":
          a.emit(0x48, 0xFF, 0xC8)                   # dec rax
        else:
          a.emit(0x48, 0x01, 0xCA)                   # add rdx,rcx
        a.label(lf)
        if op == "%":
          a.emit(0x48, 0x89, 0xD0)                 # mov rax,rdx
        a.label(dend)
      else:
        a.emit(0x48, 0x39, 0xC8)                     # cmp rax,rcx
        a.emit(0x0F, CMP_SETCC[op], 0xC0)            # setcc al
        a.emit(0x0F, 0xB6, 0xC0)                     # movzx eax,al
    else:
      raise AssertionError(k)

  # -- statements
  def stmts(self, lst):
    for s in lst:
      self.stmt(s)

  def stmt(self, s):
    a, k = self.a, s[0]
    if k == "cpush":                                     # an item of the array of the comprehension (at [rsp]: the statements keep the stack balanced)
      objs = self.tk(s[1]) in PTR_KINDS
      room = a.new_label("cp_room")
      self.expr(s[1])
      a.emit(0x50)                                       # push rax   (the value)
      a.emit(0x48, 0x8B, 0x54, 0x24, 0x08)               # mov rdx,[rsp+8]   (the array)
      a.emit(0x48, 0x8B, 0x0A)                           # mov rcx,[rdx]     (the length)
      a.emit(0x48, 0x3B, 0x4A, 0x08)                     # cmp rcx,[rdx+8]   (the capacity)
      a.jcc(2, room)                                     # jb: there is room
      a.emit(0x48, 0x89, 0xD0)                           # mov rax,rdx
      a.emit(0x41, 0xB8, struct.pack("<I", 1 if objs else 0))   # mov r8d,objects
      a.call("rt_comp_grow")                             # rax = a bigger array (the old one is freed)
      a.emit(0x48, 0x89, 0x44, 0x24, 0x08)               # mov [rsp+8],rax
      a.emit(0x48, 0x89, 0xC2)                           # mov rdx,rax
      a.emit(0x48, 0x8B, 0x0A)                           # mov rcx,[rdx]
      a.label(room)
      a.emit(0x48, 0x8B, 0x72, 0x10)                     # mov rsi,[rdx+16]  (the items)
      a.emit(0x58)                                       # pop rax   (the value)
      a.emit(0x48, 0x89, 0x04, 0xCE)                     # mov [rsi+rcx*8],rax
      a.emit(0x48, 0xFF, 0xC1)                           # inc rcx
      a.emit(0x48, 0x89, 0x0A)                           # mov [rdx],rcx
    elif k == "append":                                  # a ++= x: one item at the end of the array of the variable (s[1]); a shared array is copied first, a full one grows
      base = s[1]
      objs = self.elem_kind(base) in PTR_KINDS
      room = a.new_label("ap_room")
      self.expr(s[2])
      a.emit(0x50)                                       # push rax   (the item: owned, it moves into the array)
      self.cow_array(base, objs)                         # the variable holds its own array
      self.var_load(base[1], base[2], base[3], False)    # rax = the array (not a new reference)
      a.emit(0x48, 0x89, 0xC2)                           # mov rdx,rax
      a.emit(0x48, 0x8B, 0x0A)                           # mov rcx,[rdx]     (the length)
      a.emit(0x48, 0x3B, 0x4A, 0x08)                     # cmp rcx,[rdx+8]   (the capacity)
      a.jcc(2, room)                                     # jb: there is room
      a.emit(0x48, 0x83, 0x40, 0xF8, 0x08)               # add qword [rax-8],8   (one more reference: the variable store below releases the old array)
      a.emit(0x41, 0xB8, struct.pack("<I", 1 if objs else 0))   # mov r8d,objects
      a.call("rt_comp_grow")                             # rax = a bigger array (the items moved, the old one is empty)
      self.var_store(base[1], base[2], base[3], "array")
      self.var_load(base[1], base[2], base[3], False)    # rax = the new array
      a.emit(0x48, 0x89, 0xC2)                           # mov rdx,rax
      a.emit(0x48, 0x8B, 0x0A)                           # mov rcx,[rdx]
      a.label(room)
      a.emit(0x48, 0x8B, 0x72, 0x10)                     # mov rsi,[rdx+16]  (the items)
      a.emit(0x58)                                       # pop rax   (the item)
      a.emit(0x48, 0x89, 0x04, 0xCE)                     # mov [rsi+rcx*8],rax
      a.emit(0x48, 0xFF, 0xC1)                           # inc rcx
      a.emit(0x48, 0x89, 0x0A)                           # mov [rdx],rcx
    elif k == "assign":
      inplace = self.types.get(("inplace", id(s)))        # a = a op x on an array of numbers: a loop on the items (the checker made it)
      v = s[2]
      if inplace is not None:
        self.stmts(inplace)
      elif (v[0] == "bin" and v[1] == "+" and v[2][0] == "var" and v[2][1] == s[1] and v[2][3] == s[4]
            and self.tk(v) in ("str", "text") and self.tk(v[3]) == self.tk(v) and self.tk(v[2]) == self.tk(v)
            and ("lifted", id(v)) not in self.types):
        self.append_string(s, v)
      else:
        self.expr(s[2])
        self.var_store(s[1], s[3], s[4], self.tk(s[2]))
    elif k == "fn":
      pass                                             # created on scope entry (hoisted)
    elif k == "return":
      if s[1] is None:
        a.emit(0x31, 0xC0)
      elif s[1][0] == "tuple":                         # return a, b, c: compute all (owned), the first goes to rax, the others to the result buffer
        items = s[1][1]
        n = len(items)
        for x in items:
          self.expr(x)
          a.emit(0x50)                                 # push rax
        a.emit(0x48, 0x8B, 0x84, 0x24, struct.pack("<i", 8 * (n - 1)))   # mov rax,[rsp+8(n-1)]    the first value
        for j in range(1, n):
          a.emit(0x48, 0x8B, 0x8C, 0x24, struct.pack("<i", 8 * (n - 1 - j)))   # mov rcx,[rsp+8(n-1-j)]
          a.rip([0x48, 0x89, 0x0D], f"ret:{j - 1}")    # mov [ret:j-1],rcx
        a.emit(0x48, 0x81, 0xC4, struct.pack("<i", 8 * n))   # add rsp,8n
      else:
        self.expr(s[1])
      a.jmp(self.exit_label)
    elif k == "take":
      self.take(s[1])
    elif k == "put":
      self.put(s[1][1])
    elif k == "delete":
      self.delete(s[1], s[3])
    elif k == "exprstmt":
      self.expr(s[1])
      tt = prune(self.types.get(id(s[1]), INT))
      if tt.kind == "tuple":                           # a call that returns several values, not used: release all of them
        for j, pt in enumerate(tt.params):
          if code_kind(prune(pt).kind) in PTR_KINDS:
            if j:
              a.rip([0x48, 0x8B, 0x05], f"ret:{j - 1}")   # mov rax,[ret:j-1]
            self.release()
          elif j == 0:
            pass
      elif self.tk(s[1]) in PTR_KINDS:                 # the result of a call is not used: release it
        self.release()
    elif k == "skip":
      pass
    elif k == "block":
      self.stmts(s[1])
    elif k == "print":                                     # (print, items, line, separator, newline?, target): target = (opened here?, node) of `>>h` `+>f` `*>f`
      sep, newline, target = s[3], s[4], s[5]
      blank = self.strings.index(b" ")
      def to_file(depth):                                  # until swap_back: the output goes to the file (its Windows handle is `depth` words above [rsp])
        if target is not None:
          if depth:
            a.emit(0x4C, 0x8B, 0x5C, 0x24, 8 * depth)      # mov r11,[rsp+8*depth]
          else:
            a.emit(0x4C, 0x8B, 0x1C, 0x24)                 # mov r11,[rsp]
          a.rip([0x4C, 0x89, 0x1D], "stdout")              # mov [stdout],r11
      def swap_back():
        if target is not None:
          a.rip([0x4C, 0x8B, 0x1D], "stdout_real")         # mov r11,[stdout_real]
          a.rip([0x4C, 0x89, 0x1D], "stdout")              # mov [stdout],r11
      def print_literal(idx):
        to_file(0)
        a.rip([0x48, 0x8D, 0x0D], f"str:{idx}")            # lea rcx,[str]
        a.emit(0xBA, struct.pack("<I", len(self.strings[idx])))  # mov edx,len
        a.call("rt_print_str")
        swap_back()
      if target is not None:
        self.expr(target[1])                               # the handle (`+>f` and `*>f` open the file: they are handles too)
        a.emit(0x50)                                       # push rax   (the handle)
        a.call("rt_hout")                                  # rax = its Windows handle: a runtime error if it is not open for writing
        a.emit(0x50)                                       # push rax
      for n, (kind, v) in enumerate(s[1]):
        if n and sep:
          print_literal(blank)
        if kind == "str":
          print_literal(v)
        else:
          v = self.types.get(("shown", id(v)), v)          # a nested array / dictionary: a call that makes a str
          self.expr(v)
          tv = self.tk(v)
          pushed = tv in PTR_KINDS
          if pushed:
            a.emit(0x50)                               # push rax   (the str / text / array: released after printing)
          to_file(1 if pushed else 0)
          if tv == "dict":                             # k:v k:v, separated by a blank
            kk, vk = self.dict_kinds(v)
            a.emit(0x48, 0x8D, 0x15)                   # lea rdx,[rip+the routine that prints a key]
            a._ref({1: "rt_print_value_str", 2: "rt_print_value_text"}.get(kk, "rt_print_int"))
            a.emit(0x4C, 0x8D, 0x05)                   # lea r8,[rip+the routine that prints a value]
            a._ref({"float": "rt_print_float", "str": "rt_print_value_str", "text": "rt_print_value_text", "fn": "rt_print_fn"}.get(vk, "rt_print_int"))
            a.call("rt_print_dict")
          elif tv == "array":                          # the items one after another, separated by a blank
            a.emit(0x48, 0x8D, 0x15)                   # lea rdx,[rip+the routine that prints one item]
            a._ref({"float": "rt_print_float", "str": "rt_print_value_str", "text": "rt_print_value_text", "fn": "rt_print_fn"}.get(self.elem_kind(v), "rt_print_int"))
            a.call("rt_print_array")
          else:
            a.call({"str": "rt_print_value_str", "text": "rt_print_value_text", "float": "rt_print_float", "fn": "rt_print_fn"}.get(tv, "rt_print_int"))
          swap_back()
          if pushed:
            a.emit(0x58)                               # pop rax
            self.release()
      if newline:
        print_literal(0)
      if target is not None:
        if target[0]:                                  # `+>f` `*>f`: the file was opened here: close it
          a.emit(0x48, 0x8B, 0x44, 0x24, 0x08)         # mov rax,[rsp+8]   the handle
          a.call("rt_close")
        a.emit(0x48, 0x83, 0xC4, 0x10)                 # add rsp,16
    elif k == "if":
      le = a.new_label("if_end")
      self.expr(s[1])
      self.test_rax(self.tk(s[1]))
      if s[3]:
        lelse = a.new_label("if_else")
        a.jcc(4, lelse)
        self.stmts(s[2])
        a.jmp(le)
        a.label(lelse)
        self.stmts(s[3])
      else:
        a.jcc(4, le)
        self.stmts(s[2])
      a.label(le)
    elif k == "while":
      ls, le = a.new_label("wh_start"), a.new_label("wh_end")
      a.label(ls)
      self.expr(s[1])
      self.test_rax(self.tk(s[1]))
      a.jcc(4, le)
      self.loops.append((ls, le))
      self.stmts(s[2])
      self.loops.pop()
      a.jmp(ls)
      a.label(le)
    elif k == "loop":                                    # init; Ls: [if !cond goto Le]; body; Lc: step; goto Ls; Le:
      self.stmts(s[1])
      ls, lc, le = a.new_label("lp_start"), a.new_label("lp_next"), a.new_label("lp_end")
      a.label(ls)
      if s[2] is not None:
        self.expr(s[2])
        self.test_rax(self.tk(s[2]))
        a.jcc(4, le)
      self.loops.append((lc, le))
      self.stmts(s[3])
      a.label(lc)
      self.stmts(s[4])
      self.loops.pop()
      a.jmp(ls)
      a.label(le)
    elif k == "break":
      a.jmp(self.loops[-1][1])
    elif k == "continue":
      a.jmp(self.loops[-1][0])
    elif k == "exit":
      self.expr(s[1])
      if self.g.flags["m"]:
        a.emit(0x50)                                   # push rax
        a.call("rt_heapstats")
        a.emit(0x58)                                   # pop rax
      a.emit(0x48, 0x89, 0xC1)                         # mov rcx,rax
      self.exit_process()
    else:
      raise AssertionError(k)

  def exit_process(self):
    a = self.a
    if self.console:                                     # \\61 changes the colors: they are put back (rcx: the exit code)
      a.emit(0x48, 0x83, 0xE4, 0xF0, 0x51, 0x51)         # and rsp,-16; push rcx; push rcx
      a.call("rt_con_restore")
      a.emit(0x59, 0x59)                                 # pop rcx; pop rcx
    a.emit(0x48, 0x83, 0xE4, 0xF0)                       # and rsp,-16
    a.emit(0x48, 0x83, 0xEC, 0x20)                       # sub rsp,32 (shadow space)
    a.rip([0xFF, 0x15], "ExitProcess")                   # call [ExitProcess]

  # -- whole program
  def program(self, ast):
    a = self.a
    self.analyze(ast, self.g)
    self.alloc_flags()
    a.label("main")
    a.emit(0x48, 0x83, 0xEC, 0x28)                       # sub rsp,0x28 (align + shadow)
    a.emit(0xB9, struct.pack("<i", -11))                 # mov ecx,STD_OUTPUT_HANDLE
    a.rip([0xFF, 0x15], "GetStdHandle")
    a.rip([0x48, 0x89, 0x05], "stdout")
    a.rip([0x48, 0x89, 0x05], "stdout_real")             # (print >>h .. puts another one into [stdout] for a while)
    a.emit(0xB9, struct.pack("<I", 65001))               # mov ecx,CP_UTF8
    a.rip([0xFF, 0x15], "SetConsoleOutputCP")
    a.rip([0xFF, 0x15], "GetProcessHeap")
    a.rip([0x48, 0x89, 0x05], "heap")
    if self.console:                                     # [con_attr]: the colors at the start + 1 (0: no console)
      a.emit(0xB8, 4, 0, 0, 0)                           # mov eax,4
      a.call("rt_con_query")
      a.emit(0x48, 0xFF, 0xC0)                           # inc rax
      a.rip([0x48, 0x89, 0x05], "con_attr")
    self.hoist(self.g)
    self.stmts(ast)
    if self.g.flags["m"]:
      a.call("rt_heapstats")
    a.emit(0x31, 0xC9)                                   # xor ecx,ecx
    self.exit_process()
    while self.queue:                                    # user functions (may queue nested ones)
      self.gen_function(self.queue.pop(0))
    self.emit_uninit_stubs()
    rt_begin = len(a.code)
    self.runtime()
    if PRUNE_RUNTIME:
      a.prune(rt_begin)                                  # the routines of the runtime that no call reaches are not in the .exe
    a.resolve_labels()
    return a

  def runtime(self):
    a = self.a
    prologue = [0x55, 0x48, 0x89, 0xE5, 0x48, 0x83, 0xEC, 0x30, 0x48, 0x83, 0xE4, 0xF0]
    epilogue = [0x48, 0x89, 0xEC, 0x5D, 0xC3]

    # rt_print_str: rcx = pointer, rdx = length
    a.label("rt_print_str")
    a.emit(prologue)
    a.emit(0x49, 0x89, 0xD0)                             # mov r8,rdx
    a.emit(0x48, 0x89, 0xCA)                             # mov rdx,rcx
    a.rip([0x48, 0x8B, 0x0D], "stdout")                  # mov rcx,[stdout]
    a.rip([0x4C, 0x8D, 0x0D], "written")                 # lea r9,[written]
    a.emit(0x48, 0xC7, 0x44, 0x24, 0x20, 0, 0, 0, 0)     # mov qword [rsp+32],0
    a.rip([0xFF, 0x15], "WriteFile")
    a.emit(epilogue)

    # rt_print_value_str: rax = null (empty) or pointer to [u64 length][bytes]
    a.label("rt_print_value_str")
    empty = a.new_label("ps_empty")
    a.emit(0x48, 0x85, 0xC0)                             # test rax,rax
    a.jcc(4, empty)
    a.emit(0x48, 0x8B, 0x10)                             # mov rdx,[rax] (length)
    a.emit(0x48, 0x8D, 0x48, 0x08)                       # lea rcx,[rax+8] (contents)
    a.jmp("rt_print_str")
    a.label(empty)
    a.emit(0xC3)                                         # ret

    # rt_print_value_text: rax = null or [u64 code-point count][u32 code points].
    # The code points are encoded as UTF-8 into a 1024-byte buffer on the stack; the buffer is written with one WriteFile
    # when it is nearly full and at the end (not one call per character).
    # Registers: r8 = next code point, r9 = how many are left, r10 = next output byte, r11 = flush limit (buffer + 1020).
    # Frame: [rsp .. rsp+0x20) shadow space, [rsp+0x20] 5th argument, buffer at rsp+0x30; r8, r9 are saved at [rbp-8], [rbp-16] over WriteFile.
    t_loop, t_final, t_flush, t_done = (a.new_label(n) for n in ("pt_loop", "pt_final", "pt_flush", "pt_done"))
    t_one, t_two, t_three = (a.new_label(n) for n in ("pt_one", "pt_two", "pt_three"))
    a.label("rt_print_value_text")
    a.emit(0x55, 0x48, 0x89, 0xE5)                       # push rbp; mov rbp,rsp
    a.emit(0x48, 0x81, 0xEC, struct.pack("<I", 0x460))   # sub rsp,0x460
    a.emit(0x48, 0x83, 0xE4, 0xF0)                       # and rsp,-16
    a.emit(0x48, 0x85, 0xC0)                             # test rax,rax
    a.jcc(4, t_done)                                     # empty text: nothing to print
    a.emit(0x4C, 0x8B, 0x08)                             # mov r9,[rax]        count
    a.emit(0x4C, 0x8D, 0x40, 0x08)                       # lea r8,[rax+8]      first code point
    a.emit(0x4C, 0x8D, 0x54, 0x24, 0x30)                 # lea r10,[rsp+0x30]  buffer
    a.emit(0x4C, 0x8D, 0x9C, 0x24, struct.pack("<I", 0x30 + 1020))   # lea r11,[rsp+0x30+1020]
    a.label(t_loop)
    a.emit(0x4D, 0x85, 0xC9)                             # test r9,r9
    a.jcc(4, t_final)
    a.emit(0x4D, 0x39, 0xDA)                             # cmp r10,r11
    a.jcc(7, t_flush)                                    # ja: no room for 4 more bytes
    a.emit(0x41, 0x8B, 0x00)                             # mov eax,[r8]
    a.emit(0x49, 0x83, 0xC0, 0x04)                       # add r8,4
    a.emit(0x49, 0xFF, 0xC9)                             # dec r9
    a.emit(0x3D, struct.pack("<I", 0x80))                # cmp eax,0x80
    a.jcc(2, t_one)                                      # jb
    a.emit(0x3D, struct.pack("<I", 0x800))               # cmp eax,0x800
    a.jcc(2, t_two)
    a.emit(0x3D, struct.pack("<I", 0x10000))             # cmp eax,0x10000
    a.jcc(2, t_three)
    a.emit(0x89, 0xC1, 0xC1, 0xE9, 18, 0x80, 0xC9, 0xF0) # four bytes: ecx = cp>>18 | 0xF0
    a.emit(0x41, 0x88, 0x0A)                             # mov [r10],cl
    a.emit(0x89, 0xC1, 0xC1, 0xE9, 12, 0x80, 0xE1, 0x3F, 0x80, 0xC9, 0x80)   # cl = (cp>>12)&0x3F | 0x80
    a.emit(0x41, 0x88, 0x4A, 0x01)                       # mov [r10+1],cl
    a.emit(0x89, 0xC1, 0xC1, 0xE9, 6, 0x80, 0xE1, 0x3F, 0x80, 0xC9, 0x80)    # cl = (cp>>6)&0x3F | 0x80
    a.emit(0x41, 0x88, 0x4A, 0x02)                       # mov [r10+2],cl
    a.emit(0x24, 0x3F, 0x0C, 0x80)                       # al = cp&0x3F | 0x80
    a.emit(0x41, 0x88, 0x42, 0x03)                       # mov [r10+3],al
    a.emit(0x49, 0x83, 0xC2, 0x04)                       # add r10,4
    a.jmp(t_loop)
    a.label(t_three)
    a.emit(0x89, 0xC1, 0xC1, 0xE9, 12, 0x80, 0xC9, 0xE0) # ecx = cp>>12 | 0xE0
    a.emit(0x41, 0x88, 0x0A)                             # mov [r10],cl
    a.emit(0x89, 0xC1, 0xC1, 0xE9, 6, 0x80, 0xE1, 0x3F, 0x80, 0xC9, 0x80)    # cl = (cp>>6)&0x3F | 0x80
    a.emit(0x41, 0x88, 0x4A, 0x01)                       # mov [r10+1],cl
    a.emit(0x24, 0x3F, 0x0C, 0x80)                       # al = cp&0x3F | 0x80
    a.emit(0x41, 0x88, 0x42, 0x02)                       # mov [r10+2],al
    a.emit(0x49, 0x83, 0xC2, 0x03)                       # add r10,3
    a.jmp(t_loop)
    a.label(t_two)
    a.emit(0x89, 0xC1, 0xC1, 0xE9, 6, 0x80, 0xC9, 0xC0)  # ecx = cp>>6 | 0xC0
    a.emit(0x41, 0x88, 0x0A)                             # mov [r10],cl
    a.emit(0x24, 0x3F, 0x0C, 0x80)                       # al = cp&0x3F | 0x80
    a.emit(0x41, 0x88, 0x42, 0x01)                       # mov [r10+1],al
    a.emit(0x49, 0x83, 0xC2, 0x02)                       # add r10,2
    a.jmp(t_loop)
    a.label(t_one)
    a.emit(0x41, 0x88, 0x02)                             # mov [r10],al
    a.emit(0x49, 0xFF, 0xC2)                             # inc r10
    a.jmp(t_loop)
    a.label(t_final)
    a.emit(0x48, 0x8D, 0x54, 0x24, 0x30)                 # lea rdx,[rsp+0x30]
    a.emit(0x49, 0x39, 0xD2)                             # cmp r10,rdx
    a.jcc(4, t_done)                                     # nothing left in the buffer
    a.label(t_flush)                                     # write the buffer, then go on (back to t_loop; at the end t_final finds it empty)
    a.emit(0x4C, 0x89, 0x45, 0xF8)                       # mov [rbp-8],r8
    a.emit(0x4C, 0x89, 0x4D, 0xF0)                       # mov [rbp-16],r9
    a.emit(0x48, 0x8D, 0x54, 0x24, 0x30)                 # lea rdx,[rsp+0x30]   buffer
    a.emit(0x4D, 0x89, 0xD0)                             # mov r8,r10
    a.emit(0x49, 0x29, 0xD0)                             # sub r8,rdx           number of bytes
    a.rip([0x48, 0x8B, 0x0D], "stdout")                  # mov rcx,[stdout]
    a.rip([0x4C, 0x8D, 0x0D], "written")                 # lea r9,[written]
    a.emit(0x48, 0xC7, 0x44, 0x24, 0x20, 0, 0, 0, 0)     # mov qword [rsp+0x20],0
    a.rip([0xFF, 0x15], "WriteFile")
    a.emit(0x4C, 0x8B, 0x45, 0xF8)                       # mov r8,[rbp-8]
    a.emit(0x4C, 0x8B, 0x4D, 0xF0)                       # mov r9,[rbp-16]
    a.emit(0x4C, 0x8D, 0x54, 0x24, 0x30)                 # lea r10,[rsp+0x30]
    a.emit(0x4C, 0x8D, 0x9C, 0x24, struct.pack("<I", 0x30 + 1020))   # lea r11,[rsp+0x30+1020]
    a.jmp(t_loop)
    a.label(t_done)
    a.emit(epilogue)

    # rt_print_int: rax = signed value
    a.label("rt_print_int")
    a.rip([0x4C, 0x8D, 0x05], "numbuf_end")              # lea r8,[numbuf_end]
    a.emit(0x45, 0x31, 0xC9)                             # xor r9d,r9d
    a.emit(0x48, 0x85, 0xC0)                             # test rax,rax
    a.jcc(9, "pi_pos")                                   # jns
    a.emit(0x48, 0xF7, 0xD8)                             # neg rax
    a.emit(0x41, 0xB9, 1, 0, 0, 0)                       # mov r9d,1
    a.label("pi_pos")
    a.emit(0xB9, 10, 0, 0, 0)                            # mov ecx,10
    a.label("pi_loop")
    a.emit(0x31, 0xD2)                                   # xor edx,edx
    a.emit(0x48, 0xF7, 0xF1)                             # div rcx (unsigned)
    a.emit(0x80, 0xC2, 0x30)                             # add dl,'0'
    a.emit(0x49, 0xFF, 0xC8)                             # dec r8
    a.emit(0x41, 0x88, 0x10)                             # mov [r8],dl
    a.emit(0x48, 0x85, 0xC0)                             # test rax,rax
    a.jcc(5, "pi_loop")                                  # jnz
    a.emit(0x4D, 0x85, 0xC9)                             # test r9,r9
    a.jcc(4, "pi_done")
    a.emit(0x49, 0xFF, 0xC8)                             # dec r8
    a.emit(0x41, 0xC6, 0x00, 0x2D)                       # mov byte [r8],'-'
    a.label("pi_done")
    a.emit(0x4C, 0x89, 0xC1)                             # mov rcx,r8
    a.rip([0x48, 0x8D, 0x15], "numbuf_end")              # lea rdx,[numbuf_end]
    a.emit(0x4C, 0x29, 0xC2)                             # sub rdx,r8
    a.jmp("rt_print_str")

    # rt_print_fn: rax = a function (0: none): prints \# and the address of its code in hex
    a.label("rt_print_fn")
    a.emit(0x48, 0x85, 0xC0)                             # test rax,rax
    a.jcc(4, "pf_hex")
    a.emit(0x48, 0x8B, 0x00)                             # mov rax,[rax]
    a.label("pf_hex")
    a.rip([0x4C, 0x8D, 0x05], "numbuf_end")              # lea r8,[numbuf_end]
    a.label("pf_loop")
    a.emit(0x89, 0xC2)                                   # mov edx,eax
    a.emit(0x83, 0xE2, 0x0F)                             # and edx,15
    a.emit(0x80, 0xC2, 0x30)                             # add dl,'0'
    a.emit(0x80, 0xFA, 0x39)                             # cmp dl,'9'
    a.emit(0x76, 0x03)                                   # jbe +3
    a.emit(0x80, 0xC2, 0x27)                             # add dl,'a'-'9'-1
    a.emit(0x49, 0xFF, 0xC8)                             # dec r8
    a.emit(0x41, 0x88, 0x10)                             # mov [r8],dl
    a.emit(0x48, 0xC1, 0xE8, 0x04)                       # shr rax,4
    a.jcc(5, "pf_loop")                                  # jnz
    for ch in b"#\\":
      a.emit(0x49, 0xFF, 0xC8)                           # dec r8
      a.emit(0x41, 0xC6, 0x00, ch)                       # mov byte [r8],ch
    a.emit(0x4C, 0x89, 0xC1)                             # mov rcx,r8
    a.rip([0x48, 0x8D, 0x15], "numbuf_end")              # lea rdx,[numbuf_end]
    a.emit(0x4C, 0x29, 0xC2)                             # sub rdx,r8
    a.jmp("rt_print_str")

    # random numbers: SplitMix64, the state is the 8 bytes at "state" in .data (the initial value is written by build_pe)
    # rt_next_u64: rax = the next 64-bit number (clobbers rcx)
    a.label("rt_next_u64")
    a.rip([0x48,0x8B,0x05],"state")                      # mov rax,[state]
    a.emit(0x48,0xB9,struct.pack("<Q",0x9E3779B97F4A7C15))   # mov rcx,0x9E3779B97F4A7C15
    a.emit(0x48,0x01,0xC8)                               # add rax,rcx
    a.rip([0x48,0x89,0x05],"state")                      # mov [state],rax      z = (state += 0x9E37...)
    for shift,mult in ((30,0xBF58476D1CE4E5B9),(27,0x94D049BB133111EB)):
      a.emit(0x48,0x89,0xC1)                             # mov rcx,rax
      a.emit(0x48,0xC1,0xE9,shift)                       # shr rcx,shift
      a.emit(0x48,0x31,0xC8)                             # xor rax,rcx          z ^= z >> shift
      a.emit(0x48,0xB9,struct.pack("<Q",mult))           # mov rcx,mult
      a.emit(0x48,0x0F,0xAF,0xC1)                        # imul rax,rcx         z *= mult
    a.emit(0x48,0x89,0xC1)                               # mov rcx,rax
    a.emit(0x48,0xC1,0xE9,31)                            # shr rcx,31
    a.emit(0x48,0x31,0xC8)                               # xor rax,rcx          return z ^ (z >> 31)
    a.emit(0xC3)                                         # ret
    # rt_rand_int: rax = n  ->  n > 1: next % n;  n = 0: the next 64 bits;  n < 0: state = -n, result 0;  n = 1: the time (rt_time_us)
    a.label("rt_rand_int")
    raw,seed = a.new_label("rnd_raw"),a.new_label("rnd_seed")
    a.emit(0x48,0x85,0xC0)                               # test rax,rax
    a.jcc(4,raw)                                         # jz
    a.jcc(8,seed)                                        # js
    a.emit(0x48,0x83,0xF8,0x01)                          # cmp rax,1
    a.jcc(4,"rt_time_us")                                # je   ?1 is the time (rt_time_us returns to the caller of rt_rand_int)
    a.emit(0x49,0x89,0xC0)                               # mov r8,rax           n
    a.call("rt_next_u64")
    a.emit(0x31,0xD2)                                    # xor edx,edx
    a.emit(0x49,0xF7,0xF0)                               # div r8               unsigned: rdx = next % n
    a.emit(0x48,0x89,0xD0)                               # mov rax,rdx
    a.emit(0xC3)
    a.label(raw)
    a.call("rt_next_u64")
    a.emit(0xC3)
    a.label(seed)
    a.emit(0x48,0xF7,0xD8)                               # neg rax
    a.rip([0x48,0x89,0x05],"state")                      # mov [state],rax
    a.emit(0x31,0xC0)                                    # xor eax,eax
    a.emit(0xC3)
    # rt_rand_float: rax = bits of x  ->  bits of a double in [0, x); x must be > 0.0 (like the C function rand_float64)
    a.label("rt_rand_float")
    ok = a.new_label("rf_ok")
    a.emit(0x49,0x89,0xC0)                               # mov r8,rax           x
    a.emit(0x66,0x49,0x0F,0x6E,0xC0)                     # movq xmm0,r8
    a.emit(0x66,0x0F,0x57,0xDB)                          # xorpd xmm3,xmm3
    a.emit(0x66,0x0F,0x2E,0xC3)                          # ucomisd xmm0,xmm3
    a.jcc(6,"rt_badrand")                                # jbe  (x <= 0.0 or nan)
    a.call("rt_next_u64")
    a.emit(0x48,0xC1,0xE8,11)                            # shr rax,11           53 random bits
    a.emit(0xF2,0x48,0x0F,0x2A,0xC8)                     # cvtsi2sd xmm1,rax    (exact)
    a.emit(0x48,0xB9,struct.pack("<Q",0x3CA0000000000000))   # mov rcx,2^-53
    a.emit(0x66,0x48,0x0F,0x6E,0xD1)                     # movq xmm2,rcx
    a.emit(0xF2,0x0F,0x59,0xCA)                          # mulsd xmm1,xmm2      unit in [0,1)
    a.emit(0xF2,0x0F,0x59,0xC8)                          # mulsd xmm1,xmm0      result = unit * x
    a.emit(0x66,0x0F,0x2E,0xC8)                          # ucomisd xmm1,xmm0
    a.jcc(0xA,ok)                                        # jp   (not possible for x > 0.0, but harmless)
    a.jcc(2,ok)                                          # jb   (result < x: fine)
    a.emit(0x49,0xFF,0xC8)                               # dec r8               result >= x (rounding): the next smaller number
    a.emit(0x66,0x49,0x0F,0x6E,0xC8)                     # movq xmm1,r8
    a.label(ok)
    a.emit(0x66,0x48,0x0F,0x7E,0xC8)                     # movq rax,xmm1
    a.emit(0xC3)

    # rt_print_float: rax = bits of a double; rt_fmt_float (see FLOAT_RT) makes the text
    a.label("rt_print_float")
    a.emit(prologue)
    a.emit(0x48, 0x83, 0xEC, 0x40)                       # sub rsp,0x40   (text buffer)
    a.emit(0x48, 0x89, 0xE2)                             # mov rdx,rsp
    a.call("rt_fmt_float")                               # rax = length
    a.emit(0x48, 0x89, 0xC2)                             # mov rdx,rax
    a.emit(0x48, 0x89, 0xE1)                             # mov rcx,rsp
    a.call("rt_print_str")
    a.emit(epilogue)

    # rt_con_restore: the colors of the start of the program -> rax = 1 / 0
    a.label("rt_con_restore")
    a.rip([0x48, 0x8B, 0x05], "con_attr")                # mov rax,[con_attr]
    a.emit(0x48, 0xF7, 0xD8)                             # neg rax   (-(colors+1); the flags: 0 stays 0)
    a.jcc(5, "rt_con_set")                               # jnz
    a.emit(0xC3)                                         # ret

    # runtime errors: print message, exit code 1
    for label, idx in (("rt_divzero", 1), ("rt_notfn", 2), ("rt_negexp", 3), ("rt_badpow", 4), ("rt_badrand", 5), ("rt_nomem", 6), ("rt_badsqrt", 8), ("rt_badnum", 9), ("rt_badfmt", 10), ("rt_badindex", 11), ("rt_badsize", 12), ("rt_emptyext", 13), ("rt_badrepeat", 14), ("rt_badstrindex", 15), ("rt_badslice", 16), ("rt_badlen", 17), ("rt_badfile", 18), ("rt_badchar", 19), ("rt_badbyte", 20), ("rt_badbitlen", 21), ("rt_badelemlen", 22), ("rt_nokey", 23), ("rt_badf2i", 24), ("rt_baddate", 25), ("rt_badlog", 26), ("rt_overflow", 27), ("rt_inexact", 28), ("rt_badunpack", 29), ("rt_badwrite", 30), ("rt_badhandle", 31), ("rt_manyfiles", 32), ("rt_badspread", 33), ("rt_badnil", 34)):
      a.label(label)
      a.rip([0x48, 0x8B, 0x05], "stdout_real")         # mov rax,[stdout_real]   (an error in a `print >>h` goes to the screen)
      a.rip([0x48, 0x89, 0x05], "stdout")              # mov [stdout],rax
      if self.console:                                   # the message in the usual colors
        a.emit(0x48, 0x83, 0xE4, 0xF0)                   # and rsp,-16
        a.call("rt_con_restore")
      a.rip([0x48, 0x8D, 0x0D], f"str:{idx}")
      a.emit(0xBA, struct.pack("<I", len(self.strings[idx])))
      a.call("rt_print_str")
      a.emit(0xB9, 1, 0, 0, 0)                         # mov ecx,1
      self.exit_process()

    # rt_strcmp: rax = left string, rcx = right string -> rax = -1, 0 or 1.
    # Strings are [u64 byte length][bytes]; null is the empty string.
    a.label("rt_strcmp")
    a.emit(prologue)
    a.emit(0x49, 0x89, 0xC0)                           # mov r8,rax (left object)
    left_empty = a.new_label("sc_left_empty")
    right_empty = a.new_label("sc_right_empty")
    sc_loop = a.new_label("sc_loop")
    sc_lengths = a.new_label("sc_lengths")
    sc_less = a.new_label("sc_less")
    sc_greater = a.new_label("sc_greater")
    sc_done = a.new_label("sc_done")
    sc_same = a.new_label("sc_same")
    a.emit(0x48, 0x39, 0xC8)                           # cmp rax,rcx (same immutable object => equal)
    a.jcc(4, sc_same)
    a.emit(0x4D, 0x85, 0xC0)                           # test r8,r8 (left pointer is null?)
    a.jcc(4, left_empty)
    a.emit(0x49, 0x8B, 0x10)                           # mov rdx,[r8] (left length)
    a.emit(0x4D, 0x8D, 0x40, 0x08)                     # lea r8,[r8+8] (left bytes)
    a.jmp(sc_lengths + "_left")
    a.label(left_empty)
    a.emit(0x31, 0xD2, 0x4D, 0x31, 0xC0)               # xor edx,edx; xor r8,r8
    a.label(sc_lengths + "_left")
    a.emit(0x49, 0x89, 0xC9)                           # mov r9,rcx (right object)
    a.emit(0x4D, 0x85, 0xC9)                           # test r9,r9
    a.jcc(4, right_empty)
    a.emit(0x4D, 0x8B, 0x11)                           # mov r10,[r9] (right length)
    a.emit(0x4D, 0x8D, 0x49, 0x08)                     # lea r9,[r9+8] (right bytes)
    a.jmp(sc_lengths)
    a.label(right_empty)
    a.emit(0x45, 0x31, 0xD2, 0x4D, 0x31, 0xC9)         # xor r10d,r10d; xor r9,r9
    a.label(sc_lengths)
    a.label(sc_loop)
    a.emit(0x48, 0x85, 0xD2)                           # test rdx,rdx
    a.jcc(4, sc_lengths + "_end")
    a.emit(0x4D, 0x85, 0xD2)                           # test r10,r10
    a.jcc(4, sc_lengths + "_end")
    a.emit(0x41, 0x0F, 0xB6, 0x00)                     # movzx eax,byte [r8]
    a.emit(0x41, 0x0F, 0xB6, 0x09)                     # movzx ecx,byte [r9]
    a.emit(0x39, 0xC8)                                 # cmp eax,ecx (unsigned byte values)
    a.jcc(2, sc_less)                                  # jb
    a.jcc(7, sc_greater)                               # ja
    a.emit(0x49, 0xFF, 0xC0, 0x49, 0xFF, 0xC1)         # inc r8; inc r9
    a.emit(0x48, 0xFF, 0xCA, 0x49, 0xFF, 0xCA)         # dec rdx; dec r10
    a.jmp(sc_loop)
    a.label(sc_lengths + "_end")
    a.emit(0x4C, 0x39, 0xD2)                           # cmp rdx,r10 (remaining lengths)
    a.jcc(2, sc_less)                                  # jb
    a.jcc(7, sc_greater)                               # ja
    a.label(sc_same)
    a.emit(0x31, 0xC0)                                 # xor eax,eax
    a.jmp(sc_done)
    a.label(sc_less)
    a.emit(0x48, 0xC7, 0xC0, 0xFF, 0xFF, 0xFF, 0xFF)   # mov rax,-1 (sign-extended)
    a.jmp(sc_done)
    a.label(sc_greater)
    a.emit(0xB8, 1, 0, 0, 0)                           # mov eax,1
    a.label(sc_done)
    a.emit(epilogue)

    # rt_strcat: rax = left, rcx = right -> a newly allocated [length][bytes] object.
    # Old strings are intentionally not freed; empty result is the null pointer.
    a.label("rt_strcat")
    a.emit(prologue)
    a.emit(0x48, 0x89, 0x45, 0xF8)                     # mov [rbp-8],rax (left object)
    a.emit(0x48, 0x89, 0x4D, 0xF0)                     # mov [rbp-16],rcx (right object)
    a.emit(0x31, 0xD2)                                 # xor edx,edx
    a.emit(0x48, 0x85, 0xC0)                           # test rax,rax
    cat_left_empty = a.new_label("cat_left_empty")
    cat_right_empty = a.new_label("cat_right_empty")
    cat_empty = a.new_label("cat_empty")
    cat_left_loop = a.new_label("cat_left_loop")
    cat_right_setup = a.new_label("cat_right_setup")
    cat_right_loop = a.new_label("cat_right_loop")
    cat_finish = a.new_label("cat_finish")
    cat_done = a.new_label("cat_done")
    a.jcc(4, cat_left_empty)
    a.emit(0x48, 0x8B, 0x10)                           # mov rdx,[rax]
    a.label(cat_left_empty)
    a.emit(0x48, 0x89, 0x55, 0xE8)                     # mov [rbp-24],rdx (left length)
    a.emit(0x31, 0xD2)                                 # xor edx,edx
    a.emit(0x48, 0x8B, 0x4D, 0xF0)                     # mov rcx,[rbp-16]
    a.emit(0x48, 0x85, 0xC9)                           # test rcx,rcx
    a.jcc(4, cat_right_empty)
    a.emit(0x48, 0x8B, 0x11)                           # mov rdx,[rcx]
    a.label(cat_right_empty)
    a.emit(0x48, 0x89, 0x55, 0xE0)                     # mov [rbp-32],rdx (right length)
    a.emit(0x48, 0x8B, 0x45, 0xE8)                     # mov rax,[rbp-24]
    a.emit(0x48, 0x03, 0x45, 0xE0)                     # add rax,[rbp-32]
    a.emit(0x48, 0x85, 0xC0)                           # test rax,rax
    a.jcc(4, cat_empty)
    a.emit(0x48, 0x89, 0x45, 0xD8)                     # mov [rbp-40],rax (total length)
    a.emit(0x48, 0x8D, 0x48, 0x08)                     # lea rcx,[rax+8] (allocation size)
    a.call("rt_alloc")
    a.emit(0x48, 0x8B, 0x55, 0xD8)                     # mov rdx,[rbp-40]
    a.emit(0x48, 0x89, 0x10)                           # mov [rax],rdx (length)
    a.emit(0x48, 0x89, 0x45, 0xD0)                     # mov [rbp-48],rax (result object)
    a.emit(0x49, 0x89, 0xC2)                           # mov r10,rax (result object)
    a.emit(0x49, 0x83, 0xC2, 0x08)                     # add r10,8 (destination)
    a.emit(0x48, 0x8B, 0x45, 0xF8)                     # mov rax,[rbp-8]
    a.emit(0x48, 0x85, 0xC0)                           # test rax,rax
    a.jcc(4, cat_right_setup)
    a.emit(0x4C, 0x8D, 0x40, 0x08)                     # lea r8,[rax+8]
    a.emit(0x48, 0x8B, 0x55, 0xE8)                     # mov rdx,[rbp-24]
    a.label(cat_left_loop)
    a.emit(0x48, 0x85, 0xD2)                           # test rdx,rdx
    a.jcc(4, cat_right_setup)
    a.emit(0x41, 0x8A, 0x08, 0x41, 0x88, 0x0A)         # mov cl,[r8]; mov [r10],cl
    a.emit(0x49, 0xFF, 0xC0, 0x49, 0xFF, 0xC2)         # inc r8; inc r10
    a.emit(0x48, 0xFF, 0xCA)                           # dec rdx
    a.jmp(cat_left_loop)
    a.label(cat_right_setup)
    a.emit(0x48, 0x8B, 0x45, 0xF0)                     # mov rax,[rbp-16]
    a.emit(0x48, 0x85, 0xC0)                           # test rax,rax
    a.jcc(4, cat_finish)
    a.emit(0x4C, 0x8D, 0x40, 0x08)                     # lea r8,[rax+8]
    a.emit(0x48, 0x8B, 0x55, 0xE0)                     # mov rdx,[rbp-32]
    a.label(cat_right_loop)
    a.emit(0x48, 0x85, 0xD2)                           # test rdx,rdx
    a.jcc(4, cat_finish)
    a.emit(0x41, 0x8A, 0x08, 0x41, 0x88, 0x0A)         # mov cl,[r8]; mov [r10],cl
    a.emit(0x49, 0xFF, 0xC0, 0x49, 0xFF, 0xC2)         # inc r8; inc r10
    a.emit(0x48, 0xFF, 0xCA)                           # dec rdx
    a.jmp(cat_right_loop)
    a.label(cat_finish)
    a.emit(0x48, 0x8B, 0x45, 0xD0)                     # mov rax,[rbp-48]
    a.jmp(cat_done)
    a.label(cat_empty)
    a.emit(0x31, 0xC0)                                 # xor eax,eax
    a.label(cat_done)
    a.emit(epilogue)

    # rt_textcmp: rax = left, rcx = right -> -1/0/1; lexicographical Unicode code-point order.
    # Objects are [u64 code-point length][u32 code points]; null is empty.
    a.label("rt_textcmp")
    a.emit(prologue)
    a.emit(0x49, 0x89, 0xC0)                           # mov r8,rax
    tx_left_empty = a.new_label("tc_left_empty")
    tx_right_empty = a.new_label("tc_right_empty")
    tx_loop = a.new_label("tc_loop")
    tx_end = a.new_label("tc_end")
    tx_less = a.new_label("tc_less")
    tx_greater = a.new_label("tc_greater")
    tx_same = a.new_label("tc_same")
    tx_done = a.new_label("tc_done")
    a.emit(0x48, 0x39, 0xC8)                           # cmp rax,rcx
    a.jcc(4, tx_same)
    a.emit(0x4D, 0x85, 0xC0)                           # test r8,r8
    a.jcc(4, tx_left_empty)
    a.emit(0x49, 0x8B, 0x10)                           # mov rdx,[r8]
    a.emit(0x4D, 0x8D, 0x40, 0x08)                     # lea r8,[r8+8]
    a.jmp("tc_left_ready")
    a.label(tx_left_empty)
    a.emit(0x31, 0xD2, 0x4D, 0x31, 0xC0)               # zero length and pointer
    a.label("tc_left_ready")
    a.emit(0x49, 0x89, 0xC9)                           # mov r9,rcx
    a.emit(0x4D, 0x85, 0xC9)
    a.jcc(4, tx_right_empty)
    a.emit(0x4D, 0x8B, 0x11)                           # mov r10,[r9]
    a.emit(0x4D, 0x8D, 0x49, 0x08)                     # lea r9,[r9+8]
    a.jmp(tx_loop)
    a.label(tx_right_empty)
    a.emit(0x45, 0x31, 0xD2, 0x4D, 0x31, 0xC9)
    a.label(tx_loop)
    a.emit(0x48, 0x85, 0xD2)
    a.jcc(4, tx_end)
    a.emit(0x4D, 0x85, 0xD2)
    a.jcc(4, tx_end)
    a.emit(0x41, 0x8B, 0x00)                           # mov eax,[r8]
    a.emit(0x41, 0x8B, 0x09)                           # mov ecx,[r9]
    a.emit(0x39, 0xC8)                                 # cmp eax,ecx (unsigned code points)
    a.jcc(2, tx_less)
    a.jcc(7, tx_greater)
    a.emit(0x49, 0x83, 0xC0, 0x04, 0x49, 0x83, 0xC1, 0x04)
    a.emit(0x48, 0xFF, 0xCA, 0x49, 0xFF, 0xCA)
    a.jmp(tx_loop)
    a.label(tx_end)
    a.emit(0x4C, 0x39, 0xD2)
    a.jcc(2, tx_less)
    a.jcc(7, tx_greater)
    a.label(tx_same)
    a.emit(0x31, 0xC0)
    a.jmp(tx_done)
    a.label(tx_less)
    a.emit(0x48, 0xC7, 0xC0, 0xFF, 0xFF, 0xFF, 0xFF)
    a.jmp(tx_done)
    a.label(tx_greater)
    a.emit(0xB8, 1, 0, 0, 0)
    a.label(tx_done)
    a.emit(epilogue)

    # rt_textcat: allocate [u64 code-point length][u32 code points]; old values are not freed.
    a.label("rt_textcat")
    a.emit(prologue)
    a.emit(0x48, 0x89, 0x45, 0xF8)                     # left object
    a.emit(0x48, 0x89, 0x4D, 0xF0)                     # right object
    a.emit(0x31, 0xD2, 0x48, 0x85, 0xC0)
    tx_cat_left_empty = a.new_label("tc_cat_left_empty")
    tx_cat_right_empty = a.new_label("tc_cat_right_empty")
    tx_cat_empty = a.new_label("tc_cat_empty")
    tx_cat_left_loop = a.new_label("tc_cat_left_loop")
    tx_cat_right_setup = a.new_label("tc_cat_right_setup")
    tx_cat_right_loop = a.new_label("tc_cat_right_loop")
    tx_cat_finish = a.new_label("tc_cat_finish")
    tx_cat_done = a.new_label("tc_cat_done")
    a.jcc(4, tx_cat_left_empty)
    a.emit(0x48, 0x8B, 0x10)                           # left length
    a.label(tx_cat_left_empty)
    a.emit(0x48, 0x89, 0x55, 0xE8)                     # save left length
    a.emit(0x31, 0xD2, 0x48, 0x8B, 0x4D, 0xF0, 0x48, 0x85, 0xC9)
    a.jcc(4, tx_cat_right_empty)
    a.emit(0x48, 0x8B, 0x11)                           # right length
    a.label(tx_cat_right_empty)
    a.emit(0x48, 0x89, 0x55, 0xE0)                     # save right length
    a.emit(0x48, 0x8B, 0x45, 0xE8, 0x48, 0x03, 0x45, 0xE0)
    a.emit(0x48, 0x85, 0xC0)
    a.jcc(4, tx_cat_empty)
    a.emit(0x48, 0x89, 0x45, 0xD8)                     # total code-point count
    a.emit(0x48, 0x89, 0xC1, 0x48, 0xC1, 0xE1, 0x02, 0x48, 0x83, 0xC1, 0x08) # bytes = 8 + count*4
    a.call("rt_alloc")
    a.emit(0x48, 0x8B, 0x55, 0xD8, 0x48, 0x89, 0x10)  # store code-point length
    a.emit(0x48, 0x89, 0x45, 0xD0, 0x49, 0x89, 0xC2, 0x49, 0x83, 0xC2, 0x08)
    a.emit(0x48, 0x8B, 0x45, 0xF8, 0x48, 0x85, 0xC0)
    a.jcc(4, tx_cat_right_setup)
    a.emit(0x4C, 0x8D, 0x40, 0x08, 0x48, 0x8B, 0x55, 0xE8)
    a.label(tx_cat_left_loop)
    a.emit(0x48, 0x85, 0xD2)
    a.jcc(4, tx_cat_right_setup)
    a.emit(0x41, 0x8B, 0x08, 0x41, 0x89, 0x0A)       # copy one u32 code point
    a.emit(0x49, 0x83, 0xC0, 0x04, 0x49, 0x83, 0xC2, 0x04, 0x48, 0xFF, 0xCA)
    a.jmp(tx_cat_left_loop)
    a.label(tx_cat_right_setup)
    a.emit(0x48, 0x8B, 0x45, 0xF0, 0x48, 0x85, 0xC0)
    a.jcc(4, tx_cat_finish)
    a.emit(0x4C, 0x8D, 0x40, 0x08, 0x48, 0x8B, 0x55, 0xE0)
    a.label(tx_cat_right_loop)
    a.emit(0x48, 0x85, 0xD2)
    a.jcc(4, tx_cat_finish)
    a.emit(0x41, 0x8B, 0x08, 0x41, 0x89, 0x0A)
    a.emit(0x49, 0x83, 0xC0, 0x04, 0x49, 0x83, 0xC2, 0x04, 0x48, 0xFF, 0xCA)
    a.jmp(tx_cat_right_loop)
    a.label(tx_cat_finish)
    a.emit(0x48, 0x8B, 0x45, 0xD0)
    a.jmp(tx_cat_done)
    a.label(tx_cat_empty)
    a.emit(0x31, 0xC0)
    a.label(tx_cat_done)
    a.emit(epilogue)

    # rt_alloc: rcx = size in bytes -> rax = a new zeroed object from the process heap, with a one-word header before it:
    # [rax-8] = reference count * 8 + kind (here: count 1, kind 0 = no children; closures, boxes, arrays set their kind)
    a.label("rt_alloc")
    a.emit(prologue)
    a.emit(0x4C, 0x8D, 0x41, 0x08)                       # lea r8,[rcx+8]
    a.rip([0x48, 0x8B, 0x0D], "heap")                    # mov rcx,[heap]
    a.emit(0xBA, 8, 0, 0, 0)                             # mov edx,HEAP_ZERO_MEMORY
    a.rip([0xFF, 0x15], "HeapAlloc")
    a.emit(0x48, 0x85, 0xC0)                             # test rax,rax
    a.jcc(4, "rt_nomem")                                 # HeapAlloc failed: runtime error, exit code 1
    a.emit(0x48, 0xC7, 0x00, 8, 0, 0, 0)                 # mov qword [rax],8     header
    a.emit(0x48, 0x83, 0xC0, 0x08)                       # add rax,8             the object itself
    if self.g.flags["m"]:
      a.rip([0x48, 0xFF, 0x05], "allocs")                # inc qword [allocs]
    a.emit(epilogue)

    # ---- formatting (version 8.5): the conversions between str and text (new objects), and rt_format_value for a call `fmt(x)` where fmt is a str or a text:
    # rcx = the format (object or 0), rdx = the value (int, bits of a float, or a string object of the type of the format), r8d = 0 int / 1 float / 2 string,
    # r9d = 0 if the format is a str, 1 if a text -> rax = a new object of that type (0 if empty). A bad format is a runtime error. The record of the format is at [rbp-0x70].
    # ---- rt_text_to_str
    a.label("rt_text_to_str")
    L_tts_end = a.new_label("tts_end")
    L_tts_zero = a.new_label("tts_zero")
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x81, 0xEC, 0x80, 0x00, 0x00, 0x00)  # sub rsp, 0x80
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(0x4, L_tts_zero)  # jz tts_zero
    a.emit(0x48, 0x89, 0x45, 0xF8)  # mov [rbp-8], rax
    a.emit(0x48, 0x8B, 0x08)  # mov rcx, [rax]
    a.emit(0x48, 0x85, 0xC9)  # test rcx, rcx
    a.jcc(0x4, L_tts_zero)  # jz tts_zero
    a.emit(0x48, 0x8D, 0x0C, 0x8D, 0x08, 0x00, 0x00, 0x00)  # lea rcx, [rcx*4 + 8]
    a.call("rt_alloc")  # call rt_alloc
    a.emit(0x48, 0x89, 0x45, 0xF0)  # mov [rbp-16], rax
    a.emit(0x48, 0x8B, 0x55, 0xF8)  # mov rdx, [rbp-8]
    a.emit(0x48, 0x8B, 0x0A)  # mov rcx, [rdx]
    a.emit(0x48, 0x8D, 0x72, 0x08)  # lea rsi, [rdx + 8]
    a.emit(0x48, 0x8D, 0x78, 0x08)  # lea rdi, [rax + 8]
    a.call("rt_text_to_utf8")  # call rt_text_to_utf8
    a.emit(0x48, 0x8B, 0x55, 0xF0)  # mov rdx, [rbp-16]
    a.emit(0x48, 0x89, 0x02)  # mov [rdx], rax
    a.emit(0x48, 0x89, 0xD0)  # mov rax, rdx
    a.jmp(L_tts_end)  # jmp tts_end
    a.label(L_tts_zero)
    a.emit(0x31, 0xC0)  # xor eax, eax
    a.label(L_tts_end)
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret
    # ---- rt_str_to_text
    a.label("rt_str_to_text")
    L_stt_end = a.new_label("stt_end")
    L_stt_zero = a.new_label("stt_zero")
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x81, 0xEC, 0x80, 0x00, 0x00, 0x00)  # sub rsp, 0x80
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(0x4, L_stt_zero)  # jz stt_zero
    a.emit(0x48, 0x89, 0x45, 0xF8)  # mov [rbp-8], rax
    a.emit(0x48, 0x8B, 0x08)  # mov rcx, [rax]            number of bytes
    a.emit(0x48, 0x8D, 0x50, 0x08)  # lea rdx, [rax + 8]  the bytes
    L_stt_nobom = a.new_label("stt_nobom")
    a.emit(0x48, 0x83, 0xF9, 0x03)  # cmp rcx, 3          a byte order mark (EF BB BF) at the start is dropped
    a.jcc(0xC, L_stt_nobom)  # jl
    a.emit(0x66, 0x81, 0x3A, 0xEF, 0xBB)  # cmp word [rdx], 0xBBEF
    a.jcc(0x5, L_stt_nobom)  # jne
    a.emit(0x80, 0x7A, 0x02, 0xBF)  # cmp byte [rdx+2], 0xBF
    a.jcc(0x5, L_stt_nobom)  # jne
    a.emit(0x48, 0x83, 0xC2, 0x03)  # add rdx, 3
    a.emit(0x48, 0x83, 0xE9, 0x03)  # sub rcx, 3
    a.label(L_stt_nobom)
    a.emit(0x48, 0x89, 0x55, 0xE8)  # mov [rbp-24], rdx    the bytes to decode
    a.emit(0x48, 0x89, 0x4D, 0xE0)  # mov [rbp-32], rcx    how many
    a.emit(0x48, 0x85, 0xC9)  # test rcx, rcx
    a.jcc(0x4, L_stt_zero)  # jz stt_zero
    a.emit(0x48, 0x8D, 0x0C, 0x8D, 0x08, 0x00, 0x00, 0x00)  # lea rcx, [rcx*4 + 8]
    a.call("rt_alloc")  # call rt_alloc
    a.emit(0x48, 0x89, 0x45, 0xF0)  # mov [rbp-16], rax
    a.emit(0x48, 0x8B, 0x75, 0xE8)  # mov rsi, [rbp-24]
    a.emit(0x48, 0x8B, 0x4D, 0xE0)  # mov rcx, [rbp-32]
    a.emit(0x48, 0x8D, 0x78, 0x08)  # lea rdi, [rax + 8]
    a.emit(0x48, 0x89, 0xCA)  # mov rdx, rcx
    a.call("rt_utf8_to_text")  # call rt_utf8_to_text
    a.emit(0x48, 0x8B, 0x55, 0xF0)  # mov rdx, [rbp-16]
    a.emit(0x48, 0x89, 0x02)  # mov [rdx], rax
    a.emit(0x48, 0x89, 0xD0)  # mov rax, rdx
    a.jmp(L_stt_end)  # jmp stt_end
    a.label(L_stt_zero)
    a.emit(0x31, 0xC0)  # xor eax, eax
    a.label(L_stt_end)
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret
    # ---- rt_format_value
    a.label("rt_format_core")
    L_fv_not_dt = a.new_label("fv_not_dt")
    L_fv_dt_chk = a.new_label("fv_dt_chk")
    a.emit(0x48, 0x85, 0xC9)                         # test rcx,rcx
    a.jcc(4, L_fv_not_dt)                            # jz fv_not_dt
    a.emit(0x48, 0x83, 0x39, 0x00)                   # cmp qword [rcx],0
    a.jcc(4, L_fv_not_dt)                            # jz fv_not_dt
    a.emit(0x45, 0x85, 0xC9)                         # test r9d,r9d
    a.jcc(5, L_fv_dt_chk)                            # jnz fv_dt_chk (text)
    a.emit(0x80, 0x79, 0x08, 0x40)                   # cmp byte [rcx+8],'@'
    a.jcc(5, L_fv_not_dt)                            # jne fv_not_dt
    a.emit(0x45, 0x85, 0xC0)                         # test r8d,r8d
    a.jcc(5, "rt_badfmt")                            # jnz rt_badfmt
    a.jmp("rt_fmt_datetime_str")
    a.label(L_fv_dt_chk)
    a.emit(0x83, 0x79, 0x08, 0x40)                   # cmp dword [rcx+8],'@'
    a.jcc(5, L_fv_not_dt)                            # jne fv_not_dt
    a.emit(0x45, 0x85, 0xC0)                         # test r8d,r8d
    a.jcc(5, "rt_badfmt")                            # jnz rt_badfmt
    a.jmp("rt_fmt_datetime_text")
    a.label(L_fv_not_dt)
    L_fv_a1 = a.new_label("fv_a1")
    L_fv_a2 = a.new_label("fv_a2")
    L_fv_alloc = a.new_label("fv_alloc")
    L_fv_bad = a.new_label("fv_bad")
    L_fv_end = a.new_label("fv_end")
    L_fv_n1 = a.new_label("fv_n1")
    L_fv_np = a.new_label("fv_np")
    L_fv_s0 = a.new_label("fv_s0")
    L_fv_s1 = a.new_label("fv_s1")
    L_fv_sp = a.new_label("fv_sp")
    L_fv_str = a.new_label("fv_str")
    L_fv_w = a.new_label("fv_w")
    L_fv_wide = a.new_label("fv_wide")
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x81, 0xEC, 0x80, 0x00, 0x00, 0x00)  # sub rsp, 0x80
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.emit(0x48, 0x89, 0x55, 0xF8)  # mov [rbp-8], rdx
    a.emit(0x4C, 0x89, 0x45, 0xF0)  # mov [rbp-16], r8
    a.emit(0x4C, 0x89, 0x4D, 0xE8)  # mov [rbp-24], r9
    a.emit(0x48, 0x89, 0xC8)  # mov rax, rcx
    a.emit(0x31, 0xC9)  # xor ecx, ecx
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(0x4, L_fv_sp)  # jz fv_sp
    a.emit(0x48, 0x8B, 0x08)  # mov rcx, [rax]
    a.emit(0x48, 0x8D, 0x70, 0x08)  # lea rsi, [rax + 8]
    a.label(L_fv_sp)
    a.emit(0x41, 0xB8, 0x01, 0x00, 0x00, 0x00)  # mov r8d, 1
    a.emit(0x48, 0x83, 0x7D, 0xE8, 0x00)  # cmp qword ptr [rbp-24], 0
    a.jcc(0x4, L_fv_s1)  # je fv_s1
    a.emit(0x41, 0xB8, 0x04, 0x00, 0x00, 0x00)  # mov r8d, 4
    a.label(L_fv_s1)
    a.emit(0x48, 0x8D, 0x7D, 0x90)  # lea rdi, [rbp-0x70]
    a.call("rt_fmt_spec")  # call rt_fmt_spec
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(0x5, L_fv_bad)  # jnz fv_bad
    L_fv_k, L_fv_k2, L_fv_go = a.new_label("fv_k"), a.new_label("fv_k2"), a.new_label("fv_go")
    L_fv_nc, L_fv_ct, L_fv_cok, L_fv_cd, L_fv_cw = (a.new_label(n) for n in ("fv_nc", "fv_ct", "fv_cok", "fv_cd", "fv_cw"))
    a.emit(0x48, 0x8B, 0x45, 0xF0)  # mov rax, [rbp-16]       the kind of the value
    a.emit(0x48, 0x8B, 0x55, 0xB0)  # mov rdx, [rbp-0x70+32]  the type letter
    a.emit(0x48, 0x83, 0xFA, 0x63)  # cmp rdx, 'c'            c: the character with the code of an int; formatted as a string of one character
    a.jcc(0x5, L_fv_nc)  # jne fv_nc
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax                   only for an int
    a.jcc(0x5, L_fv_bad)  # jnz fv_bad
    a.emit(0x48, 0x8B, 0x45, 0xF8)  # mov rax, [rbp-8]        the code
    a.emit(0x48, 0x83, 0x7D, 0xE8, 0x00)  # cmp qword ptr [rbp-24], 0
    a.jcc(0x5, L_fv_ct)  # jne fv_ct                         a text format
    a.emit(0x48, 0x3D, 0xFF, 0x00, 0x00, 0x00)  # cmp rax, 255
    a.jcc(0x7, "rt_badchar")  # ja rt_badchar              a str: a byte
    a.jmp(L_fv_cok)  # jmp fv_cok
    a.label(L_fv_ct)
    a.emit(0x48, 0x3D, 0xFF, 0xFF, 0x10, 0x00)  # cmp rax, 0x10FFFF
    a.jcc(0x7, "rt_badchar")  # ja rt_badchar
    a.emit(0x48, 0x3D, 0x00, 0xD8, 0x00, 0x00)  # cmp rax, 0xD800
    a.jcc(0x2, L_fv_cok)  # jb fv_cok
    a.emit(0x48, 0x3D, 0xFF, 0xDF, 0x00, 0x00)  # cmp rax, 0xDFFF
    a.jcc(0x6, "rt_badchar")  # jbe rt_badchar              a surrogate is no character
    a.label(L_fv_cok)
    a.emit(0x48, 0xC7, 0x45, 0xB8, 0x01, 0x00, 0x00, 0x00)  # mov qword ptr [rbp-72], 1      a string object of one character on the stack: length 1,
    a.emit(0x48, 0x89, 0x45, 0xC0)  # mov [rbp-64], rax                                      then the character
    a.emit(0x48, 0x8D, 0x45, 0xB8)  # lea rax, [rbp-72]
    a.emit(0x48, 0x89, 0x45, 0xF8)  # mov [rbp-8], rax        the value is now that string
    a.emit(0x48, 0xC7, 0x45, 0xF0, 0x02, 0x00, 0x00, 0x00)  # mov qword ptr [rbp-16], 2      the kind: a str
    a.emit(0x48, 0x83, 0x7D, 0xE8, 0x00)  # cmp qword ptr [rbp-24], 0
    a.jcc(0x4, L_fv_cd)  # je fv_cd
    a.emit(0x48, 0xC7, 0x45, 0xF0, 0x03, 0x00, 0x00, 0x00)  # mov qword ptr [rbp-16], 3      a text
    a.label(L_fv_cd)
    a.emit(0x48, 0xC7, 0x45, 0xB0, 0x00, 0x00, 0x00, 0x00)  # mov qword ptr [rbp-0x70+32], 0 no type letter: the rules of a string
    a.jmp(L_fv_go)  # jmp fv_go
    a.label(L_fv_nc)
    a.emit(0x48, 0x83, 0xF8, 0x02)  # cmp rax, 2
    a.jcc(0x3, L_fv_k)  # jae fv_k
    a.emit(0x48, 0x83, 0xFA, 0x73)  # cmp rdx, 's'            a number: no s, no t
    a.jcc(0x4, L_fv_bad)  # je fv_bad
    a.emit(0x48, 0x83, 0xFA, 0x74)  # cmp rdx, 't'
    a.jcc(0x4, L_fv_bad)  # je fv_bad
    a.jmp(L_fv_go)  # jmp fv_go
    a.label(L_fv_k)
    a.emit(0x48, 0x83, 0xFA, 0x73)  # cmp rdx, 's'            s: only for a str
    a.jcc(0x5, L_fv_k2)  # jne fv_k2
    a.emit(0x48, 0x83, 0xF8, 0x02)  # cmp rax, 2
    a.jcc(0x5, L_fv_bad)  # jne fv_bad
    a.jmp(L_fv_go)  # jmp fv_go
    a.label(L_fv_k2)
    a.emit(0x48, 0x83, 0xFA, 0x74)  # cmp rdx, 't'            t: only for a text; it is formatted as an s
    a.jcc(0x5, L_fv_go)  # jne fv_go
    a.emit(0x48, 0x83, 0xF8, 0x03)  # cmp rax, 3
    a.jcc(0x5, L_fv_bad)  # jne fv_bad
    a.emit(0x48, 0xC7, 0x45, 0xB0, 0x73, 0x00, 0x00, 0x00)  # mov qword ptr [rbp-0x70+32], 's'
    a.label(L_fv_go)
    a.emit(0x48, 0x83, 0x7D, 0xF0, 0x02)  # cmp qword ptr [rbp-16], 2
    a.jcc(0x3, L_fv_str)  # jae fv_str
    a.emit(0x48, 0x8D, 0x75, 0x90)  # lea rsi, [rbp-0x70]
    a.emit(0x4C, 0x8B, 0x4D, 0xF0)  # mov r9, [rbp-16]
    a.emit(0x48, 0x8B, 0x45, 0xF8)  # mov rax, [rbp-8]
    a.rip([0x48, 0x8D, 0x3D], "fmtbuf")  # lea rdi, [rip+fmtbuf]
    a.call("rt_fmt_num")  # call rt_fmt_num
    a.emit(0x48, 0x85, 0xD2)  # test rdx, rdx
    a.jcc(0x5, L_fv_bad)  # jnz fv_bad
    a.emit(0x48, 0x89, 0x45, 0xE0)  # mov [rbp-32], rax
    a.emit(0x48, 0x89, 0xC1)  # mov rcx, rax
    a.emit(0x48, 0x83, 0x7D, 0xE8, 0x00)  # cmp qword ptr [rbp-24], 0
    a.jcc(0x4, L_fv_n1)  # je fv_n1
    a.emit(0x48, 0xC1, 0xE1, 0x02)  # shl rcx, 2
    a.label(L_fv_n1)
    a.emit(0x48, 0x83, 0xC1, 0x08)  # add rcx, 8
    a.call("rt_alloc")  # call rt_alloc
    a.emit(0x48, 0x8B, 0x4D, 0xE0)  # mov rcx, [rbp-32]
    a.emit(0x48, 0x89, 0x08)  # mov [rax], rcx
    a.rip([0x48, 0x8D, 0x35], "fmtbuf")  # lea rsi, [rip+fmtbuf]
    a.emit(0x48, 0x8D, 0x78, 0x08)  # lea rdi, [rax + 8]
    a.emit(0x48, 0x83, 0x7D, 0xE8, 0x00)  # cmp qword ptr [rbp-24], 0
    a.jcc(0x5, L_fv_wide)  # jne fv_wide
    a.emit(0xF3, 0xA4)  # rep movsb
    a.jmp(L_fv_end)  # jmp fv_end
    a.label(L_fv_wide)
    a.emit(0x0F, 0xB6, 0x16)  # movzx edx, byte ptr [rsi]
    a.emit(0x89, 0x17)  # mov [rdi], edx
    a.emit(0x48, 0xFF, 0xC6)  # inc rsi
    a.emit(0x48, 0x83, 0xC7, 0x04)  # add rdi, 4
    a.emit(0x48, 0xFF, 0xC9)  # dec rcx
    a.jcc(0x5, L_fv_wide)  # jnz fv_wide
    a.jmp(L_fv_end)  # jmp fv_end
    a.label(L_fv_str)
    a.emit(0x48, 0x8B, 0x55, 0xF8)  # mov rdx, [rbp-8]
    a.emit(0x31, 0xC9)  # xor ecx, ecx
    a.emit(0x31, 0xC0)  # xor eax, eax
    a.emit(0x48, 0x85, 0xD2)  # test rdx, rdx
    a.jcc(0x4, L_fv_s0)  # jz fv_s0
    a.emit(0x48, 0x8B, 0x0A)  # mov rcx, [rdx]
    a.emit(0x48, 0x8D, 0x42, 0x08)  # lea rax, [rdx + 8]
    a.label(L_fv_s0)
    a.emit(0x48, 0x89, 0x4D, 0xE0)  # mov [rbp-32], rcx
    a.emit(0x48, 0x89, 0x45, 0xD8)  # mov [rbp-40], rax
    a.emit(0x48, 0x8B, 0x55, 0xA8)  # mov rdx, [rbp-0x70+24]
    a.emit(0x48, 0x83, 0xFA, 0xFF)  # cmp rdx, -1
    a.jcc(0x4, L_fv_np)  # je fv_np
    a.emit(0x48, 0x39, 0xD1)  # cmp rcx, rdx
    a.jcc(0xe, L_fv_np)  # jle fv_np
    a.emit(0x48, 0x89, 0xD1)  # mov rcx, rdx
    a.label(L_fv_np)
    a.emit(0x48, 0x3B, 0x4D, 0x98)  # cmp rcx, [rbp-0x70+8]
    a.jcc(0xd, L_fv_w)  # jge fv_w
    a.emit(0x48, 0x8B, 0x4D, 0x98)  # mov rcx, [rbp-0x70+8]
    a.label(L_fv_w)
    a.emit(0x48, 0x89, 0x4D, 0xD0)  # mov [rbp-48], rcx
    a.emit(0x48, 0x85, 0xC9)  # test rcx, rcx
    a.jcc(0x5, L_fv_alloc)  # jnz fv_alloc
    a.emit(0x48, 0x8D, 0x75, 0x90)  # lea rsi, [rbp-0x70]
    a.emit(0x48, 0x8B, 0x45, 0xD8)  # mov rax, [rbp-40]
    a.emit(0x48, 0x8B, 0x55, 0xE0)  # mov rdx, [rbp-32]
    a.emit(0x41, 0xBA, 0x01, 0x00, 0x00, 0x00)  # mov r10d, 1
    a.rip([0x48, 0x8D, 0x3D], "fmtbuf")  # lea rdi, [rip+fmtbuf]
    a.call("rt_fmt_str")  # call rt_fmt_str
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(0x5, L_fv_bad)  # jnz fv_bad
    a.emit(0x31, 0xC0)  # xor eax, eax
    a.jmp(L_fv_end)  # jmp fv_end
    a.label(L_fv_alloc)
    a.emit(0x41, 0xBA, 0x01, 0x00, 0x00, 0x00)  # mov r10d, 1
    a.emit(0x48, 0x83, 0x7D, 0xE8, 0x00)  # cmp qword ptr [rbp-24], 0
    a.jcc(0x4, L_fv_a1)  # je fv_a1
    a.emit(0x48, 0xC1, 0xE1, 0x02)  # shl rcx, 2
    a.emit(0x41, 0xBA, 0x04, 0x00, 0x00, 0x00)  # mov r10d, 4
    a.label(L_fv_a1)
    a.emit(0x48, 0x83, 0xC1, 0x08)  # add rcx, 8
    a.call("rt_alloc")  # call rt_alloc
    a.emit(0x48, 0x89, 0x45, 0xC8)  # mov [rbp-56], rax
    a.emit(0x48, 0x8B, 0x4D, 0xD0)  # mov rcx, [rbp-48]
    a.emit(0x48, 0x89, 0x08)  # mov [rax], rcx
    a.emit(0x48, 0x8D, 0x78, 0x08)  # lea rdi, [rax + 8]
    a.emit(0x48, 0x8D, 0x75, 0x90)  # lea rsi, [rbp-0x70]
    a.emit(0x48, 0x8B, 0x45, 0xD8)  # mov rax, [rbp-40]
    a.emit(0x48, 0x8B, 0x55, 0xE0)  # mov rdx, [rbp-32]
    a.emit(0x41, 0xBA, 0x01, 0x00, 0x00, 0x00)  # mov r10d, 1
    a.emit(0x48, 0x83, 0x7D, 0xE8, 0x00)  # cmp qword ptr [rbp-24], 0
    a.jcc(0x4, L_fv_a2)  # je fv_a2
    a.emit(0x41, 0xBA, 0x04, 0x00, 0x00, 0x00)  # mov r10d, 4
    a.label(L_fv_a2)
    a.call("rt_fmt_str")  # call rt_fmt_str
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(0x5, L_fv_bad)  # jnz fv_bad
    a.emit(0x48, 0x8B, 0x45, 0xC8)  # mov rax, [rbp-56]
    a.jmp(L_fv_end)  # jmp fv_end
    a.label(L_fv_bad)
    a.jmp("rt_badfmt")  # jmp rt_badfmt
    a.label(L_fv_end)
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret

    # ---- version 9.1: rt_read_file (files and handles: see version 81) and rt_split (%s)
    # rt_read_all: rax = a Windows handle -> rax = a new str with the bytes from the file position to the end (0 if there are none).
    a.label("rt_read_all")
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x83, 0xEC, 0x60)  # sub rsp, 0x60
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.emit(0x48, 0x89, 0x45, 0xF8)  # mov qword ptr [rbp-8], rax
    a.emit(0x48, 0x89, 0xC1)  # mov rcx, rax
    a.emit(0x48, 0x8D, 0x55, 0xF0)  # lea rdx, [rbp-16]
    a.rip([0xFF, 0x15], "GetFileSizeEx")  # api GetFileSizeEx
    a.emit(0x85, 0xC0)  # test eax, eax
    a.jcc(4, "rt_badfile")  # je rt_badfile
    a.emit(0x48, 0x8B, 0x4D, 0xF0)  # mov rcx, qword ptr [rbp-16]
    a.emit(0x48, 0xB8, 0x00, 0x00, 0x00, 0x00, 0x10, 0x00, 0x00, 0x00)  # mov rax, 0x1000000000
    a.emit(0x48, 0x39, 0xC1)  # cmp rcx, rax
    a.jcc(7, "rt_badfile")  # ja rt_badfile
    a.emit(0x48, 0x85, 0xC9)  # test rcx, rcx
    a.jcc(4, "rt_read_all_none")  # je .none
    a.emit(0x48, 0x83, 0xC1, 0x08)  # add rcx, 8
    a.call("rt_alloc")  # call rt_alloc
    a.emit(0x48, 0x89, 0x45, 0xE8)  # mov qword ptr [rbp-24], rax
    a.emit(0x48, 0x8B, 0x55, 0xF0)  # mov rdx, qword ptr [rbp-16]
    a.emit(0x48, 0x89, 0x10)  # mov qword ptr [rax], rdx
    a.emit(0x48, 0x89, 0x55, 0xD0)  # mov qword ptr [rbp-48], rdx   remaining
    a.emit(0x48, 0x83, 0xC0, 0x08)  # add rax, 8
    a.emit(0x48, 0x89, 0x45, 0xD8)  # mov qword ptr [rbp-40], rax   write position
    a.label("rt_read_all_loop")
    a.emit(0x4C, 0x8B, 0x45, 0xD0)  # mov r8, qword ptr [rbp-48]
    a.emit(0x49, 0x81, 0xF8, 0x00, 0x00, 0x00, 0x40)  # cmp r8, 0x40000000
    a.jcc(6, "rt_read_all_ok")  # jbe .ok
    a.emit(0x41, 0xB8, 0x00, 0x00, 0x00, 0x40)  # mov r8d, 0x40000000
    a.label("rt_read_all_ok")
    a.emit(0x48, 0x8B, 0x4D, 0xF8)  # mov rcx, qword ptr [rbp-8]
    a.emit(0x48, 0x8B, 0x55, 0xD8)  # mov rdx, qword ptr [rbp-40]
    a.emit(0x4C, 0x8D, 0x4D, 0xE0)  # lea r9, [rbp-32]
    a.emit(0x48, 0xC7, 0x45, 0xE0, 0x00, 0x00, 0x00, 0x00)  # mov qword ptr [rbp-32], 0
    a.emit(0x48, 0xC7, 0x44, 0x24, 0x20, 0x00, 0x00, 0x00, 0x00)  # mov qword ptr [rsp+0x20], 0
    a.rip([0xFF, 0x15], "ReadFile")  # api ReadFile
    a.emit(0x85, 0xC0)  # test eax, eax
    a.jcc(4, "rt_badfile")  # je rt_badfile
    a.emit(0x8B, 0x45, 0xE0)  # mov eax, dword ptr [rbp-32]
    a.emit(0x85, 0xC0)  # test eax, eax
    a.jcc(4, "rt_read_all_done")  # je .done   the end of the file
    a.emit(0x48, 0x01, 0x45, 0xD8)  # add qword ptr [rbp-40], rax
    a.emit(0x48, 0x29, 0x45, 0xD0)  # sub qword ptr [rbp-48], rax
    a.jcc(5, "rt_read_all_loop")  # jne .loop
    a.label("rt_read_all_done")
    a.emit(0x48, 0x8B, 0x45, 0xE8)  # mov rax, qword ptr [rbp-24]
    a.emit(0x48, 0x8B, 0x08)  # mov rcx, qword ptr [rax]
    a.emit(0x48, 0x2B, 0x4D, 0xD0)  # sub rcx, qword ptr [rbp-48]
    a.emit(0x48, 0x89, 0x08)  # mov qword ptr [rax], rcx
    a.emit(0x48, 0x85, 0xC9)  # test rcx, rcx
    a.jcc(5, "rt_read_all_end")  # jne .end
    a.call("rt_release")  # call rt_release
    a.label("rt_read_all_none")
    a.emit(0x31, 0xC0)  # xor eax, eax
    a.label("rt_read_all_end")
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret
    # rt_read_file (<s): rax = the name (a text) -> rax = a new str with the bytes of the file.
    a.label("rt_read_file")
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x83, 0xEC, 0x40)  # sub rsp, 0x40
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.emit(0xBA, 0x00, 0x00, 0x00, 0x80)  # mov edx, 0x80000000   GENERIC_READ
    a.emit(0x41, 0xB8, 0x03, 0x00, 0x00, 0x00)  # mov r8d, 3   OPEN_EXISTING
    a.call("rt_create")  # call rt_create
    a.emit(0x48, 0x83, 0xF8, 0xFF)  # cmp rax, -1
    a.jcc(4, "rt_badfile")  # je rt_badfile
    a.emit(0x48, 0x89, 0x45, 0xF8)  # mov qword ptr [rbp-8], rax
    a.call("rt_read_all")  # call rt_read_all
    a.emit(0x48, 0x89, 0x45, 0xF0)  # mov qword ptr [rbp-16], rax
    a.emit(0x48, 0x8B, 0x4D, 0xF8)  # mov rcx, qword ptr [rbp-8]
    a.rip([0xFF, 0x15], "CloseHandle")  # api CloseHandle
    a.emit(0x48, 0x8B, 0x45, 0xF0)  # mov rax, qword ptr [rbp-16]
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret
    # rt_write: rax = the data (a str), rcx = a Windows handle -> rax = the number of bytes written.
    a.label("rt_write")
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x83, 0xEC, 0x60)  # sub rsp, 0x60
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.emit(0x48, 0x89, 0x4D, 0xF8)  # mov qword ptr [rbp-8], rcx
    a.emit(0x48, 0xC7, 0x45, 0xE0, 0x00, 0x00, 0x00, 0x00)  # mov qword ptr [rbp-32], 0   the length
    a.emit(0x48, 0xC7, 0x45, 0xE8, 0x00, 0x00, 0x00, 0x00)  # mov qword ptr [rbp-24], 0   remaining
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(4, "rt_write_done")  # je .done
    a.emit(0x48, 0x8B, 0x08)  # mov rcx, qword ptr [rax]
    a.emit(0x48, 0x89, 0x4D, 0xE0)  # mov qword ptr [rbp-32], rcx
    a.emit(0x48, 0x89, 0x4D, 0xE8)  # mov qword ptr [rbp-24], rcx
    a.emit(0x48, 0x83, 0xC0, 0x08)  # add rax, 8
    a.emit(0x48, 0x89, 0x45, 0xF0)  # mov qword ptr [rbp-16], rax
    a.label("rt_write_loop")
    a.emit(0x4C, 0x8B, 0x45, 0xE8)  # mov r8, qword ptr [rbp-24]
    a.emit(0x4D, 0x85, 0xC0)  # test r8, r8
    a.jcc(4, "rt_write_done")  # je .done
    a.emit(0x49, 0x81, 0xF8, 0x00, 0x00, 0x00, 0x40)  # cmp r8, 0x40000000
    a.jcc(6, "rt_write_ok")  # jbe .ok
    a.emit(0x41, 0xB8, 0x00, 0x00, 0x00, 0x40)  # mov r8d, 0x40000000
    a.label("rt_write_ok")
    a.emit(0x48, 0x8B, 0x4D, 0xF8)  # mov rcx, qword ptr [rbp-8]
    a.emit(0x48, 0x8B, 0x55, 0xF0)  # mov rdx, qword ptr [rbp-16]
    a.emit(0x4C, 0x8D, 0x4D, 0xD8)  # lea r9, [rbp-40]
    a.emit(0x48, 0xC7, 0x45, 0xD8, 0x00, 0x00, 0x00, 0x00)  # mov qword ptr [rbp-40], 0
    a.emit(0x48, 0xC7, 0x44, 0x24, 0x20, 0x00, 0x00, 0x00, 0x00)  # mov qword ptr [rsp+0x20], 0
    a.rip([0xFF, 0x15], "WriteFile")  # api WriteFile
    a.emit(0x85, 0xC0)  # test eax, eax
    a.jcc(4, "rt_badwrite")  # je rt_badwrite
    a.emit(0x8B, 0x45, 0xD8)  # mov eax, dword ptr [rbp-40]
    a.emit(0x85, 0xC0)  # test eax, eax
    a.jcc(4, "rt_badwrite")  # je rt_badwrite
    a.emit(0x48, 0x01, 0x45, 0xF0)  # add qword ptr [rbp-16], rax
    a.emit(0x48, 0x29, 0x45, 0xE8)  # sub qword ptr [rbp-24], rax
    a.jmp("rt_write_loop")  # jmp .loop
    a.label("rt_write_done")
    a.emit(0x48, 0x8B, 0x45, 0xE0)  # mov rax, qword ptr [rbp-32]
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret
    for name, item in FILE_RT.items():                    # rt_create, rt_to_utf16, the file and directory operations, rt_dir_open / rt_dir_next: machine code from tools/file_rt.asm
      blob, relocs = item if isinstance(item, tuple) else (item, [])
      a.label(name)
      base = len(a.code)
      a.emit(blob)
      for off, target in relocs:
        if target in IMPORTS:                              # a call of a Windows function: rip-relative displacement of its import
          a.fix.append((base + off, target))
        else:                                              # a call of another routine of the runtime
          a.refs.append((base + off, target))
    # rt_write_file (s*>f, s+>f): rax = the name (a text), rcx = the data (a str), rdx = 1 to append -> rax = the number of bytes written.
    a.label("rt_write_file")
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x83, 0xEC, 0x40)  # sub rsp, 0x40
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.emit(0x48, 0x89, 0x4D, 0xF8)  # mov qword ptr [rbp-8], rcx
    a.emit(0x48, 0x85, 0xD2)  # test rdx, rdx
    a.jcc(5, "rt_write_file_app")  # jne .app
    a.emit(0xBA, 0x00, 0x00, 0x00, 0x40)  # mov edx, 0x40000000   GENERIC_WRITE
    a.emit(0x41, 0xB8, 0x02, 0x00, 0x00, 0x00)  # mov r8d, 2   CREATE_ALWAYS
    a.jmp("rt_write_file_open")  # jmp .open
    a.label("rt_write_file_app")
    a.emit(0xBA, 0x04, 0x00, 0x00, 0x00)  # mov edx, 4   FILE_APPEND_DATA
    a.emit(0x41, 0xB8, 0x04, 0x00, 0x00, 0x00)  # mov r8d, 4   OPEN_ALWAYS
    a.label("rt_write_file_open")
    a.call("rt_create")  # call rt_create
    a.emit(0x48, 0x83, 0xF8, 0xFF)  # cmp rax, -1
    a.jcc(4, "rt_badwrite")  # je rt_badwrite
    a.emit(0x48, 0x89, 0x45, 0xF0)  # mov qword ptr [rbp-16], rax
    a.emit(0x48, 0x89, 0xC1)  # mov rcx, rax
    a.emit(0x48, 0x8B, 0x45, 0xF8)  # mov rax, qword ptr [rbp-8]
    a.call("rt_write")  # call rt_write
    a.emit(0x48, 0x89, 0x45, 0xE8)  # mov qword ptr [rbp-24], rax
    a.emit(0x48, 0x8B, 0x4D, 0xF0)  # mov rcx, qword ptr [rbp-16]
    a.rip([0xFF, 0x15], "CloseHandle")  # api CloseHandle
    a.emit(0x48, 0x8B, 0x45, 0xE8)  # mov rax, qword ptr [rbp-24]
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret
    # rt_open (<*s, *>s, +>s): rax = the name (a text), rcx = 0 read, 1 write, 2 append -> rax = the handle.
    # The table of open files (made at the first open): 256 entries of 32 bytes: [handle, mode (0 free, 1 read, 2 write), Windows handle].
    # The handle: 'Kota' * 2^32 + (the number of this open) * 256 + the entry: a closed handle never fits a later file.
    a.label("rt_open")
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x83, 0xEC, 0x60)  # sub rsp, 0x60
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.emit(0x48, 0x89, 0x4D, 0xF8)  # mov qword ptr [rbp-8], rcx
    a.emit(0x48, 0x89, 0x45, 0xF0)  # mov qword ptr [rbp-16], rax
    a.rip([0x48, 0x8B, 0x05], "ftable")  # load rax, ftable
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(5, "rt_open_have")  # jne .have
    a.rip([0x48, 0x8B, 0x0D], "heap")  # load rcx, heap
    a.emit(0xBA, 0x08, 0x00, 0x00, 0x00)  # mov edx, 8   HEAP_ZERO_MEMORY
    a.emit(0x41, 0xB8, 0x00, 0x20, 0x00, 0x00)  # mov r8d, 8192
    a.rip([0xFF, 0x15], "HeapAlloc")  # api HeapAlloc
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(4, "rt_nomem")  # je rt_nomem
    a.rip([0x48, 0x89, 0x05], "ftable")  # store ftable, rax
    a.label("rt_open_have")
    a.emit(0xB9, 0x00, 0x01, 0x00, 0x00)  # mov ecx, 256
    a.label("rt_open_find")
    a.emit(0x48, 0x83, 0x78, 0x08, 0x00)  # cmp qword ptr [rax+8], 0
    a.jcc(4, "rt_open_found")  # je .found
    a.emit(0x48, 0x83, 0xC0, 0x20)  # add rax, 32
    a.emit(0xFF, 0xC9)  # dec ecx
    a.jcc(5, "rt_open_find")  # jne .find
    a.jmp("rt_manyfiles")  # jmp rt_manyfiles
    a.label("rt_open_found")
    a.emit(0x48, 0x89, 0x45, 0xE8)  # mov qword ptr [rbp-24], rax
    a.emit(0x48, 0x8B, 0x45, 0xF8)  # mov rax, qword ptr [rbp-8]
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(4, "rt_open_read")  # je .read
    a.emit(0x48, 0x83, 0xF8, 0x01)  # cmp rax, 1
    a.jcc(4, "rt_open_write")  # je .write
    a.emit(0xBA, 0x04, 0x00, 0x00, 0x00)  # mov edx, 4
    a.emit(0x41, 0xB8, 0x04, 0x00, 0x00, 0x00)  # mov r8d, 4
    a.jmp("rt_open_open")  # jmp .open
    a.label("rt_open_write")
    a.emit(0xBA, 0x00, 0x00, 0x00, 0x40)  # mov edx, 0x40000000
    a.emit(0x41, 0xB8, 0x02, 0x00, 0x00, 0x00)  # mov r8d, 2
    a.jmp("rt_open_open")  # jmp .open
    a.label("rt_open_read")
    a.emit(0xBA, 0x00, 0x00, 0x00, 0x80)  # mov edx, 0x80000000
    a.emit(0x41, 0xB8, 0x03, 0x00, 0x00, 0x00)  # mov r8d, 3
    a.label("rt_open_open")
    a.emit(0x48, 0x8B, 0x45, 0xF0)  # mov rax, qword ptr [rbp-16]
    a.call("rt_create")  # call rt_create
    a.emit(0x48, 0x83, 0xF8, 0xFF)  # cmp rax, -1
    a.jcc(5, "rt_open_opened")  # jne .opened
    a.emit(0x48, 0x83, 0x7D, 0xF8, 0x00)  # cmp qword ptr [rbp-8], 0
    a.jcc(4, "rt_badfile")  # je rt_badfile
    a.jmp("rt_badwrite")  # jmp rt_badwrite
    a.label("rt_open_opened")
    a.emit(0x49, 0x89, 0xC2)  # mov r10, rax
    a.rip([0x48, 0x8B, 0x05], "fcount")  # load rax, fcount
    a.emit(0x48, 0xFF, 0xC0)  # inc rax
    a.rip([0x48, 0x89, 0x05], "fcount")  # store fcount, rax
    a.emit(0x48, 0xC1, 0xE0, 0x08)  # shl rax, 8
    a.emit(0x48, 0x8B, 0x55, 0xE8)  # mov rdx, qword ptr [rbp-24]
    a.rip([0x48, 0x8B, 0x0D], "ftable")  # load rcx, ftable
    a.emit(0x48, 0x29, 0xCA)  # sub rdx, rcx
    a.emit(0x48, 0xC1, 0xEA, 0x05)  # shr rdx, 5
    a.emit(0x48, 0x09, 0xD0)  # or rax, rdx
    a.emit(0x48, 0xBA, 0x00, 0x00, 0x00, 0x00, 0x61, 0x74, 0x6F, 0x4B)  # mov rdx, 0x4b6f746100000000
    a.emit(0x48, 0x01, 0xD0)  # add rax, rdx
    a.emit(0x48, 0x8B, 0x55, 0xE8)  # mov rdx, qword ptr [rbp-24]
    a.emit(0x48, 0x89, 0x02)  # mov qword ptr [rdx], rax
    a.emit(0x4C, 0x89, 0x52, 0x10)  # mov qword ptr [rdx+16], r10
    a.emit(0xB9, 0x01, 0x00, 0x00, 0x00)  # mov ecx, 1
    a.emit(0x48, 0x83, 0x7D, 0xF8, 0x00)  # cmp qword ptr [rbp-8], 0
    a.jcc(4, "rt_open_mode")  # je .mode
    a.emit(0xB9, 0x02, 0x00, 0x00, 0x00)  # mov ecx, 2
    a.label("rt_open_mode")
    a.emit(0x48, 0x89, 0x4A, 0x08)  # mov qword ptr [rdx+8], rcx
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret
    # rt_entry: rax = a handle, rcx = the modes wanted (1 read, 2 write) -> rax = its entry; a runtime error if it is not an open file of such a mode.
    a.label("rt_entry")
    a.rip([0x48, 0x8B, 0x15], "ftable")  # load rdx, ftable
    a.emit(0x48, 0x85, 0xD2)  # test rdx, rdx
    a.jcc(4, "rt_badhandle")  # je rt_badhandle
    a.emit(0x49, 0x89, 0xC0)  # mov r8, rax
    a.emit(0x41, 0x81, 0xE0, 0xFF, 0x00, 0x00, 0x00)  # and r8d, 255
    a.emit(0x49, 0xC1, 0xE0, 0x05)  # shl r8, 5
    a.emit(0x4C, 0x01, 0xC2)  # add rdx, r8
    a.emit(0x48, 0x39, 0x02)  # cmp qword ptr [rdx], rax
    a.jcc(5, "rt_badhandle")  # jne rt_badhandle
    a.emit(0x48, 0x85, 0x4A, 0x08)  # test qword ptr [rdx+8], rcx
    a.jcc(4, "rt_badhandle")  # je rt_badhandle
    a.emit(0x48, 0x89, 0xD0)  # mov rax, rdx
    a.emit(0xC3)  # ret
    # rt_hread (<<i): rax = a handle -> rax = a new str with the rest of the file.
    a.label("rt_hread")
    a.emit(0xB9, 0x01, 0x00, 0x00, 0x00)  # mov ecx, 1
    a.call("rt_entry")  # call rt_entry
    a.emit(0x48, 0x8B, 0x40, 0x10)  # mov rax, qword ptr [rax+16]
    a.jmp("rt_read_all")  # jmp rt_read_all
    # rt_hwrite (s>>i): rax = the data (a str), rcx = a handle -> rax = the number of bytes written.
    a.label("rt_hwrite")
    a.emit(0x49, 0x89, 0xC1)  # mov r9, rax
    a.emit(0x48, 0x89, 0xC8)  # mov rax, rcx
    a.emit(0xB9, 0x02, 0x00, 0x00, 0x00)  # mov ecx, 2
    a.call("rt_entry")  # call rt_entry
    a.emit(0x48, 0x8B, 0x48, 0x10)  # mov rcx, qword ptr [rax+16]
    a.emit(0x4C, 0x89, 0xC8)  # mov rax, r9
    a.jmp("rt_write")  # jmp rt_write
    # rt_close (&i): rax = a handle.
    a.label("rt_close")
    a.emit(0xB9, 0x03, 0x00, 0x00, 0x00)  # mov ecx, 3
    a.call("rt_entry")  # call rt_entry
    a.emit(0x48, 0x8B, 0x48, 0x10)  # mov rcx, qword ptr [rax+16]
    a.emit(0x48, 0xC7, 0x00, 0x00, 0x00, 0x00, 0x00)  # mov qword ptr [rax], 0
    a.emit(0x48, 0xC7, 0x40, 0x08, 0x00, 0x00, 0x00, 0x00)  # mov qword ptr [rax+8], 0
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x83, 0xEC, 0x30)  # sub rsp, 0x30
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.rip([0xFF, 0x15], "CloseHandle")  # api CloseHandle
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret
    # rt_hout (print >>h): rax = a handle -> rax = its Windows handle; a runtime error if it is not a file open for writing.
    a.label("rt_hout")
    a.emit(0xB9, 0x02, 0x00, 0x00, 0x00)  # mov ecx, 2
    a.call("rt_entry")  # call rt_entry
    a.emit(0x48, 0x8B, 0x40, 0x10)  # mov rax, qword ptr [rax+16]
    a.emit(0xC3)  # ret
    # rt_ioread (<<i): rax = i: 0 = the next line of stdin, 1 = a key (waits, no echo), -1 = the key that is waiting or '', else the rest of the file of the handle i.
    a.label("rt_ioread")
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(4, "rt_readline")  # je rt_readline
    a.emit(0x48, 0x83, 0xF8, 0x01)  # cmp rax, 1
    a.jcc(4, "rt_getch")  # je rt_getch
    a.emit(0x48, 0x83, 0xF8, 0xFF)  # cmp rax, -1
    a.jcc(4, "rt_kbhit")  # je rt_kbhit
    a.jmp("rt_hread")  # jmp rt_hread
    # rt_cmdline: -> rax = a new str with the bytes (UTF-16, little endian) of the command line (GetCommandLineW)
    a.label("rt_cmdline")
    L_cl_loop, L_cl_done = a.new_label("cl_loop"), a.new_label("cl_done")
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x83, 0xEC, 0x30)  # sub rsp, 0x30
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.rip([0xFF, 0x15], "GetCommandLineW")
    a.emit(0x48, 0x89, 0x45, 0xF8)  # mov [rbp-8], rax   the command line
    a.emit(0x48, 0x89, 0xC2)  # mov rdx, rax
    a.label(L_cl_loop)
    a.emit(0x66, 0x83, 0x3A, 0x00)  # cmp word ptr [rdx], 0
    a.jcc(4, L_cl_done)  # je cl_done
    a.emit(0x48, 0x83, 0xC2, 0x02)  # add rdx, 2
    a.jmp(L_cl_loop)
    a.label(L_cl_done)
    a.emit(0x48, 0x2B, 0x55, 0xF8)  # sub rdx, [rbp-8]   the length in bytes
    a.emit(0x48, 0x89, 0x55, 0xF0)  # mov [rbp-16], rdx
    a.emit(0x48, 0x8D, 0x4A, 0x08)  # lea rcx, [rdx+8]
    a.call("rt_alloc")
    a.emit(0x48, 0x8B, 0x55, 0xF0)  # mov rdx, [rbp-16]
    a.emit(0x48, 0x89, 0x10)  # mov [rax], rdx   the length of the str
    a.emit(0x48, 0x8D, 0x78, 0x08)  # lea rdi, [rax+8]
    a.emit(0x48, 0x8B, 0x75, 0xF8)  # mov rsi, [rbp-8]
    a.emit(0x48, 0x89, 0xD1)  # mov rcx, rdx
    a.emit(0xFC)  # cld
    a.emit(0xF3, 0xA4)  # rep movsb
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret
    # rt_readline (<<0): -> rax = a new str with the next line of stdin, "\n" included (cr lf becomes lf); 0 (the empty str) at the end of input.
    # Locals: [rbp-8] handle, -16 the str, -24 capacity, -32 length, -40 count read, -48 the byte, -56 the new str while growing.
    a.label("rt_readline")
    L_rl_loop, L_rl_store, L_rl_done, L_rl_empty, L_rl_end = (a.new_label(n) for n in ("rl_loop", "rl_store", "rl_done", "rl_empty", "rl_end"))
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x83, 0xEC, 0x70)  # sub rsp, 0x70
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.emit(0xB9, 0xF6, 0xFF, 0xFF, 0xFF)  # mov ecx, -10   STD_INPUT_HANDLE
    a.rip([0xFF, 0x15], "GetStdHandle")
    a.emit(0x48, 0x89, 0x45, 0xF8)  # mov qword ptr [rbp-8], rax
    a.emit(0xB9, 0x48, 0x00, 0x00, 0x00)  # mov ecx, 72
    a.call("rt_alloc")  # call rt_alloc
    a.emit(0x48, 0x89, 0x45, 0xF0)  # mov qword ptr [rbp-16], rax   the str
    a.emit(0x48, 0xC7, 0x45, 0xE8, 0x40, 0x00, 0x00, 0x00)  # mov qword ptr [rbp-24], 64   its capacity
    a.emit(0x48, 0xC7, 0x45, 0xE0, 0x00, 0x00, 0x00, 0x00)  # mov qword ptr [rbp-32], 0   its length
    a.label(L_rl_loop)
    a.emit(0x48, 0x8B, 0x4D, 0xF8)  # mov rcx, qword ptr [rbp-8]
    a.emit(0x48, 0x8D, 0x55, 0xD0)  # lea rdx, [rbp-48]   one byte at a time: nothing of the next line is taken
    a.emit(0x41, 0xB8, 0x01, 0x00, 0x00, 0x00)  # mov r8d, 1
    a.emit(0x4C, 0x8D, 0x4D, 0xD8)  # lea r9, [rbp-40]
    a.emit(0x48, 0xC7, 0x45, 0xD8, 0x00, 0x00, 0x00, 0x00)  # mov qword ptr [rbp-40], 0
    a.emit(0x48, 0xC7, 0x44, 0x24, 0x20, 0x00, 0x00, 0x00, 0x00)  # mov qword ptr [rsp+0x20], 0
    a.rip([0xFF, 0x15], "ReadFile")
    a.emit(0x85, 0xC0)  # test eax, eax
    a.jcc(4, L_rl_done)  # jz rl_done   (a closed pipe is the end of input)
    a.emit(0x83, 0x7D, 0xD8, 0x00)  # cmp dword ptr [rbp-40], 0
    a.jcc(4, L_rl_done)  # jz rl_done
    a.emit(0x48, 0x8B, 0x45, 0xE0)  # mov rax, qword ptr [rbp-32]
    a.emit(0x48, 0x3B, 0x45, 0xE8)  # cmp rax, qword ptr [rbp-24]
    a.jcc(2, L_rl_store)  # jb rl_store
    a.emit(0x48, 0x8B, 0x4D, 0xE8)  # mov rcx, qword ptr [rbp-24]
    a.emit(0x48, 0x8D, 0x0C, 0x4D, 0x08, 0x00, 0x00, 0x00)  # lea rcx, [rcx*2+8]
    a.call("rt_alloc")  # call rt_alloc   full: twice the room
    a.emit(0x48, 0x89, 0x45, 0xC8)  # mov qword ptr [rbp-56], rax
    a.emit(0x48, 0x8D, 0x78, 0x08)  # lea rdi, [rax+8]
    a.emit(0x48, 0x8B, 0x75, 0xF0)  # mov rsi, qword ptr [rbp-16]
    a.emit(0x48, 0x83, 0xC6, 0x08)  # add rsi, 8
    a.emit(0x48, 0x8B, 0x4D, 0xE0)  # mov rcx, qword ptr [rbp-32]
    a.emit(0xFC)  # cld
    a.emit(0xF3, 0xA4)  # rep movsb
    a.emit(0x48, 0x8B, 0x45, 0xF0)  # mov rax, qword ptr [rbp-16]
    a.call("rt_release")  # call rt_release
    a.emit(0x48, 0x8B, 0x45, 0xC8)  # mov rax, qword ptr [rbp-56]
    a.emit(0x48, 0x89, 0x45, 0xF0)  # mov qword ptr [rbp-16], rax
    a.emit(0x48, 0xD1, 0x65, 0xE8)  # shl qword ptr [rbp-24], 1
    a.label(L_rl_store)
    a.emit(0x48, 0x8B, 0x45, 0xF0)  # mov rax, qword ptr [rbp-16]
    a.emit(0x48, 0x8B, 0x4D, 0xE0)  # mov rcx, qword ptr [rbp-32]
    a.emit(0x8A, 0x55, 0xD0)  # mov dl, byte ptr [rbp-48]
    a.emit(0x88, 0x54, 0x08, 0x08)  # mov byte ptr [rax+rcx+8], dl
    a.emit(0x48, 0xFF, 0x45, 0xE0)  # inc qword ptr [rbp-32]
    a.emit(0x80, 0xFA, 0x0A)  # cmp dl, 10
    a.jcc(5, L_rl_loop)  # jne rl_loop
    a.emit(0x48, 0x85, 0xC9)  # test rcx, rcx   rcx = the position of the newline: cr lf -> lf
    a.jcc(4, L_rl_done)  # jz rl_done
    a.emit(0x80, 0x7C, 0x08, 0x07, 0x0D)  # cmp byte ptr [rax+rcx+7], 13
    a.jcc(5, L_rl_done)  # jne rl_done
    a.emit(0xC6, 0x44, 0x08, 0x07, 0x0A)  # mov byte ptr [rax+rcx+7], 10
    a.emit(0x48, 0xFF, 0x4D, 0xE0)  # dec qword ptr [rbp-32]
    a.label(L_rl_done)
    a.emit(0x48, 0x8B, 0x45, 0xF0)  # mov rax, qword ptr [rbp-16]
    a.emit(0x48, 0x8B, 0x4D, 0xE0)  # mov rcx, qword ptr [rbp-32]
    a.emit(0x48, 0x85, 0xC9)  # test rcx, rcx
    a.jcc(4, L_rl_empty)  # jz rl_empty
    a.emit(0x48, 0x89, 0x08)  # mov qword ptr [rax], rcx
    a.jmp(L_rl_end)  # jmp rl_end
    a.label(L_rl_empty)
    a.call("rt_release")  # call rt_release   nothing read: the empty str is 0
    a.emit(0x31, 0xC0)  # xor eax, eax
    a.label(L_rl_end)
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret
    # rt_split: rax = a str or a text (0 = empty), r8d = size of a character (1 or 4) -> rax = a new array of the words (str or text objects). Two passes: count the words, then make them.
    # Locals: [rbp-8] the string, -16 size, -24 count, -32 the array, -40 position, -48 remaining, -56 index, -64 start of the word, -72 its length.
    a.label("rt_split")
    L_sp_have, L_sp_count, L_sp_counted, L_sp_h2, L_sp_fill, L_sp_done = (a.new_label(n) for n in ("sp_have", "sp_count", "sp_counted", "sp_h2", "sp_fill", "sp_done"))
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x81, 0xEC, 0x80, 0x00, 0x00, 0x00)  # sub rsp, 0x80
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.emit(0x48, 0x89, 0x45, 0xF8)  # mov [rbp-8], rax
    a.emit(0x4C, 0x89, 0x45, 0xF0)  # mov [rbp-16], r8
    a.emit(0x31, 0xC9)  # xor ecx, ecx
    a.emit(0x31, 0xF6)  # xor esi, esi
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(4, L_sp_have)  # jz sp_have
    a.emit(0x48, 0x8B, 0x08)  # mov rcx, [rax]
    a.emit(0x48, 0x8D, 0x70, 0x08)  # lea rsi, [rax+8]
    a.label(L_sp_have)
    a.emit(0x48, 0x89, 0x75, 0xD8)  # mov [rbp-40], rsi
    a.emit(0x48, 0x89, 0x4D, 0xD0)  # mov [rbp-48], rcx
    a.emit(0x48, 0xC7, 0x45, 0xE8, 0x00, 0x00, 0x00, 0x00)  # mov qword [rbp-24], 0
    a.label(L_sp_count)
    a.emit(0x48, 0x8B, 0x75, 0xD8)  # mov rsi, [rbp-40]
    a.emit(0x48, 0x8B, 0x4D, 0xD0)  # mov rcx, [rbp-48]
    a.emit(0x4C, 0x8B, 0x45, 0xF0)  # mov r8, [rbp-16]
    a.call("rt_split_word")
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(4, L_sp_counted)  # jz sp_counted
    a.emit(0x48, 0x89, 0x75, 0xD8)  # mov [rbp-40], rsi
    a.emit(0x48, 0x89, 0x4D, 0xD0)  # mov [rbp-48], rcx
    a.emit(0x48, 0xFF, 0x45, 0xE8)  # inc qword [rbp-24]
    a.jmp(L_sp_count)  # jmp sp_count
    a.label(L_sp_counted)
    a.emit(0x48, 0x8B, 0x4D, 0xE8)  # mov rcx, [rbp-24]
    self.new_array_n(True)                               # rax = the array (the items are zero)
    a.emit(0x48, 0x89, 0x45, 0xE0)  # mov [rbp-32], rax
    a.emit(0x48, 0x8B, 0x45, 0xF8)  # mov rax, [rbp-8]
    a.emit(0x31, 0xC9)  # xor ecx, ecx
    a.emit(0x31, 0xF6)  # xor esi, esi
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(4, L_sp_h2)  # jz sp_h2
    a.emit(0x48, 0x8B, 0x08)  # mov rcx, [rax]
    a.emit(0x48, 0x8D, 0x70, 0x08)  # lea rsi, [rax+8]
    a.label(L_sp_h2)
    a.emit(0x48, 0x89, 0x75, 0xD8)  # mov [rbp-40], rsi
    a.emit(0x48, 0x89, 0x4D, 0xD0)  # mov [rbp-48], rcx
    a.emit(0x48, 0xC7, 0x45, 0xC8, 0x00, 0x00, 0x00, 0x00)  # mov qword [rbp-56], 0
    a.label(L_sp_fill)
    a.emit(0x48, 0x8B, 0x45, 0xC8)  # mov rax, [rbp-56]
    a.emit(0x48, 0x3B, 0x45, 0xE8)  # cmp rax, [rbp-24]
    a.jcc(3, L_sp_done)  # jae sp_done
    a.emit(0x48, 0x8B, 0x75, 0xD8)  # mov rsi, [rbp-40]
    a.emit(0x48, 0x8B, 0x4D, 0xD0)  # mov rcx, [rbp-48]
    a.emit(0x4C, 0x8B, 0x45, 0xF0)  # mov r8, [rbp-16]
    a.call("rt_split_word")                              # rax = the word, rdx = its length
    a.emit(0x48, 0x89, 0x75, 0xD8)  # mov [rbp-40], rsi
    a.emit(0x48, 0x89, 0x4D, 0xD0)  # mov [rbp-48], rcx
    a.emit(0x48, 0x89, 0x45, 0xC0)  # mov [rbp-64], rax
    a.emit(0x48, 0x89, 0x55, 0xB8)  # mov [rbp-72], rdx
    a.emit(0x48, 0x89, 0xD1)  # mov rcx, rdx
    a.emit(0x48, 0x0F, 0xAF, 0x4D, 0xF0)  # imul rcx, [rbp-16]
    a.emit(0x48, 0x83, 0xC1, 0x08)  # add rcx, 8
    a.call("rt_alloc")
    a.emit(0x48, 0x8B, 0x55, 0xB8)  # mov rdx, [rbp-72]
    a.emit(0x48, 0x89, 0x10)  # mov [rax], rdx      the length
    a.emit(0x48, 0x8B, 0x7D, 0xE0)  # mov rdi, [rbp-32]
    a.emit(0x48, 0x8B, 0x7F, 0x10)  # mov rdi, [rdi+16]   the items
    a.emit(0x48, 0x8B, 0x4D, 0xC8)  # mov rcx, [rbp-56]
    a.emit(0x48, 0x89, 0x04, 0xCF)  # mov [rdi+rcx*8], rax
    a.emit(0x48, 0x8B, 0x75, 0xC0)  # mov rsi, [rbp-64]
    a.emit(0x48, 0x8D, 0x78, 0x08)  # lea rdi, [rax+8]
    a.emit(0x48, 0x8B, 0x4D, 0xB8)  # mov rcx, [rbp-72]
    a.emit(0x48, 0x0F, 0xAF, 0x4D, 0xF0)  # imul rcx, [rbp-16]
    a.emit(0xF3, 0xA4)  # rep movsb
    a.emit(0x48, 0xFF, 0x45, 0xC8)  # inc qword [rbp-56]
    a.jmp(L_sp_fill)  # jmp sp_fill
    a.label(L_sp_done)
    a.emit(0x48, 0x8B, 0x45, 0xE0)  # mov rax, [rbp-32]
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret

    # ---- rt_lines (//s): rax = a str or a text (0 = empty), r8d = size of a character (1 or 4) -> rax = a new array of its lines, without the LF and a CR
    # before it; a final LF does not begin another line. Two passes like rt_split. Locals: [rbp-8] position, -16 size, -24 end, -32 the array, -40 index,
    # -48 start of the line, -56 its bytes, -64 the number of lines.
    a.label("rt_lines")
    L_ln_have, L_ln_count, L_ln_count_wide, L_ln_count_got, L_ln_count_next, L_ln_counted, L_ln_sized, L_ln_fill, L_ln_scan, L_ln_scan_wide, L_ln_scan_got, L_ln_eol, L_ln_last_wide, L_ln_last_got, L_ln_keep, L_ln_narrow, L_ln_empty, L_ln_store, L_ln_done = (a.new_label("l_ln_have"), a.new_label("l_ln_count"), a.new_label("l_ln_count_wide"), a.new_label("l_ln_count_got"), a.new_label("l_ln_count_next"), a.new_label("l_ln_counted"), a.new_label("l_ln_sized"), a.new_label("l_ln_fill"), a.new_label("l_ln_scan"), a.new_label("l_ln_scan_wide"), a.new_label("l_ln_scan_got"), a.new_label("l_ln_eol"), a.new_label("l_ln_last_wide"), a.new_label("l_ln_last_got"), a.new_label("l_ln_keep"), a.new_label("l_ln_narrow"), a.new_label("l_ln_empty"), a.new_label("l_ln_store"), a.new_label("l_ln_done"))
    a.emit(0x55)                                         # push rbp
    a.emit(0x48, 0x89, 0xE5)                             # mov rbp, rsp
    a.emit(0x48, 0x81, 0xEC, 0x80, 0x00, 0x00, 0x00)     # sub rsp, 0x80
    a.emit(0x48, 0x83, 0xE4, 0xF0)                       # and rsp, -16
    a.emit(0x4C, 0x89, 0x45, 0xF0)                       # mov [rbp-16], r8
    a.emit(0x31, 0xC9)                                   # xor ecx, ecx
    a.emit(0x31, 0xF6)                                   # xor esi, esi
    a.emit(0x48, 0x85, 0xC0)                             # test rax, rax
    a.jcc(4, L_ln_have)
    a.emit(0x48, 0x8B, 0x08)                             # mov rcx, [rax]
    a.emit(0x48, 0x8D, 0x70, 0x08)                       # lea rsi, [rax+8]
    a.label(L_ln_have)
    a.emit(0x48, 0x89, 0x75, 0xF8)                       # mov [rbp-8], rsi
    a.emit(0x49, 0x0F, 0xAF, 0xC8)                       # imul rcx, r8
    a.emit(0x48, 0x01, 0xF1)                             # add rcx, rsi
    a.emit(0x48, 0x89, 0x4D, 0xE8)                       # mov [rbp-24], rcx
    a.emit(0x31, 0xFF)                                   # xor edi, edi
    a.emit(0x49, 0x89, 0xF1)                             # mov r9, rsi
    a.emit(0x45, 0x31, 0xD2)                             # xor r10d, r10d
    a.label(L_ln_count)
    a.emit(0x48, 0x3B, 0x75, 0xE8)                       # cmp rsi, [rbp-24]
    a.jcc(3, L_ln_counted)
    a.emit(0x48, 0x83, 0x7D, 0xF0, 0x04)                 # cmp qword ptr [rbp-16], 4
    a.jcc(4, L_ln_count_wide)
    a.emit(0x0F, 0xB6, 0x16)                             # movzx edx, byte ptr [rsi]
    a.jmp(L_ln_count_got)
    a.label(L_ln_count_wide)
    a.emit(0x8B, 0x16)                                   # mov edx, dword ptr [rsi]
    a.label(L_ln_count_got)
    a.emit(0x41, 0x89, 0xD2)                             # mov r10d, edx
    a.emit(0x83, 0xFA, 0x0A)                             # cmp edx, 10
    a.jcc(5, L_ln_count_next)
    a.emit(0x48, 0xFF, 0xC7)                             # inc rdi
    a.label(L_ln_count_next)
    a.emit(0x48, 0x03, 0x75, 0xF0)                       # add rsi, [rbp-16]
    a.jmp(L_ln_count)
    a.label(L_ln_counted)
    a.emit(0x49, 0x39, 0xF1)                             # cmp r9, rsi
    a.jcc(4, L_ln_sized)
    a.emit(0x41, 0x83, 0xFA, 0x0A)                       # cmp r10d, 10
    a.jcc(4, L_ln_sized)
    a.emit(0x48, 0xFF, 0xC7)                             # inc rdi
    a.label(L_ln_sized)
    a.emit(0x48, 0x89, 0x7D, 0xC0)                       # mov [rbp-64], rdi
    a.emit(0x48, 0x89, 0xF9)                             # mov rcx, rdi
    self.new_array_n(True)
    a.emit(0x48, 0x89, 0x45, 0xE0)                       # mov [rbp-32], rax
    a.emit(0x48, 0xC7, 0x45, 0xD8, 0x00, 0x00, 0x00, 0x00) # mov qword ptr [rbp-40], 0
    a.label(L_ln_fill)
    a.emit(0x48, 0x8B, 0x45, 0xD8)                       # mov rax, [rbp-40]
    a.emit(0x48, 0x3B, 0x45, 0xC0)                       # cmp rax, [rbp-64]
    a.jcc(3, L_ln_done)
    a.emit(0x48, 0x8B, 0x75, 0xF8)                       # mov rsi, [rbp-8]
    a.emit(0x48, 0x89, 0x75, 0xD0)                       # mov [rbp-48], rsi
    a.label(L_ln_scan)
    a.emit(0x48, 0x3B, 0x75, 0xE8)                       # cmp rsi, [rbp-24]
    a.jcc(3, L_ln_eol)
    a.emit(0x48, 0x83, 0x7D, 0xF0, 0x04)                 # cmp qword ptr [rbp-16], 4
    a.jcc(4, L_ln_scan_wide)
    a.emit(0x0F, 0xB6, 0x16)                             # movzx edx, byte ptr [rsi]
    a.jmp(L_ln_scan_got)
    a.label(L_ln_scan_wide)
    a.emit(0x8B, 0x16)                                   # mov edx, dword ptr [rsi]
    a.label(L_ln_scan_got)
    a.emit(0x83, 0xFA, 0x0A)                             # cmp edx, 10
    a.jcc(4, L_ln_eol)
    a.emit(0x48, 0x03, 0x75, 0xF0)                       # add rsi, [rbp-16]
    a.jmp(L_ln_scan)
    a.label(L_ln_eol)
    a.emit(0x48, 0x89, 0xF0)                             # mov rax, rsi
    a.emit(0x48, 0x03, 0x45, 0xF0)                       # add rax, [rbp-16]
    a.emit(0x48, 0x89, 0x45, 0xF8)                       # mov [rbp-8], rax
    a.emit(0x48, 0x89, 0xF1)                             # mov rcx, rsi
    a.emit(0x48, 0x2B, 0x4D, 0xD0)                       # sub rcx, [rbp-48]
    a.jcc(4, L_ln_empty)
    a.emit(0x48, 0x2B, 0x75, 0xF0)                       # sub rsi, [rbp-16]
    a.emit(0x48, 0x83, 0x7D, 0xF0, 0x04)                 # cmp qword ptr [rbp-16], 4
    a.jcc(4, L_ln_last_wide)
    a.emit(0x0F, 0xB6, 0x16)                             # movzx edx, byte ptr [rsi]
    a.jmp(L_ln_last_got)
    a.label(L_ln_last_wide)
    a.emit(0x8B, 0x16)                                   # mov edx, dword ptr [rsi]
    a.label(L_ln_last_got)
    a.emit(0x83, 0xFA, 0x0D)                             # cmp edx, 13
    a.jcc(5, L_ln_keep)
    a.emit(0x48, 0x2B, 0x4D, 0xF0)                       # sub rcx, [rbp-16]
    a.jcc(4, L_ln_empty)
    a.label(L_ln_keep)
    a.emit(0x48, 0x89, 0x4D, 0xC8)                       # mov [rbp-56], rcx
    a.emit(0x48, 0x83, 0xC1, 0x08)                       # add rcx, 8
    a.call("rt_alloc")
    a.emit(0x48, 0x8B, 0x4D, 0xC8)                       # mov rcx, [rbp-56]
    a.emit(0x48, 0x89, 0xCA)                             # mov rdx, rcx
    a.emit(0x48, 0x83, 0x7D, 0xF0, 0x04)                 # cmp qword ptr [rbp-16], 4
    a.jcc(5, L_ln_narrow)
    a.emit(0x48, 0xC1, 0xEA, 0x02)                       # shr rdx, 2
    a.label(L_ln_narrow)
    a.emit(0x48, 0x89, 0x10)                             # mov [rax], rdx
    a.emit(0x48, 0x8B, 0x75, 0xD0)                       # mov rsi, [rbp-48]
    a.emit(0x48, 0x8D, 0x78, 0x08)                       # lea rdi, [rax+8]
    a.emit(0xF3, 0xA4)                                   # rep movsb
    a.jmp(L_ln_store)
    a.label(L_ln_empty)
    a.emit(0x31, 0xC0)                                   # xor eax, eax
    a.label(L_ln_store)
    a.emit(0x48, 0x8B, 0x55, 0xE0)                       # mov rdx, [rbp-32]
    a.emit(0x48, 0x8B, 0x52, 0x10)                       # mov rdx, [rdx+16]
    a.emit(0x48, 0x8B, 0x4D, 0xD8)                       # mov rcx, [rbp-40]
    a.emit(0x48, 0x89, 0x04, 0xCA)                       # mov [rdx+rcx*8], rax
    a.emit(0x48, 0xFF, 0x45, 0xD8)                       # inc qword ptr [rbp-40]
    a.jmp(L_ln_fill)
    a.label(L_ln_done)
    a.emit(0x48, 0x8B, 0x45, 0xE0)                       # mov rax, [rbp-32]
    a.emit(0x48, 0x89, 0xEC)                             # mov rsp, rbp
    a.emit(0x5D)                                         # pop rbp
    a.emit(0xC3)                                         # ret

    L_sp_fits, L_sp_done, L_sp_from_start, L_sp_wide, L_sp_empty_target, L_sp_run_from_start, L_sp_no_source, L_sp_written, L_sp_counted, L_sp_compare, L_sp_start, L_sp_next, L_sp_have_code, L_sp_finished = (a.new_label("l_sp_fits"), a.new_label("l_sp_done"), a.new_label("l_sp_from_start"), a.new_label("l_sp_wide"), a.new_label("l_sp_empty_target"), a.new_label("l_sp_run_from_start"), a.new_label("l_sp_no_source"), a.new_label("l_sp_written"), a.new_label("l_sp_counted"), a.new_label("l_sp_compare"), a.new_label("l_sp_start"), a.new_label("l_sp_next"), a.new_label("l_sp_have_code"), a.new_label("l_sp_finished"),)
    # ---- version 13.3: a str or a text changed in place. All take r8d = size of a character (1 or 4).
    # rt_sm_own: rax = the object (not 0) -> rax = a copy of its own
    a.label("rt_sm_own")
    a.emit(0x55)                                         # push rbp
    a.emit(0x48, 0x89, 0xE5)                             # mov rbp, rsp
    a.emit(0x48, 0x83, 0xEC, 0x40)                       # sub rsp, 0x40
    a.emit(0x48, 0x83, 0xE4, 0xF0)                       # and rsp, -16
    a.emit(0x48, 0x89, 0x45, 0xF8)                       # mov [rbp-8], rax
    a.emit(0x4C, 0x89, 0x45, 0xF0)                       # mov [rbp-16], r8
    a.emit(0x48, 0x8B, 0x08)                             # mov rcx, [rax]
    a.emit(0x49, 0x0F, 0xAF, 0xC8)                       # imul rcx, r8
    a.emit(0x48, 0x83, 0xC1, 0x08)                       # add rcx, 8
    a.call("rt_alloc")
    a.emit(0x48, 0x8B, 0x75, 0xF8)                       # mov rsi, [rbp-8]
    a.emit(0x48, 0x8B, 0x0E)                             # mov rcx, [rsi]
    a.emit(0x48, 0x0F, 0xAF, 0x4D, 0xF0)                 # imul rcx, [rbp-16]
    a.emit(0x48, 0x83, 0xC1, 0x08)                       # add rcx, 8
    a.emit(0x48, 0x89, 0xC7)                             # mov rdi, rax
    a.emit(0xF3, 0xA4)                                   # rep movsb
    a.emit(0x48, 0x89, 0xEC)                             # mov rsp, rbp
    a.emit(0x5D)                                         # pop rbp
    a.emit(0xC3)                                         # ret
    # rt_sm_append: rax = a string that only its variable (and the caller) holds, rdx = the string to append (0 = empty) -> rax = the string, perhaps moved.
    # The room is what HeapSize says; when it is too small the block grows to twice what is needed.
    a.label("rt_sm_append")
    a.emit(0x55)                                         # push rbp
    a.emit(0x48, 0x89, 0xE5)                             # mov rbp, rsp
    a.emit(0x48, 0x83, 0xEC, 0x60)                       # sub rsp, 0x60
    a.emit(0x48, 0x83, 0xE4, 0xF0)                       # and rsp, -16
    a.emit(0x48, 0x85, 0xD2)                             # test rdx, rdx
    a.jcc(4, L_sp_done)
    a.emit(0x48, 0x89, 0x45, 0xF8)                       # mov [rbp-8], rax
    a.emit(0x48, 0x89, 0x55, 0xF0)                       # mov [rbp-16], rdx
    a.emit(0x4C, 0x89, 0x45, 0xE8)                       # mov [rbp-24], r8
    a.emit(0x48, 0x8B, 0x08)                             # mov rcx, [rax]
    a.emit(0x48, 0x03, 0x0A)                             # add rcx, [rdx]
    a.emit(0x48, 0x89, 0x4D, 0xE0)                       # mov [rbp-32], rcx
    a.emit(0x49, 0x0F, 0xAF, 0xC8)                       # imul rcx, r8
    a.emit(0x48, 0x83, 0xC1, 0x10)                       # add rcx, 16
    a.emit(0x48, 0x89, 0x4D, 0xD8)                       # mov [rbp-40], rcx
    a.rip([0x48, 0x8B, 0x0D], "heap")                    # mov rcx,[heap]
    a.emit(0x31, 0xD2)                                   # xor edx, edx
    a.emit(0x4C, 0x8B, 0x45, 0xF8)                       # mov r8, [rbp-8]
    a.emit(0x49, 0x83, 0xE8, 0x08)                       # sub r8, 8
    a.rip([0xFF, 0x15], "HeapSize")
    a.emit(0x48, 0x3B, 0x45, 0xD8)                       # cmp rax, [rbp-40]
    a.jcc(3, L_sp_fits)
    a.rip([0x48, 0x8B, 0x0D], "heap")                    # mov rcx,[heap]
    a.emit(0x31, 0xD2)                                   # xor edx, edx
    a.emit(0x4C, 0x8B, 0x45, 0xF8)                       # mov r8, [rbp-8]
    a.emit(0x49, 0x83, 0xE8, 0x08)                       # sub r8, 8
    a.emit(0x4C, 0x8B, 0x4D, 0xD8)                       # mov r9, [rbp-40]
    a.emit(0x4D, 0x01, 0xC9)                             # add r9, r9
    a.rip([0xFF, 0x15], "HeapReAlloc")
    a.emit(0x48, 0x85, 0xC0)                             # test rax, rax
    a.jcc(4, "rt_nomem")
    a.emit(0x48, 0x83, 0xC0, 0x08)                       # add rax, 8
    a.emit(0x48, 0x89, 0x45, 0xF8)                       # mov [rbp-8], rax
    a.label(L_sp_fits)
    a.emit(0x48, 0x8B, 0x45, 0xF8)                       # mov rax, [rbp-8]
    a.emit(0x48, 0x8B, 0x08)                             # mov rcx, [rax]
    a.emit(0x48, 0x0F, 0xAF, 0x4D, 0xE8)                 # imul rcx, [rbp-24]
    a.emit(0x48, 0x8D, 0x7C, 0x08, 0x08)                 # lea rdi, [rax+rcx+8]
    a.emit(0x48, 0x8B, 0x75, 0xF0)                       # mov rsi, [rbp-16]
    a.emit(0x48, 0x8B, 0x0E)                             # mov rcx, [rsi]
    a.emit(0x48, 0x0F, 0xAF, 0x4D, 0xE8)                 # imul rcx, [rbp-24]
    a.emit(0x48, 0x83, 0xC6, 0x08)                       # add rsi, 8
    a.emit(0xF3, 0xA4)                                   # rep movsb
    a.emit(0x48, 0x8B, 0x4D, 0xE0)                       # mov rcx, [rbp-32]
    a.emit(0x48, 0x89, 0x08)                             # mov [rax], rcx
    a.label(L_sp_done)
    a.emit(0x48, 0x89, 0xEC)                             # mov rsp, rbp
    a.emit(0x5D)                                         # pop rbp
    a.emit(0xC3)                                         # ret
    # rt_sm_put: rax = the string (of its own), rcx = index (negative: from the end), rdx = the code
    a.label("rt_sm_put")
    a.emit(0x48, 0x85, 0xC0)                             # test rax, rax
    a.jcc(4, "rt_badstrindex")
    a.emit(0x4C, 0x8B, 0x08)                             # mov r9, [rax]
    a.emit(0x48, 0x85, 0xC9)                             # test rcx, rcx
    a.jcc(9, L_sp_from_start)
    a.emit(0x4C, 0x01, 0xC9)                             # add rcx, r9
    a.label(L_sp_from_start)
    a.emit(0x4C, 0x39, 0xC9)                             # cmp rcx, r9
    a.jcc(3, "rt_badstrindex")
    a.emit(0x49, 0x83, 0xF8, 0x04)                       # cmp r8, 4
    a.jcc(4, L_sp_wide)
    a.emit(0x48, 0x81, 0xFA, 0xFF, 0x00, 0x00, 0x00)     # cmp rdx, 255
    a.jcc(7, "rt_badbyte")
    a.emit(0x88, 0x54, 0x08, 0x08)                       # mov byte ptr [rax+rcx+8], dl
    a.emit(0xC3)                                         # ret
    a.label(L_sp_wide)
    a.emit(0x48, 0x81, 0xFA, 0xFF, 0xFF, 0x10, 0x00)     # cmp rdx, 0x10FFFF
    a.jcc(7, "rt_badchar")
    a.emit(0x89, 0x54, 0x88, 0x08)                       # mov dword ptr [rax+rcx*4+8], edx
    a.emit(0xC3)                                         # ret
    # rt_sm_putrun: rax = the string, rcx = position, rdx = a string of the same type written there (it must fit)
    a.label("rt_sm_putrun")
    a.emit(0x45, 0x31, 0xC9)                             # xor r9d, r9d
    a.emit(0x48, 0x85, 0xC0)                             # test rax, rax
    a.jcc(4, L_sp_empty_target)
    a.emit(0x4C, 0x8B, 0x08)                             # mov r9, [rax]
    a.label(L_sp_empty_target)
    a.emit(0x48, 0x85, 0xC9)                             # test rcx, rcx
    a.jcc(9, L_sp_run_from_start)
    a.emit(0x4C, 0x01, 0xC9)                             # add rcx, r9
    a.label(L_sp_run_from_start)
    a.emit(0x4C, 0x39, 0xC9)                             # cmp rcx, r9
    a.jcc(7, "rt_badstrindex")
    a.emit(0x45, 0x31, 0xD2)                             # xor r10d, r10d
    a.emit(0x48, 0x85, 0xD2)                             # test rdx, rdx
    a.jcc(4, L_sp_no_source)
    a.emit(0x4C, 0x8B, 0x12)                             # mov r10, [rdx]
    a.label(L_sp_no_source)
    a.emit(0x49, 0x29, 0xC9)                             # sub r9, rcx
    a.emit(0x4D, 0x39, 0xCA)                             # cmp r10, r9
    a.jcc(7, "rt_badstrindex")
    a.emit(0x4D, 0x85, 0xD2)                             # test r10, r10
    a.jcc(4, L_sp_written)
    a.emit(0x49, 0x0F, 0xAF, 0xC8)                       # imul rcx, r8
    a.emit(0x48, 0x8D, 0x7C, 0x08, 0x08)                 # lea rdi, [rax+rcx+8]
    a.emit(0x48, 0x8D, 0x72, 0x08)                       # lea rsi, [rdx+8]
    a.emit(0x4C, 0x89, 0xD1)                             # mov rcx, r10
    a.emit(0x49, 0x0F, 0xAF, 0xC8)                       # imul rcx, r8
    a.emit(0xF3, 0xA4)                                   # rep movsb
    a.label(L_sp_written)
    a.emit(0xC3)                                         # ret
    # rt_sm_putn: rax = the string, rcx = an array of indexes, rdx = an array of codes of the same length, or one code when r9d = 1
    a.label("rt_sm_putn")
    a.emit(0x55)                                         # push rbp
    a.emit(0x48, 0x89, 0xE5)                             # mov rbp, rsp
    a.emit(0x48, 0x83, 0xEC, 0x60)                       # sub rsp, 0x60
    a.emit(0x48, 0x83, 0xE4, 0xF0)                       # and rsp, -16
    a.emit(0x48, 0x89, 0x45, 0xF8)                       # mov [rbp-8], rax
    a.emit(0x48, 0x89, 0x4D, 0xF0)                       # mov [rbp-16], rcx
    a.emit(0x48, 0x89, 0x55, 0xE8)                       # mov [rbp-24], rdx
    a.emit(0x4C, 0x89, 0x45, 0xE0)                       # mov [rbp-32], r8
    a.emit(0x4C, 0x89, 0x4D, 0xD8)                       # mov [rbp-40], r9
    a.emit(0x45, 0x31, 0xD2)                             # xor r10d, r10d
    a.emit(0x48, 0x85, 0xC9)                             # test rcx, rcx
    a.jcc(4, L_sp_counted)
    a.emit(0x4C, 0x8B, 0x11)                             # mov r10, [rcx]
    a.label(L_sp_counted)
    a.emit(0x4C, 0x89, 0x55, 0xD0)                       # mov [rbp-48], r10
    a.emit(0x4D, 0x85, 0xC9)                             # test r9, r9
    a.jcc(5, L_sp_start)
    a.emit(0x45, 0x31, 0xDB)                             # xor r11d, r11d
    a.emit(0x48, 0x85, 0xD2)                             # test rdx, rdx
    a.jcc(4, L_sp_compare)
    a.emit(0x4C, 0x8B, 0x1A)                             # mov r11, [rdx]
    a.label(L_sp_compare)
    a.emit(0x4D, 0x39, 0xDA)                             # cmp r10, r11
    a.jcc(5, "rt_badlen")
    a.label(L_sp_start)
    a.emit(0x48, 0xC7, 0x45, 0xC8, 0x00, 0x00, 0x00, 0x00) # mov qword ptr [rbp-56], 0
    a.label(L_sp_next)
    a.emit(0x4C, 0x8B, 0x55, 0xC8)                       # mov r10, [rbp-56]
    a.emit(0x4C, 0x3B, 0x55, 0xD0)                       # cmp r10, [rbp-48]
    a.jcc(3, L_sp_finished)
    a.emit(0x48, 0x8B, 0x55, 0xE8)                       # mov rdx, [rbp-24]
    a.emit(0x48, 0x83, 0x7D, 0xD8, 0x00)                 # cmp qword ptr [rbp-40], 0
    a.jcc(5, L_sp_have_code)
    a.emit(0x48, 0x8B, 0x52, 0x10)                       # mov rdx, [rdx+16]
    a.emit(0x4A, 0x8B, 0x14, 0xD2)                       # mov rdx, [rdx+r10*8]
    a.label(L_sp_have_code)
    a.emit(0x48, 0x8B, 0x4D, 0xF0)                       # mov rcx, [rbp-16]
    a.emit(0x48, 0x8B, 0x49, 0x10)                       # mov rcx, [rcx+16]
    a.emit(0x4A, 0x8B, 0x0C, 0xD1)                       # mov rcx, [rcx+r10*8]
    a.emit(0x48, 0x8B, 0x45, 0xF8)                       # mov rax, [rbp-8]
    a.emit(0x4C, 0x8B, 0x45, 0xE0)                       # mov r8, [rbp-32]
    a.call("rt_sm_put")
    a.emit(0x48, 0xFF, 0x45, 0xC8)                       # inc qword ptr [rbp-56]
    a.jmp(L_sp_next)
    a.label(L_sp_finished)
    a.emit(0x48, 0x89, 0xEC)                             # mov rsp, rbp
    a.emit(0x5D)                                         # pop rbp
    a.emit(0xC3)                                         # ret

    # ---- version 9.4: rt_split_sep: rax = a str or a text (0 = empty), rdx = the separator (a str or a text, 0 = empty), r8d = size of a character (1 or 4) -> rax = a new array of the pieces (str or text objects; an empty piece is 0).
    # The empty separator splits into characters (the empty string gives no pieces). Two passes: count the pieces, then make them (like rt_split). Locals: [rbp-8] the string, -16 size, -24 count, -32 the array, -40 position, -48 remaining, -56 index, -64 start of the piece, -72 its length, -80 the separator.
    a.label("rt_split_sep")
    L_sps_sepok, L_sps_have, L_sps_count, L_sps_counted, L_sps_h2, L_sps_fill, L_sps_next, L_sps_done = a.new_label("sps_sepok"), a.new_label("sps_have"), a.new_label("sps_count"), a.new_label("sps_counted"), a.new_label("sps_h2"), a.new_label("sps_fill"), a.new_label("sps_next"), a.new_label("sps_done")
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x81, 0xEC, 0x90, 0x00, 0x00, 0x00)  # sub rsp, 0x90
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.emit(0x48, 0x89, 0x45, 0xF8)  # mov [rbp-8], rax
    a.emit(0x4C, 0x89, 0x45, 0xF0)  # mov [rbp-16], r8
    a.emit(0x48, 0x85, 0xD2)  # test rdx, rdx
    a.jcc(5, L_sps_sepok)  # jnz sepok
    a.emit(0x48, 0x8D, 0x55, 0xA8)  # lea rdx, [rbp-88]
    a.emit(0x48, 0xC7, 0x45, 0xA8, 0x00, 0x00, 0x00, 0x00)  # mov qword ptr [rbp-88], 0
    a.label(L_sps_sepok)
    a.emit(0x48, 0x89, 0x55, 0xB0)  # mov [rbp-80], rdx
    a.emit(0x31, 0xC9)  # xor ecx, ecx
    a.emit(0x31, 0xF6)  # xor esi, esi
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(4, L_sps_have)  # jz have
    a.emit(0x48, 0x8B, 0x08)  # mov rcx, [rax]
    a.emit(0x48, 0x8D, 0x70, 0x08)  # lea rsi, [rax+8]
    a.label(L_sps_have)
    a.emit(0x48, 0x89, 0x75, 0xD8)  # mov [rbp-40], rsi
    a.emit(0x48, 0x89, 0x4D, 0xD0)  # mov [rbp-48], rcx
    a.emit(0x48, 0xC7, 0x45, 0xE8, 0x00, 0x00, 0x00, 0x00)  # mov qword ptr [rbp-24], 0
    a.emit(0x48, 0x8B, 0x7D, 0xB0)  # mov rdi, [rbp-80]
    a.emit(0x48, 0x83, 0x3F, 0x00)  # cmp qword ptr [rdi], 0
    a.jcc(5, L_sps_count)  # jne count
    a.emit(0x48, 0x85, 0xC9)  # test rcx, rcx
    a.jcc(4, L_sps_counted)  # jz counted
    a.label(L_sps_count)
    a.emit(0x48, 0x8B, 0x75, 0xD8)  # mov rsi, [rbp-40]
    a.emit(0x48, 0x8B, 0x4D, 0xD0)  # mov rcx, [rbp-48]
    a.emit(0x4C, 0x8B, 0x45, 0xF0)  # mov r8, [rbp-16]
    a.emit(0x48, 0x8B, 0x7D, 0xB0)  # mov rdi, [rbp-80]
    a.emit(0x4C, 0x8B, 0x0F)  # mov r9, [rdi]
    a.emit(0x48, 0x83, 0xC7, 0x08)  # add rdi, 8
    a.call("rt_sep_next")  # call rt_sep_next
    a.emit(0x48, 0x89, 0x75, 0xD8)  # mov [rbp-40], rsi
    a.emit(0x48, 0x89, 0x4D, 0xD0)  # mov [rbp-48], rcx
    a.emit(0x48, 0xFF, 0x45, 0xE8)  # inc qword ptr [rbp-24]
    a.emit(0x4D, 0x85, 0xDB)  # test r11, r11
    a.jcc(5, L_sps_count)  # jnz count
    a.label(L_sps_counted)
    a.emit(0x48, 0x8B, 0x4D, 0xE8)  # mov rcx, [rbp-24]
    self.new_array_n(True)                               # rax = the array (the items are zero)
    a.emit(0x48, 0x89, 0x45, 0xE0)  # mov [rbp-32], rax
    a.emit(0x48, 0x8B, 0x45, 0xF8)  # mov rax, [rbp-8]
    a.emit(0x31, 0xC9)  # xor ecx, ecx
    a.emit(0x31, 0xF6)  # xor esi, esi
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(4, L_sps_h2)  # jz h2
    a.emit(0x48, 0x8B, 0x08)  # mov rcx, [rax]
    a.emit(0x48, 0x8D, 0x70, 0x08)  # lea rsi, [rax+8]
    a.label(L_sps_h2)
    a.emit(0x48, 0x89, 0x75, 0xD8)  # mov [rbp-40], rsi
    a.emit(0x48, 0x89, 0x4D, 0xD0)  # mov [rbp-48], rcx
    a.emit(0x48, 0xC7, 0x45, 0xC8, 0x00, 0x00, 0x00, 0x00)  # mov qword ptr [rbp-56], 0
    a.label(L_sps_fill)
    a.emit(0x48, 0x8B, 0x45, 0xC8)  # mov rax, [rbp-56]
    a.emit(0x48, 0x3B, 0x45, 0xE8)  # cmp rax, [rbp-24]
    a.jcc(3, L_sps_done)  # jae done
    a.emit(0x48, 0x8B, 0x75, 0xD8)  # mov rsi, [rbp-40]
    a.emit(0x48, 0x8B, 0x4D, 0xD0)  # mov rcx, [rbp-48]
    a.emit(0x4C, 0x8B, 0x45, 0xF0)  # mov r8, [rbp-16]
    a.emit(0x48, 0x8B, 0x7D, 0xB0)  # mov rdi, [rbp-80]
    a.emit(0x4C, 0x8B, 0x0F)  # mov r9, [rdi]
    a.emit(0x48, 0x83, 0xC7, 0x08)  # add rdi, 8
    a.call("rt_sep_next")  # call rt_sep_next
    a.emit(0x48, 0x89, 0x75, 0xD8)  # mov [rbp-40], rsi
    a.emit(0x48, 0x89, 0x4D, 0xD0)  # mov [rbp-48], rcx
    a.emit(0x4C, 0x89, 0x55, 0xC0)  # mov [rbp-64], r10
    a.emit(0x48, 0x89, 0x55, 0xB8)  # mov [rbp-72], rdx
    a.emit(0x48, 0x85, 0xD2)  # test rdx, rdx
    a.jcc(4, L_sps_next)  # jz next
    a.emit(0x48, 0x89, 0xD1)  # mov rcx, rdx
    a.emit(0x48, 0x0F, 0xAF, 0x4D, 0xF0)  # imul rcx, [rbp-16]
    a.emit(0x48, 0x83, 0xC1, 0x08)  # add rcx, 8
    a.call("rt_alloc")  # call rt_alloc
    a.emit(0x48, 0x8B, 0x55, 0xB8)  # mov rdx, [rbp-72]
    a.emit(0x48, 0x89, 0x10)  # mov [rax], rdx
    a.emit(0x48, 0x8B, 0x7D, 0xE0)  # mov rdi, [rbp-32]
    a.emit(0x48, 0x8B, 0x7F, 0x10)  # mov rdi, [rdi+16]
    a.emit(0x48, 0x8B, 0x4D, 0xC8)  # mov rcx, [rbp-56]
    a.emit(0x48, 0x89, 0x04, 0xCF)  # mov [rdi+rcx*8], rax
    a.emit(0x48, 0x8B, 0x75, 0xC0)  # mov rsi, [rbp-64]
    a.emit(0x48, 0x8D, 0x78, 0x08)  # lea rdi, [rax+8]
    a.emit(0x48, 0x8B, 0x4D, 0xB8)  # mov rcx, [rbp-72]
    a.emit(0x48, 0x0F, 0xAF, 0x4D, 0xF0)  # imul rcx, [rbp-16]
    a.emit(0xF3, 0xA4)  # rep movsb
    a.label(L_sps_next)
    a.emit(0x48, 0xFF, 0x45, 0xC8)  # inc qword ptr [rbp-56]
    a.jmp(L_sps_fill)  # jmp fill
    a.label(L_sps_done)
    a.emit(0x48, 0x8B, 0x45, 0xE0)  # mov rax, [rbp-32]
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret
    # rt_join: rax = an array of str or text (0 = empty), rdx = the separator (0 = empty), r8d = size of a character (1 or 4) -> rax = a new string of the items with the separator between them (0 if empty).
    # # Locals: [rbp-8] the array, -16 the separator, -24 size, -32 length, -40 the result.
    a.label("rt_join")
    L_jn_zero, L_jn_end = a.new_label("jn_zero"), a.new_label("jn_end")
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x83, 0xEC, 0x40)  # sub rsp, 0x40
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.emit(0x48, 0x89, 0x45, 0xF8)  # mov [rbp-8], rax
    a.emit(0x48, 0x89, 0x55, 0xF0)  # mov [rbp-16], rdx
    a.emit(0x4C, 0x89, 0x45, 0xE8)  # mov [rbp-24], r8
    a.call("rt_join_len")  # call rt_join_len
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(4, L_jn_zero)  # jz zero
    a.emit(0x48, 0xB9, 0x00, 0x00, 0x00, 0x00, 0x10, 0x00, 0x00, 0x00)  # mov rcx, 0x1000000000
    a.emit(0x48, 0x39, 0xC8)  # cmp rax, rcx
    a.jcc(7, "rt_nomem")  # ja rt_nomem
    a.emit(0x48, 0x89, 0x45, 0xE0)  # mov [rbp-32], rax
    a.emit(0x48, 0x89, 0xC1)  # mov rcx, rax
    a.emit(0x48, 0x0F, 0xAF, 0x4D, 0xE8)  # imul rcx, [rbp-24]
    a.emit(0x48, 0x83, 0xC1, 0x08)  # add rcx, 8
    a.call("rt_alloc")  # call rt_alloc
    a.emit(0x48, 0x8B, 0x55, 0xE0)  # mov rdx, [rbp-32]
    a.emit(0x48, 0x89, 0x10)  # mov [rax], rdx
    a.emit(0x48, 0x89, 0x45, 0xD8)  # mov [rbp-40], rax
    a.emit(0x48, 0x8D, 0x78, 0x08)  # lea rdi, [rax+8]
    a.emit(0x48, 0x8B, 0x45, 0xF8)  # mov rax, [rbp-8]
    a.emit(0x48, 0x8B, 0x55, 0xF0)  # mov rdx, [rbp-16]
    a.emit(0x4C, 0x8B, 0x45, 0xE8)  # mov r8, [rbp-24]
    a.call("rt_join_fill")  # call rt_join_fill
    a.emit(0x48, 0x8B, 0x45, 0xD8)  # mov rax, [rbp-40]
    a.jmp(L_jn_end)  # jmp end
    a.label(L_jn_zero)
    a.emit(0x31, 0xC0)  # xor eax, eax
    a.label(L_jn_end)
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret

    # ---- version 9.2: rt_comp_grow: rax = a full array of a list comprehension, r8d = 1 if the items are objects -> rax = a new array with the same items and twice the capacity;
    # the old array is freed (its length is set to 0 first: the items now belong to the new one).
    a.label("rt_comp_grow")
    L_cg_k = a.new_label("cg_k")
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x83, 0xEC, 0x40)  # sub rsp, 0x40
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.emit(0x48, 0x89, 0x45, 0xF8)  # mov [rbp-8], rax      old
    a.emit(0x4C, 0x89, 0x45, 0xF0)  # mov [rbp-16], r8      objects
    a.emit(0x48, 0x8B, 0x48, 0x08)  # mov rcx, [rax+8]      capacity
    a.emit(0x48, 0xD1, 0xE1)  # shl rcx, 1
    a.emit(0x48, 0x83, 0xF9, 0x08)  # cmp rcx, 8            (a new capacity of at least 8: a full array of capacity 0, 1, 2 or 3)
    a.emit(0x73, 0x05)  # jae +5
    a.emit(0xB9, struct.pack("<I", 8))  # mov ecx, 8
    a.emit(0x48, 0x89, 0x4D, 0xE8)  # mov [rbp-24], rcx     new capacity
    a.emit(0x48, 0x8D, 0x0C, 0xCD, struct.pack("<I", 24))  # lea rcx, [rcx*8+24]
    a.call("rt_alloc")
    a.emit(0xB9, struct.pack("<I", 12))  # mov ecx, 8 | 4
    a.emit(0x48, 0x83, 0x7D, 0xF0, 0x00)  # cmp qword [rbp-16], 0
    a.jcc(4, L_cg_k)  # je cg_k
    a.emit(0xB9, struct.pack("<I", 13))  # mov ecx, 8 | 5
    a.label(L_cg_k)
    a.emit(0x48, 0x89, 0x48, 0xF8)  # mov [rax-8], rcx      header: count 1, kind
    a.emit(0x48, 0x8B, 0x55, 0xF8)  # mov rdx, [rbp-8]      old
    a.emit(0x48, 0x8B, 0x0A)  # mov rcx, [rdx]        length
    a.emit(0x48, 0x89, 0x08)  # mov [rax], rcx
    a.emit(0x48, 0x8B, 0x75, 0xE8)  # mov rsi, [rbp-24]
    a.emit(0x48, 0x89, 0x70, 0x08)  # mov [rax+8], rsi      capacity
    a.emit(0x48, 0x8D, 0x78, 0x18)  # lea rdi, [rax+24]
    a.emit(0x48, 0x89, 0x78, 0x10)  # mov [rax+16], rdi     items
    a.emit(0x48, 0x8B, 0x72, 0x10)  # mov rsi, [rdx+16]     the old items
    a.emit(0xF3, 0x48, 0xA5)  # rep movsq
    a.emit(0x48, 0xC7, 0x02, 0, 0, 0, 0)  # mov qword [rdx], 0
    a.emit(0x48, 0x89, 0x45, 0xE0)  # mov [rbp-32], rax     new
    a.emit(0x48, 0x89, 0xD0)  # mov rax, rdx
    a.call("rt_release")                                 # frees the old array
    a.emit(0x48, 0x8B, 0x45, 0xE0)  # mov rax, [rbp-32]
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret
    # ---- version 9.3: rt_arr_eq: rax = array a, rdx = array b (0 = empty), r8d = kind of the items (0 int, 1 float, 2 str, 3 text, 4 fn) -> rax = 1 if they are the same, else 0
    a.label("rt_arr_eq")
    L_ae = {n: a.new_label("ae_" + n) for n in ("la", "lb", "loop", "float", "ge2", "text", "cmpd", "fn", "next", "true", "false", "end")}
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x83, 0xEC, 0x40)  # sub rsp, 0x40
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.emit(0x48, 0x89, 0x45, 0xF8)  # mov [rbp-8], rax
    a.emit(0x48, 0x89, 0x55, 0xF0)  # mov [rbp-16], rdx
    a.emit(0x4C, 0x89, 0x45, 0xE8)  # mov [rbp-24], r8
    a.emit(0x31, 0xC9)  # xor ecx, ecx
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(4, L_ae["la"])  # jz la
    a.emit(0x48, 0x8B, 0x08)  # mov rcx, [rax]
    a.label(L_ae["la"])
    a.emit(0x31, 0xF6)  # xor esi, esi
    a.emit(0x48, 0x85, 0xD2)  # test rdx, rdx
    a.jcc(4, L_ae["lb"])  # jz lb
    a.emit(0x48, 0x8B, 0x32)  # mov rsi, [rdx]
    a.label(L_ae["lb"])
    a.emit(0x48, 0x39, 0xF1)  # cmp rcx, rsi
    a.jcc(5, L_ae["false"])  # jne false
    a.emit(0x48, 0x85, 0xC9)  # test rcx, rcx
    a.jcc(4, L_ae["true"])  # jz true
    a.emit(0x48, 0x89, 0x4D, 0xE0)  # mov [rbp-32], rcx     n
    a.emit(0x48, 0xC7, 0x45, 0xD8, 0, 0, 0, 0)  # mov qword [rbp-40], 0     i
    a.label(L_ae["loop"])
    a.emit(0x48, 0x8B, 0x45, 0xF8)  # mov rax, [rbp-8]
    a.emit(0x48, 0x8B, 0x40, 0x10)  # mov rax, [rax+16]
    a.emit(0x48, 0x8B, 0x4D, 0xD8)  # mov rcx, [rbp-40]
    a.emit(0x48, 0x8B, 0x04, 0xC8)  # mov rax, [rax+rcx*8]  item of a
    a.emit(0x48, 0x8B, 0x55, 0xF0)  # mov rdx, [rbp-16]
    a.emit(0x48, 0x8B, 0x52, 0x10)  # mov rdx, [rdx+16]
    a.emit(0x48, 0x8B, 0x14, 0xCA)  # mov rdx, [rdx+rcx*8]  item of b
    a.emit(0x48, 0x83, 0x7D, 0xE8, 0x01)  # cmp qword [rbp-24], 1
    a.jcc(4, L_ae["float"])  # je float
    a.jcc(7, L_ae["ge2"])  # ja ge2
    a.emit(0x48, 0x39, 0xD0)  # cmp rax, rdx              ints
    a.jcc(5, L_ae["false"])  # jne false
    a.jmp(L_ae["next"])
    a.label(L_ae["float"])
    a.emit(0x66, 0x48, 0x0F, 0x6E, 0xC0)  # movq xmm0, rax
    a.emit(0x66, 0x48, 0x0F, 0x6E, 0xCA)  # movq xmm1, rdx
    a.emit(0x66, 0x0F, 0x2E, 0xC1)  # ucomisd xmm0, xmm1
    a.jcc(0xA, L_ae["false"])  # jp false (NaN)
    a.jcc(5, L_ae["false"])  # jne false
    a.jmp(L_ae["next"])
    a.label(L_ae["ge2"])
    a.emit(0x48, 0x83, 0x7D, 0xE8, 0x04)  # cmp qword [rbp-24], 4
    a.jcc(4, L_ae["fn"])  # je fn
    a.emit(0x48, 0x89, 0xD1)  # mov rcx, rdx
    a.emit(0x48, 0x83, 0x7D, 0xE8, 0x03)  # cmp qword [rbp-24], 3
    a.jcc(4, L_ae["text"])  # je text
    a.call("rt_strcmp")                                  # rax = -1, 0, 1
    a.jmp(L_ae["cmpd"])
    a.label(L_ae["text"])
    a.call("rt_textcmp")
    a.label(L_ae["cmpd"])
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(5, L_ae["false"])  # jne false
    a.jmp(L_ae["next"])
    a.label(L_ae["fn"])
    a.emit(0x48, 0x39, 0xD0)  # cmp rax, rdx
    a.jcc(5, L_ae["false"])  # jne false
    a.label(L_ae["next"])
    a.emit(0x48, 0xFF, 0x45, 0xD8)  # inc qword [rbp-40]
    a.emit(0x48, 0x8B, 0x4D, 0xD8)  # mov rcx, [rbp-40]
    a.emit(0x48, 0x3B, 0x4D, 0xE0)  # cmp rcx, [rbp-32]
    a.jcc(2, L_ae["loop"])  # jb loop
    a.label(L_ae["true"])
    a.emit(0xB8, 1, 0, 0, 0)  # mov eax, 1
    a.jmp(L_ae["end"])
    a.label(L_ae["false"])
    a.emit(0x31, 0xC0)  # xor eax, eax
    a.label(L_ae["end"])
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret

    # ---- version 9.3: rt_str_bits: rax = a, rdx = b (a str, 0 = empty; or an int that is one byte), r8d = flags (1: a is an int, 2: b is an int), r9d = operation (0 and, 1 or, 2 xor) -> rax = a new str (0 if empty).
    # The lengths must be equal, or one of them is 1. An int must be 0 to 255. Locals: [rbp-8] bytes of a, -16 length of a, -24 bytes of b, -32 length of b, -40 operation, -48 n, -56 the result, -64 and -72 one byte of an int.
    a.label("rt_str_bits")
    L_sb = {n: a.new_label("sb_" + n) for n in ("a_int", "a_set", "a_done", "b_int", "b_set", "b_done", "n_a", "n_ok", "empty", "end", "bad")}
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x81, 0xEC, 0x80, 0x00, 0x00, 0x00)  # sub rsp, 0x80
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.emit(0x4C, 0x89, 0x4D, 0xD8)  # mov [rbp-40], r9
    a.emit(0x41, 0xF6, 0xC0, 0x01)  # test r8b, 1
    a.jcc(5, L_sb["a_int"])  # jnz a_int
    a.emit(0x31, 0xC9)  # xor ecx, ecx
    a.emit(0x31, 0xF6)  # xor esi, esi
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(4, L_sb["a_set"])  # jz a_set
    a.emit(0x48, 0x8B, 0x08)  # mov rcx, [rax]
    a.emit(0x48, 0x8D, 0x70, 0x08)  # lea rsi, [rax+8]
    a.label(L_sb["a_set"])
    a.emit(0x48, 0x89, 0x75, 0xF8)  # mov [rbp-8], rsi
    a.emit(0x48, 0x89, 0x4D, 0xF0)  # mov [rbp-16], rcx
    a.jmp(L_sb["a_done"])
    a.label(L_sb["a_int"])
    a.emit(0x48, 0x3D, 0xFF, 0x00, 0x00, 0x00)  # cmp rax, 255
    a.jcc(7, "rt_badbyte")  # ja rt_badbyte
    a.emit(0x48, 0x89, 0x45, 0xB8)  # mov [rbp-72], rax
    a.emit(0x48, 0x8D, 0x75, 0xB8)  # lea rsi, [rbp-72]
    a.emit(0x48, 0x89, 0x75, 0xF8)  # mov [rbp-8], rsi
    a.emit(0x48, 0xC7, 0x45, 0xF0, 0x01, 0x00, 0x00, 0x00)  # mov qword [rbp-16], 1
    a.label(L_sb["a_done"])
    a.emit(0x41, 0xF6, 0xC0, 0x02)  # test r8b, 2
    a.jcc(5, L_sb["b_int"])  # jnz b_int
    a.emit(0x31, 0xC9)  # xor ecx, ecx
    a.emit(0x31, 0xF6)  # xor esi, esi
    a.emit(0x48, 0x85, 0xD2)  # test rdx, rdx
    a.jcc(4, L_sb["b_set"])  # jz b_set
    a.emit(0x48, 0x8B, 0x0A)  # mov rcx, [rdx]
    a.emit(0x48, 0x8D, 0x72, 0x08)  # lea rsi, [rdx+8]
    a.label(L_sb["b_set"])
    a.emit(0x48, 0x89, 0x75, 0xE8)  # mov [rbp-24], rsi
    a.emit(0x48, 0x89, 0x4D, 0xE0)  # mov [rbp-32], rcx
    a.jmp(L_sb["b_done"])
    a.label(L_sb["b_int"])
    a.emit(0x48, 0x81, 0xFA, 0xFF, 0x00, 0x00, 0x00)  # cmp rdx, 255
    a.jcc(7, "rt_badbyte")  # ja rt_badbyte
    a.emit(0x48, 0x89, 0x55, 0xC0)  # mov [rbp-64], rdx
    a.emit(0x48, 0x8D, 0x75, 0xC0)  # lea rsi, [rbp-64]
    a.emit(0x48, 0x89, 0x75, 0xE8)  # mov [rbp-24], rsi
    a.emit(0x48, 0xC7, 0x45, 0xE0, 0x01, 0x00, 0x00, 0x00)  # mov qword [rbp-32], 1
    a.label(L_sb["b_done"])
    a.emit(0x48, 0x8B, 0x4D, 0xF0)  # mov rcx, [rbp-16]     length of a
    a.emit(0x48, 0x8B, 0x55, 0xE0)  # mov rdx, [rbp-32]     length of b
    a.emit(0x48, 0x39, 0xD1)  # cmp rcx, rdx
    a.jcc(4, L_sb["n_ok"])  # je n_ok
    a.emit(0x48, 0x83, 0xFA, 0x01)  # cmp rdx, 1
    a.jcc(4, L_sb["n_ok"])  # je n_ok               b has one byte: n = length of a (rcx)
    a.emit(0x48, 0x83, 0xF9, 0x01)  # cmp rcx, 1
    a.jcc(5, L_sb["bad"])  # jne bad
    a.emit(0x48, 0x89, 0xD1)  # mov rcx, rdx          a has one byte: n = length of b
    a.label(L_sb["n_ok"])
    a.emit(0x48, 0x89, 0x4D, 0xD0)  # mov [rbp-48], rcx
    a.emit(0x48, 0x85, 0xC9)  # test rcx, rcx
    a.jcc(4, L_sb["empty"])  # jz empty
    a.emit(0x48, 0x83, 0xC1, 0x08)  # add rcx, 8
    a.call("rt_alloc")
    a.emit(0x48, 0x89, 0x45, 0xC8)  # mov [rbp-56], rax
    a.emit(0x48, 0x8B, 0x4D, 0xD0)  # mov rcx, [rbp-48]
    a.emit(0x48, 0x89, 0x08)  # mov [rax], rcx
    a.emit(0x48, 0x8B, 0x75, 0xF8)  # mov rsi, [rbp-8]
    a.emit(0x4C, 0x8B, 0x45, 0xF0)  # mov r8, [rbp-16]
    a.emit(0x48, 0x8B, 0x55, 0xE8)  # mov rdx, [rbp-24]
    a.emit(0x4C, 0x8B, 0x4D, 0xE0)  # mov r9, [rbp-32]
    a.emit(0x8B, 0x4D, 0xD8)  # mov ecx, [rbp-40]
    a.call("rt_str_bits_fill")
    a.emit(0x48, 0x8B, 0x45, 0xC8)  # mov rax, [rbp-56]
    a.jmp(L_sb["end"])
    a.label(L_sb["empty"])
    a.emit(0x31, 0xC0)  # xor eax, eax
    a.label(L_sb["end"])
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret
    a.label(L_sb["bad"])
    a.jmp("rt_badbitlen")

    # ---- reference counting (version 8.0): rt_release, rt_release_keep, rt_free_obj; arrays: rt_print_array
    # The kind (low 3 bits of the header): 0 string / text / static, 1 closure (children: the boxes, their number is at [obj+8]),
    # 2 box of a plain value, 3 box of an object (the content is released), 4 array of plain items, 5 array of objects.
    # An array is [length][capacity in items][data pointer][items...]: the data pointer is obj+24 (items inside the object)
    # until the array grows (growing is not implemented yet; the code that frees an array already handles a separate buffer).
    # ---- rt_release
    a.label("rt_release")
    L_rel_ret = a.new_label("rel_ret")
    # rt_release: rax = object (or 0). Drops one reference and frees the object when none is left.
    # Clobbers rax, rcx, rdx, r8-r11. The count is kept in units of 8, the low 3 bits are the object kind.
    a.emit(0x48, 0x85, 0xC0)  # test rax, rax
    a.jcc(0x4, L_rel_ret)  # jz rel_ret
    a.emit(0x48, 0x83, 0x68, 0xF8, 0x08)  # sub qword ptr [rax-8], 8
    a.emit(0x48, 0xF7, 0x40, 0xF8, 0xF8, 0xFF, 0xFF, 0xFF)  # test qword ptr [rax-8], -8
    a.jcc(0x5, L_rel_ret)  # jnz rel_ret
    a.jmp("rt_free_obj")  # jmp rt_free_obj
    a.label(L_rel_ret)
    a.emit(0xC3)  # ret
    # ---- rt_release_keep
    a.label("rt_release_keep")
    a.emit(0x50)  # push rax
    a.call("rt_release")  # call rt_release
    a.emit(0x58)  # pop rax
    a.emit(0xC3)  # ret
    # ---- rt_free_obj
    a.label("rt_free_obj")
    L_fo_arr = a.new_label("fo_arr")
    L_fo_arr_data = a.new_label("fo_arr_data")
    L_fo_arr_loop = a.new_label("fo_arr_loop")
    L_fo_box = a.new_label("fo_box")
    L_fo_cl_loop = a.new_label("fo_cl_loop")
    L_fo_closure = a.new_label("fo_closure")
    L_fo_free = a.new_label("fo_free")
    L_fo_dict = a.new_label("fo_dict")
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x83, 0xEC, 0x50)  # sub rsp, 0x50
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.emit(0x48, 0x89, 0x45, 0xF8)  # mov [rbp-8], rax
    a.emit(0x48, 0x8B, 0x48, 0xF8)  # mov rcx, [rax-8]
    a.emit(0x83, 0xE1, 0x07)  # and ecx, 7
    a.emit(0x83, 0xF9, 0x01)  # cmp ecx, 1
    a.jcc(0x4, L_fo_closure)  # je fo_closure
    a.emit(0x83, 0xF9, 0x03)  # cmp ecx, 3
    a.jcc(0x4, L_fo_box)  # je fo_box
    a.emit(0x83, 0xF9, 0x04)  # cmp ecx, 4
    a.jcc(0x4, L_fo_arr)  # je fo_arr
    a.emit(0x83, 0xF9, 0x05)  # cmp ecx, 5
    a.jcc(0x4, L_fo_arr)  # je fo_arr
    a.emit(0x83, 0xF9, 0x06)  # cmp ecx, 6
    a.jcc(0x4, L_fo_dict)  # je fo_dict   (version 10: a dictionary releases the array of keys, the array of values and the table)
    a.label(L_fo_free)
    a.emit(0x48, 0x8B, 0x45, 0xF8)  # mov rax, [rbp-8]
    a.emit(0x4C, 0x8D, 0x40, 0xF8)  # lea r8, [rax-8]
    a.rip([0x48, 0x8B, 0x0D], "heap")  # mov rcx, [rip+heap]
    a.emit(0x31, 0xD2)  # xor edx, edx
    a.rip([0xFF, 0x15], "HeapFree")  # call [rip+HeapFree]
    if self.g.flags["m"]:
      a.rip([0x48, 0xFF, 0x05], "frees")                 # inc qword [frees]
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret
    a.label(L_fo_closure)
    a.emit(0x48, 0x8B, 0x45, 0xF8)  # mov rax, [rbp-8]
    a.emit(0x48, 0x8B, 0x48, 0x08)  # mov rcx, [rax+8]
    a.emit(0x48, 0x89, 0x4D, 0xF0)  # mov [rbp-16], rcx
    a.emit(0x48, 0x8D, 0x50, 0x10)  # lea rdx, [rax+16]
    a.emit(0x48, 0x89, 0x55, 0xE8)  # mov [rbp-24], rdx
    a.label(L_fo_cl_loop)
    a.emit(0x48, 0x8B, 0x4D, 0xF0)  # mov rcx, [rbp-16]
    a.emit(0x48, 0x85, 0xC9)  # test rcx, rcx
    a.jcc(0x4, L_fo_free)  # jz fo_free
    a.emit(0x48, 0xFF, 0xC9)  # dec rcx
    a.emit(0x48, 0x89, 0x4D, 0xF0)  # mov [rbp-16], rcx
    a.emit(0x48, 0x8B, 0x55, 0xE8)  # mov rdx, [rbp-24]
    a.emit(0x48, 0x8B, 0x02)  # mov rax, [rdx]
    a.emit(0x48, 0x83, 0xC2, 0x08)  # add rdx, 8
    a.emit(0x48, 0x89, 0x55, 0xE8)  # mov [rbp-24], rdx
    L_fo_more = a.new_label("fo_more")
    a.emit(0x48, 0x83, 0x7D, 0xF0, 0x00)                 # cmp qword [rbp-16],0
    a.jcc(5, L_fo_more)
    a.emit(0x48, 0x89, 0x45, 0xF0)                       # mov [rbp-16],rax   (the last one: the block is freed first, then the object is released
    a.emit(0x48, 0x8B, 0x45, 0xF8)                       # mov rax,[rbp-8]     by a jump: a long list takes no stack)
    a.emit(0x4C, 0x8D, 0x40, 0xF8)                       # lea r8,[rax-8]
    a.rip([0x48, 0x8B, 0x0D], "heap")                    # mov rcx,[heap]
    a.emit(0x31, 0xD2)                                   # xor edx,edx
    a.rip([0xFF, 0x15], "HeapFree")
    if self.g.flags["m"]:
      a.rip([0x48, 0xFF, 0x05], "frees")                 # inc qword [frees]
    a.emit(0x48, 0x8B, 0x45, 0xF0)                       # mov rax,[rbp-16]
    a.emit(0x48, 0x89, 0xEC)                             # mov rsp,rbp
    a.emit(0x5D)                                         # pop rbp
    a.jmp("rt_release")
    a.label(L_fo_more)
    a.call("rt_release")  # call rt_release
    a.jmp(L_fo_cl_loop)  # jmp fo_cl_loop
    a.label(L_fo_box)
    a.emit(0x48, 0x8B, 0x45, 0xF8)  # mov rax, [rbp-8]
    a.emit(0x48, 0x8B, 0x00)  # mov rax, [rax]
    a.call("rt_release")  # call rt_release
    a.jmp(L_fo_free)  # jmp fo_free
    a.label(L_fo_dict)
    for off in (0, 8, 16):                               # the keys, the values, the table
      a.emit(0x48, 0x8B, 0x45, 0xF8)  # mov rax, [rbp-8]
      a.emit(0x48, 0x8B, 0x40, off)  # mov rax, [rax+off]
      a.call("rt_release")  # call rt_release
    a.jmp(L_fo_free)  # jmp fo_free
    a.label(L_fo_arr)
    a.emit(0x48, 0x8B, 0x45, 0xF8)  # mov rax, [rbp-8]
    a.emit(0x48, 0x8B, 0x48, 0xF8)  # mov rcx, [rax-8]
    a.emit(0x83, 0xE1, 0x07)  # and ecx, 7
    a.emit(0x83, 0xF9, 0x05)  # cmp ecx, 5
    a.jcc(0x5, L_fo_arr_data)  # jne fo_arr_data
    a.emit(0x48, 0x8B, 0x08)  # mov rcx, [rax]
    a.emit(0x48, 0x89, 0x4D, 0xF0)  # mov [rbp-16], rcx
    a.emit(0x48, 0x8B, 0x50, 0x10)  # mov rdx, [rax+16]
    a.emit(0x48, 0x89, 0x55, 0xE8)  # mov [rbp-24], rdx
    a.label(L_fo_arr_loop)
    a.emit(0x48, 0x8B, 0x4D, 0xF0)  # mov rcx, [rbp-16]
    a.emit(0x48, 0x85, 0xC9)  # test rcx, rcx
    a.jcc(0x4, L_fo_arr_data)  # jz fo_arr_data
    a.emit(0x48, 0xFF, 0xC9)  # dec rcx
    a.emit(0x48, 0x89, 0x4D, 0xF0)  # mov [rbp-16], rcx
    a.emit(0x48, 0x8B, 0x55, 0xE8)  # mov rdx, [rbp-24]
    a.emit(0x48, 0x8B, 0x04, 0xCA)  # mov rax, [rdx+rcx*8]
    a.call("rt_release")  # call rt_release
    a.jmp(L_fo_arr_loop)  # jmp fo_arr_loop
    a.label(L_fo_arr_data)
    a.emit(0x48, 0x8B, 0x45, 0xF8)  # mov rax, [rbp-8]
    a.emit(0x48, 0x8B, 0x50, 0x10)  # mov rdx, [rax+16]
    a.emit(0x48, 0x8D, 0x48, 0x18)  # lea rcx, [rax+24]
    a.emit(0x48, 0x39, 0xCA)  # cmp rdx, rcx
    a.jcc(0x4, L_fo_free)  # je fo_free
    a.emit(0x49, 0x89, 0xD0)  # mov r8, rdx
    a.rip([0x48, 0x8B, 0x0D], "heap")  # mov rcx, [rip+heap]
    a.emit(0x31, 0xD2)  # xor edx, edx
    a.rip([0xFF, 0x15], "HeapFree")  # call [rip+HeapFree]
    a.jmp(L_fo_free)  # jmp fo_free
    # ---- rt_print_array
    a.label("rt_print_array")
    L_pa_done = a.new_label("pa_done")
    L_pa_item = a.new_label("pa_item")
    L_pa_loop = a.new_label("pa_loop")
    a.emit(0x55)  # push rbp
    a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
    a.emit(0x48, 0x83, 0xEC, 0x50)  # sub rsp, 0x50
    a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
    a.emit(0x48, 0x89, 0x45, 0xF8)  # mov [rbp-8], rax
    a.emit(0x48, 0x89, 0x55, 0xF0)  # mov [rbp-16], rdx
    a.emit(0x31, 0xC9)  # xor ecx, ecx
    a.emit(0x48, 0x89, 0x4D, 0xE8)  # mov [rbp-24], rcx
    a.label(L_pa_loop)
    a.emit(0x48, 0x8B, 0x45, 0xF8)  # mov rax, [rbp-8]
    a.emit(0x48, 0x8B, 0x4D, 0xE8)  # mov rcx, [rbp-24]
    a.emit(0x48, 0x3B, 0x08)  # cmp rcx, [rax]
    a.jcc(0x3, L_pa_done)  # jae pa_done
    a.emit(0x48, 0x85, 0xC9)  # test rcx, rcx
    a.jcc(0x4, L_pa_item)  # jz pa_item
    a.rip([0x48, 0x8D, 0x0D], "str:7")  # lea rcx, [rip+str7]
    a.emit(0xBA, 0x01, 0x00, 0x00, 0x00)  # mov edx, 1
    a.call("rt_print_str")  # call rt_print_str
    a.label(L_pa_item)
    a.emit(0x48, 0x8B, 0x45, 0xF8)  # mov rax, [rbp-8]
    a.emit(0x48, 0x8B, 0x4D, 0xE8)  # mov rcx, [rbp-24]
    a.emit(0x48, 0x8B, 0x50, 0x10)  # mov rdx, [rax+16]
    a.emit(0x48, 0x8B, 0x04, 0xCA)  # mov rax, [rdx+rcx*8]
    a.emit(0xFF, 0x55, 0xF0)  # call [rbp-16]
    a.emit(0x48, 0x8B, 0x4D, 0xE8)  # mov rcx, [rbp-24]
    a.emit(0x48, 0xFF, 0xC1)  # inc rcx
    a.emit(0x48, 0x89, 0x4D, 0xE8)  # mov [rbp-24], rcx
    a.jmp(L_pa_loop)  # jmp pa_loop
    a.label(L_pa_done)
    a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
    a.emit(0x5D)  # pop rbp
    a.emit(0xC3)  # ret
    if self.g.flags["m"]:                                       # rt_heapstats: prints "heap: allocs=A frees=F live=L" (before exit)
      ia = len(self.strings); self.strings.append(b"heap: allocs=")
      ib = len(self.strings); self.strings.append(b" frees=")
      ic = len(self.strings); self.strings.append(b" live=")
      a.label("rt_heapstats")
      a.emit(0x55)  # push rbp
      a.emit(0x48, 0x89, 0xE5)  # mov rbp, rsp
      a.emit(0x48, 0x83, 0xEC, 0x50)  # sub rsp, 0x50
      a.emit(0x48, 0x83, 0xE4, 0xF0)  # and rsp, -16
      a.rip([0x48, 0x8D, 0x0D], f"str:{ia}")  # lea rcx, [rip+strA]
      a.emit(0xBA, 0x0D, 0x00, 0x00, 0x00)  # mov edx, 13
      a.call("rt_print_str")  # call rt_print_str
      a.rip([0x48, 0x8B, 0x05], "allocs")  # mov rax, [rip+allocs]
      a.call("rt_print_int")  # call rt_print_int
      a.rip([0x48, 0x8D, 0x0D], f"str:{ib}")  # lea rcx, [rip+strB]
      a.emit(0xBA, 0x07, 0x00, 0x00, 0x00)  # mov edx, 7
      a.call("rt_print_str")  # call rt_print_str
      a.rip([0x48, 0x8B, 0x05], "frees")  # mov rax, [rip+frees]
      a.call("rt_print_int")  # call rt_print_int
      a.rip([0x48, 0x8D, 0x0D], f"str:{ic}")  # lea rcx, [rip+strC]
      a.emit(0xBA, 0x06, 0x00, 0x00, 0x00)  # mov edx, 6
      a.call("rt_print_str")  # call rt_print_str
      a.rip([0x48, 0x8B, 0x05], "allocs")  # mov rax, [rip+allocs]
      a.rip([0x48, 0x2B, 0x05], "frees")  # sub rax, [rip+frees]
      a.call("rt_print_int")  # call rt_print_int
      a.rip([0x48, 0x8D, 0x0D], "str:0")  # lea rcx, [rip+str0]
      a.emit(0xBA, 0x01, 0x00, 0x00, 0x00)  # mov edx, 1
      a.call("rt_print_str")  # call rt_print_str
      a.emit(0x48, 0x89, 0xEC)  # mov rsp, rbp
      a.emit(0x5D)  # pop rbp
      a.emit(0xC3)  # ret

    for name, item in TIME_RT.items():                   # rt_utf8_to_text, rt_text_to_utf8, rt_time_format, rt_time_us, rt_date, rt_fmt_datetime_*: machine code from tools/time_rt.asm
      blob, relocs = item if isinstance(item, tuple) else (item, [])
      a.label(name)
      base = len(a.code)
      a.emit(blob)
      for off, target in relocs:
        (a.fix if target in IMPORTS else a.refs).append((base + off, target))

    # rt_strupper / rt_textupper / rt_strrev / rt_textrev: rax = str / text object (0 = empty) -> rax = a new object in upper case / reversed (0 for 0).
    # The conversion itself is machine code from tools/int_rt.asm (rt_upper_str, rt_upper_text, rt_reverse_str, rt_reverse_text:
    # rsi = source contents, rdi = destination contents, rcx = count).
    for label, elem_shift, conv in (("rt_strupper", 0, "rt_upper_str"), ("rt_textupper", 2, "rt_upper_text"),
                                    ("rt_strlower", 0, "rt_lower_str"), ("rt_textlower", 2, "rt_lower_text"),
                                    ("rt_strrev", 0, "rt_reverse_str"), ("rt_textrev", 2, "rt_reverse_text")):
      up_done = a.new_label("up_done")
      a.label(label)
      a.emit(prologue)
      a.emit(0x48, 0x85, 0xC0)                           # test rax,rax
      a.jcc(4, up_done)                                  # the empty string stays empty (rax = 0)
      a.emit(0x48, 0x89, 0x45, 0xF8)                     # mov [rbp-8],rax      source object
      a.emit(0x48, 0x8B, 0x08)                           # mov rcx,[rax]        length
      a.emit(0x48, 0x89, 0x4D, 0xF0)                     # mov [rbp-16],rcx
      if elem_shift:
        a.emit(0x48, 0xC1, 0xE1, elem_shift)             # shl rcx,2            4 bytes per code point
      a.emit(0x48, 0x83, 0xC1, 0x08)                     # add rcx,8            + the length word
      a.call("rt_alloc")                                 # rax = new object
      a.emit(0x48, 0x8B, 0x4D, 0xF0)                     # mov rcx,[rbp-16]
      a.emit(0x48, 0x89, 0x08)                           # mov [rax],rcx        length
      a.emit(0x48, 0x89, 0x45, 0xE8)                     # mov [rbp-24],rax     result
      a.emit(0x48, 0x8B, 0x75, 0xF8)                     # mov rsi,[rbp-8]
      a.emit(0x48, 0x83, 0xC6, 0x08)                     # add rsi,8            source contents
      a.emit(0x48, 0x8D, 0x78, 0x08)                     # lea rdi,[rax+8]      destination contents
      a.call(conv)
      a.emit(0x48, 0x8B, 0x45, 0xE8)                     # mov rax,[rbp-24]
      a.label(up_done)
      a.emit(epilogue)

    for name, item in INT_RT.items():                    # rt_isprime, rt_upper_*, rt_is_blank, ...: machine code from tools/int_rt.asm (calls between them: relocs)
      blob, relocs = item if isinstance(item, tuple) else (item, [])
      a.label(name)
      base = len(a.code)
      a.emit(blob)
      for off, target in relocs:
        a.refs.append((base + off, target))

    for name, item in DICT_RT.items():                    # rt_dict_*, rt_print_dict: machine code from tools/dict_rt.asm (they call rt_alloc, rt_release, ... and each other: relocs)
      blob, relocs = item if isinstance(item, tuple) else (item, [])
      a.label(name)
      base = len(a.code)
      a.emit(blob)
      for off, target in relocs:
        a.refs.append((base + off, target))

    for name, blob in FLOAT_RT.items():                   # rt_fmt_float, rt_fpow, rt_fmod: machine code from tools/float_rt.asm
      a.label(name)
      a.emit(blob)

    # rt_fmodfloor: xmm0 = x, xmm1 = y (not 0)  ->  xmm0 = x mod y with the sign of y (floored; a zero result is +0.0),
    # xmm4 = fmod(x, y) (sign of x), edx = 1 if the floored remainder differs from fmod. Keeps xmm1, xmm2; clobbers xmm3, rax, rcx.
    a.label("rt_fmodfloor")
    done, zero = a.new_label("fm_done"), a.new_label("fm_zero")
    a.call("rt_fmod")
    a.emit(0x66, 0x0F, 0x28, 0xE0)                       # movapd xmm4,xmm0
    a.emit(0x31, 0xD2)                                   # xor edx,edx
    a.emit(0x66, 0x0F, 0x57, 0xDB)                       # xorpd xmm3,xmm3
    a.emit(0x66, 0x0F, 0x2E, 0xC3)                       # ucomisd xmm0,xmm3
    a.jcc(0xA, done)                                     # jp   (nan)
    a.jcc(4, zero)                                       # je   (remainder 0)
    a.emit(0x66, 0x48, 0x0F, 0x7E, 0xC0)                 # movq rax,xmm0
    a.emit(0x66, 0x48, 0x0F, 0x7E, 0xC9)                 # movq rcx,xmm1
    a.emit(0x48, 0x31, 0xC8)                             # xor rax,rcx   (do the signs differ?)
    a.jcc(9, done)                                       # jns
    a.emit(0xF2, 0x0F, 0x58, 0xC1)                       # addsd xmm0,xmm1
    a.emit(0xBA, 1, 0, 0, 0)                             # mov edx,1
    a.jmp(done)
    a.label(zero)
    a.emit(0x66, 0x0F, 0x57, 0xC0)                       # xorpd xmm0,xmm0   (+0.0)
    a.label(done)
    a.emit(0xC3)                                         # ret


# ----------------------------------------------------------------------------
# PE32+ writer
# ----------------------------------------------------------------------------
IMMORTAL = 1 << 62                      # header of the static objects (reference count in units of 8, kind 0)
IMAGE_BASE = 0x140000000
SECT_ALIGN = 0x1000
FILE_ALIGN = 0x200
IMPORTS = ["GetStdHandle", "WriteFile", "CreateFileW", "GetFileSizeEx", "ReadFile", "CloseHandle", "SetConsoleOutputCP", "ExitProcess", "GetProcessHeap", "HeapAlloc", "HeapFree", "HeapSize", "HeapReAlloc", "GetSystemTimePreciseAsFileTime", "GetLocalTime", "GetCommandLineW", "GetConsoleMode", "SetConsoleMode", "DeleteFileW", "GetFileAttributesW", "GetFileAttributesExW", "CreateDirectoryW", "RemoveDirectoryW", "MoveFileW", "FindFirstFileW", "FindNextFileW", "FindClose", "GetEnvironmentVariableW", "FileTimeToLocalFileTime", "FileTimeToSystemTime", "SystemTimeToTzSpecificLocalTime", "SystemTimeToFileTime", "GetFullPathNameW", "SetCurrentDirectoryW", "GetModuleFileNameW", "CreateProcessW", "WaitForSingleObject", "GetExitCodeProcess", "SetConsoleTitleW", "GetConsoleScreenBufferInfo", "SetConsoleTextAttribute", "SetConsoleCursorPosition", "FillConsoleOutputCharacterW", "FillConsoleOutputAttribute", "Sleep", "PeekConsoleInputW", "ReadConsoleInputW"]


def align(x, a):
  return (x + a - 1) // a * a


def build_pe(asm, vars_, strings, byte_strings, text_strings):
  # ---- .data layout: fixed runtime area, then variables, then strings
  sym = {"stdout": 0, "stdin": 8, "written": 0x10, "heap": 0x18, "numbuf_end": 0x40, "state": 0x40,
         "allocs": 0x48, "frees": 0x50, "ftable": 0x58, "fcount": 0x60, "stdout_real": 0x68, "con_attr": 0x70}                        # (allocs, frees: the counters of DEBUG_HEAP)
  off = 0x80
  for name, idx in vars_.items():
    sym["var:" + name] = off + idx * 8
  off += len(vars_) * 8
  for name in asm.static_closures:                            # 8-byte header (never freed) + 16 bytes: [code, nparams]
    sym[name] = off + 8
    off += 24
  sym["fmtbuf"] = off                                         # the output buffer of rt_fmt_num (a number as ASCII, at most 2000 bytes)
  off += 2048
  for j in range(MAX_RET - 1):                                # the result buffer: the values 2, 3, ... of `return a, b, c` (the first is in rax)
    sym[f"ret:{j}"] = off
    off += 8
  data = bytearray(off)
  for name in asm.static_closures:
    struct.pack_into("<Q", data, sym[name] - 8, IMMORTAL)
  data[0x40:0x48] = struct.pack("<Q",0x123456789ABCDEF0)       # the state of the random generator at the start of every program
  for i, s in enumerate(strings):
    sym[f"str:{i}"] = len(data)
    data += s + b"\0"
  for tag, objs in (("bstr", byte_strings), ("btext", text_strings)):   # static string objects, 8-aligned
    for i, s in enumerate(objs):
      if not s:
        continue                                  # the empty string is 0: no object
      while len(data) % 8:
        data.append(0)
      data += struct.pack("<Q", IMMORTAL)             # header: the reference count of a static object never reaches 0
      sym[f"{tag}:{i}"] = len(data)
      if tag == "bstr":
        data += struct.pack("<Q", len(s)) + s
      else:
        data += struct.pack("<Q", len(s)) + struct.pack("<" + "I" * len(s), *s)
  data_vsize = len(data)

  # ---- .idata layout
  n = len(IMPORTS)
  ilt_off = 40
  iat_off = ilt_off + 8 * (n + 1)
  names_off = iat_off + 8 * (n + 1)
  hint_offs, blob = [], bytearray()
  for name in IMPORTS:
    hint_offs.append(names_off + len(blob))
    entry = struct.pack("<H", 0) + name.encode() + b"\0"
    if len(entry) % 2:
      entry += b"\0"
    blob += entry
  dll_off = names_off + len(blob)
  blob += b"kernel32.dll\0"
  idata_size = names_off + len(blob)

  # ---- section RVAs / file offsets
  code = asm.code
  text_rva = 0x1000
  idata_rva = text_rva + align(len(code), SECT_ALIGN)
  data_rva = idata_rva + align(idata_size, SECT_ALIGN)
  image_size = data_rva + align(data_vsize, SECT_ALIGN)

  text_raw, idata_raw, data_raw = (align(len(code), FILE_ALIGN),
                                   align(idata_size, FILE_ALIGN),
                                   align(data_vsize, FILE_ALIGN))
  text_fo = FILE_ALIGN
  idata_fo = text_fo + text_raw
  data_fo = idata_fo + idata_raw

  # ---- resolve rip-relative fixups
  iat_rva = {name: idata_rva + iat_off + 8 * i for i, name in enumerate(IMPORTS)}
  for pos, name in asm.fix:
    target = iat_rva[name] if name in iat_rva else data_rva + sym[name]
    code[pos:pos + 4] = struct.pack("<i", target - (text_rva + pos + 4))

  # ---- build .idata
  idata = bytearray(idata_size)
  struct.pack_into("<IIIII", idata, 0, idata_rva + ilt_off, 0, 0, idata_rva + dll_off, idata_rva + iat_off)
  for i in range(n):
    struct.pack_into("<Q", idata, ilt_off + 8 * i, idata_rva + hint_offs[i])
    struct.pack_into("<Q", idata, iat_off + 8 * i, idata_rva + hint_offs[i])
  idata[names_off:names_off + len(blob)] = blob

  # ---- headers
  dos = bytearray(0x40)
  dos[0:2] = b"MZ"
  struct.pack_into("<I", dos, 0x3C, 0x40)

  coff = struct.pack("<HHIIIHH", 0x8664, 3, 0, 0, 0, 240, 0x0022)
  opt = struct.pack(
      "<HBBIIIII", 0x20B, 14, 0, text_raw, idata_raw + data_raw, 0, text_rva, text_rva)
  opt += struct.pack("<QII", IMAGE_BASE, SECT_ALIGN, FILE_ALIGN)
  opt += struct.pack("<HHHHHH", 6, 0, 0, 0, 6, 0)
  opt += struct.pack("<IIIIHH", 0, image_size, FILE_ALIGN, 0, 3, 0x8100)
  opt += struct.pack("<QQQQII", 0x100000, 0x1000, 0x100000, 0x1000, 0, 16)
  dirs = [(0, 0)] * 16
  dirs[1] = (idata_rva, 40)                                   # import table
  dirs[12] = (idata_rva + iat_off, 8 * (n + 1))               # IAT
  for rva, size in dirs:
    opt += struct.pack("<II", rva, size)
  assert len(opt) == 240

  def section(name, vsize, rva, rawsize, rawptr, flags):
    return struct.pack("<8sIIIIIIHHI", name, vsize, rva, rawsize, rawptr, 0, 0, 0, 0, flags)

  sections = (section(b".text", len(code), text_rva, text_raw, text_fo, 0x60000020)
              + section(b".idata", idata_size, idata_rva, idata_raw, idata_fo, 0xC0000040)
              + section(b".data", data_vsize, data_rva, data_raw, data_fo, 0xC0000040))

  headers = bytes(dos) + b"PE\0\0" + coff + opt + sections
  assert len(headers) <= FILE_ALIGN
  out = bytearray(headers.ljust(FILE_ALIGN, b"\0"))
  out += bytes(code).ljust(text_raw, b"\0")
  out += bytes(idata).ljust(idata_raw, b"\0")
  out += bytes(data).ljust(data_raw, b"\0")
  return bytes(out)


# ----------------------------------------------------------------------------
def compile_source(src, warnings=None, path=None, defines=None, fixed=()):       # fixed: the switches (letters) that the command line gave: pragmas do not change them       # path: the file of src, if it is one: includes are searched in its directory
  names = set()                         # the functions of \\30 (REPR_LIB): known only after a pass of the checker
  records = {}
  first_error = None                    # the program does not check with one type per function: the second try makes copies (generic functions)
  while True:
    parser = Parser(tokenize(strip_comments(src.replace("\r\n", "\n"))))
    parser.set_source(path)
    parser.defines = dict(defines or {})
    parser.defines.setdefault("MAIN", "1")                   # %MAIN: '1' in the main file, empty in the modules (-dMAIN=x sets it for the main file)
    parser.fixed = set(fixed)
    parser.repr_names = names
    parser.repr_records = records
    parser.generic = first_error is not None
    parser.first_error = first_error
    try:
      return compile_parsed(parser, warnings)
    except MissingRepr as e:
      names, records = names | e.names, e.records
    except NeedGeneric as e:
      first_error = e.error
    except CompileError as e:
      msg = re.sub(r"'([^'\s]+?)#\d+'", r"'\1'", str(e))                    # (the names of the copies)
      raise CompileError(msg if len(parser.files) == 1 else localize(msg, parser.files)) from None


class NeedGeneric(Exception):
  def __init__(self, error):
    self.error = error


class MissingRepr(Exception):
  def __init__(self, names, records):
    self.names, self.records = names, records


def compile_parsed(parser, warnings):
  ast = parser.unit()
  for sc in parser.scopes:                # the name of a record is not also a variable or a function
    for name in list(sc.slots) + [f.name for f in sc.named_fns] + list(sc.consts) + list(sc.params):
      name = name if isinstance(name, str) else name[0]
      if name in parser.records:
        raise CompileError(f"line {parser.records[name].line}: '{name.rpartition('.')[2]}' is a record, it cannot also be the name of a variable or a function")
  ast, dead = split_uncalled(ast)       # (before the library: its functions are not split)
  library = parser.library()
  ast += library
  parser.global_scope.init_any = any(sc.flags["i"] for sc in parser.scopes)      # a function with the init check on needs the hidden flags of the variables
  checker = Checker(parser.global_scope)
  checker.byte_strings, checker.text_strings = parser.byte_strings, parser.text_strings
  checker.repr_names = parser.repr_names
  checker.records = list(parser.records.values())
  try:
    checker.run(ast, dead, parser.generic, {s[1] for s in library if s[0] == "fn"})
  except CompileError as e:
    if not parser.generic:
      raise NeedGeneric(e) from None
    first = str(parser.first_error)
    if " of the call" not in first and all(len(copies) < 2 for _, copies in checker.templates.values()):
      raise CompileError(first) from None   # no function is needed twice: the message of the first try
    raise
  if checker.repr_missing:
    raise MissingRepr(checker.repr_missing, record_layouts(checker.records))
  if warnings is not None:
    warnings.extend(localize(w, parser.files) for w in parser.warnings)
  ast = checker.linked(ast)
  init = InitCheck(parser.global_scope)
  init.direct = checker.direct
  init.run(ast + dead)                  # (use before assignment is also checked in the functions that nothing calls)
  for s in dead:
    parser.global_scope.named_fns.remove(s[1])
  asm = CodeGen(parser.global_scope, parser.strings, parser.byte_strings, parser.text_strings, parser.fn_globals,
                checker.types, checker.env, init, console=61 in parser.kota_libs).program(ast)
  return build_pe(asm, parser.vars, parser.strings, parser.byte_strings, parser.text_strings)


def run_exe(path, args=()):
  """run a compiled program with the arguments args (Windows only) and return its exit code"""
  if os.name != "nt":
    print("kota: cannot run a Windows .exe on this system", file=sys.stderr)
    return 1
  return subprocess.call([os.path.abspath(path), *args])


DEFAULTS = {n: globals()[n] for n in ("CHECK_INIT", "CHECK_BOUNDS", "CHECK_OVERFLOW", "CHECK_ASSERTS", "WARN_UNUSED_VALUE", "ROUND_HALF_UP", "DEBUG_HEAP")}


class Help(argparse.HelpFormatter):       # `-d, --define V[=X]` (not `-d V[=X], --define V[=X]`)
  def _format_action_invocation(self, action):
    if not action.option_strings or action.nargs == 0:
      return super()._format_action_invocation(action)
    return ", ".join(action.option_strings) + " " + self._format_args(action, self._get_default_metavar_for_optional(action))


class OnOff(argparse.Action):             # -x: off, +x: on
  def __init__(self, option_strings, dest, **kw):
    super().__init__(option_strings, dest, nargs=0, default=None, **kw)

  def __call__(self, parser, ns, values, option_string=None):
    setattr(ns, self.dest, option_string.startswith("+"))


def main():
  ap = argparse.ArgumentParser(description="Compile a Kota program to a Windows x64 .exe (and run it with -e or -c)",
                               prefix_chars="-+", formatter_class=Help,
                               epilog="with -e or -c, what follows '--' is passed to the program as its arguments")
  ap.add_argument("source", nargs="?", help="the Kota source file (.ko)")
  ap.add_argument("-o", "--output", help="the name of the .exe")
  ap.add_argument( "-e", "--execute", action="store_true",
                   help="compile, run the .exe, delete it (the exit code is the one of the program)" )
  ap.add_argument("-k", "--keep", action="store_true", help="with -e or -c: do not delete the .exe")
  ap.add_argument( "-c", "--command", metavar="TEXT",
                   help="Kota source text instead of a file: compile, run, delete (like python -c)" )
  ap.add_argument("-v", "--version", action="version",
                   version=f"Kota Compiler Version {VERSION} {VERS_DATE}")
  for letter, dest, what in (("i", "init", "check variables that may be not initialized"), ("b", "bounds", "check string/array bounds"),
                             ("n", "overflow", "check too big numbers/int overflow"), ("a", "asserts", "check asserts"),
                             ("w", "warn", "warn about unused values"), ("r", "round", "floating-point round half up"),
                             ("m", "heap", "debug heap/print memory allocations")):
    default = "+" if DEFAULTS[FLAG_NAMES[letter]] else "-"
    ap.add_argument("-" + letter, "+" + letter, dest=dest, action=OnOff, help=f"-{letter}: off, +{letter}: on ({what} [{default}])")
  ap.add_argument("-d", "--define", action="append", default=[], metavar="V[=X]", help="define the preprocessor variable V (as '1', or as the str X)")
  ap.add_argument("-p", "--prelude", metavar="FILE|OFF", help="the prelude (names of library functions): the text of FILE instead of the built-in one, OFF: none")
  argv, prog_args = sys.argv[1:], []
  if "--" in argv:                                       # what follows is for the program
    n = argv.index("--")
    argv, prog_args = argv[:n], argv[n + 1:]
  args = ap.parse_args(argv)
  if args.command is not None and args.source:
    ap.error("a source file and -c cannot be used together")
  if args.command is None and not args.source:
    ap.error("a source file or -c is required")
  run = args.execute or args.command is not None
  global CHECK_INIT, CHECK_BOUNDS, CHECK_OVERFLOW, CHECK_ASSERTS, WARN_UNUSED_VALUE, ROUND_HALF_UP, DEBUG_HEAP
  for n, v in DEFAULTS.items():
    globals()[n] = v
  fixed = set()
  dest_letter = {"init": "i", "bounds": "b", "overflow": "n", "asserts": "a", "warn": "w", "round": "r", "heap": "m"}
  for dest, n in (("init", "CHECK_INIT"), ("bounds", "CHECK_BOUNDS"), ("overflow", "CHECK_OVERFLOW"), ("asserts", "CHECK_ASSERTS"),
                  ("warn", "WARN_UNUSED_VALUE"), ("round", "ROUND_HALF_UP"), ("heap", "DEBUG_HEAP")):
    if getattr(args, dest) is not None:
      globals()[n] = getattr(args, dest)
      fixed.add(dest_letter[dest])
  global PRELUDE_TEXT
  PRELUDE_TEXT = PRELUDE
  if args.prelude is not None:
    if args.prelude.upper() == "OFF":
      PRELUDE_TEXT = ""
    else:
      try:
        with open(args.prelude, encoding="utf-8") as f:
          PRELUDE_TEXT = f.read()
      except OSError as e:
        ap.error(f"-p: cannot read the prelude '{args.prelude}': {e.strerror or e}")
  defines = {}
  for d in args.define:
    name, _, value = d.partition("=")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
      ap.error(f"-d: bad name of a preprocessor variable: '{name}'")
    defines[name] = value if "=" in d else "1"
  if prog_args and not run:
    ap.error("arguments after '--' are used together with -e or -c")
  if args.keep and not run:
    ap.error("-k is used together with -e or -c")
  name = args.source if args.command is None else "<command>"
  warnings = []
  try:
    if args.command is None:
      with open(args.source, encoding="utf-8") as f:
        text = f.read()
    else:
      text = args.command
    exe = compile_source(text, warnings, args.source, defines, fixed)
  except CompileError as e:
    print(f"{name}: error: {e}", file=sys.stderr)
    return 1
  except OSError as e:                                   # the source file is missing, a directory, not readable ...
    print(f"{name}: error: cannot read the source file: {e.strerror or e}", file=sys.stderr)
    return 1

  for w in warnings:
    print(f"{name}: warning: {w}", file=sys.stderr)
  out = args.output
  if out is None and (args.keep or not run):             # where the .exe stays: next to the source, or yyyymmdd_HHMMSS.exe for -c
    out = (os.path.splitext(args.source)[0] if args.command is None else time.strftime("%Y%m%d_%H%M%S")) + ".exe"
  temp = out is None                                     # run and delete: a file in the temp directory
  if temp:
    fd, out = tempfile.mkstemp(suffix=".exe", prefix="kota_")
    os.close(fd)
  with open(out, "wb") as f:
    f.write(exe)
  if not run:
    print(f"wrote {out} ({len(exe)} bytes)")
    return 0
  try:
    code = run_exe(out, prog_args)
  finally:
    if args.keep:
      print(f"kept {out}", file=sys.stderr)
    else:
      try:
        os.remove(out)
      except OSError:
        pass
  return code


if __name__ == "__main__":
  sys.exit(main())
