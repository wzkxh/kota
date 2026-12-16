# Kota Language Reference: Target Multi-Level TOC

* **Program Structure, Modules & Compilation**
  * Source files, `.ko` extension, UTF-8 encoding, line endings (`LF` / `CR LF`), compilation to Windows x64 `.exe`
  * File layout & top-of-file ordering (pragmas, exports `>`, imports `<`, includes `%"..."`)
  * Includes (`%"file.ko"`, `%'file.ko'`), single-inclusion rule, path resolution (`-c`), diagnostics naming included files
  * Modules (`>a, b, c` explicit vs. implicit export; `<m` qualified vs. `<*m` unqualified; single-run initialization; cycle prohibition; name clashes & `m.x` errors)
  * Prelude (`sin`, `cos`, `tan`, `exp`, `log`, `replace` mapping to `\11`–`\31`, non-reserved override rules, `-pFILE` / `-pOFF`)
  * Preprocessor & compile-time switches
    * `%V` preprocessor variables and `-dV` / `-dV=X` CLI flags
    * Compile-time conditional blocks (`if %V:`, `elif %V:`) vs. runtime `%V` expressions
    * Command-line switches (`-i`, `-b`, `-n`, `-a`, `-w`, `-r`, `-m` with `+`/`-` toggles and defaults)
    * Pragmas (`%-x`, `%+x`), file vs. function scope, ordering ("too late") rules, and CLI precedence
* **Lexical Elements**
  * Whitespace and indentation rules (spaces only, 2-space preference, `TAB`/control/unexpected characters as errors outside strings/comments)
  * Comments (`--` line comment, `# ` compatibility line comment vs. `2#` binary literal, `--[[ ... ]]` multi-bracket stream comment and indentation/line-ending behavior)
  * Identifiers (`_` rules, leading `_` vs. negative literal prefix `_5` vs. dummy `_` in loops/placeholders)
  * Keywords, synonyms, and Unicode token aliases (`\`, `=`, `!`; `∀`, `…`, `λ`, `≡`, `∈`)
  * Statement terminators, continuations, and punctuation/operators (keep lexical token rules here; cross-reference block syntax)
  * *(Planned / shifting items to reconcile: e.g., `===` vs. `~~`, `.[e]` / `.[e:e]`, `!`/`!!`/`!!!` and `!>h/s`)*
* **Literals & Collection Constructors**
  * Numeric literals
    * Integer literals (decimal, `_` separators, hex `#ff`/`0xff`, binary `2#...`, 64-bit full-width behavior)
    * Date literals (`yyyy.mm.dd` -> TJD integer, Julian/Gregorian cutoff, invalid date error)
    * Float literals (decimal/scientific with `+`/`-`/`_`, `#inf`, `#nan`, `#pi`, `#tau`, overflow/underflow rules)
    * Negative literals (`_5`, `_1.5`, `_#ff`, `_#inf`, etc. vs. unary `-` vs. `--` comment)
  * String literals
    * Byte strings `'...'` (`str`) and Unicode strings `"..."` (`text`), `^` escapes (`^@`, `^n`, `^t`, `^r`, `^^`, `^"`, `^'`, `^XX`, `^uXXXX`, `^UXXXXXX`), non-join of adjacent literals, compile-time `+` folding of same-kind literals, hex byte string `#'...'`
    * Multiline string syntax (currently not yet implemented)
  * Special & callable literals
    * Truth values / absence of dedicated boolean or null/none/unit types (`0`/`1` convention)
    * Null function `\0` and function/lambda literals (`\...`, `\(...)`); \nn functions
  * Collection literals & constructors (distinguish true literals from general expressions/operators)
    * Array literals (`1 2 3` number sequence) vs. `[e,...]` array expression
    * Dictionary constructor `#[k:v,...]` and empty dictionary expression `z#:z`
    * Unimplemented/experimental collections (`#{...}` set, `#<...>` tuple/struct)
* **Types & Data Model**
  * Metavariable legend (`i`, `f`, `n`, `b`, `c`, `t`, `s`, `a`, `d`, `v`, `e`, `z`, `T`, `[]T`, `[K]V`) ---> move to Appendix
  * Core types (`int`, `float`, `str`, `text`, `function`, `array`, `dictionary`) plus `void`
  * Homogeneous collection rules (allowed item/key/value types, no nested arrays/dictionaries in current spec, `[]T` and `[K]V` notation)
  * Static type inference rules (first assignment, parameter inference from body/calls, single-signature functions, `return` agreement, `\0` type resolution, recursive function types)
  * Value vs. reference semantics, mutability, equality (`==`, `!=`, `~~` / `===`), truthiness rules, and explicit vs. limited implicit conversions (`str+int`/`n+s`, `float*int` / mixed `int`/`float` in ops)
  * *(Planned / shifting items to reconcile: `===` vs. `~~`, tuples/sets)*
* **Scope, Binding & Constants**
  * Lexical scopes & blocks (top-level/global vs. function nesting; note whether blocks create scopes)
  * Local, global (`^name`), and enclosing-function (`@name`) variables—especially on assignment (`=`, `op=`, `++=`, multi-target) and shadowing/conflict rules
  * Loop, comprehension, and fold variable scoping and post-loop persistence (`for`, `[... for ...]`, `#[... for ...]`, `(v=start; ... for ...)`)
  * Hoisting (`function name` at scope entry, non-conditional placement, constant binding of function names)
  * Constants (`BIGLETTERS` naming rule, where constants may be defined, single-assignment rule, compile-time vs. runtime evaluation / constant folding)
  * Definite-assignment & uninitialized-variable checking (compile-time vs. runtime `variable 'x' is not initialized`)
* **Expressions & Operators**
  * Precedence and associativity table (levels 12 down to 1, chaining rules, token disambiguation such as `++` vs. `+ +` or `?!` vs. `? !`)
  * Evaluation semantics (left-to-right evaluation, short-circuiting `&&`/`||`/`?!`, conditional `c ? a ! b`, constant folding / dead-branch behavior)
  * Core & composite expressions
    * Indexing, index arrays, and slicing (`a[i]`, `a[ii]`, `a[i..j]`, `a[i...j]`, `a[i:j]`, `d[k]`, `d[k;w]`, `s[i]`, `s[i..j]`, `s@i`)
    * Ranges (`..n`, `...n`, `m..n`, `m...n`), membership (`::` / `∈`), date component extraction (`d@k`), shape/reshape (`$a`, `n$x`), append/pair (`++`)
    * List comprehensions (`[e for ...]`), dictionary comprehensions (`#[k:v for ...]`), and folds (`(v=start; e for ...)`)
    * Unimplemented/experimental expression forms (`\: block`, `\{ block }`, `.[e]` / `.[e:e]`, `^1`/`^2` or `@1`)
  * Operator semantics by domain (keep core expression rules clean; cross-reference formatting/I/O/random/time if placed in Runtime/Built-ins)
    * Arithmetic (floored `\` and `%`, `^` power, overflow & float rules)
    * Bitwise, shifts, and rotates (`&`, `|`, `~`, `<<`, `>>`, `+>`, `<*`, `*>`, including `str` bytewise ops)
    * String/text operations (case, reverse, length, strip, words, split/join, remove/count/find/starts/ends, cut/pad/center/drop, number parsing)
    * Array/vector lifting (itemwise scalar ops vs. non-lifted ops and length-mismatch rules)
* **Statements, Blocks & Control Flow**
  * Statement boundaries, line continuation, and empty statement (`skip` / `;`)
  * Block forms (`{ ... }`, `:` + indented block, one-line `:` block and nesting/termination rules)
  * Simple & control statements (`print` / `!` and any `!`/`!!`/`!!!`/`!>` variants, `assert`, `return` / `=`, `exit`, `break`, `continue`, expression statements)
  * Conditional & multi-way branching (`if` / `elif` / `else`, `case [expr] ... when ... [else ...]`)
  * Loops & iteration (`while`, `until`, `for` numeric/range/collection forms, `if`/`while`/`until` loop clauses, pre-calculated bounds/collections, loop variable behavior)
* **Unified Unpacking, Assignments & Functions**
  * Shared unpacking & binding model (positional targets, `*rest` capture, current limits/non-nested state, left-hand target vs. right-hand value evaluation order, and planned `...*...` / `call(...*...)` forms)
  * Assignments (single `=`, chained `a = b = ...`, parallel/multiple & array/multi-return unpacking, compound `op=` including `++=` and `?!=`, item/slice/dict targets)
  * Function definitions (`function` and `\`, named and anonymous/lambda, single-param without parens, `*rest` parameters, `void` vs. value return rules, multiple return values)
  * Calls, recursion & closures (argument/callee evaluation order, parameter limits, direct/mutual/closure recursion, tail-call non-guarantee, lexical capture & loop-closure behavior)
* **Runtime, Built-ins, Formatting & I/O**
  * Memory management (reference counting, Copy-on-Write / lazy copy on mutation, shared vs. copied values, uncollected reference cycles)
  * Formatting (`$`: `str`/`text` format specifiers, width/precision/grouping/flags/types, rounding & UTF-8 conversions)
  * File, handle, and console I/O (`<`, `*>`, `+>`, `<*`, `<<`, `>>`, `&`, `<0` / `>0` / `!>` variants)
  * Random & time (`?` random & seed, `?1` UTC microseconds, `?'...'`/`?"..."` local time formatting)
  * Library / built-in functions (`\10`–`\99` table, call/alias restrictions, `\90` args, `\30` repr, `\31` replace, math functions)
  * Runtime errors & safety checks (`CHECK_OVERFLOW`, `CHECK_BOUNDS`, `CHECK_ASSERTS`, stack overflow note, catalog of `runtime error: ...` messages)
* **Diagnostics & Quick Reference**
  * Compile error and warning format and catalog (including `tests/err_*.ko` / `.error` / `.warn` alignment)
  * Metavariable legend & character/sigil quick-reference index (built from `characters_76_text.txt`, marking `NYI`/`NIY`/experimental entries)
  * Operator & type matrix (built from `ops.xlsx`)
