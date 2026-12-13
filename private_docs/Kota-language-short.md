# Kota - language summary

Kota is a small imperative language with 64-bit integers and floats, byte strings and Unicode
strings, arrays and dictionaries, first-class functions and closures, checked by static types that
are never written but inferred. `kota.py` compiles a `.ko` source file into a Windows x64 console
`.exe`. This is a shorter version of LANGUAGE.md (version 11.19): the same structure, fewer details
and no list of compile error texts.

## 1. Lexical structure

- Source is UTF-8 text, lines end with LF or CR LF. Indentation consists of spaces only (use 2).
  A TAB or another control character is an error outside strings and comments.
- **Comments:**
  - `--` to the end of the line.
  - `--[[ ... ]]` inside a line or over several lines; two or more `[` are closed by the first run
    of as many `]` (`--[[[ a[b[0]] ]]]`). `--]]` as the closer of a multi-line comment is fine.
    The whole comment counts as one blank. `--` inside a string is text.
  - `# ` (a hash and a blank, or a hash at the end of the line, not right after a digit) is also a
    comment; it exists to ease copying code from other languages, write `--`.
- **Identifiers:** ASCII letters, digits and `_`, not starting with a digit.
- **Keywords:** `if elif else while until for break continue print exit function return skip
  assert case when`. `\` is a synonym of `function` where an operand or a statement is expected.
- **Operators and punctuation:** `+ - * / \ % ^ & | ~ << >> +> <* *> == === != < <= > >= && || !
  ? ?! = ( ) [ ] { } ; , : @ $ ..` and the assignment forms `+= -= *= /= \= %= ^= &= |= ~= &&= ||=
  <<= >>= +>= <*= *>= ?!=`. `#[` and `#:` are single tokens (dictionaries). `∀ … λ ≡ ∈` are
  experimental synonyms of `for ... \ === ::`.

### Numbers
- **Int literals:** decimal digits with optional single `_` between digits (`1_000_000`);
  hexadecimal `#ff`, `#FF_FF` (or `0xff`); binary `2#0001_1011`. Hex and binary may use all 64 bits:
  `#ffffffffffffffff` is -1. Range -9223372036854775808 ... 9223372036854775807.
- **Negative literals:** an underscore directly before a number makes it negative, as one literal:
  `_5`, `_1.5`, `_#ff`. So `5 -3` is 2 (the operator `-`), `5 _3` is an array of two items.
- **Date literals** `yyyy.mm.dd` (4, 2, 2 digits): `2026.10.29`; the value is an int, the number
  of days since 1968.05.24 (TJD). Before 1582.10.15 the calendar is Julian. An impossible date is
  an error.
- **Float literals** (64 bit): `1.5`, `1_000.25`, `6.02e23`, `1E-9`, `5e3`; digits are required on
  both sides of the dot (no `.5`, no `1.`); no literal for infinity or NaN.

### Strings
- `'...'` is a byte string (**str**), `"..."` a Unicode string (**text**). No raw newline inside.
- Escapes use `^`: `^n` newline, `^t` tab, `^r` CR, `^@` the zero character, `^^` a caret, `^"` and
  `^'` quotes, `^XX` two hex digits (a byte in a `str`, U+00XX in a `text`), `^uXXXX` and `^UXXXXXX`
  a Unicode character (UTF-8 bytes in a `str`). Any other escape is an error.
- Non-ASCII source characters become UTF-8 bytes in a `str` and code points in a `text`.
- Literals are not joined by writing them one after another (`'a' 'b'` is an error): use `+` (a
  line may end with it). Two literals of the same kind joined with `+` are one literal made by the
  compiler.
- **Hex string** `#'01020304 05ff'`: the `str` of these bytes (blanks are ignored; two digits make
  a byte). There is no such form for a `text`.
- Output is UTF-8: a `str` is written as it is, a `text` is encoded.

### Arrays and dictionaries
- **Number arrays:** two or more number literals in a row, on one line: `1 2 _5 999 #FF`,
  `3.0 5.0 6` (if one is a float, all are). For one or no items use `[x]`, `1$x`, `0$x`.
- **General form** `[e, ...]`: one or more expressions, newlines allowed inside. All items are
  numbers (ints and floats mix: all become floats), or all `str`, or all `text`, or all functions
  of one type. Items are evaluated left to right, an item cannot be an array.
- **Dictionary literal** `#[k:v, k:v]`; the empty dictionary is made from two examples of the
  types: `0#:0` (int keys, int values), `''#:""`, `0#:\0` (function values).

## 2. Values and types

Seven types and `void`:
- **int** - 64-bit signed (two's complement); a result that does not fit is a runtime error.
- **float** - 64-bit IEEE 754.
- **str** - immutable byte string (zero bytes allowed); its length counts bytes.
- **text** - immutable Unicode string; its length counts characters.
- **function** - a closure, written `fn(T1,T2)->R` in messages.
- **array** - one dimension, items of one type (int, float, str, text, function; not arrays, not
  dictionaries), written `[]T`.
- **dictionary** - entries `key:value` in the order of first insertion, written `[K]V`; keys are
  int, str or text, values int, float, str, text or function. No way to delete an entry.
- **void** - the result of a function that returns no value; only a call statement may use it.

Arrays and dictionaries are **values**, as in J: assignment, passing and returning give a copy
(made lazily), so `b = a; b[0] = 1` does not change `a`, and a function cannot change the array of
its caller. Strings are immutable. Closures share the variables they use.

**Types are inferred and checked at compile time:**
- A variable has the type of the first value assigned to it; later values must have the same type.
- A parameter gets its type from the body and from the calls; a function has one signature
  (`f(1)` and `f(1.5)` cannot both be called). The result type is the type of its `return`s, which
  must agree. A function with no `return expr` is void.
- **Numbers mix only inside operators:** `+ - * % ^` give a float if either side is a float; `/`
  always gives a float, `\` always an int; comparisons are done on floats; `1 == 1.0` is 1. There is
  no other implicit conversion: a float where an int is expected is an error (`x = 0` then
  `x = 0.5` too). Explicit conversions: `++n` (int to float), `&x` `<x` `>x` (float to int by
  rounding, floor, ceiling).
- `str` and `text` do not mix and never convert by themselves (a format converts, see 4).
- **Truth:** `0`, `0.0`, `-0.0`, `''`, `""`, an empty array and an empty dictionary are false; any
  other value is true (NaN is true). A function is true; only an unset function is false.
  Comparisons and `&& || !` give the int 0 or 1.
- **Null function** `\0`: a function that is not there (false in a condition; calling it is the
  runtime error `call of an unset function`). Its type comes from what is done with it.

## 3. Lines and blocks

- A statement ends at the end of the line, at `;`, at a closing `)` or `}`, at `else`/`elif`/
  `when`. `;` is needed only to separate statements on one line when the next one does not start
  with a keyword: `a = 1; b = 2`.
- A statement continues on the next line if the line ends with a binary operator, `,`, `=`, an
  `op=`, the `?` or the `!` of `c ? a ! b`, or while a `(` is open (newlines inside parentheses are
  ignored). Blank lines and comment-only lines are ignored.
- A **block** follows `if`, `elif`, `else`, `while`, `until`, `for`, `function`, `case`, `when`.
  Three forms:
  1. **Braces** `{ ... }`, free layout; mostly for one-line code.
  2. **Indented:** `:` at the end of the line and more-indented lines, as in Python. The block ends
     when the indentation returns.
  3. **One line:** `:` followed by statements on the same line, up to the end of the line or of
     the construct around it (a closing `)` `}` `,` or the `!` of `c ? a ! b`). `if a: b; c` is
     `if a {b; c}`. `else` and `elif` may follow on the same line. One-line bodies nest.
- `{ ... }` is also a statement anywhere. `skip` is the empty statement. Blocks do not make scopes.

```
if x > 0: print 'positive'; n += 1 else: print 'no'
for i=..10:
  if i % 2: continue
  print i
```

## 4. Expressions

Precedence, highest to lowest; binary operators are left-associative except `^ $ @`:

| level | operators |
|---|---|
| 12 | call `f(x)`, index `a[i]`, slice `a[i..j]`, `d[k;w]`; primary: literal, name, `(e)`, `[e,...]`, comprehension, fold, `#[k:v]`, function literal |
| 11 | unary `+ - ~ ! ? \| / << >> > < & && ++ :: $` |
| 10 | `^` power, `$` reshape / format, `@` code of a character (right to left) |
| 9 | `* / \ % << >> +> <* *> &` |
| 8 | `+ - ~ \|` |
| 7 | `++` append / pair, `#:` empty dictionary |
| 6 | `< <= > >=` (chained) |
| 5 | `== !=` (chained), `===`, `::` (not chained) |
| 4 | `&&` |
| 3 | `\|\|` |
| 2 | `c ? a ! b`, `x ?! y` (right to left) |
| 1 | ranges `..n` `...n` `m..n` `m...n` |

After an operand, `+ - | & < > / << >> ++ :: $ @ ?` are binary; at the start of an operand they are
unary. `&&` and `||` short-circuit. `c ? a ! b` evaluates only one branch; both branches have
one type (ints and floats mix). `x ?! y` is `x` if it is true, else `y` (`x` is computed once);
`x ?!= y` is `x = x ?! y`. A chain `a < b <= c` is `a < b && b <= c` with `b` computed once.

### Arithmetic
- **Division and modulo are floored.** `a / b` is a float division. `a \ b` is the integer division
  (rounds toward minus infinity, always an int). `a % b` has the sign of `b`. For ints
  `a \ b * b + a % b == a`. Division or modulo by zero (also by `0.0`) is a runtime error.
  `-7 \ 2` is -4, `-7 % 3` is 2.
- **Integer overflow:** an int result of `+ - * ^`, of `-x`, of `|x` and of `\` that does not fit
  is the runtime error `integer overflow` (switch `n` off: the ints wrap around). Bit operations
  and shifts are not checked.
- **Float arithmetic** is IEEE 754: too large gives `inf`, `inf - inf` is `nan`; a comparison with
  NaN is false except `!=`. A float prints with at most 15 significant digits, trailing zeros
  removed, `.0` for whole numbers: `1.5`, `100.0`, `0.3`; `1e+15`, `1.5e-07` outside 1e-4 ... 1e15.
- **Power** `a ^ b`: int ^ int is an int (a negative exponent is an error). With a float the result
  is a float: an integer-valued exponent allows any base, a fractional one needs a positive base.
  `x ^ 0` is 1. Unary operators bind tighter than `^`: `-2^2` is 4.
- **Bit operators** `& | ~` (xor) and unary `~` (not) work on the 64 bits; they also work on
  `str` byte by byte (`'abcd' & 'ABCD'`, `s | 32`). **Shifts and rotates:** `x << n` left,
  `x >> n` logical right, `x +> n` arithmetic right, `x <* n` / `x *> n` rotate left / right; a
  negative count shifts the other way. They bind tighter than comparisons: `a & 1 == 0` is
  `(a & 1) == 0`.

### Unary operators (the type of the operand decides)

| operator | number | `str` / `text` |
|---|---|---|
| `+x` | as it is | the int in the string: `+'42'`, `+" -1_000 "` |
| `++x` | int to float, float as it is | the float in the string: `++'2.5e-3'` |
| `-x` | negative | reversed string |
| `\|x` | absolute value | length (bytes / characters) |
| `/x` | square root (negative: error) | the words (split at blanks) |
| `<<x` `>>x` | floor / ceiling, a float | lower / upper case |
| `<x` `>x` `&x` | floor / ceiling / round, an int | `&x` strips blanks; `>x` reads the file `x` |
| `&&x` | round, a float | |
| `~x` | bit not (int) | every byte inverted (`str`) |
| `?x` | random: int `n` gives `0..n-1`, float gives `[0,x)`, `?1` is the time | `?'y4/m2/d2'` local time |
| `::n` | 1 if prime, else 0 | |
| `$a` | | `$` of an array: items; of a dictionary: entries |
| `!x` | not | not |

`&x` rounds to the nearest whole number, a tie goes to the even one (`&2.5` is 2; switch `r`: up).
A float that does not fit an int is the runtime error `the float does not fit into an int`.
`>0` reads a line of standard input (with its newline; `''` at the end); `&>0` without it.
`?1` is the UTC time in microseconds; the time format has `y2 y4 m1 m2 d1 d2 H1 H2 M1 M2 S1 S2 F1 F2
F3 w1 w2 w3`; other characters are copied.

### Strings
- `s + t` concatenates (`'x' + 5` is `'x5'`: a number is converted as `print` shows it);
  `s * n` repeats; both operands have the same string type.
- `s[i]` is one character as a string (negative `i` from the end), `s[ii]` picks characters,
  `s[i..j]` is a slice; a string cannot be assigned into. `s@i` is the code of a character (`'a'@0`
  is 97), `s@ii` an array of codes. Out of range is a runtime error.
- `s / sep` splits (`"a, b" / ", "` is `["a","b"]`), `array / sep` joins (`['a','b'] / '-'`,
  `1 2 3 / '+'` is `'1+2+3'`); an empty separator splits into characters and joins directly.
- `s1 - s2` removes the characters that are in `s2`; `s1 \ s2` counts `s2` in `s1`; `s1 % s2` is
  the position of the first `s2` or -1; `s1 << s2` / `s1 >> s2` is 1 if `s1` starts / ends with
  `s2`. `x::s` is 1 if `x` is a substring. Comparisons are by contents.
- **Date components** `d@k` of a day number: `k` = 1 year, 2 month, 3 day, `_3` day of the year, 7
  day of the week (Monday is 1); an array `k` gives an array: `2026.10.29@1 2 3` is `2026 10 29`.
- A bad number in `+s` or `++s` is the runtime error `bad number in a string`.

### Format `fmt $ value`
`fmt` is a `str` or a `text` (the result has its type), the value one number or string:
`[0][width][,|_][.precision][type]`.
- `0` zero fill; `width` the least number of characters (numbers right, strings left);
  `,` or `_` group digits (by 3, by 4 for `x` `X` `b`); `.precision` digits after the point (`f`,
  `e`), significant digits (`g`), or characters kept (`s`).
- Types: int `d x X b` (and `c`: the character with that code, an array of codes gives a string);
  float `f e g` or none; strings `s` (any), `t` (a `text` value), `s` for a `str` value.
  `'08.2f'$x`, `',d'$1234567` is `1,234,567`, `'x'$255` is `ff`, `'c'$97` is `'a'`.
- `'t'$text` encodes a `text` into a `str` with UTF-8, `"s"$str` decodes. A 5 rounds up
  (`'.2f'$2.675` is `2.68`). A bad format is a compile error if it can be seen, else the runtime
  error `bad format`.

### Arrays
- **Item by item** (as in APL and J): every scalar operator with an array operand works for each
  item and gives a new array: `a + 1`, `a * b` (the same length, else a runtime error), `-a`, `|a`,
  `a == 3`, `::a`, `w + '!'`. `a op= x` keeps the type of `a`. Not item by item: `!a`, `&&`, `||`,
  `?:`, `$`, `===`, joins, splits and words.
- **Indexing** `a[i]` (first is 0, `a[-1]` the last; out of range is a runtime error), index
  arrays `a[3 4 _1]` (a new array; the same item may repeat), slices `a[i..j]` (`j` excluded),
  `a[i...j]` (`j` included), `a[i..]`, `a[..j]`, `a[:]`; bounds count from the end when negative and
  are cut to the array.
- **Assignment:** `a[i] = v`, `a[i] op= v`, `a[i..j] = v` (one value for all, or an array with
  as many items as the slice), `a[ii] = v`; `a` must be a variable. The index is computed once.
- **Ranges** `..n` is `0 ... n-1`, `...n` is `1 ... n`, `m..n` is `m ... n-1`, `m...n` is
  `m ... n`; arrays of ints; `m..n` with `n <= m` is empty.
- `n$x` makes an array of `n` items: one value is repeated (`4$2` is `2 2 2 2`, `0$0` is the empty
  int array), an array is cut or repeated (`5$8 9` is `8 9 8 9 8`). `$a` is the number of items.
- `a ++ b` appends: array and array, array and item, item and array, two items make an array
  (`1 2 ++ 3`, `0 ++ 1 2`, `1 ++ 2`); `a ++= x`.
- `a === b` is 1 if two arrays (or two dictionaries) have the same type, length and items.
  `x::a` is 1 if `x` is an item.
- **Comprehension** `[e for header clauses]`: a new array of the values of `e`. The header is the
  one of `for` and must end; clauses: `if c`, `while c`, `until c`. `[x*x for x=1...10 if x % 2]`,
  `[f(c) for c::'abc']`. The loop variables are local to it.
- **Fold** `(s=0; s+x for x::a)`: `s = 0` and then `s = s+x` for every step; the value is `s`
  (local, of the type of the start). `(p=1; p*i for i=1...n)`.

### Dictionaries
`d[k]` (a missing key is the runtime error `key not found in the dictionary`), `d[k;w]` (`w` when
the key is missing), `d[k] = v`, `d[k] op= v`; `$d` entries; `x::d` is 1 if `x` is a key; `for k,v::d`;
printed as `k:v k:v`. Comprehension `#[k:v for header]`; a repeated key keeps its place and gets
the later value. Nothing else works on dictionaries (no `==`, no slices); `===` compares two.

## 5. Statements

| statement | meaning |
|---|---|
| `name = expr` | assign; creates the variable (`^name` a global, `@name` a variable of an enclosing function, see 6) |
| `a = b = c = expr` | chained: `expr` is computed once, then `c`, `b`, `a` get it |
| `a, b = e1, e2` | multiple assignment: all values are computed first, left to right, then stored left to right (`a, b = b, a` swaps); 2 to 20 variables; constants too |
| `a, b, c = array` | one value that is an array (a literal, a variable, `s@(i..j)`, a call of a function that returns an array): its items go to the variables; the length must be exactly that, else the runtime error `the number of values is not the number of variables` |
| `x, y = f()` | a function that returns several values (`return 1, "s"`) |
| `a[i] = e`, `a[i..j] = e`, `a[ii] = e`, `d[k] = e` | assign items or slices (`a` must be a variable); also `op=` and chains |
| `name op= expr` | `name = name op expr`; `&&=`, `\|\|=`, `?!=` short-circuit; `a ++= x` appends |
| `print a, b, "text"`, `!a, b` | print the items one after another, then a newline; an array prints its items separated by blanks, a dictionary `k:v k:v`; `print` alone is an empty line |
| `if c block` `elif c block` `else block` | conditional |
| `while c block`, `until c block` | loops; `until` runs the body first and stops when `c` is true |
| `for i=a...b block` | `i` takes the ints `a` ... `b` (both included), computed once |
| `for i=a..b block`, `for i=a:b block` | `b` excluded: `a` ... `b-1`; `for i=..n` is 0 to n-1, `for i=...n` is 1 to n; a missing end means no end |
| `for e::a block`, `for i,e::a block` | the items of an array, one by one (with two names `i` is the index); the array is evaluated once. A `str` or a `text` gives its characters (`str`: bytes) as strings of one character. A dictionary gives its values, `for k,v::d` the keys and values |
| `for block` | the endless loop; leave it with `break`. Do not write `while 1:` (it gets a warning) |
| `for header if c while d until e block` | clauses after the header: `if` skips a step, `while` ends the loop at the first false, `until` ends it after the step whose `c` is true |
| `case [x] block` | see below |
| `break`, `continue` | inside a loop of the same function |
| `function name(params) block`, `\name p block` | a named function (see 6) |
| `assert c[, report]` | if `c` is false print `assertion failed (line N): report` (the report is evaluated only then; default: the text of the condition) and exit with code 1 |
| `return [e, ...]`, `= e` | the result: none, one, or several values (up to 20) |
| `exit n` | end the program with exit code `n`; the end of the file exits with 0 |
| `skip`, `{ ... }`, `expr` | the empty statement, a block, an expression statement (usually a call) |
| `%"file.ko"` | include (see 7) |

The variable of `for` is an ordinary variable of the scope; the loop counts with a hidden counter,
so assigning to it in the body changes nothing for the next values. Loops have no `else`.

### The case statement
```
case x:                      case:                          case x {when 2,3: !4 when 5: !5}
  when 1: print 'one'          when x<0: print 'negative'
  when 2,3: print 'few'        when x>0 { print 'positive' }
  when 10..20: print 'ten'     else: print 'zero'
  else: print 'many'
```
The first `when` with a value equal to `x` runs; there is no fall through (`break` belongs to the
loop around). With `x`, a value may be a range `m..n` (`m <= x < n`) or `m...n` (`m <= x <= n`),
also for strings. Without `x` the first `when` with a true condition runs. `else` is last.

## 6. Functions and scope

```
function add(a,b): return a+b      -- body: { ... }, or `:` and an indented block, or `:` one line
function twice x: return 2*x       -- one parameter: no parentheses
\sq x:=x*x                         -- `\` is a short `function`; `:=` is `: return`
f = \(a,b):=a*b                    -- a function literal; any expression can be called: f(x)(y)
```
- A function returns only through `return` or `=`; there is no implicit result. A function without
  `return expr` is **void** and can only be called as a statement. A function that returns a value
  must do it on every path (not checked).
- **Several values:** `return a, b, c` (every `return` gives the same number, up to 20); use them as
  `x, y, z = f()` or ignore them. Such a call cannot be nested in another expression.
- Up to 20 parameters; arguments go from left to right. Recursion works.
- `function name` definitions are created when the scope is entered (**hoisted**): usable before
  the definition. A name defined with `function` is a constant and cannot be assigned.
- **Scope:** variables outside functions are global. In a function, parameters and every name
  assigned by `name = ...` are local for the whole body. Reading a global or an outer variable needs
  nothing special. To **assign** a global write `^name = e`; to assign a variable of the enclosing
  function write `@name = e` (like `nonlocal`). Item assignment `a[i] = v` needs no prefix.
- **Closures** share the variables they use, also after the creator has returned; the variable of a
  loop is one variable for all the steps (`[(\x:=x+i) for i=1...3]` are three functions that add 3).
  Objects are reference counted; a closure that refers to itself through a captured variable is
  never freed.
- **A variable must be assigned before it is read.** A read that no assignment can precede is a
  compile error. If it is unclear (an assignment on some paths only, a variable that another
  function may assign), the check is made when the variable is read: `variable 'x' is not
  initialized`.

### Constants
A name of capital letters, digits and `_` with a letter (`WIDTH`, `X2`) is a **constant**: assigned
once, by `NAME = expr` directly in the statements of the program or of a function (not inside an
`if`, a loop or a `{ }` block). The value may be any expression (`AREA = WIDTH * HEIGHT`). A second
assignment is an error. A function may define a constant with the name of a global one.

## 7. Programs, library, options

### Include
`%'file.ko'` or `%"file.ko"` at the top level of a file puts the statements of that file there. The
file is looked for in the directory of the file that includes it; a file is included once (a cycle
ends). The included file is a whole program text: its blocks are closed in it. Errors in it say
`line 2 in inc/b.ko`.

### Library functions
Functions without names: `\10` to `\99` (always two digits). The version is chosen at compile
time by the types of the arguments, as for operators; nothing is converted (`\11(1)` is an error,
`\11(1.0)` is right). A name is made by assignment: `sin = \11`, then `sin(x)`; such a name can be
copied, but not passed to a function, stored or returned. Put these lines in a file and include it.

| function | meaning |
|---|---|
| `\11(x)` `\12(x)` `\13(x)` | sine, cosine, tangent of a float (radians); NaN for `inf` and huge values |
| `\17(x)` | e to the power x; `inf` from 800, `0.0` from -800 |
| `\18(x)` | natural logarithm; a runtime error for `x <= 0` |
| `\31(s,a,b)` | in `s` replace every `a` with `b` (same as `s / a / b`); for str and for text |
| `\90()` | the arguments of the program: an array of `str` (UTF-8), the program name is not in it; split by the rules of the Windows C runtime |

### Command line
`kota.py prog.ko [-o prog.exe]` compiles. `-e` compiles, runs and deletes the exe (the exit code is
the one of the program); `-c "text"` does the same for a program given as text; `-k` keeps the
exe; `-v` the version; `-h` the help.

**Switches**, `-x` off and `+x` on (default in brackets): `i` check variables that may be
unassigned (+), `b` array and string bounds (+), `n` too big numbers, the int overflow (+), `a`
asserts (+), `w` warn about unused values (-), `r` round half up instead of to even (-), `m` print
the heap statistics (-).

**Preprocessor:** `-dV` defines `V` as `'1'`, `-dV=X` as the string `X`; `-d` can be repeated. `%V`
in the program is that string, `''` if `V` is not defined (an empty value is the same). `if %V:` is
decided by the compiler: the block that is not taken is parsed but not compiled, so it may hold
code that does not compile for this program (a type error, a function that does not exist) and a
function defined in it does not exist.

**Pragmas:** the statement `%-n` or `%+n` (`i b n a w r m`) sets a switch from inside the program:
at the top level for the whole program, directly in a function body for that function (not in
a block; `m` only for the whole program). It must come before any code that depends on the
switch, else it is an error (`'%-n' is too late`). A switch given on the command line is not
changed by a pragma.

## 8. Errors

Compile errors and warnings: `file: error: line N: message`, `file: warning: line N: message`
(a line of an included file: `line N in name`). Types, names, layout, literals and the rules above
are checked; the warnings are: an unused value (`+w`), `while 1`, `a[i...]`.

Runtime errors are written to standard output with exit code 1: `division by zero`,
`negative exponent`, `square root of a negative number`, `logarithm of a number that is not above
zero`, `integer overflow`, `the int is not exact as a float`, `the float does not fit into an int`,
`bad number in a string`, `bad format`, `array index out of range`, `string index out of range`,
`slice out of range`, `key not found in the dictionary`, `arrays of different lengths in an
operation`, `the assigned array has a different length than the slice or the index array`,
`the number of values is not the number of variables`, `negative repeat count`, `bad array size`,
`cannot read the file`, `bad date or date component in '@'`, `variable 'x' is not initialized`,
`call of an unset function`, `out of memory`. A failed `assert` prints `assertion failed (line N)`
and exits with code 1. Very deep recursion overflows the stack and crashes.

## 9. Example

```
-- word lengths, a table of squares and a small closure
sin = \11
function longest(words):
  best = ''
  for w::words: if |w > |best: best = w
  return best
words = /'the quick brown fox jumps over the lazy dog'
print longest(words), ' ', $words
count = #[w:|w for w::words]                 -- a dictionary: word to length
for k,v::count: if v == 5: print k, ' has 5 letters'
sq = [i*i for i=1...5]                       -- 1 4 9 16 25
print sq, ' sum=', (s=0; s+x for x::sq)
a,b = [3,4]
print '08.3f'$/(a*a+b*b), ' ', 'x'$255
function counter():
  n = 0
  return \():
    @n += 1
    return n
next = counter()
next(); next()
case next():
  when 3: print 'three'
  else: print 'other'
print '.4f'$sin(1.0)
```

Output:

```
quick 9
quick has 5 letters
brown has 5 letters
jumps has 5 letters
1 4 9 16 25 sum=55
0005.000 ff
three
0.8415
```

## 10. Characters

| char | usage |
|---|---|
| `'` `"` | `str`, `text` literals |
| `#` | hex `#ff`, binary `2#101`, hex string `#'01 ff'`, `#[` dictionary, `#:`; `# ` comment |
| `!` | not; `c ? a ! b`; `print` statement; `!=` |
| `?` | random, time, conditional, `?!` first true |
| `/` | square root / words; division / split / join |
| `%` | modulo / find in a string; `%'file'` include, `%V` preprocessor, `%-x` `%+x` pragma |
| `&` `\|` `~` | strip / round to int, and; absolute value / length, or; not, xor |
| `+` `-` `*` | identity / parse int, add / concatenate; negative / reverse, subtract / remove; multiply / repeat |
| `<` `>` | floor / ceiling to int, less / greater; `<<` `>>` floor / lower case, shifts, starts / ends with |
| `\` | function; integer division / count in a string |
| `^` | power; `^name` a global; escape in strings |
| `$` | shape; reshape / format |
| `@` | `@name` a variable of an enclosing function; code of a character, date component |
| `:` `::` | block; membership, prime test, `for e::a` |
| `_` | negative sign of literals; `_` in names and numbers |
