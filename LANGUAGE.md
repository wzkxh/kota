# Kota: A Language Reference

Kota is a small imperative language with 64-bit integers and floats, byte strings and unicode
strings, first-class functions and closures, checked by static types. `kota.py` compiles a `.ko`
source file into a Windows x64 console `.exe`. This file defines the language; the reasons
behind the decisions are in [IMPLEMENTATION.txt](docs/IMPLEMENTATION.txt), the history in
[RELEASE_NOTES.md](RELEASE_NOTES.md). The library functions `\nn` are listed in
[library.md](docs/library.md) and described at the end, in [section 9](#9-library-functions).
See additional documents in [docs/](docs/).

## 1. Lexical structure
- Source is UTF-8 text. Line endings `LF` or `CR LF`.
- `TAB` is like any other control (e.g. BEL, ESC, HT) or unexpected (`` ` ``,`¥`) character:
  just text inside strings and comments, *unexpected character* anywhere else. Indentation consists
  of spaces only. And better use 2 spaces.
- **Comments:**
  - `--` to the end of the line.
  - `# ` to the end of the line: a hash followed by a space or by the end of the line, but not
    directly after a digit (`2#` starts a binary literal).
  - `--[[ ... ]]`, inside a line or over several lines: two or more `[`, closed by the first run
    of as many `]` (`--[[[ a[b[0]] ]]]`). The whole comment, newlines included, counts as one blank:
    it does not end a statement. A line is indented by the spaces before its first character or
    comment. An unclosed comment is an error.
  - `--` and `#` inside a string is text.
- **Identifiers:** ASCII letters, digits, `_`; not starting with a digit.
- **Keywords:** `if elif else while until for break continue print function return skip assert
  case when exit delete`. `\` (read: `λ`) is a synonym of `function` where an operand or statement is
  expected. `=` is a synonym of `return`. `!` is a synonym of `print`, `!!` of `print!`, and `/` of
  `delete` (both only at the start of a statement). See [synonyms.md](docs/synonyms.md).

### Integer literals
- **Integer literals** (64-bit): decimal digits, -9223372036854775808 ... 9223372036854775807. `_`
  may separate digits (`1_000_000`), not at the start or the end and not doubled. Hexadecimal `#ff`,
  `#FF_FF` or `0xff`, `0XFF_FF` (digits `0-9 a-f A-F`, `_` between digits) and binary `2#0001_1011`
  (base 2 only) may use all 64 bits: `#ffffffffffffffff`, `0xFFFFFFFFFFFFFFFF` and 64 binary ones
  are -1.
- **Date literals**: `yyyy.mm.dd` (4 digits for year, 1 or 2 digits for month and day):
  `2026.11.12`, `2026.1.5`. The value is an int, the day number CJD (the julian day number):
  `0` is `_4713.11.24`, `9999.12.31` is `5_373_484`. The calendar is the proleptic Gregorian one
  (its rules for all years). Year `0000` is 1 BC; `_` before a literal is the sign of the year:
  `_0044.03.15`. A date that does not exist or is before `_4713.11.24` is an error.
- **Timestamp literals**: `yyyy.mm.dd@HH:MM:SS[.ffffff]`; the month, day, hour, minute and second may
  have one digit: `2026.1.5@7:5:3`. All three parts of the time are needed (`2026.1.5@3:7` is the day
  of the month 3 of the date, `:` and 7). The value is an int,
  `(146_097 + CJD) * 86_400_000_000 + microsecond of the day`, from `12_622_780_800_000_000`
  (`_4713.11.24`) to `476_891_884_799_999_999` (the end of 9999). A timestamp is a local time unless
  said otherwise. `1601.01.01@0:0:0` is `211_845_110_400_000_000`, `1970.01.01@0:0:0` is
  `223_489_584_000_000_000`. Dates and timestamps never overlap; `t % 86_400_000_000` is the time of
  day and `t \ 86_400_000_000 - 146_097` is the date.

### Float literals
- **Float literals** (64-bit): `digits.digits`, `digits[.digits]e|E[sign]digits` (sign: `+`, `-` or
  `_`: `1e_3` is `1e-3`); digits are 0-9 with optional `_` between digits: `1.5`, `1_000.25`,
  `6.02e23`, `1E-9`, `5e3` (the float 5000.0). No `.5`, no `1.`. Too large for a double is an error,
  too small gives 0.0 or a denormal. Named floats (lower case): `#inf`, `#nan`, `#tau`, `#pi` (½τ);
  they are number literals (`1.0 2 #inf #tau` is a `[]float`), the negative ones are `_#inf`
  ... `_#tau`. Also `∞`, `π`, `τ` can be used.

### Negative literals
- **Negative literals**: (before a date or a timestamp literal `_` is the sign of the year only) an
  underscore directly before a number makes it negative, as one literal:
  `_5`, `_1.5`, `_0xFF`, `_#ff`, `_2#101`, `_1_000`. `_` followed by a digit or by `#` and a digit
  or letter always starts such a number (so `_5` is not a name; `_N`, `_x`, `__5` are names); `_2x`
  is a bad number. `-5` is the operator `-` applied to 5, `_5` is the literal -5: `5 -3` is 2,
  `5 _3` is an array. The range is as for `-`: `_9223372036854775808` is allowed. For a hexadecimal
  or binary literal the 64 bits are negated: `_#ffffffffffffffff` is 1. Also for the float literals.

### String literals
- **String literals:** `'...'` is a byte string (`str`), `"..."` a unicode string (`text`). A string
  cannot contain a raw newline.
  - Escape character `^`: `^@` the character 0 (the same as `^00`), `^n` LF (newline), `^t` TAB,
    `^r` CR, `^^` caret, `^"` quote, `^'` apostrophe (both quotes in both kinds).
  - `^XX` (two hex digits, `^e9`, `^E9`, `^00`): the byte XX in a byte string; the character U+00XX
    in a unicode string.
  - `^uXXXX` (4 hex digits), `^UXXXXXX` (6 hex digits): a Unicode character (to 10FFFF, no
    surrogates); in a byte string its UTF-8 bytes.
  - Other characters stand for themselves; non-ASCII source text becomes UTF-8 bytes in a `str`,
    code points in a `text`. Any other escape is an error.
  - A string may contain the byte 0 (a `text` may contain U+0000).
  - String literals are not joined by writing them one after another: `'a' 'b'` is an error. Use `+`
    (a line may end with it), or a comma between the items of `print`. Two literals of the same kind
    joined with `+` (`'abc' + 'def'`) are one literal made by the compiler at compile time.
  - A hex string `#'01020304 05ff'`: the `str` of these bytes (two hex digits make a byte, blanks
    are ignored; an odd number of digits is an error). No hex form of a `text`.
  - A literal never changes: after `s = 'abc'; s@0 = #41` the literal is still `'abc'` (see
    "Changing a string"). `''` and `""` are the empty string.
  - Output is UTF-8: a `str` is written as it is, a `text` is encoded before printing.

### Array literals and the general array form
- **Array literals:** two or more number literals one after another (separated by blanks, on one
  line) are an array: `1 2 _5 999 #FF`, `3.0 5.0 6`. If one of them is a float all items are floats
  (the ints are converted). There is no such literal for an array of 0 or 1 items; use `[x]` or
  `1$x` for one item and `0$x` for none (see 5).
- **General array form:** (not actually a literal, but a primary expression) `[e,...]`, one or more
  expressions of any complexity separated by commas.
  Newlines inside the brackets are allowed, their indentation does not matter. All items are numbers
  (if all are ints: an array of int, else an array of float, the ints are converted), or all are
  `str`, or all are `text`, or all are functions of one type (the same parameter types and the same
  result type), or all are arrays or all dictionaries of one type (see 5, nested values): `[1 2,3 4]`,
  `[[1,2],[3]]`, `[1 2]` (one item, the array `1 2`). They are evaluated from left to right.
  `[1, 2.5]` is `1.0 2.5`, `['a', 'b' + 'c']`, `[f, g]`.

### Dictionary literals
- **General dictionary form:** (not actually a literal, but a primary expression) `#[e:e,...]`, a
  sequence of key-value pairs. `#[` is one token. No dictionaries with default value for absent
  keys.
- **Empty dictionary:** (expression too) `e#:e`. `#:` is one token, the operator that makes an empty
  dictionary from two examples of types (see 5); `0#:0` is `0`, `#:`, `0`.
- **Empty set:** `#:e`, an empty set of items of the type of `e` (see 5).

### Set literals
- `#{e,...}`, items separated by commas; `#{}` is the empty set. `#{` is one token. `#{*x}` adds all
  the items of `x` (an array, a set, the values of a dictionary, the characters of a string) and can
  be mixed with single items: `#{*a, 'z'}`.
  Items side by side have one type as in `[e,...]`: with a float among them the ints are floats.
- `[*s]` is the array of the items of a set (of an array: a copy).
- `[]` is an empty array, `#[]` an empty dictionary.

### Operators and other tokens
- **Unicode forms:** `∀` is `for`, `ω` is `while`, `∃` is `if`, `∄` is `else`, `↑` is `continue`,
  `↓` is `break`, `⊢` is `assert`, `∧` is `&&`, `∨` is `||`, `…` is `...`, `λ` is ` \ `, `≡` is
  `===`, `∈` is `::`, `≤` is `<=`, `≥` is `>=`, `≠` is `!=`, `‼` is `!!`, `√` is `/` (`√9.0` is
  3.0), and the float literals `∞` is `#inf`, `π` is `#pi`, `τ` is `#tau` (`_∞` is `_#inf`: `x = 1.0
  π τ ∞ _∞`); the lexer makes the same token, so the forms can be mixed (`∀ x∈a: print x`,
  `λx:=x*2`, `for i=1…3`, `a ≡ b`, `ω x ≠ 0 ∧ y: x -= 1`; `∧=` and `∨=` are `&&=` and `||=`). They
  don't require spaces around them. Inside strings and comments they are ordinary characters.
- **Compatibility forms:** `# ` comments and `0x` hex literals exist only to ease the migration of
  existing sources and programs from other languages, and for the ease of copying code and constants
  between them. They are not Kota style and are discouraged in new programs: write `--` comments and
  `#ff` / `2#...` literals.
- **Operators / punctuation:** `+ - * / \ % ^ & | ~ << >> +> <* *> == != < <= > >= && || ! ? ?!
  = ( ) [ ] { } ; , : @ $` and the assignment forms   `= += -= *= /= \= %= ^= &= |= ~= &&= ||=
  <<= >>= +>= <*= *>= ?!=`.

## 2. Values and types
- **Types**
Seven types, and `void` for a function without a result:
  - **int** - 64-bit signed integer (two's complement); a result that does not fit is a runtime
    error;
  - **float** - 64-bit IEEE 754 number;
  - **str** - byte string, a value (a sequence of bytes, a zero byte is allowed); its length counts
    bytes;
  - **text** - Unicode string, a value (a sequence of characters, code points); its length counts
    characters;
  - **function** - a closure; written `fn(T1,T2)->R` in compiler messages.
  - **array** - a one-dimensional sequence of values of one type (length 0 or more); written `[]T`
    in compiler messages. The items are ints, floats, strs, texts, functions, arrays or
    dictionaries (one type in an array), made by array literals (see 1), `n$x` (see 5) and `[e,...]`.
    An array is a value, as in J: assignment, passing and returning give a copy, so `b = a; b[0] = 1`
    does not change `a`, and a function cannot change the array of its caller (it returns the new
    one). (The copy is made lazily, at the first change of an array that is also held elsewhere.)
    A closure shares the variable, as always. Its items can be assigned (`a[i] = v`) and deleted
    (`/a[i]`).
  - **dictionary** - a table of entries `key:value` in the order in which the keys were first added;
    written `[K]V` in compiler messages (`[str]int`; a function `(int,float)str`). The keys are
    ints, strs or texts (one type in a dictionary), the values are ints, floats, strs, texts,
    functions, arrays or dictionaries; made by `#[k:v,...]`, `0#:0` (empty) or a dictionary
    comprehension (see 5). A dictionary is a value, as an array is: assignment, passing and
    returning give a copy (made lazily, at the first change of a dictionary that is also held
    elsewhere), so `b = a; b[k] = v` does not change `a`. An empty dictionary exists: `0#:0` is an
    empty dictionary of ints with int values, and a comprehension without pairs is one (see 5); it
    is false as a truth value. An entry is deleted with `/d[k]`.
  - **set** - a collection of different values, in the order of adding; written `{}T` in compiler
    messages. The items are ints, floats, strs or texts (one type in a set); `-0.0` is `0.0`. A set
    is a value, as a dictionary is. It is false as a truth value when empty (see 5, sets).
  - **void** - the result of a function that returns no value (see 7). Only a call statement may use
    it; it is not a value: it cannot be assigned, printed, passed, returned, compared or used in an
    expression.

- **Type inference** Types are checked at compile time, never written, and inferred:
  - A variable has the type of the first value assigned to it; later values must have the same type.
  - The items of `[]` and `#{}`, the keys and values of `#[]`, get their types from what is done
    with them (`s = #{}` then `s ++= 'a'`: a set of str); if nothing says, they are ints. For an
    array of arrays write the type out: `a = []` then `a ++= [1,2]` appends two ints (`0$[0]` is an
    empty array of arrays).
  - A parameter gets its type from its use in the body and from the calls. A function defined with
    `function` at the top level of a program or a module may be called with different types: there
    is one version of it for each combination of argument types (`function add(a,b): = a+b` serves
    `add(1,2)`, `add(1.5,2.5)` and `add('a','b')`), and each version must be correct. A recursion
    that needs more than 50 versions of a function is an error.
  - One signature only: a function literal, a function inside a function, a function without
    parameters or with a rest parameter `*c`. A function used as a value (`g = f`, `apply(f,x)`)
    has, as that value, the one signature that its use gives.
  - A function that nothing calls (and that is not used as a value) is not compiled. Its syntax,
    names, numbers of arguments and the types that are definite are checked; nothing is guessed,
    so it needs no hints about its parameters.
  - A function's result type is the type of its `return` expressions, which must agree. A function
    with no `return expr` at all is void: `fn(int)->void`. A function has either a value on all its
    `return`s or on none: `return 5` and a bare `return` in one function is an error. That a
    function with a result returns it on every path (also at the end of the body) is not checked:
    the result of a path without `return` is not defined.
  - Calls check the number and types of the arguments. Calling a number is an error.
  - Function types may refer to themselves (`function f(a): return a(a)` with `d = f(q)`,
    `function q(x): return x`).
- **Numbers** (int, float) are accepted by the binary `+ - * / \ % ^` (arithmetic),
  `< <= > >= == !=` (comparison), `&& ||` (logic) and `++` (array), by the unary
  `+` `-` `!` `?` `|` `/`, by conditions (`if`, `while`, `until`,
  `c ? a ! b`, `x ?! y`, `assert`, `case:` and the clauses of loops) and by `print`. **Floats
  only:** the unary `>>` `~~` (ceiling, round to a float) and `>` (ceiling
  to an int); `<<` and `<` are floor for a float and read for an int (see files). The unary `~`
  takes both (int: bitwise not; float: round to an int). **Ints only:** the unary `*`, `&` as
  closing a handle, the binary `& | ~ << >> +> <* *>` (`& | ~` and `<< >>` have forms for strings
  too) and `exit`.
- **Functions** are accepted by `==` and `!=` (equal if they are the same function; same
  signature), by `++`, `!`, `&& ||` and conditions.
- **Strings** (`str`, `text`) are accepted by:
  - unary `+` (parse int), `++` (parse float), `-` (reverse), `|` (the length), `<` `>`
    (lower, upper case), `&` (strip), `/` (the words), `<<` (read the file), `<*` `*>` `+>` (open
    file), `?` (the time), `!` (is empty);
  - binary `*> +>` (write or append to a file) and `>>` with an int (write to a handle);
  - `+` (concatenation, also with a number), `*` with an int (repetition, `s * n` or `n * s`: 0
    gives the empty string, a negative `n` is the runtime error `negative repeat count`), `/ - \ %
    << >>` (split, remove, count, find, starts with, ends with), `/ % -` with an int (cut or pad,
    center, drop), `++` (append, pair);
  - `== != < <= > >=` (by contents; `str` by unsigned bytes, `text` by code points; chains work
    too), `x::s`, `&& ||`, conditions and `print`;
  - `s[i]`, `s[i..j]`, `s@i`, and `$` (as the left operand: a format);
  - a `str` only (not a `text`): the bit operators `& | ~` and the unary `~`.

  Both operands must have the same string type: `str` and `text` do not mix and do not convert (a
  format converts). Assignment, passing, returning and closures share the string; strings never
  change, `+` makes a new one. Strings, closures, boxes, arrays and dictionaries are reference
  counted: an object is freed when nothing refers to it any more (see 7 for the cycles that are
  not).
- **Int and float mix inside operators:** `+ - * % ^` give a float if either side is a float (the
  other side is converted), else an int. `/` always gives a float, `\` always an int. A comparison
  with a float operand is done on floats. `1 + 0.5` is 1.5, `7 / 2` is 3.5, `7 \ 2` is 3, `1 == 1.0`
  is 1.
- There is no other implicit conversion: assigning, passing or returning a float where an int is
  expected is an error, and vice versa (`x = 0` then `x = 0.5` is an error; `f(1)` and `f(1.5)`
  cannot both be called).
- The branches of `c ? a ! b` have the same type, int and float mix as in an operator; `str` and
  `text` branches must match exactly.
- **Dictionaries** are accepted by assignment, passing, returning, branches of `c ? a ! b` (both of
  the same type), `print` (not a dictionary of arrays or dictionaries of functions), as a truth value, by indexing `d[k]` and
  `d[k;w]`, by item assignment `d[k] = v`, by `delete d[k]`, by unary `$` (the number of entries), by `===`, by `for`,
  by `x::d` (is `x` a key). Nothing else (no `==`, no operators, no slices). A
  parameter used as `d[k]`, `d[k] = v` or `$d` is an array or a dictionary as the calls say (an
  array if nothing says); a str or text key, and `d[k;w]`, make it a dictionary.
- **Arrays** are accepted by assignment, passing, returning, branches of `c ? a ! b` (both of the
  same type), `print` (not an array of arrays or dictionaries of functions), as a truth value, by indexing and slicing `a[i]`
  `a[i..j]` `a[ii]`, by `delete`, by ranges `m..n`, by unary `$` and by binary `$`, an array of str, text, int or
  float by binary `/` (join), by unary `<=` and `>=` and by every scalar operator, item by item
  (section 5, operators on arrays). Unary `<=a` is a new array: the items of an array `a` of int,
  float, str or text sorted ascending (`<=3 1 2` is `1 2 3`), `>=a` descending; `a` is not changed;
  strings are compared as `<` does. `for k::<=names:` is the loop over a sorted array. Nothing else
  yet.
- Truth: `0`, `0.0` and `-0.0` are false, any other number (also NaN) is true; the empty string is
  false, any other string is true; an array is true if its length is not 0, a dictionary if it has
  entries; a function is true (only an unset function, see 8, is false: `if f`, `while f`, `!f`,
  `f && g`, `f ? a ! b`, `assert f`). Comparisons and logical operators give the int `0` or `1`.
- **Null function**, the literal `\0`: a function that is not there (the same as an unset function:
  false in a condition, calling it is `runtime error: call of an unset function`). Its type is a
  function type that comes from what is done with it: assigned to or from a function, called,
  stored in a dictionary or an array of functions; if nothing makes it a function it is a compile
  error (`f = \0` alone). It is the example of a function value in `0#:\0`.

## 3. Statements and lines
- A statement ends at the end of the line, at `;`, at a closing `)` or `}`, at `else`/`elif`, or
  at `when`, where another statement starts with a keyword
  (`if while until for break continue print exit return skip assert function case`) or with `{`.
  So `;` is needed only to separate statements on one line when the next one starts otherwise:
  `a = 1; b = 2`; `i = i + 1 if i == 2: print i` needs none.
- `;` is a statement separator, it can't be used as `skip`, one `;` may follow a statement where
  it is not actually needed e.g. after 1 in `a=1 if c: ...` i.e before keyword, or before `}` or
  at the end of a line (just giving up to the tradition, but not encouraged. A `;` at the start
  of a line or block, after another `;` or after `:` is a compile error, and so is an empty block
  `{}`, except as the whole body of a function (`function f() {}`). To do nothing write `skip`.
- A statement continues on the next line if the line ends with
  `+ - * / \ % ^ & | ~ << >> +> <* *> ? == != < <= > >= && || ?! = ,` or an `op=` form, with the `!`
  of a conditional `c ? a ! b` (any other `!` does not continue a line), or while a
  `(` is open (newlines inside parentheses are ignored; inside `{ }` they count again).
- Blank lines and comment-only lines are ignored.

## 4. Blocks
A block follows `if cond`, `elif cond`, `else`, `while cond`, `until cond`, the header of `for`,
`function name(...)`, `function(...)`, `case [expr]`, `when values`, the `else` of `case`.
Three forms:
1. **Braces** `{ ... }`; layout is free; the `{` may be on the next line. These blocks are mainly
   for usage in one line. Using them for multi-line blocks is discouraged.
2. **Indented:** (like Python) `:` at the end of the line and more-indented lines. The block ends
   when the indentation returns. Extra indentation after a line not ending in `:` and a dedent to an
   unknown column are errors.
3. **One-line:** `:` followed by statements on the same line, up to the end of the line or to the
   end of the construct around it: a closing `)`, `}` or `,`, or the `!` of `c ? a ! b` when the
   body is in its middle part. `if a: b; c` is `if a {b; c}`. `else` and `elif` may follow on the
   same line. One-line bodies nest: `if a: b; while c: d; if e: g else: h; i` is
   `if a {b; while c {d; if e {g} else {h; i}}}`. `(\(a): if a: =2*a; else: =0)(1)` and
   `apply(\x:=x*2, 5)` end the body at `)` / `,`. An indented block may follow a one-line prefix:
   `if a: while c:` + indented lines.

`{ ... }` is a statement and may stand anywhere a statement can: `a(); {b(); c()}; d()`,
`a(){b()}c(){d()}`, `if a: b(); {c()} elif d: e()`, `if a: {b} c`. In a one-line body the rest of
the line belongs to the body: in `if a: {b} c()` the `c()` is in the body, in `if a {b} c()` it is
not. `skip` is the empty statement. `else`/`elif` may be on the line after the closing `}` or after
the dedent. An `else`/`elif` belongs to the nearest `if` that can take one, also across lines.
Blocks do not create scopes.

## 5. Expressions
Precedence (priority), highest to lowest; binary operators are left-associative unless noted.

| level | operators | associativity |
|---:|---|---|
| 13 | literal v `^v` `@v` `%V` (e) \[e,…] \[e `for` …] (v=e; e `for` …) #[e:e,…] #[e:e `for` …] #{e,…} #{e `for` …} | primary |
| 12 | `f(args)` `a[i]` `a[i..j]` `d[k;w]` | |
| 11 | `+` `-` `~` `!` `?` `\|` `/` `<` `>` `<=` `>=` `<<` `>>` `<*` `*>` `+>` `&` `$` `*` `~~` `++` `::` `#:` | unary |
| 10 | `^` `$` `@` `#:` | right |
| 9 | `*` `/` `\` `%` `<<` `>>` `+>` `<*` `*>` `&` | left |
| 8 | `+` `-` `~` `\|` | left |
| 7 | `++` `//` | left |
| 6 | `<` `<=` `>` `>=` | chained |
| 5 | `==` `!=` | chained |
| 5 | `===` `::` | no chain |
| 4 | `&&` | left, short-circuit |
| 3 | `\|\|` | left, short-circuit |
| 2 | `c ? a ! b` `x ?! y` | right, short-circuit |
| 1 | `..n` `...n` `m..n` `m...n` | no chain |

- Before a value `//` is an operator of its own: the cube root of a number, the lines of a string.
- Assignments (`=`, `op=`) are statements and have no level.
- `&&` and `||` short-circuit and give 0 or 1.

- **Division and modulo are mathematical (floored).** `a / b` is float division, always a float
  (ints are converted). `a \ b` is integer division: `a \ b` is floor(a / b), it rounds toward minus
  infinity and is always an int. `a % b` has the sign of `b` (it is 0 if `b` divides `a`) and
  `|a % b| < |b|`. For ints always `a \ b * b + a % b == a`. Floats follow the same definitions (the
  identity holds for floats up to rounding: `(-7 \ 3.2) * 3.2 + -7 % 3.2` is `-7.000000000000001`).
  Division or modulo by zero (also `0.0`, `-0.0`) is a runtime error for ints and floats.
  `-9223372036854775808 \ -1` is an integer overflow (`x % -1` is 0).
- **Integer overflow:** an int result of `+`, `-`, `*`, `^` (also in `+=` and so on, and item by
  item for arrays), of `-x`, of `|x` and of `\` that does not fit into -2^63 ... 2^63-1 is the
  runtime error `integer overflow`. The bit operations and shifts (`& | ~ << >> +> <* *>`) do not
  check: they work on the 64 bits. The compiler constant `CHECK_OVERFLOW` at the top of kota.py
  (True) turns the checks off (False: the ints wrap around, a bit faster).
- **Float arithmetic** is IEEE 754 double arithmetic; too large results become `inf`/`-inf`,
  `inf - inf` is `nan`. Float comparisons are exact; a comparison with NaN is false except `!=`.
- **Power** `a ^ b`: int ^ int is an int (see integer overflow); a negative exponent is a runtime
  error. If an operand is a float the result is a float: with an integer-valued exponent any base is
  allowed (`10.0 ^ -2`, `(-2.0) ^ 3`); with a fractional exponent the base must be positive
  (otherwise a runtime error). `0.0 ^ negative` is division by zero; `x ^ 0` is 1. Unary operators
  bind tighter than `^`: `-2^2` is `(-2)^2` = 4.
- **Bit operators** `& | ~` (xor) and unary `~` (not) work on the
  64 bits as unsigned bits (`~0` is -1, `-1 & #ff` is 255). Comparisons treat ints as signed. They
  work on a `str` too (not on a `text`), byte by byte, and give a new `str`: `'abcd' & 'ABCD'`, `~s`
  (every byte inverted). The two strings have the same length, or one of them has the length 1 (its
  byte is used for all the bytes of the other), or one is an int from 0 to 255 that is one byte:
  `s | 32`, `32 | s`, `s ~ 'x'` (`s &= 'a'`, `s |= 32` too). Strings of other different lengths are
  the runtime error `strings of different lengths in a bit operation`, an int that is not a byte is
  `a byte value must be from 0 to 255`. If one of the two strings is empty the result is empty (when
  the other has the length 1) or an error (else). An int with an int is as before. They bind tighter
  than comparisons: `a & 1 == 0` is `(a & 1) == 0`; `1 | 1 + 1` is `1 | (1 + 1)`.
- **Shifts and rotates:** `x << n` left, `x >> n` logical right, `x +> n` arithmetic right (sign bit
  copied), `x <* n` rotate left, `x *> n` rotate right. For `<< >> +>` a count of 64 or more shifts
  everything out (result 0; `+>` gives 0 or -1 by the sign). A negative count shifts the other way:
  `x >> -n` is `x << n`, `x << -n` is `x >> n`, `x +> -n` is `x << n`. A rotate takes the count
  modulo 64: `x <* -n` is `x *> n`, `x *> -n` is `x <* n`.
- **Unary plus**, `+x`: a number as it is (`+x` is `x`, also `+-0.0` is `-0.0`); for a `str` or a
  `text` the int in the string (see below). `+x + 1` is `(+x) + 1`.
- **Negative and reverse**, unary `-x`: the negative of an int or a float; a `str` or a `text` in
  reverse order as a new string: `-'abc'` is `'cba'`. A `str` is reversed by bytes (UTF-8 text in a
  `str` is not kept), a `text` by characters. `-` before a number literal is part of the literal.
  The empty string stays empty. `- -s` or `-(-s)` is `s` (`--` starts a comment).
- **`<<x`** depends on the type of `x`:
  - `float`: the floor as a float: `<<2.7` is `2.0`, `<<-2.5` is `-3.0` (`inf`, `-inf` and NaN stay
    as they are);
  - `int`: `<<0` reads a line of the standard input, `<<1` a key or a character of it, `<<_1` the
    key that is waiting, any other `<<h` reads the file of the handle `h`; the result is a `str`
    (see below);
  - `str`, `text`: the content of the file of that name, a `str` (see below).
- **`>>x`**, a `float`: the ceiling as a float (`>>2.1` is `3.0`, `>>-0.5` is `-0.0`); any other
  type is an error.
- **Lower and upper case**, unary `<s` and `>s` of a `str` or a `text`: a new string of the same
  type: `>'abc'` is `'ABC'`, `<"ABC"` is `"abc"` (for a float they are the floor and the ceiling,
  an int). A `str` changes the ASCII letters only (other bytes stay); a `text` also changes the
    letters of Latin-1, Latin Extended-A, Greek and Cyrillic that have a one-character form in the
    other case and whose other case gives the letter back (the sharp s `ß` and `İ` stay; `Σ` gives
    `σ`, `ς` gives `Σ`).
  Not for functions.
- **Absolute value and length**, unary `|x`: for an int or a
  float the absolute value, of the same type (the smallest int stays as it is, `|-0.0` is `0.0`, the
  sign of NaN is cleared); for a `str` the number of bytes, for a `text` the number of characters,
  an int (0 for the empty string). `|x + 1` is `(|x) + 1`, `|(a - b)` needs the parentheses. Not for
  functions.
- **Prime test**, unary `::n`: for an int `n` the int 1 if `n` is a prime number, else 0
  (`::-3`, `::0`, `::1` are 0, `::2` is 1). There is no power operator `**`; the power is `a^2`.
- **Scatter (spread)**, `*a`, gives the items of `a` in a list:
  - in a call of a function with a rest parameter: in the place of the rest (see 7);
  - in a call of another function, or of a library function with one number of parameters:
    `f(*a)`, `f(1,*a,4)`, `\71(*1582 10 15)`. Only one `*` in such a call; `a` is an array and gives
    as many items as the other arguments leave, else runtime error;
  - in `[...]`: `[0,*a,*b]` joins (`[*s]` is also the array of the items of a set); in `#{...}`;
  - in a multiple assignment (see there).
  `*a` anywhere else is a compile error.
- **Blanks** (for words, strip and the number in a string): in a `str` the bytes `^09` ... `^0d`
  (tab, newline, vertical tab, form feed, cr) and `^20` (space); in a `text` these and also U+0085,
  U+00A0, U+1680, U+2000 ... U+200A, U+2028, U+2029, U+202F, U+205F, U+3000.
- **Words**, unary `/s` of a `str` or a `text` (for a number `/x` is the square root): the array of
  its words, of the same type: `/'a bb ^n^rccc^t    d'` is `['a','bb','ccc','d']`. Words are
  separated by one or more blanks (other control characters belong to the words); a string without
  words (also the empty one) gives the empty array.
- **Strip**, unary `&s` of a `str` or a `text`: `s` without the
  blanks at both ends, a new string of the same type: `&'  a b^n'` is `'a b'`.
- **Split and join**, binary `/` with a string on both sides, or an array on the left and a string
  on the right (for numbers `/` is the division): as in Python. `s / sep` splits the string at the
  separator: `"a, b, ccc, dd" / ", "` is `["a","b","ccc","dd"]`; `array / sep` joins the items, with
  the separator between them: `['a','bb','c'] / ','` is `'a,bb,c'`. The items of the array are
  strings of the type of the separator (an array of `str` with a `str`, an array of `text` with a
  `text`), or ints or floats, which are converted as `print` shows them (`1 2 3 / '+'` is `'1+2+3'`,
  any separator type); a split gives an array of the type of the string. `str` and `text` do not
  mix. Details of a split: the separator may be longer than one character; the pieces between the
  separators stay when they are empty (`'a,,b' / ','` has 3 pieces, `',' / ','` has 2); the empty
  string has one piece, an empty one (`'' / ','` is `['']`); the search goes from left to right and
  the separators do not overlap (`'aaa' / 'aa'` is `['', 'a']`). The empty separator joins without
  anything between the items (`['a','b'] / ''` is `'ab'`) and splits into characters (`'abc' / ''`
  is `['a','b','c']`, the empty string gives an empty array). The join of an empty array is the
  empty string. `/=` cannot be used (the result has another type).
- **Replace:** `s / a / b` is `s` with every `a` replaced by `b`, from the left, without overlap (an
  empty `a`: `b` goes between the characters): `'banana'/'an'/'-'` is `'b--a'`. More pairs are a
  longer chain, one pair at a time: `'ab'/'a'/'b'/'b'/'c'` is `'cc'`. Written as one expression (`s`,
  `a`, `b` all `str` or all `text`) it is done in one pass, with no array of pieces.
- **Remove, count, find, starts with, ends with**, binary operators with a `str` or a `text` on both
  sides (the same type; for numbers `- \ % << >>` are as before):
  - `s1 - s2`: `s1` without all the characters that are in `s2` (`'hello world' - 'lo'` is
    `'he wrd'`).
  - `s1 \ s2`: how many times `s2` is in `s1`, not overlapping (`'aaaa' \ 'aa'` is 2; an empty `s2`
    is the length of `s1` plus 1).
  - `s1 % s2`: the position of the first `s2` in `s1` (bytes in a `str`, characters in a `text`), -1
    if there is none; 0 for an empty `s2`.
  - `s1 << s2`, `s1 >> s2`: 1 if `s1` starts / ends with `s2`, else 0 (always 1 for an empty `s2`).
  They are item by item for an array on either side, as the other operators (section 5).
- **Cut and pad, center, drop**, binary operators with a `str` or a `text` `s` on the left and an
  int `i` on the right; the result has the type of `s`. Lengths are bytes of a `str`, characters of
  a `text`; the blank is the space.
  - `s / i`: the first `i` characters of `s`, the last `-i` if `i < 0`. A shorter `s` is filled with
    blanks to the length `|i`: at the end, or at the front if `i < 0`. `'abc' / 2` is `'ab'`,
    `'abc' / _2` is `'bc'`, `'abc' / 5` is `'abc  '`, `'abc' / _5` is `'  abc'`, `s / 0` is empty.
  - `s % i`: `s` centered in `i` characters; of an odd number of blanks the extra one is at the end
    (`'ab' % 5` is `' ab  '`). If `i <= |s`, also for a negative `i`, the result is `s`.
  - `s - i`: `s` without its first `i` characters, without the last `-i` if `i < 0`; empty if
    nothing is left (`'hello' - 2` is `'llo'`, `'hello' - _2` is `'hel'`). They are item by item for
    an array on either side (`['ab','c'] / 3`, `'abc' - 1 2`), and `/=`, `%=`, `-=` can be used.
    Write a negative literal as `s - _1`: `--` starts a comment.
- **Number and string**, `s + n` and `n + s` (`s` a `str` or a `text`, `n` an int or a float): the
  number is converted as `print` shows it (`5`, `2.5`, `0.3`), in the type of `s`, and put at the
  end / at the front: `'x' + 5` is `'x5'`, `2.5 + "y"` is `"2.5y"`. Two strings are concatenated as
  before.
- **Append and pair**, binary `a ++ b` (like `,` in J): `b` an array of the type of `a`: the items
  of `a`, then the items of `b` (`1 2 ++ 3 4` is `1 2 3 4`); `b` an item of the type of the items of
  `a`: `a` and the item at the end (`1 2 ++ 3` is `1 2 3`); `a` an item and `b` an array: the item
  at the front (`0 ++ 1 2` is `0 1 2`). `a` and `b` both items: an array of the two (`1 ++ 2` is
  `1 2`), so `0 ++ 1 ++ a` is `(0 ++ 1) ++ a`; the items have exactly the same type (an int is not
  turned into a float, a `str` and a `text` do not mix); one exception: a number joined with a `str`
  or a `text` (a pair of a string and a number, an array of strings and a number) is turned into a
  string first, as `s + n` does (`['a'] ++ 5` is `['a','5']`, `5 ++ ['a']` is `['5','a']`, `'ab' ++ 5` is
  `['ab','5']`); a new array, `a` and `b` are not changed.
  `++` is looser than `+` `-`, left to right: `a ++ 1 + 1` is
  `a ++ 2`, `a ++ 2 * 3` is `a ++ 6`, `a + 1 ++ 5` is `(a + 1) ++ 5`. `a ++= x` is `a = a ++ x`
  (`x ++= a` for an item `x` is a type error:
  the result is an array); it appends to the array of the variable when nobody else holds it (a
  shared array is copied first, as for `a[i] = v`). `++` is one token: `2++3` is an error, write
  `2 + +3`.
- **Remove**, binary `a // x`, for an array or a set `a`: `x` an item: `a` without every item equal
  to `x`; `x` an array (for a set `a`: a set): `a` without every item that is in `x`
  (`5 7 9 7 // 7` is `5 9`, `5 7 9 7 // 5 9` is `7 7`). The order stays, items are compared as `::`
  compares, and it is no error if there is nothing to remove. A new value; `a //= x` is
  `a = a // x`. It has the level of `++`, left to right (`a // x+1` removes `x+1`). Not for arrays of
  arrays or dictionaries yet, not for strings (their characters are removed by `-`). `//` is one
  token; before a value it is the unary `//` (cube root, lines), and `a / /x` needs the blank.
- **Date and timestamp components**, `d@k` with an int `d`: for a date (`0 ... 5_373_484`) `k` is
  `1` year, `2` month, `3` day of the month, `_3` day of the year, `7` day of the week (1 Monday ...
  7 Sunday). For a timestamp `k` may also be `4` hour, `5` minute, `6` second, `_6` seconds of day
  (`d % 1_000_000` gives microseconds). An array of ints `k` gives the array of the components:
  `2026.10.29@1 2 3 _3 7` is `2026 10 29 302 4`. Another `k`, or a `d` that is neither a date nor a
  timestamp, is the runtime error `bad date or date component in '@'`. `d` is one int (not an array).
- **Code of a character**, binary `s@i` (the reverse of the format `c`): `s` a `str` or a `text`,
  `i` an int, the position in `s` (bytes in a `str`, code points in a `text`; a negative `i` counts
  from the end, as in `s[i]`); the result is the code, an int: `'a'@0` is `97`, `'é'@0` is `195`
  (the first byte), `"é"@0` is `233`. `i` an array of ints (`s@ii`): the array of the codes, in the
  order of `ii`: `'abc'@2 0` is `99 97`. A position outside `s` is the runtime error
  `string index out of range`. `@` has the level of `^` and `$`, right to left: `s@i + 1` is
  `(s@i) + 1`, `s@i^2` is `s@(i^2)`. The left operand is one string (not an array of strings, no
  item by item). After an operand `@` is this operator, in front of a name `@name` is the variable
  of an enclosing function.
- **Operators on arrays**, as in APL and J: a scalar operator with an array operand is made for
  every item and gives a new array. `a + 1`, `1 + a` and `a + b` (two arrays of the same length) are
  arrays; the same for `- * / \ % ^ & | ~ << >> +> <* *> == != < <= > >=` (comparisons give arrays
  of 0 and 1) and for the unary `+ - ~ / | ? << >> :: ++ ~~ & <` (`-a`, `|a`, `::a`: the prime test
  of every item, `<<a`...) and `>a` (the ceiling of every item), `<a` (read every file), `<*a` `*>a`
  `+>a` (open every file). The item types combine as for scalars: `a + 0.5` of an int array is a
  float array, `w + '!'` of an array of str is an array of str (`w * 2`, `-w`, `|w`, `w == 'bb'`
  too). Arrays of different lengths are the runtime error
  `arrays of different lengths in an operation`; an empty array gives an empty array. `a op= x` is
  `a = a op x`: the result must have the type of `a` (`a += 1` for ints, not for `a += 0.5`). Not
  item by item: `!a`, `&&`, `||`, `c ? x ! y` (they use the truth of the whole array), unary and
  binary `$` and `===`, the join `array / sep`, the split `s / sep` and the words `/s` (a str on the
  right of `/`, or an array of ints, floats or strings with a str on the right, is a split or a
  join). A comparison chain `a < b <= c` is for scalars only. Operands of unknown type (a parameter
  of a function) are decided by the calls: `function f(x): return x * 2` works for ints, floats and
  arrays.
- **Read a file**, unary `<<s` of a `str` or a `text`, a
  file name: the `str` of all the bytes of the file, without any decoding or conversion (CRLF
  stays); an empty file gives the empty string. The name is relative to the current directory, at
  most 1000 characters; an empty name, a missing or unreadable file (also a directory) is the
  runtime error `cannot read the file`. `/<<'f.txt'` are the words of a file.
- **Write and append**, binary `s *> name` and `s +> name`: `s` (a `str`, or a `text`, written as
  UTF-8) is written to the file `name` (`str` or `text`): `*>` replaces the file, `+>` adds at its
  end; both make a missing file. The result is the number of bytes written, an int. Failure:
  `runtime error: cannot write the file`.
  These operators bind tighter than `+`: `s + '^n' +> f` is `s + ('^n' +> f)`, which writes only
  the newline. Write `(s + '^n') +> f`.
- **Handles.** Unary `<*name` opens a file for reading, `*>name` for writing (an existing file is
  emptied), `+>name` for appending; the result is a handle, an int. For a handle `h`:
  - `<<h` reads the file from where the reading is to the end, to a `str` (all of it the first time,
    then empty);
  - `s >> h` writes `s` (`str` or `text`, as above), the result is the number of bytes written;
  - `&h` closes the file; it has no value.
  A handle that is not open, or is open for the other direction, is `runtime error: bad file
  handle`. Handles of closed files are never given out again. At most 256 files can be open at once
  (`runtime error: too many open files`). Files still open at the end are closed by the system.
- **Standard input**, `<<i` of an int `i` (any int expression; a file handle is never 0 or 1):
  - `<<0` reads a line: the next line as a `str`, with its newline (cr lf is given as
    `^n`; the last line may have none); the empty string at the end of the input, so an empty line
    (`'^n'`) differs from the end. `&<<0` is the line without the newline. The bytes are not
    converted: input typed in a console is in the console's code page.
  - `<<1` reads a key, as a `str`. If the input is a console, it waits for one, with no Enter and no
    echo. A character key gives its character in UTF-8 (one byte for ASCII; Enter is `^r`, Esc
    `^1b`, Backspace `^08`, Ctrl+A is `^01`). A key without a character gives its name: `'up'`
    `'down'` `'left'` `'right'` `'home'` `'end'` `'pgup'` `'pgdn'` `'ins'` `'del'` `'f1'` ...
    `'f12'`; other such keys (Shift, Ctrl, Alt, CapsLock ...) are not seen. If the input is not a
    console, it reads the next byte; the empty string at the end of the input.
  - `<<_1` does not wait: it gives the key that `<<1` would give now, and the key stays; the empty
    string if no key is waiting, and always if the input is not a console. So `if <<_1: k = <<1`
    takes a key only if there is one.
  - Examples: `!!':',<<1,':'` -- prints ':', waits for a key, prints the key, prints ':'.
    `p=''; until c=='^r' {c = <<1; p+=c}` -- reads a password. Pressing ^c aborts the program.
- **Round, floor, ceiling.** Result a float (the same type as `x`): `~~x` round, `<<x` floor,
  `>>x` ceiling of a float. Result an int: `~x` round, `<x` floor, `>x` ceiling of a float. Round:
  the nearest whole number, a tie goes to the even one (`~~2.5` is `2.0`, `~~3.5` is `4.0`, `~~-2.5`
  is `-2.0`, `~~-0.5` is `-0.0`, `~2.5` is `2`); `inf`, `-inf` and NaN stay as they are for the
  float forms. For an int result a nan, an inf or a number outside of -2^63 ... 2^63-1 is the
  runtime error `the float does not fit into an int`. All of them except `~x` (the bitwise not of an
  int) are errors for an int operand. `~~` is one token: `~ ~x` is two nots. An operand of `~` that
  nothing else decides is an int.
- **Lines**, unary `//s` of a `str` or a `text`: the array of its lines, of the same type:
  `//'a^nb^r^n'` is `['a','b']`. A line ends with `^n`; a `^r` before it (or at the end of the
  string) is removed, another `^r` stays. A final `^n` does not begin another line; empty lines are
  kept (`//'a^n^n'` is `['a','']`), the empty string has no lines.
- **Cube root**, unary `//x` of an int or a float, always a float: `//8` is `2.0`, `//_8` is `_2.0`.
- **Square root**, unary `/x`, also `√x` (`/s` of a string are the
  words): the square root of an int or a float, always a float: `/4` is `2.0`, `/2` is
  `1.4142135623731`. `/-0.0` is `-0.0`, NaN stays NaN, a negative number is a runtime error.
- **Number as a float:** `++n` is the int `n` as a float, `++x` is the float `x` as it is; with
  `CHECK_OVERFLOW` an int that a float cannot keep exactly (it needs more than 53 bits: above 2^53
  in size, unless it is a multiple of a power of 2) is the runtime error
  `the int is not exact as a float`.
- **Number in a string (parse int/float):** `+s` is the int, `++s` is the float in a `str` or a
  `text` (`+'42'` is 42, `+" -1_000 "` is -1000, `++'2.5e-3'` is `0.0025`). Accepted: blanks at
  both ends, an optional sign `+` `-` `_` (`_` is the minus sign, as in a literal), decimal digits
  (ASCII only) with a single `_` between two digits; for `++s` also `.` and digits (digits are
  required on both sides of the dot) and an exponent `e` or `E`, an optional sign and digits (`/'7'`
  is 7.0). For `+s` the digits may also be written as in a program, after the sign: hexadecimal
  `#hhh`, `0xhhh`, `0Xhhh` and binary `2#bbb` (base 2 only), with a single `_` between two digits,
  of up to 64 bits (the bit pattern is the int: `+'#ffffffffffffffff'` is -1, `+'-#ff'` is -255).
  Anything else, an empty string, a number that does not fit into an int (`+'9223372036854775808'`)
  or that is too large for a float (`++'1e999'`) is the runtime error
  `runtime error: bad number in a string`. The result of `++s` is the nearest float when the digits
  make a whole number below 2^53 and the exponent is within 22 (`3.14`, `1.5e10`, `0.000125`);
  otherwise it may differ from the literal in the last digit (at most 18 digits are used).
- **Strings: character and slice.** `s[i]` is the character number `i` of a str or a text (the first
  is 0, a negative `i` counts from the end: `s[-1]` is the last) as a string of one character of the
  same type (a byte for `str`, a code point for `text`); an `i` outside the string is the runtime
  error `string index out of range` (removed with `CHECK_BOUNDS = False`). A character or a
  slice of a string cannot be assigned with `[]` (`s[0] = 'x'` is a compile error). `s[ii]`
  with an array of ints `ii` is the string of the picked characters (`'hello'[4 0 0]` is `ohh`); an
  empty `ii` gives the empty string. Slices: see the next item.
- **Changing a string:** `s@i` reads a code, and these write codes into a `str` or a `text` that
  is in a variable. Its length does not change.
  - `s@i = n` sets the code at `i` (negative: from the end); `s@i += n` and the other `op=` work.
  - `s@ii = nn` sets the codes at the indexes `ii` to the array `nn` of the same length, or all of
    them to one int: `s@2 3 = #61 #62`, `s@(p..p+4) = 0`.
  - `s@p = t` writes the string `t` (of the same type) from position `p`; it must fit:
    `code@p = #'deadbeef'`.
  - A code is from 0 to 255 in a `str`, to `#10ffff` in a `text`. A code or an index outside is a
    runtime error.
  - A string is still a value: after `t = s`, changing `s` leaves `t` as it was.
  - `s += t` appends in place when only `s` holds the string, keeping spare room, so building a
    long string in a loop is fast.
- **Slices**, `a[i..j]`, `a[i...j]`, `a[i:j]` of an array, a str or a text give a new array or
  string of the same type. `a[i..j]` and `a[i:j]` are from `i` up to `j`, `j` not included;
  `a[i...j]` includes `j`; `a[i..]` `a[i:]` `a[i...]` go to the end; `a[..j]` `a[:j]` start at the
  beginning; `a[..]` and `a[:]` are all of it (`a[...j]` and `a[...]` are errors: use `..`;
  `a[i...]` is allowed and the compiler warns that `a[i..]` is the same). Inside `[]` the dots (or
  `:`) are a notation of the bounds, not an operator. As in Python, negative bounds count from the
  end (`a[0...-1]` is all of `a`), bounds outside are cut to it, and a slice with nothing left is
  empty (no error): `'hello'[1..3]` is `el`, `'abc'[1..10]` is `bc`, `'abc'[2..1]` is empty. The
  bounds are ints. A slice of an array is a target of an assignment, `a[i..j] = v`, with the same
  bounds, but they are checked: negative counts from the end and a bound outside of the array is the
  runtime error `slice out of range` (`a[i..j]` with `j` below `i` is empty). `v` is an array of the
  same type with exactly as many items as the slice (else `the assigned array has a different length
  than the slice or the index array`), or one value of the type of the items that is set into every
  item of the slice (`a[3:6] = 1`, `a[:] = 0`, `a[5..] = 5`). The value is computed before the slice
  is assigned: `a[3..10] = a[5..12]` and `a[5..12] = a[3..10]` work. `a[i..j] op= v` is
  `a[i..j] = a[i..j] op v`: the bounds are computed once, `v` is one value or an array with as many
  items as the slice (also an array of indexes: `a[ii] op= v`). A float array takes floats only
  (`f[1..2] = 0` is an error). `op=` on a slice is not supported yet. A chain stores the one value
  into every target, the last first: `a[:] = b[..] = 8` sets all items of both arrays, which can
  have different lengths. Practical hint: `[:]` and `[..]` are useful for assignment; use `:` inside
  `[]`, `..` in `for` header.
- **Index arrays**, `a[ii]` with an array of ints `ii` (`a[3 4 _1]`, `a[x]`): a new array of the
  items the indexes name, in the order of `ii`; an index can repeat; negative counts from the end; a
  bad one is `array index out of range`. The index is an array if its type is an array, an item if
  it is an int. `a[ii] = v` sets those items: `v` is an array with one item for each index, or one
  value for all of them; if an index repeats, the last one wins (`a[1 1] = 5 6` sets `a[1]` to 6).
- **Ranges in expressions**, `..n` is the array `0 ... n-1`, `...n` is `1 ... n`, `m..n` is
  `m ... n-1`, `m...n` is `m ... n` (arrays of ints, the lowest level of the precedence:
  `c ? a ! b .. n` is `(c ? a ! b) .. n`, `..n + 1` is `..(n + 1)`; use parentheses otherwise).
  `m..n` with `n` not above `m` is the empty array; the end is required: `m..` is an error outside
  of `[]` and `for`. A range is an ordinary int array: `a[(1..4)]` is an index array.
- **Indexing**, `a[i]`: the item number `i` of the array `a` (the first is 0), both are any
  expressions, `i` is an int. A negative index counts from the end: `a[-1]` is the last item,
  `a[-2]` the one before it. An index that is not in `-n ... n-1` (`n` is the length) is the runtime
  error `array index out of range`; the compiler constant `CHECK_BOUNDS` at the top of kota.py (True
  by default) set to False removes the check (faster; a bad index then reads or writes other
  memory). The item of an array of `str`, `text` or functions is shared with the array. An item is
  like a variable: `a[i] = v` assigns it (see 6), also `a[i] op= v`, `a[i] = b[j] = v` (a chain of
  variables and items in any order, `x = a[0] = y = 1`) and a multiple assignment
  `a[1],a[2],x = 7,8,9`; the value has the type of the items.
- **List comprehension**, `[e for header]` and `[e for header clauses]`: a new array with the value
  of the expression `e` for every step of a loop. The clauses after the header are `if c` (only the
  steps for which `c` is true), `while c` (the loop ends at the first step for which `c` is false)
  and `until c` (the loop ends after the first step for which `c` is true, that step is included);
  at most one of each; the `if` and `while` are tested in the order of the text before `e`, the
  `until` after it. The header is the one of the `for` statement, but the loop must have an end:
  `[-x for x::a]`, `[x * x for x=1...10]`, `[i + x for i,x::a]`, `[x for x=:n if x % 2]`. The loop
  variables are local to the comprehension: they exist only in `e` and `c` and do not change the
  variables around it. `e` is any value (not an array): the items of the array have its type, so the
  result of a loop without steps is the empty array of that type. The end bound and the array of the
  header are computed once, before the loop. Not supported: a second `for`.
- **Fold**, `(v=start; e for header clauses)`: the same as `v = start` and then
  `for header clauses: v = e`; the value is `v`. `v` is local to the fold (a variable of the same
  name around it is not changed, `start` is read outside) and has the type of `start`: the sum of an
  array is `(s=0; s+x for x::a)`, the product of `1...n` is `(p=1; p*i for i=1...n)`. The clauses
  are the ones of the comprehension (`(s=0; s+x for x::a if x % 2)`, the first `x` above 50:
  `(r=0; x for x=1...100 until x > 50)` keeps the last one). The loop must have an end, as for a
  comprehension. In the arguments of a call a fold needs its own parentheses:
  `f((s=0; s+x for x::a))`.
- **Dictionary literal**, `#[k:v,k:v,...]`: a new dictionary; at least one pair; the keys are ints,
  strs or texts of one type, the values are of one type (ints and floats do not mix: `#[1:1, 2:2.5]`
  is an error). The keys and values are computed from left to
  right (the key of a pair, then its value); a key that is repeated keeps its first place and gets
  the later value. A one-line function as a value ends at the `,` or the `]`:
  `#[1:\x:=x*2, 2:\x:=x*3]`.
- **Dictionary item**, `d[k]`: the value of the key `k`; a key that is not in the dictionary is the
  runtime error `key not found in the dictionary`. `d[k;w]`: the value of the key `k`, or `w` (of
  the type of the values) when there is no such key; `w` is always computed. `d[k] = v` adds the key
  or changes its value (the key keeps its place in the order); also `d[k] op= v`, chains and
  multiple assignment as for array items (see 6). `d[k;w] op= v` is `d[k] = d[k;w] op v` (`k` and
  `w` are computed once); `d[k;w] = v` is an error. A comma inside the brackets of an index is an
  error (kept free for several indexes). As for arrays `d` must be a variable in an assignment. A
  dictionary is printed as `k:v k:v`: the entries in order, separated by blanks, strings without
  quotes.
- **Dictionary comprehension**, `#[k:v for header clauses]`: a dictionary of the pairs `k:v` of the
  steps of the loop; the header and the clauses (`if`, `while`, `until`) are those of a list
  comprehension (see above); a key that comes again keeps its place and gets the later value;
  without any pair the result is an empty dictionary, of the types of `k` and `v`. A function
  literal as `v` needs parentheses: `#[i:(\x:=x*2) for i=1...3]`.
- **Empty dictionary**, `k#:v` (level 10, right to left: `0#:0#:0` is `0#:(0#:0)`): the operands
  only give the types of the keys and of the values, they are not computed, and the result is an
  EMPTY dictionary. The key is `0` (int), `''` (str) or `""` (text), the value is `0`, `0.0`, `''`,
  `""` or `\0` (a function: its type comes from what is stored in the dictionary or called); for
  arrays, dictionaries and sets as values it is `0$x`, `[x]`, `k#:v` or `#:x` of such examples
  (`''#:0$0` is `[str][]int`, `''#:0$[0$0]` `[str][][]int`, `''#:0#:''` `[str][int]str`):
  `0#:0.0` is `[int]float`, `''#:""` is `[str]text`, `0#:\0` has functions as values. Any other
  operand (`1#:2`, a variable, another array, a function literal) is a compile error.
- **Empty set**, unary `#:x`: `#:0` is an empty `{}int`, `#:0.0` `{}float`, `#:''` `{}str`, `#:""`
  `{}text`. Any other operand is a compile error. (`#{}` is an empty set whose type comes from what
  is done with it.)
- **Nested values:** the items of an array and the values of a dictionary can be arrays and
  dictionaries, to any depth. Types stay static: all items of one array have one type, so
  `[1,[2]]` is an error. Everything is a value: a change of `b` after `b = a` does not change `a`,
  at any depth.
  - **Empty:** `0$[0$0]` is an empty `[][]int`, `0$(''#:0)` an empty array of dictionaries.
    (`0$(0$0)` is `0$0`: `$` keeps the rank of an array, see below.)
  - **`$`** counts and repeats the items at the same rank: `3$r` with `r = [1 2,3 4]` is
    `[1 2,3 4,1 2]`; a dictionary is one value (`2$d` is an array of two).
  - **`++`:** the depth decides: `m ++ row` and `row ++ m` add one item, `m ++ m` appends the
    items. `m ++= row` appends a row.
  - **Operators** go item by item at every depth: `m+1` is `[m[0]+1, m[1]+1, ...]`, and again
    inside. `m+v` with a flat `v` adds `v[i]` to the row `i`; different lengths are a runtime error.
    `===` compares at every depth.
  - **Changing:** `m[i][j] = v`, `op=`, `++=`, `delete m[i][j]`, `d[k][i] = v`, `d[k][k2] = v`,
    slices at the end (`m[i][a..b] = v`). The outer items must exist: nothing is created (a missing
    key is `key not found in the dictionary`). `d[k] ++= x` appends in place.
  - **`print`:** a row on a line; one more newline for each level (depth 3: an empty line between
    the blocks). A dictionary of arrays or dictionaries prints one `k:value` after another the same
    way: `#['a':1 2,'b':3 4]` is the lines `a:1 2` and `b:3 4`. `\30` gives the source form.
  - **Not implemented yet:** `x::m` and `<=m` `>=m` on arrays of arrays or dictionaries, join of
    nested arrays, a slice before the last index of a target (`m[0..1][0] = v`), `m[i,j]`.
- **Membership**, `x::c` (the level of `==`, not chained): 1 if `x` is an item of the array `c`
  (compared as `==` compares: floats as numbers, strs and texts by contents, functions by identity),
  a substring of the str or text `c` (of the same kind; the empty string is in every string), a key
  of the dictionary `c`; else 0. `x` must have the type of the items, of the string or of the keys
  (no mixing of ints and floats); there is no lifting over arrays. `∈` is the same operator. In the
  bounds of a `for` (outside of brackets) `::` after the first bound is the end of the range, as in
  `for i=m::`. A negation is written `!(x::c)`.
- **Sets** (`s`, `t` sets, `e` an item):
  - `s ++ e` with `e` added, `s // e` without it (no error if it is not there);
  - `s ++ t` and `s | t` union, `s & t` intersection, `s // t` difference, `s ~ t` symmetric
    difference;
  - `++=` `//=` `|=` `&=` `~=` change the variable (`++=` and `//=` take an item or a set);
  - `-` is not defined for sets;
  - `e::s` is `e` in the set, `t::s` is `t` a subset of `s`, `s === t` the same items (in any order);
  - `$s` the number of items, `<=s` `>=s` the sorted array of the items;
  - `for e::s`, `for i,e::s` (`i` counts from 0): the loop goes over the items that the set had at
    its start;
  - `/s[..]`, `/s[:]` or `/s[]` removes everything (also of an array or a dictionary);
  - `print` gives the items separated by blanks, `\30` the form `#{1,2}` (an empty set is
    written with the type of its items: `#:0`, `#:0.0`, `#:''`, `#:""`).
  - A set has no indexes; `==` and `+` are not defined.
  - **Comprehension:** `#{e for header clauses}`, as a list comprehension: the set of the values of
    `e` (`#{x%3 for x=..10 if x>0}`).
- **Sorted array**, unary `<=a` `>=a`: returns sorted array, also applied to dictionaries and returns
  sorted keys (in loop `for k,v::<=d` it returns pairs key-value with sorted keys).
- **Shape**, unary `$a`: for an array the number of items, an int (`$1 1` is 2, `$(0$0)` is 0), for
  a dictionary the number of entries (`$#[1:2, 3:4]` is 2); the name is `shape` because later arrays
  may have more dimensions. It is not defined for scalars (a number, a str, a text and a function
  are scalars; compile error), use `|s` for the length of a string. Like all unary operators it
  binds tightest: `$a$b` is `($a)$b`, `b` reshaped to the shape of `a`.
- **Reshape**, binary `n$x`: a new array of `n` items, `n` is an int. If `x` is one value (number,
  str, text, function) it is repeated `n` times: `4$2` is `2 2 2 2`, `1$2` is the array of one item
  `2`, `0$2`, `0$0` and `0$999` are the empty array of ints, `2$"xx"` is two items of text, `0$'a'`
  is an empty array of str. If `x` is an array, the result takes its items from the beginning, and
  goes round again if `n` is larger: `2$1 2 3` is `1 2`, `4$1 2 3` is `1 2 3 1`, `5$8 9` is
  `8 9 8 9 8`. The items of an object type are shared with `x` (the result is a new array). A
  negative `n` is the runtime error `bad array size`, an empty array `x` with `n > 0` is
  `an empty array cannot be extended`. `$` has the level of `^` and groups to the right: `2$3$4` is
  `2$(3$4)`, `3$2^3` is `3$8`, `$(2$1) * 5`; `n$x$y` is `n$(x$y)`.
- **Random numbers**, unary `?x`: for an int `n > 1`, `?n` is an int in `0 ... n-1`; `?0` is the
  next raw 64 bits as an int; for an int `m < 0`, `?m` sets the state of the generator to `-m` and
  gives 0; for a float `x > 0.0`, `?x` is a float in `[0, x)`. `?1` is the current time (below).
  `?0.0`, a negative float and NaN are runtime errors. `?x` has the type of `x`; the operand may be
  any int, float, str or text expression.
- **Time**, `?1`: the timestamp of the current UTC time (not local): for elapsed times, which do not
  jump with the daylight saving time. The local time is `\70(2)`.
  `?'format'` and `?"format"`: the current local time as a `str` or as a `text`,
  made by the format. A format code is a letter and a digit; any other character, also an unknown
  code such as `y3`, is copied as it is (a `str` format: byte by byte, also bytes that are not
  UTF-8).
  The same codes format a date or a timestamp with `'@...'$x` (`y4` of a year below 0 starts with `_`:
  `_4712`; `y2` has no sign).

  | code | result |
  |---|---|
  | `y2` `y4` | year, last two digits (00...99) / four digits |
  | `m1` `m2` | month 1...12 / 01...12 |
  | `d1` `d2` | day 1...31 / 01...31 |
  | `H1` `H2` | hour 0...23 / 00...23 |
  | `M1` `M2` | minute 0...59 / 00...59 |
  | `S1` `S2` | second 0...59 / 00...59 |
  | `F1` `F2` `F3` | fraction of a second: tenths 0...9, hundredths 00...99, thousandths 000...999 |
  | `w1` `w2` `w3` | weekday: 1...7 (Monday is 1) / `Mo`...`Su` / `Mon`...`Sun` |

  `?'Now: y4/m2/d2 H2:M2:S2.F3'` is `Now: 2026/11/26 23:35:58.296`. The result has at most 64
  characters (a code that does not fit ends it); an empty result is the empty string.
- **Format:** a `str` or a `text` as the left operand of binary `$` formats the value on the right
  (the type `c` makes a character of an int, see below): `'08.2f'$x`, `"6d"$n`, `',d'$1234567` (the
  format is applied to ONE value; `$` has the level of `^` and groups to the right, so `'d'$3 + 1`
  is `('d'$3) + 1`, a type error; the calling form `fmt(x)` of 8.5 to 9.0 does not exist any more: a
  str or a text is not a function). If the type of the left operand is not known yet (a parameter of
  a function) it is an int (reshape), unless something shows that it is a str or a text. The result
  has the type of the format (a `str` format gives a `str`, a `text` format a `text`; an empty
  result is the empty string). The format is `[0][width][,|_][.precision][type]`:
  - **The empty format converts:** `''$x` is `x` as a `str`, `""$x` is `x` as a `text`. A number is
    written as `print` shows it (`''$42` is `'42'`, `''$_5` is `'-5'`, `""$3.0` is `"3.0"`); a `text`
    becomes its UTF-8 bytes (`''$t`), a `str` is decoded (`""$s`), a string of the format's own type
    stays as it is. A date or a timestamp is an int here: `''$2026.12.26` is `'2461401'`.
  - **Blanks** at the start and at the end of a format are copied to the result: `' d  '$10` is
    `' 10  '`, `' '$s` is `s` with a blank in front. They are outside the width. (The format `c` of
    an array of codes takes none.)
  - **Texts** `<...>`: a text between `<` and `>` goes to the result as it is, without the brackets:
    `'<total: >5d<% >'$42` is `'total:    42% '`, `'<n = >'$5` is `'n = 5'`. In the format of a number
    or a string the texts (and blanks) stand only at the ends; in a date format (`'@...'`, `?'...'`)
    anywhere, and no codes are read in them: `'<Today: >@y2/m2/d2< (ok)>'$d`. A text cannot contain
    `<` or `>`. A literal format of `$` with an unpaired `<` or `>` is a compile error.
  - **`'@'`** (nothing after `@`) is the short form of a date `y4.m2.d2` and of a timestamp
    `y4.m2.d2 H2:M2:S2`: `'@'$d` is `'2026.12.26'`, `"@"$t` is `"2026.12.26 03:04:05"`.
  - `0`: fill with zeros after the sign instead of blanks (numbers only). With a separator (below) the
    zeros are digits of the groups: `'08_x'$255` is `000_00ff`, `'09_x'$255` is `0000_00ff`,
    `'010_d'$255` is `00_000_255`, `'012_.2f'$1234.5` is `0_001_234.50`; the width counts the separators
    too, and the result never starts with a separator (so it can be one character longer than the width).
  - `width` (at most 2000): the least number of characters; numbers are aligned right, strings left
    (a `str` counts bytes, a `text` counts characters).
  - `,` or `_`: that character between groups of digits: for `d` (and floats) groups of three digits
    of the integer part, counted from the right; for `x`, `X` and `b` groups of four; in the
    fraction of a float (types `f`, `e`, `g` and no type) groups of three digits counted from the
    point to the right (`',d'$1234567` is `1,234,567`, `'_d'$1234567` is `1_234_567`,
    `'_x'$1234567890` is `4996_02d2`, `'_b'$173` is `1010_1101`, `'_.5f'$1234.56789` is
    `1_234.567_89`, `'_.6e'$1234.5678` is `1.234_568e+03`). Not for `s`.
  - `.precision` (at most 99): for `f` and `e` the digits after the point, for `g` and no type the
    significant digits, for `s` the number of characters kept (the first ones). Not for an int with
    `d u x X b`.
  - `type`: for an int `d` (signed decimal, the default), `u` (unsigned decimal), `x` (hexadecimal,
    small letters), `X` (capital letters), `b` (binary); `u x X b` show the 64 bits of the int as an
    unsigned number, 0 ... 2^64-1, so they have no sign (`'u'$_1` is `18446744073709551615`,
    `'x'$_1` is `ffffffffffffffff`, `'x'$#9876_5432_10AB_CDEF` is `9876543210abcdef`, `'016x'$255` is
    `00000000000000ff`); for a float `f` (default precision 6), `e` (`1.234568e+04`, default 6),
    `g` (default 15; `1e+20` or `0.5`, no trailing zeros) or no type (as `print` shows it: 15
    significant digits, `3.0`); an int may also use `f e g` (it becomes a float), or `c` (the
    character that has the code: `'c'$97` is `'a'`, `"c"$1103` is `"я"`; for a `str` format the code
    is 0 to 255 (a byte), for a `text` format any Unicode code point except the surrogates D800 to
    DFFF, else the runtime error `bad character code`; the width works as for strings, the zero flag
    and `,` `_` are errors; with an array of ints as the value the format must be exactly `c` and
    the result is the string of all the characters: `'c'$97 98` is `'ab'`, `"c"$1103 1104` is
    `"яа"`, the empty array gives the empty string); for a string `s` if the value is a `str`, `t`
    if the value is a `text` (the letter says the type of the value; with the other type, or with a
    number, it is an error); no letter: any string. A negative number has `-` in front with `d` and
    with no type; `u x X b` never (`'x'$-255` is `ffffffffffffff01`, `'d'$-255` is `-255`).
  - Rounding: a 5 is rounded up (`'.2f'$2.675` is `2.68`, `'.0f'$2.5` is `3`): the number is first
    rounded to 15 significant digits. At most 17 significant digits are made, the digits after them
    are zeros (`'.17e'$0.1`); the 16th and the 17th digit may differ by 1 from the exact one. `inf`,
    `-inf` and `nan` are written as such (blanks, never zeros).
  - A string value of the other string type is converted to the type of the format with UTF-8:
    `'t'$t` with a `text` `t` encodes it into a `str`, `"s"$s` with a `str` `s` decodes it into a
    `text` (a byte order mark (BOM), the bytes EF BB BF, at the start is dropped); `'s'$s` and
    `"t"$t` change nothing (but pad or cut, the width and the precision of a `str` count bytes, of a
    `text` characters, after the conversion). `'s'$t` and `"t"$s` are errors.
  - There must be exactly one value (not a function, an array, a dictionary or void). A format that
    is a bad one, or does not fit the value (`'d'$1.5`, `'s'$5`, `'.2d'$5`, `',x'$5`,
    `'05s'$('a')`), is a compile error when the format is a literal and the type of the value is
    known, else the runtime error `runtime error: bad format`; `runtime error: cannot read the file`
    (`<<s`); `runtime error: cannot write the file`, `bad file handle`, `too many open files` (see
    files); `runtime error: bad character code` (the format type `c`);
    `runtime error: a byte value must be from 0 to 255`,
    `runtime error: strings of different lengths in a bit operation` (`& | ~` of strings).
  - `'@...'$t`: the date or timestamp `t` by the format that follows `@` (the codes and the texts of
    `?'format'`, see above); a bare `'@'` is the default form (above).
- **Conditional** `c ? a ! b`: `c` is evaluated, then only `a` or only `b`. A one-line function body
  in the middle part ends at the `!`: `c ? \x:=x+1 ! \x:=x-1`. A line may end with `?` or `!`
  (expression continues on the next line).
- **First true**, `x ?! y`: `x` if it is true, else `y`; `x` is computed once, `y` only if needed
  (`name = s ?! 'anonymous'`). It is `x ? x ! y` with `x` computed once: the types follow the rules
  of the branches of the conditional, and both sides must have a value. `x ?!= y` is
  `x = x ?! y`. `?!` is one token: `c ? !a ! b` needs the blank.
- **Chained comparisons:** `a < b <= c` is `a < b && b <= c` with `b` evaluated once; evaluation
  stops at the first false link. Chains form within `== !=` or within `< <= > >=`; `a < b == c` is
  `(a < b) == c`.
- **Array comparison**, `a === b` (the level of `== !=`, no chain): 1 if the two arrays have the
  same type, the same length and the same items, else 0. It compares whole arrays; the operands must
  be arrays of the same type (an int, a float or a string is a compile error: use `==`). Two
  dictionaries of the same type: 1 if they have the same keys and equal values (in any order), else
  0; the values are compared as the items of arrays are (below). Items: ints; floats as numbers
  (`0.0` and `-0.0` are the same, NaN is not equal to anything); strings by contents; functions by
  identity; arrays and dictionaries as items by the same rules. Empty arrays of the same type are
  the same.

## 6. Statements
- `name = expr`, `^name = expr`, `@name = expr`: assign, creates a variable / a global / an
  enclosing function's variable (see 7)
- `a = b = c = expr`: chained assignment: `expr` is computed once, `c` gets it, then `b = c`, then
  `a = b`; any number of names, each may be `^name` or `@name`; constants too (`A = B = 1`)
- `var1, var2 = expr1, expr2`: multiple assignment: all the values are computed first, from left to
  right, then the variables are assigned from left to right (`a, b = b, a` swaps; a name written
  twice gets the last value). At least two variables, the same number of values, at most 20; each
  name may be `^name` or `@name`; constants too (`A, B = 1, 2`, with the rules of constants). Not
  with `+=` and so on, not chained. Also `a, b, c = array`: one value, an array (a literal, a
  variable, `s@(i..j)`, ...) or a call of a function that returns an array: the items go to the
  variables; the array must have exactly that many items, else the runtime error
  `the number of values is not the number of variables` (`a, b = 1 2`, `x, y = ["xxx", "yyyyy"]`,
  `b0, b1 = s@(2*i..2*i+2)`, `lo, hi = bounds()`). A function that returns several values
  (`return 1, 2`) is used the same way
  - `*x` among the values gives the items of the array `x` (`a,b,c = 0,*x`); one `*` at most.
  - One variable may be `*m` (`h,*m,z = x`): it gets an array of the values that the others leave
    (it can be empty). `x` needs an item for every other variable, else runtime error. The values may
    be listed (`h,*m = 1,2,3`); with `*x` among listed values all of them have one type.
- `a[i] = expr`, `a[i] op= expr`, `a[i] = b[j] = expr`: assign an item of an array (see 5; slices
  `a[i..j] = expr` and index arrays `a[ii] = expr` too, also with `op=`); the expression has the
  type of the items, an int is not converted to a float. `a` must be a variable (`a`, `^a`, `@a`),
  not an expression: the changed array is stored back into it. The index is computed once (also in
  `a[f(x)] += 1`). In a multiple assignment first the indexes of the items are computed (left to
  right), then the values, then the stores from left to right with the saved indexes: after `i=2`,
  `i,a[i] = 1,5` makes `i` 1 and changes `a[2]`. A dictionary: `d[k] = expr`, `d[k] op= expr`,
  `d[k;w] op= expr` (see 5); `d` must be a variable.
- `name op= expr`: `name = name op expr` for `+ - * / \ % ^ & | ~ && || << >> +> <* *> ++ ?!`;
  `&&=`, `||=` and `?!=` short-circuit; also `^name op= expr`, `@name op= expr`
- `print a, b, "text", ...`, `!a,b,"text", ...`: print the items separated by a blank, then a
  newline; `print` alone prints an empty line. `!` is a short `print` at the start of a statement
  (`!1 2 3`, `!-1,'=',_1`, `!2+x`, `!~x`; `!` alone prints an empty line; elsewhere `!` is the
  logical not or the second half of `c ? a ! b`). `!!` (also `‼`) and `print!` at the start of a
  statement print without the blanks between the items: `!!1,'a',2.5` and `print! 1,'a',2.5` are
  `1a2.5`. A last item `..` or `...` leaves out the newline: `print 'x',...` (the next output
  continues the line). Items are numbers, strings, arrays, dictionaries, sets, records or functions
  (a function prints as `\#` and the address of its code in hex, e.g. `\#140002099`); a dictionary
  prints `k:v k:v` (the entries in order, separated by blanks); an array prints its items separated
  by a blank (`1 2 3`, `1.5 2.0`).
  The head of the statement is `!`, `!!`, `‼`, `print` or `print!`; no blank may stand inside it
  (`print !x` prints the logical not of `x`, `print!x` prints `x` without blanks). A blank (or none,
  where the next character cannot go on the head) separates the head from the items; the blank
  matters for items that begin with `!`, `>`, `*` or `+`.
  Where to: the head may be followed at once, with no blank, by `>>h`, `+>f` or `*>f`: `print>>h, a, b`
  writes to the open file of the handle `h`, `print+>f a, b` appends to the file `f` and `print*>f a, b`
  replaces it (`f` is a `str` or a `text`; the file is opened and closed by the statement). The file is
  one operand (a name, a call, an index, a literal), then a blank or a comma. With a blank before it,
  `print >>h,x` is a print of two items, the expression `>>h` and `x`. The items are
  evaluated before they are written, so output of a function that is called in an item goes to the
  screen. A runtime error is written to the screen.
- `delete a[i]`, `delete a[ii]`, `delete a[i..j]`, `delete a[]`, `delete d[k]`: removes items of an array or an
  entry of a dictionary; `/a[i]` is the same (`/` at the start of a statement). `a` / `d` must be a
  variable (`a`, `^a`, `@a`), one target in a statement. The items behind the deleted ones move
  down and the array gets shorter. The array or dictionary is a value: a copy held elsewhere does
  not change. The characters of a string cannot be deleted.
  - `a[i]`: one item; a negative `i` counts from the end (`/a[-1]` removes the last one).
  - `a[ii]` (an array of ints): all the items that `ii` names. The indexes are those of the array
    before the deletion, in any order; a repeated index counts once (`/a[4 2 8 2]` removes three).
  - `a[i..j]`, with all the forms of a slice (`a[..j]`, `a[i..]`, `a[i...j]`, `a[:]`, `a[..]`): the
    bounds are those of a slice assignment (checked, see 5); `a[:]` empties the array.
  - `a[]`: all of it, and `a` starts anew: an array, dictionary or set as small as a new one, the
    old memory is freed. (`a[..]` and `a[:]` of an array keep its memory for new items; of a
    dictionary or a set they are the same as `[]`.) `[]` with nothing inside is only for `delete`.
  - `d[k]`: the entry with the key `k`; the other entries keep their order; a key that is added
    again goes to the end. No default form `d[k;w]`, and no array of keys.

  A bad index, slice or key is the runtime error `array index out of range`, `slice out of range`
  or `key not found in the dictionary` (the checks of an index follow `-b`).
- `if cond block [elif cond block]... [else block]`: conditional (`else if` also works)
- `case [expr] block` of `when v,... block` ... `[else block]`: choice among several blocks, see
  below
- `> a, b`, `< m, *n`: export and import of modules, only at the top of a file (see 7)
- `while cond block`: loop: test first
- `until cond block`: loop: the body runs first, the loop ends when `cond` is true (so the body runs
  at least once); `continue` goes to the test
- `for i=a...b block`: `i` takes the int values `a`, `a+1`, ... `b` - human range: both bounds
  included; `a` and `b` are ints, computed once
- `for i=a..b block`, `for i=a:b block`: the same, programmer's range: `b` excluded: `a` ... `b-1`
  (`:` is the same as `..`; `...` and `..` are a notation of `for`, not the range operators of
  expressions). The step is always +1. A missing first bound is 1 for `...` and 0 for `..`:
  `for i=...7` is 1 to 7, `for i=..7` is 0 to 6. A missing end bound means no end (`10...` and
  `10..` are the same): the loop goes on (to ∞; actually, to the largest int, and past it the values
  wrap around to the smallest int; nothing is checked, only `break` (or `return`, `exit`) leaves it.
  At least one bound is needed. `for i=:b: ...` is `for i=..b` and `for i=a:: ...` is
  `for i=a: : ...` (no end); `::` is the same as two `:` only here.
- `for e::array block`, `for i,e::array block`: `e` takes the items of the array one by one; with
  two names `i` is the index (0, 1, ...) and `e` the item. The array is evaluated once and is a
  value: changing the variable in the body does not change the loop. A `str` or a `text` after `::`
  works the same: the items are the characters (a `str`: the bytes) as strings of one character;
  also in a list comprehension: `[f(c) for c::'abcd']`
- `for v::dict block`, `for k,v::dict block`: the same for a dictionary, in the order of the
  entries: `v` takes the values; with two names `k` is the key and `v` the value. The dictionary is
  evaluated once and is a value, as the array above. `_` as a name of `for` is an experimental
  placeholder (it may change or go away): nothing is assigned, so `for k,_::d` takes the keys,
  `for _,v::d` the values (and `for i,_::a` the indexes of an array); the two names must be
  different, but `_,_` is allowed. Elsewhere `_` is still an ordinary name
- `for k::<=d block`, `for k,v::<=d block` (and `>=d`): the dictionary in the order of the sorted
  keys; with two names `k` is the key and `v` the value (with an array: `for i,v::<=a`, `i` is the
  index). The loop runs over the dictionary as it was at its start
- `for block`: the endless loop (leave it with `break`)
- `for header if c while d until e block`: clauses after the header of any `for` (not of
  `for block`), before the block; at most one of each, any of them: `if c` skips the steps where `c`
  is false; `while c` ends the loop at the first step where `c` is false; `until c` ends it after a
  step whose body has run (also by `continue`) when `c` is true. `if` and `while` are tested in the
  order of the text. `for i=1.. while i*i < 50 block` needs no end bound
- `break`, `continue`: only inside a loop of the same function; `continue` goes to the next value in
  `for`, to the test in `until`

The variable of `for` (`i`, `e`; also `^i` and `@i`) is an ordinary variable of the current scope,
created if it does not exist; its type must be int for `a...b` (and the type of the items for `::`;
of the keys and the values of a dictionary). It is changed by the loop only when the body is about
to run, so after the loop it keeps the last value it had (a loop that does not run leaves it alone).
The loop counts with a hidden counter: assigning to the variable in the body does not change which
values come next. A closure made in the body sees the one variable (the last value). The loops have
no `else`.
- `return [expr[, expr...]]`, `= expr[, expr...]`: only inside a function; `=` needs a value; up to
  20 values (see 7)
- `exit rc[, msg]`: end the program with the exit code `rc` (int; the end of the file exits with 0).
  `msg`: one item as in `print`, printed (with a new line) before the exit
- `skip`: the empty statement
- `{ ... }`: a block as a statement (see 4)
- `expr`: an expression as a statement; the value is discarded; usually a call

### The case statement
```
case x:                        case:
  when 1: print 'one'            when x<0: print 'negative'
  when 2,3:                      when x>0 { print 'positive' }
    print 'two or three'         else: print 'zero'
  else: print 'many'

case x {when 2,3: !4 when 5: !5}
case {when a<0,b<0 {!-1} else {!0}}
```
- `case [expr] block`: the block (any form of section 4) holds one or more `when v,v,... block` and
  then optionally `else block`, nothing else.
- The first `when` that has a value equal to the value of `expr` is executed. There is no fall
  through and `break` is not needed (`break` and `continue` belong to the loop around). `expr` is
  computed once; the values of `when` are computed from left to right and only until one is equal.
- The comparison is that of `==` between scalars: ints and floats mix, a `str` with a `str`, a
  `text` with a `text`, functions of the same type; arrays and dictionaries cannot be used.
- With `expr`, a value may also be a range with both bounds: `when m..n` is `m <= x < n`,
  `when m...n` is `m <= x <= n` (`when 'a'...'z', 0..10:`). It is a pair of comparisons, so it works
  for whatever `<` compares (ints, floats, `str`, `text`); with `n` below `m` nothing matches.
- Without `expr` the first `when` with a true condition is executed; `when a,b` is true if `a` or
  `b` is.
- An `if` that stands on the line of a `when` takes `else` (and `elif`) only on that line: a later
  one belongs to the `case`.

### Printing floats
At most 15 significant digits, trailing zeros removed, `.0` if the number would look like an int:
`1.5`, `100.0`, `0.1`, `0.3` (for `0.1 + 0.2`). From 1e-4 up to (not including) 1e15 fixed notation,
otherwise `d.ddde+XX` / `d.ddde-XX` with at least two exponent digits (`1e+15`, `1.5e-07`). Special
values: `0.0`, `-0.0`, `inf`, `-inf`, `nan`.

In a printed array or set of floats (each row of nested arrays) the whole numbers lose their `.0`
(`1.5 2 3`); if all of them are whole and nothing else shows floats (a fraction, an exponent, `inf`,
`nan`, `-0.0`), the first one keeps it: `1.0 2 3`.

### Records

A record is an object with named fields, like a struct of C or a record of Pascal, handled by
reference. It is declared at the top level of a program or a module, in any of these forms:

`record` may be written `§` (`§ Point: x, y`).

```
record Point {x,y}
record Point: x, y
record Point:
  x
  y
```

- `Point(1,2)` creates a record; a value is given for every field. `p.x` reads a field, `p.x = v`
  and `p.x op= v` assign it.
- A field has one type in the whole program, found from its use; any type (numbers, strings,
  arrays, dictionaries, sets, functions, records). `record Node: data, next` with
  `l = Node(10,Node(20,^0))` gives `data` an int and `next` a `Node`.
- `^0` is "no record". Reading or assigning a field of it is a runtime error. A record is false
  when it is `^0`: `while p: p = p.next`.
- **References:** assignment, passing and returning give the same record, not a copy: after `q = p`,
  `q.x = 5` changes `p.x`.
- **Comparison:** `p == q` and `p != q` tell whether it is the same record. `p === q` compares the
  contents: every field, records and containers in them too, recursively (functions as `==` does).
  So it is also for `===` of arrays and dictionaries that hold records. `===` of a cycle never ends.
- **Print:** the fields one after another, separated by a blank; a record in a field prints the
  same way, in place, and `^0` prints as `^0`. An array or dictionary of records is printed with a
  record per row. A cycle cannot be printed (it never ends).
- Records cannot be ordered, written by `\30`, or be keys of dictionaries or items of sets.
- **Containers** stay values. In a field, an array, dictionary, set or string belongs to the
  record: `p.items ++= x`, `p.d[k] += 1`, `p.name@0 = #41`, `delete p.items[0]` change it for all
  who hold `p`; `a = p.items` takes its value. In arrays and dictionaries records are references:
  `a[i].x = 9` changes the record, the array is not copied.
- A function in a field is an ordinary value: `p.f(1)` calls it (there is no `self`).
- A module's records are exported like its other names: `m.Point(1,2)`.
- Records are freed when nothing holds them. A **cycle** (`a.next = b; b.next = a`, or a function
  in a field that keeps its own record) is never freed: set a link to `^0` to break it.

## 7. Functions and scope
```
function f1(a,b) { print a, b }
function f2(x) { return 2*x }
function f3(x) { = 2*x }            -- the same as f2
function f4(x): return 2*x          -- the same as f2
function f5(x):=2*x                 -- the same as f4
function f6 x: return 2*x           -- one parameter: no parentheses
\f7 x:=2*x                          -- '\' is a short 'function'
\f8(a,b){=a+b}
foo = function(){ =10 }             -- function literals have the same body forms
bar = \():=10
xyz = \n: m = 2*n; return m         -- one-line block, one parameter without ()
print (\(a,b):=a*b)(6,7)
```
- A function returns only through `return` / `=`; there are no expression bodies and no implicit
  result.
- **Rest parameter:** the last parameter may be written `*c` (`function f(a,*c)`, `\(*c):=$c`,
  `function f *c`). The arguments from its place on become the array `c` (`f(1)`: `c` is empty;
  `f(1,2,3)`: `c` is `2 3`). All of them have the type of the items of one array (not arrays or
  dictionaries): `f(int,*int)` is called with `f(1)`, `f(1,2)`, `f(1,2,3)`, not with `f(1,2 3)`.
  The items of an array are passed with the scatter `*a`: `f(1,*2 3)`, `f(1,*[2,3])`, `f(1,*a,4)`;
  a single `*a` is `c` itself (no copy), several pieces are joined into a new array. `*a` stands
  only in the place of the rest parameter. A call needs the number of the other parameters at
  least. It works for a function that the call can see by its name or in a variable that holds it;
  a call through a variable of a function parameter does not know about it (it is a call with so
  many arguments, a compile error).
- **void:** a function that has no `return expr` (no `return` at all, or only bare `return`s and the
  end of the body) returns no value: it is void. Call it as a statement: `f(x)`, `c ? f() ! g()`,
  `h = f; h(x)`. Such a call gives no warning. It is an error to use a void call where a value is
  needed: `x = f()`, `print f()`, `g(f())`, `return f()`, `1 + f()`, `if f()`, `f()()`. A function
  that returns a value must do it on all paths; this is not checked (a `return` in a loop may always
  be taken, and then a `return` after the loop would be fake), so a path without `return` gives an
  undefined result.
- **Several values:** `return a, b, c` (or `= a, b, c`) returns three values; every `return` of the
  function must give the same number of values (a function with one value is an ordinary function).
  The call is used as `x, y, z = f(...)` (the number of variables is the number of values, see 6) or
  as a statement `f(...)` (the values are dropped). The values may have different types (a tuple
  type is written `(int,str,float)`: `fn(int)->(int,str)`). It is an error to use such a call
  anywhere else: `x = f()`, `print f()`, `g(f())`, `return f()`, `1 + f()`, `if f()`. The values are
  returned in a result buffer: nothing else may run between the return and the assignment, so a call
  that returns several values cannot be nested in another expression. In the arguments of a call a
  `,` ends a one-line body, so write `{ return a, b }` there. At most 20 values.
- Any expression can be called: `f(x)`, `f(x)(y)`, `(\a:=a)(1)`. Arguments are evaluated left to
  right, then the callee. At most 20 parameters or arguments.
- `function name` definitions of a scope are created when the scope is entered (hoisting), so they
  can be used before the definition. A definition inside an `if` or loop still belongs to the
  enclosing scope and is not conditional. A name defined with `function` is a constant: it is
  defined once in its scope and cannot be assigned (`f = ...`, `^f = ...`, `f += ...` are errors);
  the function can be passed around and assigned to other variables. `function ^name` does not
  exist.
- Recursion works, also mutual and through variables holding literals.

### Scope
- Outside functions variables are global. Inside a function, parameters and every name assigned by a
  plain `name = ...` are local for the whole body.
- A function reads globals and variables of the functions around it by plain name.
- `^name` is the global variable `name`, mainly for assignment: `^name = e` assigns it (creating
  it), `^name` reads it; at the top level it equals `name`. Once `^name` is used in a function, the
  plain `name` there is the global too. A name cannot be both local (or parameter) and `^name` in
  one function.
- **When `^name` and `@name` are needed:** only when a plain name is the target of an assignment
  (`name = e`, `name op= e`, `name ++= e`, `a, name = ...`), because that would make a local
  variable. Everything else works with the plain name, for globals and for the variables of the
  functions around: reading, calling, indexing `name[i]`, `name[k;w]`, an item or slice assignment
  `name[i] = e`, `name[i..j] op= e`, `name[k] = e` (the variable that exists is changed, nothing new
  is made: arrays and dictionaries need no `^`). `^name` and `@name` are valid in all these places
  too: a reference to a global or an outer variable may always be written with them.
- `@name` (draft, like `nonlocal` in Python) is the variable `name` of the nearest enclosing
  function that has it as local or parameter: `@name = e` assigns, `@name` reads; the plain name
  then means the same. A name cannot be both local and `@name` in one function; without such a
  variable it is an error.
- A function value shares the variables it uses with its creator and other closures, also after the
  creator has returned. The variable of a loop is one variable for all the steps (also in a
  comprehension): functions made in the steps all see its last value (`[(\x:=x+i) for i=1...3]` is
  three functions that add 3). Captured variables and closures are freed when nothing refers to them
  any more, except a closure that refers to itself through a variable it captured (for example a
  function defined inside a function that calls itself): such a cycle is never freed.
- **A variable must be assigned before it is read.** Variables and constants exist from the moment
  execution reaches their assignment; only `function name` definitions exist from the start of their
  scope. A read that no assignment can precede is a compile error. A read that every path prepares
  needs nothing. In the unclear cases the check is made when the variable is read: the program stops
  with a runtime error `variable 'x' is not initialized` if the variable was never assigned. The
  unclear cases are:
  - an assignment only on some paths (one branch of an `if`, the body of a loop, which may not run);
  - after a call, a variable that some function can assign (`^x`, `@x`);
  - a global read in a function, unless it is assigned before every call in the top-level code;
  - a variable of an enclosing function read in a nested function, unless it is assigned before
    every call in the enclosing function and at every exit of it.

  Parameters are assigned when the function starts.

### Constants
A name of capital letters, digits and `_` with at least one letter (`MAX_SPEED`, `X2`, `_N`) is a
constant; a name with a lowercase letter is a variable.
- A constant is a variable that is assigned once: by `NAME = expr` directly in the statements of the
  program or of a function body (not inside `if`, `elif`, `else`, a loop or a `{ }` block), and
  nowhere else. The value may be any expression: `WIDTH = 80`, `AREA = WIDTH * HEIGHT`,
  `SIZE = f(3)`, `SEED = ?100`. It exists from the line where it is assigned; reading it earlier is
  an error, as for every variable.
- Its scope is the program or that function (also the functions nested in it). A function may define
  a constant of the same name as a global one. A constant cannot be written as `^NAME` or `@NAME`
  inside a function. Parameters cannot have such names.
- Any second assignment (`NAME = ...`, `NAME += ...`) is an error.

### The prelude

Some names of library functions ([section 9](#9-library-functions)) need not be assigned: the prelude is a text in kota.py,

```
sin,cos,tan = \11,\12,\13
exp,log = \17,\18
```

Each line is `names = values`. A name is bound (as if the line stood at the top of the file) only if
the file (the program, a module) uses it and does not define it itself at the top level, with an
assignment, `function` or a constant; so no name is reserved and the program's own is always
used. A parameter or a local variable of the same name is only a new name. The command line
option `-pFILE` (or `-p FILE`) takes the lines of a file instead of the built-in ones, `-pOFF` takes
no prelude (the prelude may be replaced by external startup.ko).

### Modules

A module is a `.ko` file that another file imports; it can also be run as a program. Exports and
imports stand at the top of a file, before every other statement (pragmas may stand among them).

- `> a, b, c`: the names (variables, constants, functions) that an importer sees. Without any `>` all
  top-level objects of the file are exported. An exported name must be defined at the top level of
  the same file. What a module imports is its own business: it is not exported.
- `<m`, `< m1,m2`: import the modules `m.ko`, ..., looked for in the directory of the importing file
  (with `-c`: the current directory). The exported `x` of `m` is written `m.x`.
- A module in another directory is named by its path, relative to the same directory: `<lib/m`,
  `<../m`, `< *../lib/m`. A path is made of names, `..` and `/`; a path with other characters (blanks,
  `-`) is a string: `<'my dir/m'` or `<"my dir/m"`. The name of the module is the last part (`m.x`);
  two different files of the same name cannot both be imported into one program.
- `< *m`: the exported names of `m` are written `x` (without `m.`), as names of the importing file
  itself. `< *m1,m2,*m3` mixes both forms. There is no way to select single names for the import.

The test code of a module belongs under `if %MAIN:` (see "Preprocessor variables").
The top-level statements of a module run at the place of its import, once, also if several files
import it. Modules cannot import each other in a circle. An importer may assign an exported variable
(`m.count = 5`; inside a function `^m.count = 5`, as for any global), not a constant or a function.
The names of different files never clash, except:

- the same name exported by two modules that are both imported with `*` is an error;
- after `< *m` the name `x` in the importing file **is** the `x` of the module: `x = 5` assigns it,
  and `function x` is an error. A local variable or a parameter `x` of a function is a new one, as
  for any global name.

Errors name a module's objects as `m.x`. A pragma at the top level of a module works like one at the
top level of the program.

## 8. Preprocessor variables, command line options, pragmas

### Preprocessor variables `%V`, options `-dV`, `-dV=X`
`%V` (a name after `%` in an expression: the unary `%`) is a `str`: the value of the variable `V`
given on the command line, `''` if it is not defined. `%MAIN` is `'1'` in the program (the file
that is compiled) and empty in the modules it imports, so `if %MAIN:` holds the test code of a
module, which is compiled only when the module is run as a program (`-dMAIN=x` sets another value
for the program). `-dV` defines `V` as `'1'`, `-dV=X` (or
`-d V=X`) as the `str` `X`; `-d` can be repeated (`-dA=b -d c=d`). An empty value is the same as not
defined. `if %V: ...` (exactly that condition; also after `elif`) is decided at compile time: the
block that is not taken is parsed (its syntax must be right) but not compiled, so it may contain
what does not compile for this program (a type error, a function that does not exist), and a
function defined in it does not exist. Any other use of `%V` is an ordinary `str` (also `if !%V`,
`%V == 'x'`).

### Command line options `-x`, `+x`
The switches of the command line, `-x` off and `+x` on (in brackets the default): `-i`
checks variables that may be unassigned (+), `-b` array bounds (+), `-n` too big numbers, the int
overflow (+), `-a` asserts (+: off drops them), `-w` warns about an unused value (-), `-r` rounds
half up (-), `-m` the heap statistics (-). `kota.py -h` lists all the options.

### Pragmas: `%-x` and `%+x`
The statement `%-x` (off) or `%+x` (on) sets the same switch from inside the program (`x` is one of
`i b n a w r m`, as on the command line). Written directly at the top level of a file (also of a
module) it is for the whole program; written directly in the body of a function it is for that
function (a function inside it starts with the switches of the function around it). Not inside an
`if`, a loop or another block. `%+m` / `%-m` is for the whole program only (not in a function). A
pragma must come before any code that depends on the switch, else it is an error:
*`'%-n' is too late`*. That code is: `i` reading a variable; `b` an index `a[i]` or a slice; `n`
`+ - * ^`, `-x`, `|x`, `++x` and `op=`; `a` an `assert`; `w` an expression statement that is not a
call; `r` `~x` and `~~x`. A switch that was given on the command line is not changed by a pragma
(the command line wins; the pragma is not an error then).

## 9. Library functions
Functions without names: `\10` to `\99` (always two digits; `\0` is the null function). A library
function has versions, chosen at compile time by the types of the arguments, as for the operators;
no version for the given types is a compile error. Nothing is converted: `\11(1)` is an error,
`\11(1.0)` is right. A name is made by assignment: `sin = \11; cos = \12`, then `sin(x)`. Such a
name is an alias: it must not get another value, and it can be copied (`f = sin`), but it cannot be
passed to a function, stored in an array or returned (a library function is no value of a function
type). Calls can be nested and are expressions of the type of the version. They do not work on
arrays item by item.
**Console.** (`\60` to `\64`) These work on the screen, and `print` goes on from the color and the
place that they set (its output is not buffered). If the output is not a console (a file, a pipe)
they do nothing and the value is 0 (positions and sizes: `_1,_1`).

- `\1` .. `\9` are for the functions of the library that are written in Kota; a program that uses one
  of them gets a compile error. They are: `\1()` the command line as one str, `\4(dir)` opens a search
  of a directory (an int, 0 if there is no such directory), `\5(search)` gives the next name of a search
  as a str, `''` after the last one (and closes the search), `\6(name)` the value of an environment
  variable as a str (`''` if there is none), `\7()` the time zone in minutes, `\2(v)` and `\3(k)` set and
  ask the console; `\61`, `\62`, `\63`, `\70`, `\85` and `\95` are made of them.
- `\11(x)` (float -> float): sine (x in radians);
- `\12(x)` (float -> float): cosine;
- `\13(x)` (float -> float): tangent; `\11`, `\12`, `\13` give NaN for `inf` and for `|x| >= 2^63`;
  NaN stays NaN in all of them;
- `\14(y,x)` (float, float -> float): atan2, the angle of the point (x, y) from the x axis in
  radians, from -π to π (`\14(1.0,1.0)` is π/4, `\14(0.0,-1.0)` is π, `\14(0.0,0.0)` is 0.0);
- `\15(x)` (float -> int): the 64 bits of the float `x` (IEEE double: the sign, 11 bits of the
  exponent, 52 of the fraction) as an int; `\15(1.0)` is `#3FF0000000000000`;
- `\16(n)` (int -> float): the float with the bits `n`; `\16(\15(x))` is `x`;
- `\17(x)` (float -> float): e to the power x; `inf` from 800 up, 0.0 from -800 down;
- `\18(x)` (float -> float): natural logarithm; a runtime error for x <= 0;
- `\30(x)` (any value -> str): repr: `x` written as source text, which the compiler reads back as
  the same value: `5` `_5`, `1.5` `_0.0` `#nan` (floats: the shortest digits), `'a^00b'` (a str:
  valid UTF-8 stays as it is, else bytes from 127 are `^xx`), `"text"`, `[1,2]`, `#["x":1,"y":2]`;
  empty: `0$0`, `0$''`, `''#:0` ... A float array is written as `print` writes it (`1.0 2 3`). A
  function (also as an item) is a compile error;
- `\60(title)` (str or text -> int): the title of the window; 1 if set.
- `\61(fg[,bg])` (str,str or text,text -> int): the colors of what is printed next. A color is a letter
  of `kbgcrmywKBGCRMYW` (black, blue, green, cyan, red, magenta, yellow, white; capitals: bright), `bg`
  is `'k'` if not given; `\61('Yb')` is `\61('Y','b')`. Another letter ends the program.
- `\61()`: the colors that the program found at its start. They are also put back when the program
  ends (also by `exit` or a runtime error; not by Ctrl+C).
- `\62(row,col)` (int,int -> int): moves the cursor; rows and columns count from 0 at the top left of
  the visible window. 0 if the place is outside the screen buffer.
- `\62()`: two values, the row and the column of the cursor (`r,c = \62()`).
- `\63()`: two values, the rows and the columns of the window.
- `\64()`: clears the window with the current colors; the cursor goes to 0,0.
- `\70(k)` (int -> int): now; `k` = 0: the offset of the local time from UTC in minutes (`+120`,
  `-300`, `+330`; the time zone and the daylight saving time that are valid now); 1: the local date
  (CJD); 2: the local timestamp. Another `k` is the runtime error `bad argument of \70`; written in
  Kota;
- `\71(y,m,d)` (int,int,int -> int): makes a date (CJD; `_4713.11.24` ... `9999.12.31`); a date
  that does not exist (month 13, `1900.02.29`) or is out of this range ends the program with
  `bad date`; written in Kota;
- `\72(y,m,d[,H,M[,S[,ffffff]]])` (int,int,int,*int -> int): makes a timestamp (the same range); a part of the time or of the date out of range ends the program with `bad timestamp`, a
  day that the month does not have with `bad date`; written in Kota;
- `\73(s)` (str -> int; text -> int): parses a date (`yyyy-mm-dd`, `yyyy/mm/dd`, `yyyy.mm.dd`; a year
  below 0 has `_` in front: `'_0044-03-15'`) to CJD; written in Kota;
- `\74(s)` (str -> int; text -> int): parses a timestamp (`yyyy-mm-dd [HH:MM[:SS[.ffffff]]]`,
  separators `-` `/` `.`, gap space / `T` / `@`; `_` for a year below 0) to a timestamp; written in Kota;
- `\80(f)` (str -> int; text -> int): 1 if the file or directory `f` (a path as in `<<f`) exists,
  else 0;
- `\81(f)` (str -> int; text -> int): 1 if `f` exists and is a file (not a directory), else 0;
- `\82(f)` (str -> int; text -> int): 1 if `f` exists and is a directory, else 0;
- `\83(f)` (str -> int; text -> int): byte size of the file `f`, or -1 (no such file, a directory,
  or an error);
- `\84(f)` (str -> int; text -> int): last-write time of the file or directory `f` as
  a timestamp (local time, with the daylight saving time of that date), or -1 on error;
- `\85(f)` (str -> []str; text -> []str): names of entries in directory `f` (UTF-8), excluding `.`
  and `..`; empty array if `f` is empty or does not exist;
- `\86(f)` (str -> int; text -> int): creates the single directory `f` (its parent must already
  exist); 1 on success, else 0 (already exists, missing parent, a file exists there, no
  permission, or an invalid path); never a runtime error;
- `\87(f)` (str -> int; text -> int): removes the single empty directory `f`; 1 on success, else 0
  (no such directory, not empty, a file, no permission, or an invalid path); never a runtime error;
- `\88(f)` (str -> int; text -> int): deletes the file `f` (a path as in `<<f`); 1 if it is deleted,
  else 0 (no such file, a directory, no permission, an empty or a too long name); never a runtime
  error;
- `\89(f1,f2)` (str, str -> int; text, text -> int): renames or moves `f1` to `f2`; 1 on success,
  else 0;
- `\90()` (-> []str): the arguments of the program, UTF-8, without the program name; the split is
  done by the rules of the C runtime of Windows: blanks (space, tab) separate; `"..."` keeps blanks
  (`""` inside is a quote); `2n` backslashes and a quote are `n` backslashes and the quote works,
  `2n+1` are `n` backslashes and a literal quote; backslashes elsewhere are literal. No arguments:
  the empty array. Written in Kota: a real function, so `args = \90` can be passed and stored like
  any function.
- `\91(p)` (str -> str; text -> str): the full path of `p`, from the current directory, with `.`
  and `..` resolved (the Windows function `GetFullPathNameW`: `c:abc` is relative to the current
  directory of the drive `c:`); `''` for `''`;
- `\92(p)` (str -> (str,str); text -> (str,str)): `dir,name = \92(p)`: the directory part and the
  name: `'c:\abc\def'` gives `'c:\abc'` and `'def'`, `'c:\abc'` gives `'c:\'` and `'abc'`, `'name'`
  gives `''` and `'name'`, `'a\b\'` gives `'a\b'` and `''`; written in Kota;
- `\93(a,b,...)` (str,*str -> str; text,*text -> str): the parts (all `str` or all `text`) joined
  with one `\` between them; empty parts are skipped; a part that starts with `\` does not drop the
  parts before it; `\93('c:','abc')` is `'c:\abc'`; written in Kota;
- `\94()` (-> str): the current directory; `\94(d)` (str -> int; text -> int): makes `d` the
  current directory, 1 on success, else 0;
  (`\91`, `\92` and `\93` take `/` and `\` and write `\`.)
- `\95(name[,default])` (str[,str] -> str; text[,text] -> text): the value of the environment variable
  `name`: `\95('USERPROFILE')`; on Windows the name is not case-sensitive (`\95('userprofile')` is the
  same); a str name gives a str (UTF-8), a text name a text (`\95("HOME")`), the default has the same
  type. A variable that does not exist, or is empty, gives the default, `''` (`""`) without one; more
  than one default ends the program; written in Kota
- `\96()` (-> str): the full path of the running program (the `.exe`, not the `.ko` source);
- `\98(ms)` (int -> int): sleeps for `ms` milliseconds and gives 0; 0 or less does not wait;
- `\99(prog[,args[,wait]])` (str[,[]str[,int]] -> int; text[,[]text[,int]] -> int): starts the program
  `prog` with the arguments `args`. Without `wait` (or `wait` 0) it does not wait: 1 if the program is
  started, else 0. With `wait` not 0 it waits for the end and gives the exit code (not negative),
  -1 if the program is not started. Windows searches `prog` (`'notepad'` is found through `PATH`).
  The arguments are quoted so that the program gets them unchanged, by the rules that `\90` reads;
  `cmd` and batch files have rules of their own (`\99('cmd',['/c','x.bat'],1)`). Nothing of the
  output is captured: the program writes where this one writes. Written in Kota.
