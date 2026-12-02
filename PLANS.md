## Not in the language (yet)

- ord/chr, str/text; array <-> str/text; ('i'$c) 'c'$i "c"$i 't'$t "s"%s as%'' at%"," %as %at at%","
- \>0 \>1 read line from stdin, read one char interactively;
- map/reduce; comprehension [x for x::y] or other for forms;
- array ops on elements: a+b, a+x, a<1, a==0, a+=k; etc;
- a[i..j] op= v (only assignment implemented);
- match: `a === b` compare as a whole (1 2 3 == 2 2 2 -> 0 1 0; 1 2 3 === 2 2 2 -> 0);
- array ops: take drop etc; a++b; a++=b; a++e; a++=e; delete etc;
- join string array: `a%','`; split string: `s%','`, `%s`;
- str ops unary ~ & | ~ str+str or str+str1 or str+int or str1+str or int+str1;
- may also have :: for something; e.g. some enumerator or so;
- string array indexing a[i..j].[k..l] b.[k..l];
- each substr: a.[k..m], each fn?: a.fn(...);
- apply scalar fn to array;
- sort;
- error processing: return res,error; error gets to \_error - either check it later or;
- have alerted calls like \*f(...) or f!(...) which raise runtime error;
- maybe try-catch expression (d.get(k,m)) like expr or_else expr_when_failure;
- ask about exceptions;
- negative n cycles from the end: -5$1 2 3 -> 2 3 1 2 3; probably not needed;
- implicit conversion on assignment (strict now); on calls; rules;
- input (no way to read a value yet); get;
- print --> put;
- parameters (argv argc env);
- preprocessor (`%V`): if %V: ... x+%V and -dV and -dV=100; optimize if 0: ...;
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
- dictionaries, sets, tuples;
- structures; classes;
- enums;
- bool?; #true, #false or 0# 1#;
- big integers;
- many int and float types (other sizes);
- `else` on loops -- not sure;
- `select` or `switch` or `case` statement;
- `break 2` or `break break`;
- radix 3..36 literals 3#122 8#377 36#zzz;
- date 2026.11.29 and time 11:06:23 and timestamp literals;
- `#'...'` hex strings;
- `"^ctrl..."` multi-line strings, with/without indents, with/without interpretation, etc.
- integer overflow detection as option; pragmas & cli options (TODO_pragmas.txt);
- more operations on strings, numbers;
- standard library (functions and/or operators):
  - os/file system: open/close, read/write, properties, dir, start, current_time;
  - strings: replace, regex;
  - math functions (sqrt, sin, cos, tan, atan (atan2), exp, log);
  - time, date, etc;
  - json;
- modules, import;
- `function f(x):y` === `f=\(x):y`? stackless? i doubt;
- checking that every path of a function returns a value of the declared kind;
- optimization;
- if it's not too much work (≈10%), make an option to print out AST. This is rather optional;
- if it's not too much work (≈10%), make an option to print out Assembler listing. This is VERY optional;
- like in PL/I, dump vars with their types. Very optional too.

os/sys
start process [wait] path [args...] -> rc
dir path -> list of strings (skipping . and ..) add \\* dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY
filestat -> dir/file/other size created modified
exists path/isfile path/isdir path
read bytes path -> blob   write p,b
read strings path -> array of text    write p,at
read str/text from console -> s/t
path join, split, base/dir/extname, abspath
mkdir, rmdir, delete, copy, move, cwd
