## Not in the language (yet)
- Claude:
- Module paths (\<dir/m, \<../m, a library folder next to kota.py), and move the examples there.
- standard library (functions and/or operators); map; preamble;
- preamble as text inside kota.py. -p to ignore it. from home? hmmmm;
- preamble.ko with base definitions; opt. -p; paths; stdlib/startup;
- named and optional fn arguments;
- error processing:
  - guarded executions: try a|e: when_ok_block and catch a|e: when_bad_block (?..:.. ?!..:..)
  - both above can even have else: do_in_opposite_case
  - have alerted calls like \*f(...) or f!(...) which raise runtime error;
  - maybe try-catch expression like expr or_else expr_when_failure;
  - ask about exceptions; discuss;
  - return res,error; error gets to \_error - either check it later or;
- str match s~\~re; can have some simple re? check js;
- float approx eq x~\~y; see CT below; probably still not needed;
- comparison tolerance (abs(a-b) and CT\*max(|a,|b)));
- built-ins like %DATE, %FILENAME etc -- no; although %MAIN %EMU? -- yes;
- revise blocks. one-line :-block is actually more than that;
- revise ranges: array in expr, rear/write index, for, compreh/fold, when, delete;
- think of restructuring LANGUAGE.md. take from other languages. not to miss anything;
- make manual/tutorial;
- estimate what is needed to re-write compiler kota.py in Kota;
- dict scalar ops - on the same keys, not actually needed;
- d[ ['a','b','c'] ] = 1 2 3;
- array ops: take drop etc;
- short strings 0-7 chars kept in 64-bit words;
- flexible string representation: 1/2/4 byts per chars as needed; see at bottom;
- int literal in float op - convert to float at compile time -- now one command - fast;
- J-style matrix, tensor, 2 3 4$1;
- with h=+>fn: work_with_file(h) -- close at the end &h
- big integers -- see examples;
- stmt blocks inside expr: \: body | \{ body } -- must have return|=
- string array indexing a[i..j].[k..l] b.[k..l];
- each substr: a.[k..m], each fn?: a.fn(...);
- float literals: ^number @number;
- negative n cycles from the end: -5$1 2 3 -> 2 3 1 2 3; probably not needed;
- implicit conversion on assignment (strict now); on calls; rules;
- multi-value with split (a,b,\*c = x,y,p,q,r);
- named and optional fn arguments; \*c in arguments;
- fn(x,...) <=> x.fn(...); Uniform Function Call Syntax (UFCS);
- fn(x) <=> fn x; statement fn x,y,...;
- `f(1)` and `f(1.5)` cannot both be called in this order, but the reverse is ok;
- optimization: maybe string literals in one table;
- print -0.0 as 0.0; unclear if needed; probably not;
- tuples; records; structures; classes; #();
- json and csv library fns;
- enums;
- bool?; #true, #false or 0# 1#;
- many int and float types (other sizes);
- `else` on loops -- not sure;
- `break 2` or `break break`;
- radix 3..36 literals 3#122 8#377 36#zzz;
- some day these: ² ^2  ³ ^3  ¼ 0.25  ½ 0.5  ¾ 0.75;
- `"^ctrl..."` multi-line strings, with/without indents, with/without interpretation, etc.
- `function f(x):y` === `f=\(x):y`? stackless? i doubt it;
- ? m3 Jan...Dec, m4 January...December, d3 001...365 (or n1,n2,n3)
- ? h1 1...12, h2 01...12, a1 a/p, a2 am/pm, A1 A/P, A2 AM/PM, w4 Monday...Sunday
- checking that every path of a function returns a value of the declared kind;
- optimization - of the target program;
- optimization - of the compiler; split kota.py into several files? ask;
- option to print out AST. This is rather optional;
- option to print out Assembler listing. This is VERY optional;
- like in PL/I, dump vars with their types. Very optional too;
- opts/pragmas: inline fns; struct packing;

---

## SSO and PEP 393 — Flexible String Representation
Depending on the largest character in a string:
- 1 byte per character — if all characters fit in Latin-1 (U+0000–U+00FF).
- 2 bytes per character — if all characters fit in BMP (U+0000–U+FFFF).
- 4 bytes per character — if any character is above U+FFFF.

string optimization (SSO), and your proposed tagged 64-bit representation is
a particularly compact implementation.

A few observations:
- 7 bytes of inline data + 6 bits of length + 1 tag bit = exactly 64 bits.
- Longer strings use a pointer to allocated storage.
- Assignment of short strings copies the word.
- Concatenation creates a new value, as you intend.
- Empty string is simply length zero; no allocation.
- str: 0 or 1-7 bytes (ascii?); text: 0 or 1 wide unicode or 1-7 bytes (or ascii)

---

integer overflow. it's integer overflow which hardware doesn't detect. so we have a flag
to checking that too. (also for MININT/-1, MININT\*-1, -MININT)

zerodiv - always. hardware traps it.

zdiv, fp overflow etc - hw or software?

