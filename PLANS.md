## Not in the language (yet)
- version 11.0 = version 65

- delete a[i] for array and dict;
- array ops: take drop delete etc;
- dict scalar ops - on the same keys, not actually needed;
- d[ ['a','b','c'] ] = 1 2 3;
- preprocessor (`%V`): if %V: ... 10^+%V (str) and -dV and -dV=100; optimize if 0: ...;
- include/import: `%literalstr`; don't import twice; \_var - no export;
- int literal in float op - convert to float at compile time; one command - fast;
- parameters (argv argc env);
- built-ins like %DATE, %FILENAME, %MAIN etc. -- no;
- make manual/tutorial
- date 2026.11.29 (and time 11:06:23) and timestamp literals;
- date and timestamp parts with @: d@1 2 3 7 \_3; ts@1 2 3 4 5 6 7 \_3 \_6 0
- sort -- see examples;
- big integers -- see examples;
- integer overflow detection as option; pragmas & cli options (##pragmas);
- \>0 \>1 read line from stdin, read one char interactively;
- input (no way to read a value yet); get;
- map fn? probably no b/c list compreh. is enough;
- stmt blocks inside expr: \: body | \{ body } -- must have return|=
- string array indexing a[i..j].[k..l] b.[k..l];
- each substr: a.[k..m], each fn?: a.fn(...);
- error processing: return res,error; error gets to \_error - either check it later or;
- have alerted calls like \*f(...) or f!(...) which raise runtime error;
- maybe try-catch expression (d.get(k,m)) like expr or_else expr_when_failure;
- ask about exceptions;
- negative n cycles from the end: -5$1 2 3 -> 2 3 1 2 3; probably not needed;
- implicit conversion on assignment (strict now); on calls; rules;
- print/! --> put -- maybe no;
- sys/lib fns \10....99; fn aliases \name = \fn;
- multi-value with split (a,b,\*c = x,y,p,q,r);
- named and optional fn arguments; \*c in arguments;
- fn(x,...) <=> x.fn(...); Uniform Function Call Syntax (UFCS);
- fn(x) <=> fn x; statement fn x,y,...;
- `f(1)` and `f(1.5)` cannot both be called in this order, but the reverse is ok;
- overloaded fns: f(1), f(1.5) - how specify w/o types? not sure;
- short strings 0-7 chars kept in 64-bit words;
- flexible string representation: 1/2/4 byts per chars as needed;
- maybe string literals in one table;
- float literals: #i #n #p #t #inf -#inf #nan #pi #tau (or like in J?) `^1` `@1`;
- print -0.0 as 0.0; unclear if needed;
- sets, tuples;
- structures; classes;
- enums;
- bool?; #true, #false or 0# 1#;
- many int and float types (other sizes);
- `else` on loops -- not sure;
- `break 2` or `break break`;
- radix 3..36 literals 3#122 8#377 36#zzz;
- `#'...'` hex strings;
- `"^ctrl..."` multi-line strings, with/without indents, with/without interpretation, etc.
- more operations on strings, numbers;
- standard library (functions and/or operators);
- modules, import;
- `function f(x):y` === `f=\(x):y`? stackless? i doubt;
- ? m3 Jan...Dec, m4 January...December, d3 001...365 (or n1,n2,n3)
- ? h1 1...12, h2 01...12, a1 a/p, a2 am/pm, A1 A/P, A2 AM/PM, w4 Monday...Sunday
- checking that every path of a function returns a value of the declared kind;
- optimization - of the target program;
- optimization - of the compiler; split ka.py into several files? ask;
- option to print out AST. This is rather optional;
- option to print out Assembler listing. This is VERY optional;
- like in PL/I, dump vars with their types. Very optional too.

---

## pragmas

command line options and pragmas

-wuv - warn unused vars                 %+w
-civ + check init                       %-i
-cas + check assert                     %-a
-cio   check integer overlow            %-v
-cbd + check bounds (range, stack)      %-b
-cnl   check null?                      %-n
-zdv   check zerodiv?                   %-z
-cfp   check fp (result inf,nan,ufl)?   %+f
-rhu - round half up
-dbh - debug heap

-e -c -o -k -v -h already present

zdiv, fp overflow etc - hw or software?

inline fns; struct packing

Comparison tolerance, output.precision -- not worth, don't do
-- abs(a-b) and CT\*max(abs(a),abs(b))

i think at file level it must be this way: when a piece of code is compiled that needs
such flag (i.e. int a = b + c;), a global file flag is set "flag is used" (if it was
set as compiler option, fine). naturally, initially it's "flag not used". then when we
see construction #pragma check(ovf,on), we check this flag - if it's not yet used, great,
we just set this option. if it is 'used' - it means that the flag is set later than it
should have been. That "latch" or "seal" mechanism (flag_used state tracking) is a
classic, rock-solid compiler design pattern the moment any code actually consumes it.
OVF.is_locked = true

integer overflow. it's integer overflow which hardware doesn't detect. so we have a flag
to checking that too. (also for MININT/-1, MININT\*-1, -MININT)

zerodiv - always. hardware traps it.

zdiv, fp overflow etc - hw or software?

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

