# NOTES for Claude/Gemini (working notes on the Kota compiler)

Read this first in every new session, then LANGUAGE.md (the language), then skim `kota.py`. Reasons
behind decisions: docs/IMPLEMENTATION.txt. History: RELEASE_NOTES.md. The next tasks are given in the
chat.

## Functions without hints (done in 128; IMPLEMENTATION.txt section 104)
- Uncalled functions are only checked; top-level functions get one version per argument types.
- Open, if the owner wants them: versions for nested functions, literals and `*c` functions; the
  hints in `examples/security.ko` can be removed (tried on a copy: it compiles and runs).

## Code style (owner, 136; LIBRARY.txt and everywhere it applies)
- No blank before the parenthesis: `if(…)`, `for(…)`, `while(…)`.
- `{` never ends a line on the right; it stands at the start of a line, where it opens the block.
- In C: `++n` `--n`, never postfix when the old value is not used.
- Tests: `tests/039_blocks_as_statements.ko` keeps one `{` at the end of a line, as how not to do it.
- `{}` is bad everywhere except as a function body (there it is tradition, not good practice): use `skip`.
- `for i=..n` counts; `for i::..n` builds the array first.

## Records (134; IMPLEMENTATION.txt section 110; print and `===` in 136, section 112)
- Left for later by the owner: inheritance, records of several types, cycles. Mutable strings
  (`@<`, `@>` for 1,2,4,8 bytes) were discussed and postponed.

## Where the files are (owner, version 109)
- **Root:** `kota.py`, `rt.py`, `README.md`, `LANGUAGE.md` (its operator table is HTML, to stay within
  the width), `NOTES.md`, `RELEASE_NOTES.md`, `kota.vim`, `kota.ico`, `kota.reg`.
- **docs/:** `IMPLEMENTATION.txt`, `LIBRARY.txt`, `PLANS.md`, `characters.txt`, `ops_table.txt`,
  `compile-errors-warnings.md`, `runtime-errors.md`. A bare name of one of these (here or in other
  files) means the file in docs/.
- **tests/, tests/results/, tools/:** as before.
- **Not official:** `examples/`, `performance/`, `private_docs/` (the owner adds and removes them): pay
  no attention to them; this replaces older lines here about keeping them compiling.
- `ops.xlsx` / `ops.png` are not in the tree now; their relation to `ops_table.txt` is to be settled
  some day.

## What the documents need not say (owner)
- `characters.txt` only mentions the characters and `ops_table.txt` the operators: not all their
  features and options.
- No notes like "needs Windows 8": running on Windows 10 and 11 is what matters.
- Nothing obvious.

## Dates and times (done in 110, 111; IMPLEMENTATION.txt sections 86, 87)
- Dates CJD, timestamps TS_BASE-based and local, `?1` UTC, `\70(0..2)`, `\71` make date, `\72` make
  timestamp, `\73` parse date, `\74` parse timestamp; `\79` is gone; `\7` is internal.
- Proleptic Gregorian; CJD 0 = -4713.11.24; a year below 0 is `_yyyy` in literals and `\73` / `\74`
  (`y4` prints `_` too). `\73` / `\74` end the program on a bad string.
- Conversion functions for the owner's examples: `tests/230_time_conversions.ko`.

## Texts in formats (done in 114; the owner: as little work as possible)
- `<text>`: no `<` `>` inside, no escapes. Numbers and strings: at the ends only. Date formats: also
  inside; brackets are never printed. No check of `?'...'` or of formats made at run time for dates.

## Paths (done in 115)
- `\91` abspath, `\92` split (two values), `\93` join, `\94` current directory, `\96` program path.
- `\99` start-process done in 116 (no capture of output); `\8`, `\9` are internal.

## 0. Working agreement and rules for the files
- The user designs the language, runs `python rt.py` on real Windows and pastes failures. Claude
  cannot run Windows; Claude checks code with the Unicorn emulator (`tools/emu.py`;
  `pip install unicorn pefile`, `python rt.py --emu`). Keystone (`pip install keystone-engine`) is
  only needed to rebuild the machine-code blocks of the runtime (`tools/*.asm`).
- The compiler stays a single file, pure Python 3, no dependencies, emitting the PE itself.
  In theory, it must run on Python 3.11 too (no backslash and no quote of the same kind inside an
  f-string expression: 3.12 only); all the development should stay normally on 3.12, and you can
  check with 3.11 ONLY on a special demand (`uv python install 3.11`).
- Every language change = `kota.py` + `LANGUAGE.md` + tests, and a line in `RELEASE_NOTES.md`;
  decisions and their reasons go to `IMPLEMENTATION.txt`.
- **Document split (the owner's rules):** LANGUAGE.md = the language as its user sees it: short but
  complete, no implementation details. IMPLEMENTATION.txt = the details of all internal things worth
  knowing (decisions, reasons, alternatives, memory layouts, algorithms, issues); it completes
  LANGUAGE.md and has numbered sections that other files refer to: after a renumbering check every
  "section N" in all files. RELEASE_NOTES.md = no details, a list of what changed per version,
  newest first (no "current state" part: the owner removed it); old entries are history and keep the
  names of their time (old file and test names). LIBRARY.txt = the runtime routines as C (add every
  new routine).
  NOTES.md = this file, only for me. README.md = what the files are and how to run. PLANS.md = the
  owner's private list of plans.
- Rules of the owner: do only what was asked, his time is limited (do not start changes or run
  commands that were not asked for). If the language definition has conflicts or unclear cases, ask
  before implementing; simple solutions are fine, he says what may be skipped. PLANS.md is private:
  do not raise or ask about its items until he asks. Do not suggest documenting facts that follow
  directly from the grammar (noise). Prime test: never run it on big numbers (10^12 and larger) in
  tests, fuzz tools or by hand.
- Delivery: a zip of the project (not 7z); for a small change only the changed files (`kota.py` and
  the documents) are welcome.
- **Version:** the `VERSION` constant in `kota.py` (no command line option for it, the user asked
  for none). Bump it for every delivery to the user and add an entry on top of RELEASE_NOTES.md.
  Since 76 (user) versions are plain numbers: 76, 77, ... (the zip: `kota76.zip`).
- Side files of the owner: `docs/characters.txt` and `docs/ops_table.txt`; update them when asked.
- **Style:** 2 spaces per indentation level in `.py` and `.ko` files (also continuation lines).
  Numbered tests mostly use `assert` and `print 'ok'` (default `tests/results/ok.expected`);
  `er*` tests carry `-- ERROR: ...` at the failing line.
- **Names of the tests (user, 11.16; 92):** `NNN_name` (numbered, the old ones), `erNNN_*` (a
  compile error, 001..413), `rtNNN_*` (a runtime error, 001..156), `hpNN_*` (heap statistics,
  01..38), `warn_*` (a warning). Each class is numbered by itself, a new test takes the next number
  (version 92 renamed `err_*`, `rt_*`, `heap_N_*`; the old names are in the history; `err_type_*`
  and the like in IMPLEMENTATION.txt are old names too, the new names are in the same alphabetical
  order). No new classes of names. (The class `ftr_*` of feature tests was numbered in version 81,
  at the owner's wish.) The tests of file operations write `tmp_test_*.txt` in the project folder;
  rt.py removes them. Helper modules of the tests: `tests/mod_*.ko`;
  `tests/results/NAME.{expected,error,warn,exit,in,args,defs}`.
- **Loops (user, 11.16):** never `while 1:` (also in tests and in the library written in Kota):
  the endless loop is `for:`; the compiler warns about `while 1`.
- **Brackets (user, 6.3):** blanks between arguments -> blanks also after `(` and before `)`:
  `f( first, second )`; short cases (a few arguments, short names) -> no blanks: `f(a,b)`,
  `fn(T1,T2)->R`. Same for `[]`. Use it in new code and docs; fix old code only when it is free.
- Expected outputs are derived by hand or by an independent reference (Python), not copied from the
  compiler: a wrong expectation was found several times.
- The user thinks in small steps, wants "as simple as you can", accepts pragmatic limits and says
  what may be skipped. Ask before big redesigns; do the whole job of a requested feature (parser,
  checker, codegen, docs, tests). Keep answers short: what changed, notable behaviour/limits, open
  questions, how it was verified.
- End of a session: update docs and tests, bump version, zip, present it. A new version updates the
  documents too (also `compile-errors-warnings.md` and `runtime-errors.md`).
- **Line width:** write at about 100 columns, but do not be pedantic and do not spend time on it:
  `python tools/check_docs.py` once in a few versions is enough.
- Tests that no longer make sense are removed together with their files in `tests/results/`.
- **History:**  The language was called "Tiny" with extension `.tiny` until version 2, when it
  became Ka/`.ka` (compiler `ka.py`); in version 7.0 it became Kota/`.ko` (compiler `kota.py`).)

## 1. Pipeline (kota.py)
`strip_comments` -> `tokenize` -> `Parser` (AST of tuples + `Scope` objects) -> `Checker` (static
types) -> `InitCheck` (assigned before use) -> `CodeGen.analyze` (captures) -> `CodeGen` (x86-64
bytes via `Asm`) -> `build_pe` (PE32+ writer). `compile_source(src, warnings=None)` does it all;
`CompileError` carries messages `line N: ...`; warnings are collected, never fatal.

### Source preparation and lexer
- No TAB check: the lexer simply has no rule for it (error outside strings/comments).
- `strip_comments` is string-aware. `--` and `#` comments become spaces; `--[[ ... ]]` (2+ brackets,
  10.7) becomes U+DC00 plus U+DC01 per newline inside (lexer: blank, line count only). `# ` (hash +
  space, or hash at the end of a line, not right after a digit) comments to the end of the line; the
  scan loop for plain text stops at `#` as well as at quotes and `-`.
- Token = `(kind, value, line)`; kinds `num hex flt id kw str op nl indent dedent eof`. `hex` tokens
  (also binary literals) carry the value wrapped to signed 64 bit; `flt` carries a Python float;
  `str` carries `(bytes, 'b'|'u')`. Strings are scanned by hand (`lex_string`). Numbers: `flt` regex
  first (`digits[.digits][e..]`), else `\d\w*(?:#\w*)?` is taken whole and validated: binary
  `2#...`, hex `0x...` (same `hex` token as `#ff`), decimal; the error message depends on the shape.
- `nl` is emitted only when the line is finished: not while paren depth > 0, not after a
  continuation operator (`CONT_OPS`: operators, `op=` forms, `\`, `,`, `?`, `!`).
- Indentation: spaces only; one indent stack per open `{`; INDENT only if the previous line ended
  with `:`; a line starting with `}` skips indentation processing.
- Operators are matched longest first (3-char forms, then 2-char, then single). `^ \ @ ?` are plain
  `op` tokens; the parser decides (`^`: power vs. global prefix; `\`: function start vs. integer
  division; `@`: enclosing-function variable; `?`: conditional).

### Parser
- Recursive descent. `end_stmt()` accepts `;`, nl, a closing `)`/`,` (only when the innermost open
  bracket is `(`, tracked in `self.ctx`), `}`, `{`, eof/dedent, `else`/`elif`, or a statement
  keyword (`STMT_KW`, `function`). `\` is NOT a statement boundary any more (it is a binary operator
  after an operand).
- `closed_at`: a nested body may already have consumed the line end; `end_stmt` returns at once when
  `self.i == self.closed_at`.
- `!` ends a one-line body when the innermost open construct is the middle part of `c ? a ! b`:
  `cond()` pushes `?` on `ctx` around the middle expression, `end_stmt()` and `at_end()` accept `!`
  when `?` is on top.
- `block(allman=True)`: brace block / `:`-indented / `:`-one-line (`stmt()` repeated while
  `body_continues()`). `{...}` is a statement (`("block", stmts)`). `block()` counts `self.nblock`.
- `if_stmt`: after the then-block skip newlines and look for `elif`/`else` (restore if none):
  dangling else binds to the nearest `if`.
- `=` at statement start is `return`. `skip` is the empty statement. Compound assignment: `assign()`
  takes `=` or an `op=` and desugars `x op= e` to `x = x op e` (`&&=`/`||=` -> and/or nodes).
- Functions: `function`/`\` + `name (` or `name param` = definition (`fn_def`, two tokens of
  lookahead in `stmt()`), else a literal. Parameters `(a, b)` or one bare name (`parse_function`).
  `parse_function` saves and resets `self.nblock` (a function body starts counting again).
- `assert c[, r]` is rewritten in `Parser.stmt` to
  `("if", ("not", c, "in 'assert'"), [print, exit 1], [], line)`: nothing after the parser knows it
  (the third item of `"not"` is the text of the checker's message). `render_tokens()` rebuilds the
  condition text for the report from the tokens; `print_item()` parses one item of `print` and the
  report. `CHECK_ASSERTS = False` makes the parser return `("skip",)`.
- Expression levels low to high: `rng` (`..n` `m..n`, `("range", lo|None, hi, incl, line)`; the
  bounds of `for` and `[]` are read with `cond` so the dots stay a notation there) `cond` `or_`
  `and_` `eq` `cmp` `mk` (`++` `#:`) `add` (`+ - ~ |`) `mul` (`* / % \\`, the shifts and rotations,
  `&`) `power`
  `unary` `postfix`. `chain()` builds `("cmp", ops, operands)` for 2+ comparisons of one level.
  `power()` = `unary ['^' power | '$' power | '@' power]` (`$` reshape and format, `@` code of
  a character); `-5`/`-1.5` are folded into literals. `unary()` takes the prefix
  operators `+ - ~ ! ? | * < >` (`<x` floor and `>x` ceiling become `("floor", e)` / `("ceil", e)`;
  `-s` is `("neg", e)` on a str/text and calls `rt_strrev` / `rt_textrev`); `+x` becomes
  `("pos", e)` (identity for numbers, upper case for str/text: `rt_strupper` / `rt_textupper`);
  `?x`, `|x` and `::x` become `("rand", e)`, `("abs", e)`, `("prime", e)`; `*x` is
  `("scatter", e, line)`, only for the arguments of a call (`Checker.packed_call`).
- Chained assignment: `assign()` collects `a = b = c = e` (`chain_target()`), builds
  `c = e; b = c; a = b` as a `("block", [...])`; `assign_node()` makes one assignment (constants,
  declare).
- Print items: `string_item()` takes one literal or a parenthesised one; if more follows
  (`'a' + 'b'`) the parser goes back and parses an expression. A string literal elsewhere is a
  value: `("bstr", i)` / `("btext", i)` indexing `Parser.byte_strings` (bytes) /
  `Parser.text_strings` (lists of code points).
- AST (line last): statements `("assign",name,expr,line,mode[,True])` (6th element = constant
  definition) `("print",items,line) ("if",c,then,else,line) ("while",c,body,line) ("exit",e,line)
  ("exprstmt",e,line) ("return",e|None,line) ("fn",Scope) ("block",stmts) ("skip",) ("break",)
  ("continue",)`; expressions `("num",n) ("flt",x) ("var",name,line,mode) ("call",callee,args,line)
  ("fnlit",Scope) ("bin",op,l,r) ("cmp",ops,xs) ("cond",c,a,b) ("and"|"or",l,r)
  ("pos"|"neg"|"not"|"bnot"|"rand"|"abs"|"prime",e) ("bstr"|"btext",i)`; `("not",e,text)` may carry
  the text of the type error message (`assert`). `mode`: None, `^` (global), `@` (enclosing
  function).
- **void:** `Parser.return_stmt` records `Scope.ret_value_line` / `ret_naked_line` (mixing them is
  an error); `Checker.fn_ty` gives `VOID` as the result type when there is no `return expr`.
  `Checker.need_value` (assignment, arguments, `return`; a pending `value` constraint while the type
  is unknown) and `need_num` reject void; an expression statement accepts it. Not checked: that a
  function with a result returns on all paths (IMPLEMENTATION.txt section 16).
- Scopes: `Scope` per function plus the global scope (`parent is None`). `declare(name, mode, line)`
  registers assigned names; `globals_decl` / `nonlocal_decl` record names used as `^x` / `@x` (a
  name cannot be both local and marked). `^x` in a function also creates the global slot and adds it
  to `fn_globals`.
- **Constants:** `is_const_name` (capitals/digits/`_`, one capital). `assign()` calls
  `define_const()`: allowed when `self.nblock == 0` at program level or `== 1` in a function body
  (the body is one block), once per scope (`Scope.consts`: name -> line), never as `^X`/`@X` in a
  function. The value is any expression and the assignment runs in place (the 6th element of the
  assign node only marks the definition). Parameters with constant-like names are rejected in
  `parse_function`.
- No warnings by default: `WARN_UNUSED_VALUE` (module constant, False) switches the "expression
  statement that is not a call" warning on; options and pragmas will control it later.

### Name resolution (`Resolver.lookup`)
Shared by Checker and CodeGen. `lookup(name, scope, line, mode)` -> `("g",name)` |
`("l",scope,name)` | `("f",owner,name)`. `^` -> global; `@` -> nearest enclosing function owning the
name; plain names follow `globals_decl` / `nonlocal_decl`, then local, then enclosing functions,
then globals.

### Type checker (`Checker`)
- Monomorphic unification. `Ty` kinds `int`, `float`, `str`, `text`, `fn(params, ret)`, `var`.
  Variables keyed `("g",name)` or `(scope,name)`; every function has a type with a fresh variable
  per parameter and result (`fn_ty`); bodies are checked once (`check_body`). No occurs check;
  `unify_raw` skips pairs already being compared; `show()` cuts cycles.
- Operators whose result type depends on operand types that may be unknown yet (`+ - * % ^`,
  `== !=`, `?:`) are constraints (`arith`, `eq`, `order`, `cond`, `num` in `Checker.pending`),
  settled by `step()` / `solve()`; `finish()` makes what is still unknown int. `abs` (`|x`: int ->
  int, float -> float, str/text -> int; the result is a fresh variable until the operand type is
  known) is a constraint too; `prime` (`*n`) just needs an int (`operand()`). `/` (float result) and
  `\` (int result) only need numeric operands (`need_num`; `need_num(..., True)` also accepts
  `str`/`text`: `print`, `?`; `need_num(..., "truth")` also accepts functions: conditions, `&&` `||`
  `!`, `assert`). `+` on strings is in `arith`, string comparisons in `eq`/`order` (both sides the
  same string type, `same_string`). Assignments, arguments, returns use plain `unify` (strict).
- `Checker.types` maps `id(expression node)` to its `Ty` (the AST must stay alive; `compile_source`
  keeps it). Bare `return` / falling off the end are not unified; a function without `return expr`
  has the result type `VOID`.

- 9.0: `index` is `("index", res, base, line, idx type)` (an int index gives an item, an array of
  ints an array/string), `istore` and `sstore` (slice store) use the constraint
  `("istore", array type, index type, value type, line)`; the value of a store is an array if its
  type is an array, else one item. Slices are `("slice", e, lo, hi, line, incl)`, ranges
  `("range", lo, hi, incl, line)`.

### Assignment before use (`InitCheck`) and function names
- `InitCheck` (after the Checker, before the code generator) is the definite-assignment analysis
  described in IMPLEMENTATION.txt section 10: phase 1 collects the scopes and `ext` (keys assigned
  from another scope), phase 2 walks every scope in execution order with `InitState(must, may)`
  (None = unreachable) and records call sites and exits; reads of variables of other scopes are
  decided at the end (`deferred`). Results: `check_reads` (ids of var nodes whose read must check
  the flag) and `flagged` (keys of the variables that need a flag). A read that is certainly wrong
  is a compile error with the old messages. Keys are `("g", name)` for globals and `(scope, name)`
  otherwise, as in `Checker.key`.
- A name defined with `function` cannot be assigned: `Checker.stmt` (assign) looks up the scope of
  the target and rejects names in its `named_fns`.

### Code generation
- Values are 64-bit words; a float is a double's bit pattern. Expression result in **rax**. Binary
  ops: eval left, `push rax`, eval right, `mov rcx,rax`, `pop rax`. Generated code uses only
  rax/rcx/rdx as scratch (xmm0-xmm2 for floats); runtime routines may clobber rcx, rdx, r8-r11, rsi,
  rdi, rbx, r12-r15, rax, xmm0-xmm3 and preserve rbp/rsp. No value stays in a register across a
  call.
- `CodeGen.tk(e)` gives the type of a node (`int`/`float`/`str`/`text`/`fn`/`array`; unknown = int).
  Unary operators (8.1): the parser makes
  `pos neg not bnot rand abs prime(%) sqrt(/) lo(<<) hi(>>)`; `lo`/`hi`/`bnot`/`pos` are dispatched
  by `tk` in the code generator (IMPLEMENTATION.txt 19). `PTR_KINDS` are the object kinds: their
  expression results are OWNED references (reference counting, IMPLEMENTATION.txt 18: `incref` on
  variable reads, `release` / `release_keep` / `release_slot` of temporaries, `var_store(..., kind)`
  releases the old value, one `fn_exit` label per function releases the frame). Float arithmetic:
  `load_xmm` (movq for floats, cvtsi2sd for ints), `addsd` ... ; `/` and `%` and `\` check the
  divisor bits (`shl 1` ignores the sign) and jump to `rt_divzero`. `fcmp_false(op, label)` compares
  with `ucomisd` (nan-correct); `test_rax(kind)` is the truth test (floats: `shl rcx,1`). Int `\`
  and `%` are floored: `cqo; idiv`, then if the remainder is not 0 and its sign differs from the
  divisor's (`xor` of the two, `jns`), `dec rax` (for `\`) or `add rdx,rcx` (for `%`). Float `%`:
  `call rt_fmodfloor` (in `runtime()`: calls `rt_fmod`, then adds `y` if the remainder is not 0 and
  its sign differs from `y`'s; a zero becomes +0.0; returns the plain fmod in xmm4 and a 0/1 flag in
  edx). Float `\`: `movapd xmm2,xmm0; call rt_fmodfloor; subsd xmm2,xmm4; divsd xmm2,xmm1; cvtsd2si
  rax,xmm2; sub rax,rdx`. The division result is only nearly an integer (`a - fmod` can be rounded:
  13276.999999999998), so it is rounded to nearest (`cvtsd2si`), not truncated.
- Shifts: count `< 0` -> negate and use the opposite shift; `> 63` (unsigned compare) -> 0 (`+>`:
  sign fill; negative: 0); rotates: `rol/ror rax,cl` (count modulo 64 by the hardware).
- Chained comparison: the previous operand lives at `[rsp]`; each link jumps to a fail label
  (`FAIL_CC`, or `fcmp_false` for floats). Int power: square-and-multiply loop inline.
- Runtime routines (`rt_print_str`, `rt_print_int`, `rt_print_float`, `rt_print_value_str/text`,
  `rt_alloc`, `rt_strcat/textcat/strcmp/textcmp`, `rt_time_*`, `rt_divzero`, `rt_notfn`, `rt_nomem`,
  ...; the list is LIBRARY.txt) set up their own aligned frame; `exit_process` aligns too.
- Strings: a literal is `lea rax,[bstr:i]` / `[btext:i]` (a static object in `.data`; the empty one
  is `xor eax,eax`); `+` and the comparisons of strings call the routines above (`CodeGen.expr`,
  kinds `str`/`text` in the `bin` and `cmp` cases).
- `|x`: `sar/xor/sub` for ints, `btr rax,63` for floats, `test rax,rax / jz / mov rax,[rax]` for
  str/text. `*n`: `call rt_isprime`. `assert`: nothing (see the parser).
- 9.3: `("aeq", a, b, line)` is `a ~~ b` (`===` before 77; `rt_arr_eq`); the binary `& | ~` are
  checked by the constraint `bits` (ints or strs) and generated by `rt_str_bits` +
  `rt_str_bits_fill` when a side is a str; the format type `c` is handled in `rt_format_value` (a
  one-character string on the frame); the comprehension node is now
  `("comp", init, count, [loop], line)`.
- 9.2: `("comp", [loop], line)` and the statement `("cpush", e, line)` (in the loop body) are the
  list comprehension; names of its loop variables are renamed by `Parser.renames` while `e` and the
  `if` are parsed; the array of the result is in a stack slot during the loop; `rt_comp_grow` is in
  `CodeGen.runtime` next to `rt_split`. A new statement or expression node needs the checker,
  `InitCheck.collect`/`stmt`/`expr`, `CodeGen.analyze`/`a_expr` and `CodeGen.stmt`/`expr`.
- 9.1: `fmt$x` is the node `reshape` whose left operand is a str or a text (checked by `step` kind
  `dollar` when the type is not known yet); `rfile` is `>s`; `%s` is the node `prime` of a str or a
  text; `rt_read_file` and `rt_split` are written with `a.emit` in `CodeGen.runtime` (before the
  reference counting section), `rt_split_word` is in tools/int_rt.asm; the emulator (tools/emu.py)
  fakes CreateFileW, GetFileSizeEx, ReadFile (files), CloseHandle.
- 9.0 arrays: `a[i..j]` = `rt_slice_range` + `rt_arr_part`; `a[idx]` = `rt_arr_gather` /
  `rt_str_gather`; `m..n` = `rt_arr_iota`; every store with an array of indexes (also a slice store,
  through an iota array) = `CodeGen.put_items` -> `rt_arr_put` (the replaced objects go to an array
  `old` that is released); `rt_slice_wr` checks the bounds of a slice store; `cow_array` is the copy
  on write of the variable.
- `Asm.rip(opcode_bytes, symbol)`: instruction whose last 4 bytes are the rip-relative disp32.
  `call/jmp/jcc` take labels (rel32). `lea rax,[rip+label]` = `48 8D 05` + `_ref`.
- **Calling convention (own):** caller pushes arguments left to right, evaluates the callee (closure
  pointer) into rax, null check (`rt_notfn`), `push rax`, `call [rax]`. Callee:
  `push rbp; mov rbp,rsp; push 0 * nlocals`, `ret 8*(nparams+1)`. Frame: `[rbp+16]` closure pointer,
  params above, locals below.
- **Closure object:** `[code address, number of boxes (static closures: nparams, unused), box ptr 0,
  ...]`, header word before it (kind 1). Closures without free variables share one static 16-byte
  object (with an immortal header) in `.data`; others are `rt_alloc`ed. Locals/params captured by
  nested functions live in 8-byte heap boxes (`analyze` finds them); free variables are reached
  through the closure.
- **Scope entry:** `hoist(scope)` creates the closures of all `named_fns`. Constants and variables
  are assigned where their statements are. `alloc_flags()` gives every variable in
  `InitCheck.flagged` a hidden flag (a data slot for a global, a frame slot for a local, the second
  quadword of its 16-byte box for a captured variable); `var_store` sets it, `var_load(check=True)`
  tests it and jumps to a per-name stub (`stub_label`, `emit_uninit_stubs`) that prints
  `runtime error: variable 'x' is not initialized`. `CHECK_INIT = False` removes the flags.
- Random numbers: `("rand", e)` -> `rt_rand_int` / `rt_rand_float` (operand in rax; `rt_next_u64` is
  SplitMix64 on the 8 bytes at `state`; a float that is not above 0.0 and NaN end in `rt_badrand`;
  `?1` jumps to `rt_time_us`; a str/text operand calls `rt_time_str`/`rt_time_text`); written in
  `runtime()` with the compact bracket style.
- Program start: GetStdHandle(stdout), `SetConsoleOutputCP(65001)`, GetProcessHeap.
- **Machine-code blocks** (`FLOAT_RT`, `TIME_RT`, `INT_RT`, `DICT_RT`, `FILE_RT` between their
  BEGIN/END markers in kota.py): generated from `tools/float_rt.asm`, `tools/time_rt.asm`,
  `tools/int_rt.asm`, `tools/dict_rt.asm`, `tools/file_rt.asm` by `tools/build_float_rt.py` (Keystone
  assembles single instructions; the script does labels, rel32 jumps and calls of `jo`.. `jb`, `db`
  bytes, `lea rax,[rip+label]` and, since 104, `call qword ptr [rip + Name]` for a Windows function).
  Edit an .asm, run `python tools/build_float_rt.py` (rewrites kota.py between the markers), then
  the fuzz tool of the block. The blocks are position independent. A routine may call another one
  (`call rt_alloc`) and Windows (`call qword ptr [rip + GetLocalTime]`): the relocations go to
  `a.refs` (routines) or `a.fix` (imports). `rt_time_us`, `rt_time_text`, `rt_time_str`, `rt_date`,
  `rt_fmt_datetime_*` (time_rt.asm) and `rt_create` and the file routines (file_rt.asm) are such
  routines; the other runtime routines are still written by hand in `runtime()`. `rt_date_tjd` is
  the old `rt_date` of int_rt.asm (days from 1968.05.24); `rt_date` (time_rt.asm) takes an MJD or a
  timestamp.
- **Pruning** (105): `Asm.prune` runs after `runtime()` and before `resolve_labels`. A routine is the
  code from a label `rt_...` (or a label that the program refers to) to the next one; it stays if the
  program or a kept routine refers to one of its labels, or if the routine before it, that stays, does
  not end with `ret` or `jmp` (a fall-through). A hello-world .exe is 6 KB instead of 30 KB.
  `KOTA_NO_PRUNE=1`
  (environment) or `PRUNE_RUNTIME = False` keeps everything: use it to find out whether a crash is the
  fault of the pruning (`assert lab in self.labels` says "the routine ... is needed but was left out").
  A new runtime routine must be reached by `a.call` / `a.jmp` / `a.jcc` / `a.refs`: an address that is
  built in another way (a table of addresses, a computed jump) is not seen.
  - Float: `rt_fmt_float` (rax = bits, rdx = buffer -> rax = length), `rt_fpow` (xmm0, xmm1 -> xmm0,
    edx = error code), `rt_fmod` (exact integer algorithm); they set the x87 control word
    themselves. `rt_print_float` (in `runtime()`) calls `rt_fmt_float` and `rt_print_str`.
  - Time: `rt_utf8_to_text`, `rt_text_to_utf8`, `rt_time_format` (registers in the header of the
    .asm); `rt_time_us`, `rt_time_text`, `rt_time_str` are in `runtime()`.
  - Int: `rt_isprime` (rax = n -> rax = 0/1); `rt_upper_str`, `rt_upper_text`, `rt_reverse_str`,
    `rt_reverse_text` (rsi = source contents, rdi = destination contents, rcx = count; the wrappers
    `rt_strupper`/`rt_textupper`/`rt_strrev`/`rt_textrev` in `runtime()` allocate; `upper_table` is
    the data at the end of `rt_upper_text`: it stays inside that routine).

### PE writer (`build_pe`)
- Sections `.text` (RX) at 0x1000, `.idata` (RW), `.data` (RW). ImageBase 0x140000000, no relocs,
  console subsystem, 1 MB stack. kernel32 imports (`IMPORTS`): GetStdHandle, WriteFile,
  SetConsoleOutputCP, ExitProcess, GetProcessHeap, HeapAlloc, GetSystemTimePreciseAsFileTime,
  GetLocalTime.
- `.data`: 0 stdout handle, 8 unused, 0x10 `written`, 0x18 heap handle, 0x20..0x40 number buffer,
  0x40 random generator state (the initial value is written by `build_pe`), 0x48..0x80 unused, then
  globals (8 bytes each), static closures (16 each), then the print/error strings (lengths are
  explicit; NUL inside strings is fine). String objects of the program (`bstr:i`, `btext:i`,
  8-aligned, each preceded by an 8-byte immortal reference-count header,
  `[u64 length][bytes or u32s]`) follow them; the empty string has no object. Strings 0..7 are
  reserved for the runtime (newline, division by zero, unset function, negative exponent, bad power,
  bad `?` argument, out of memory, a blank for printing arrays); the "not initialized" messages are
  appended by the code generator.

### Command line (`main()`)
`kota.py source [-o out.exe]`; `-e` compiles, runs the .exe and deletes it (the exit code is the
program's); `-k` (with `-e` or `-c`) keeps it; `-c TEXT` takes the source from the command line
(implies running). `run_exe()` is the one place that starts a program (Windows only);
`python tools/test_cli.py` replaces it by the emulator. Decisions: IMPLEMENTATION.txt section 15 and
58 (the switches `-i -b -n -a -w -r -m` with `-` off and `+` on, `-dV[=X]`; `main()` sets the module
constants from `DEFAULTS` and the options each time, so tests can call it in a loop; `rt.py` sets
them by the name of the test and reads `NAME.defs` for the preprocessor variables). The compile-time
constants `CHECK_INIT`, `WARN_UNUSED_VALUE`, `CHECK_ASSERTS` are at the top of kota.py.

## 2. Testing and tools
- `python rt.py [-k name] [-v] [--emu] [--keep]`; the programs are `tests/NAME.ko`, what they must
  give is in `tests/results/` (`NAME.expected/.exit/.warn`, `erNNN_NAME.error`); see the header of
  rt.py. Output is compared as raw bytes.
- The emulator fakes kernel32 and asserts 16-byte stack alignment at every API call. It starts with
  a 64-bit x87 precision (real Windows: 53); QEMU's x87 transcendental functions are only ~4e-15
  accurate.
- When adding a feature add tests for normal use, interaction with blocks/continuation lines, error
  messages, and a regression for every bug found. Use `assert` and `print 'ok'` when practical.
- Tools (`tools/`): `emu.py` (the emulator;
  `run_pe(path, stdin, max_insns, now=datetime, unix_us=n)` also fixes the clock),
  `build_float_rt.py` (rebuilds the four machine-code blocks),
  `fuzz_float.py [count]`, `fuzz_time.py [count] [seed]` (formatting at fixed times against a Python
  reference), `fuzz_prime.py [count] [seed]` (numbers stay below 10^9),
  `fuzz_format.py [count] [seed]` (the format routines against a Python reference), `test_cli.py`
  (`-e -k -c` with the emulator).
- Tests named `hpNN_*` are compiled with `DEBUG_HEAP` (the program prints
  `heap: allocs=... frees=... live=...`; check the numbers by hand when adding one). Test numbers:
  the numbered tests run 001..229 without gaps or duplicates; a new numbered test takes the next
  number. The test directory is the owner's to renumber.

## 3. Session checklist
1. The user uploads the zip/folder. Unzip; read NOTES.md, RELEASE_NOTES.md, LANGUAGE.md;
   `pip install unicorn pefile keystone-engine`; run `python rt.py --emu`.
2. Implement the requested changes; run all tests; add/adjust tests (with comments) and docs (see
   0); bump `VERSION`.
3. Re-zip, present it, summarise what to check on Windows and any open question.

## 4. Things to ask the owner later (he said: remember to ask)
- Formats (8.5): inlining the code of a literal format at compile time; leaving out runtime routines
  that a program does not use (executable size); the `f x` call form (formats become callable that
  way: the hazard of `print 'value: ' n`); templates for several values; fill / align / sign / `#`;
  letters for the str <-> text conversions; exact digits beyond 17.
- Multi-line strings like Python's `'''...'''` ("only better") were mentioned; no design yet.
- Principle (owner): a `str` is raw bytes (maybe decoded to a `text` with UTF-8 or another code) or
  plain ASCII for messages and commands; when a choice comes up (width, reverse, upper / lower case,
  length) prefer that view. Note the places where it shows (`-'ы'` reverses bytes, `>>` changes
  ASCII letters only, widths count bytes) and ask when something is not clear.
- Arrays (8.6): overloaded functions (`foo(int)` / `foo(float)`) were proposed by the owner ("we'll
  do it probably"): not designed yet, ask when it starts. Reshape with a fill value
  (`reshape(n,x,fill)`, like J's `!.`) was mentioned as a thought only. Not done yet: arrays of
  arrays, growing, operators on arrays, `else` of loops. Type names in the language (`T[]`, `[T]`,
  ...) are postponed; messages use `[]T`, `[K]V`, `(A)R`.
- Arrays are values (8.7, copy on write, owner's decision: watch where a whole array vs a reference
  is passed). Loops (8.7): `until`, `for` become the statement `loop` (IMPLEMENTATION.txt 25).
- Style of tests (owner): never `{`, `[` or `(` at the end of a line for a vertical block; indented
  blocks for many lines; braces mainly for one line (a vertical brace block needs a statement after
  the `{`); block forms are collected in tests like `39_blocks_as_statements` and `103_loop_blocks`.
- `%` for strings (9.4): the checker's `separator_op` types it, the code generator calls
  `rt_split_sep` / `rt_join` (kota.py) that use `rt_sep_next`, `rt_join_len`, `rt_join_fill`
  (tools/int_rt.asm); details in IMPLEMENTATION.txt section 33. Adjacent string literals are not
  joined.
- Operators on arrays (9.5): the checker's `lift` rewrites an operator with an array operand into a
  list comprehension (hidden variables `%e<n>`); the code generator follows
  `types[("lifted", id(node))]`; details in IMPLEMENTATION.txt section 34.
- RELEASE_NOTES.md: keep the newest version on top, and keep the owner's paragraph about the tests
  (`- Total **nnn** programs in `tests/`...`) in the newest release only, moving it from the
  previous version and updating the count (all `tests/*.ko` except `mod_*.ko`; do not count or
  mention `examples/` and `performance/`: they are the owner's for now), so the owner can push the
  file without editing it. The owner does the final checks on Windows (no need to check with Python
  3.11 specifically when the main Python is newer).
- The smallest `.exe` (`tests/001_hello.ko`) is 28 672 bytes (measured in version 94).
- In place `a op= x` (9.6): the checker's constraint `inplace` / `Checker.inplace` makes a loop of
  item stores, kept in `types[("inplace", id(stmt))]`; the code generator follows it in `assign`;
  details in IMPLEMENTATION.txt section 35.
- `++` (9.7): the checker's constraint `cat` / `cat_lift` (a comprehension), the statement `append`
  for `a ++= x` (made by `inplace_cat`); `++` is one token (`2++3` is an error); details in
  IMPLEMENTATION.txt section 36.
- Prepend (9.8): `x ++ a` with an item on the left is handled in `cat_lift` (`prepend`);
  `0 ++ 1 ++ a` needs parentheses (left-associative); IMPLEMENTATION.txt section 37.
- 9.9: `1 ++ 2` is a pair; `ROUND_HALF_UP` (a constant, no command-line option; tests with `half_up`
  in the name are compiled with it); the fold node `fold` and the
  clauses `if/while/until` in `Parser.comprehension`; IMPLEMENTATION.txt section 38.
- 9.9.1: clauses `if/while/until` (at most one of each) on `for` too (`Parser.clauses`,
  `wrap_clauses`, a hidden flag for `until`); the short half up code; IMPLEMENTATION.txt section 39.
- 9.9.2: two binary levels (`add`: `+ - ~ | ++`, `mul`: `* / \\ %`, the shifts, `&`); keep
  `VERS_DATE` in kota.py up to date with each delivery; IMPLEMENTATION.txt section 40.
- 10: the fold is `(v=start; e for header)` (`Parser.comprehension(line, j, closer)`); dictionaries:
  nodes `dlit`, `dget` (and `index`, `istore`, `size` on a `dict` type), the type `dict`,
  constraints `dtype`, `ustore`, `sized`, object kind 6 and `DICT_RT` (tools/dict_rt.asm: its
  routines call other routines of the runtime: `relocs`); `CodeGen.cow_dict`, `dict_kinds`;
  IMPLEMENTATION.txt section 41.
- 10.1: the node `entry` (the key / value number i of the `for` header; checker constraint `entry`,
  arrays are turned into `index` through `types[("lifted", id(node))]`), `_` is a placeholder in the
  names of `for`; `===` of dictionaries (`rt_dict_eq` in tools/dict_rt.asm); IMPLEMENTATION.txt
  section 42.
- 10.1.1 (experimental): `UNICODE_FORMS` / `UNICODE_ALIASES` in the lexer (`∀ … λ ≡ ∈` =
  `for ... \ === ::`); IMPLEMENTATION.txt section 43.
- 10.2: the default of a dictionary item is `d[k;w]` (`Parser.postfix`: `;` after the index, a comma
  is an error: it is kept free for `m[i,j]`); the tests of 10 .. 10.1.1 are written densely;
  IMPLEMENTATION.txt section 44.

- 76: `~x` of a float and `~~x` round (to int / float), `*n` is the prime test, `&x` only strips;
  IMPLEMENTATION.txt section 64.
- 77: `a~~b` is the match of arrays / dictionaries (was `===`); `#inf #nan #pi #tau`; `exit [rc[,msg]]`.
- 78: `\30(x)` is repr (REPR_LIB in kota.py: Kota functions, added in a second pass by the type of x;
  `tools/fuzz_repr.py`); `exit rc[,msg]` (rc is required again); `1e_3` = `1e-3`; section 66.
  Planned by the user for later: `s~~re` (match of a str), `x~~y` (approximate equality of floats);
  section 65.
- 79: `<*s` reads a file (node `rfile`), `<<0` a line, `>x` is the node `iceil`; `s/i` `s%i` `s-i`
  (cut or pad, center, drop) are `str_int_lift` rewritings; section 67.
- 81: files (section 68). `<x` is floor / stdin / read by type, `<<h` `&h` `>>` with an int are handle
  operations; the runtime routines were assembled once with Keystone into `a.emit` lines.
- 82: modules (section 69). Helper modules of the tests are `tests/mod_*.ko` (rt.py does not run them
  by themselves). Later, maybe: paths, preamble, `%MAIN` (PLAN-modules.md is the owner's thoughts).
- 83: rest parameters `*c` (section 70), replace as a Kota function, the prelude text `PRELUDE` and
  `-p`. Limits: a call through a variable of a function parameter is not packed.
- 84: `::n` is the prime test, `*a` the scatter (section 71), `%MAIN`; examples/security.ko,
  bigint.ko are modules and tests (rt.py EXAMPLES). `python tools/check_docs.py` is for now and then
  only (below). The comments at the top of kota.py are aligned by the owner, by hand: do not touch
  their columns.
- 85: print separators, `!!`, redirects, `<<0` `<<1`, `∃ ∄ ≤ ≥ ≠ ‼` (section 72). Keep kota.vim up
  to date with every new operator/keyword/syntax change.
- 86: no include; `===` (not `~~`); `#:` is a postfix at level 12; hex and binary in `+s`; J form in
  repr; `\14`; symbols `√ ∞ π τ` (section 73). examples/ and performance/ are not run by rt.py; keep
  them compiling (loop:
  `for f in examples/*.ko performance/*.ko; do python kota.py $f -o /tmp/x.exe; done`).
- 87: the head of a print (`!`, `!!`, `print`, `print!`, attached `>>h` `+>f` `*>f`) is made by the lexer
  (section 74).
- 89: `<<s` reads a file, `<s` `>s` lower / upper case (section 76). The comments at the top of
  kota.py are aligned by the owner by hand.
- 91: `ω ↑ ↓ ⊢ ∧ ∨` are `while continue break assert && ||` (`UNICODE_FORMS`, section 77; kota.vim
  highlights them, `%+x` `%-x` `%MAIN` and the binary `@` too).
- 109: `<=d` / `>=d` are the sorted keys; `for a,b::<=x` is special in `for_stmt` (the `entry` nodes get
  a 6th item, x); IMPLEMENTATION.txt section 85.

## Sets (121; IMPLEMENTATION.txt section 97)
- Asked by the owner: `#{}` with the type inferred, the operators, `for`, proposals for clear / from
  array / to array. Chosen by Claude, the owner may change: `s::t` subset, `~`, `/s[:]` `/s[..]` (`/s[]`
  too since 125; `//` `//=` remove from arrays and sets since 127, `-` is not a set operator),
  `#{*a}`, `[*s]`; `#{1,2.5}` is an error (arrays give floats); no functions as items; no
  set comprehension.
- 122: the owner asked for int/float literals as in arrays, set comprehensions, and one `.0` per float
  row in `print`. Dictionaries with float values and \30 were left as they were.

## 124 (IMPLEMENTATION.txt section 100)
- Owner: `;` is a statement separator, sometimes ends a statement, can't be used as 'skip'; spread with
  one `*` at most (where positions matter; but [*a,0,*b] ok), not for overloaded functions, one item
  type; definitions keep `*c` last only. No fix for GetProcessHeap (comment in tools/file_rt.asm).

## Console (123; IMPLEMENTATION.txt section 99)
- The owner chose library functions over ANSI (ANSI does not work on Windows). Not tried on real
  Windows by Claude: the owner checks with `examples/console.ko`.
- Choices of Claude: background `'k'` if not given; a wrong letter is a runtime error; row 0 is the top
  of the window; `\64` clears the window only; no Ctrl+C handler; an `exit` message keeps the colors
  of the program.

## Open questions
The owner agreed to leave everything as it is now and to come back to it; the owner's own plans are
in PLANS.md, not here.
- `_` in the names of `for` is EXPERIMENTAL and may not be worth keeping. `for _,v::d` is the same
  as `for v::d`, `for i,_::a` is probably no better or faster than `for i=..$a` (both may stay for
  completeness, and the cases can be optimised). The only place where the owner thinks that
  something like it is needed is the keys of a dictionary: maybe a form of its own, e.g. `for k:::d`
  (keys). (The keys in sorted order are done in 109: `<=d`, `for k,v::<=d`.)
- `_` as a placeholder in other places (today `_` is an ordinary name outside `for`, and `_5` is a
  number, `_x` a name). Three more places, for discussion:
  1. Multiple assignment: `a,_=f()` takes the first result and drops the second (today every result
     needs a name, so a dummy variable has to be made, and it also fixes a type). The value count
     must still match; the dropped values are released. `_` twice in one list would be fine. Also
     `_,d[k]=f()`, i.e. the targets of item assignment.
  2. Parameters of a function or of a function literal: `\_,y: =y`, `function f(_,_,z)`: a callback
     that must accept more arguments than it uses (today the names must be different and every one
     is a variable). The arity and the types of the parameters still count; the argument is not
     stored (so no copy and no reference is kept).
  3. A discarded result: `_=f()` would compute and drop a value (today `f()` alone as a statement
     does that already, so this may be unnecessary); also `_` as the name of a loop variable of a
     comprehension or fold (works now because those use `for`).
  Questions: is `_` reserved (reading it is an error, assigning it never creates a variable) or only
  special in these places? Does a program that uses `_` as an ordinary variable have to break? What
  does the type checker do with a `_` that has no type (any value goes)? Also: is `_` to be allowed
  in `for k,_::d` only, or in every pattern?
- Arrays of arrays are done (120). The owner keeps `m[i,j]` for later real multi-dimensional arrays
  (`5 6$0`, as in J), not as another form of `m[i][j]`. A possible later `$$` op would raise the rank
  (`3$$1 2` -> three rows); he wants APL / Dyalog / Nial studied first. `$` keeps the rank.
- The Unicode forms (10.1.1, `∀ … λ ≡ ∈`) are experimental: they may be removed (the constant
  `UNICODE_ALIASES`).

## Style of the tests (owner's wish, version 10.2.1)
- Dense but easy to read and pretty, closer to J and K than to PEP8 (the owner: `=` and `op=` look
  better with blanks, the other operators depend: long or different parts with blanks, short code
  without; it is not important, but look at the code esthetically): no blanks around arithmetic and
  format operators (`k+1`, `'d'$i`, `a%b`) and after commas (`f(a,b)`, `#[1:10,2:20]`); blanks
  around `=` and compound assignments, around comparisons and `&&` `||`, after `;` in a fold
  (`(s=0; s+v for v::d)`), after the colon of a block and after keywords; none inside `d[k;w]`. Old
  tests are the owner's to change when he likes: do not touch them.
- A test may check itself: `assert` lines and `print 'ok'` as the last line (`-- => ok`) as in
  `133_int_math`; good for computations. Output formats, errors, exit codes and heap statistics need
  the files in `tests/results/`.
- 10.2.1: only tests changed (see RELEASE_NOTES.md).
- 10.3: `#:` (`mk` level, node `mkdict`, `rt_dict_from`), `::` as an operator (node `in`,
  `no_in_depth`, `rt_in_arr`, `rt_in_str`), dictionary comprehension
  (`comprehension(..., dictmode)`, node `dnew`), `a[i..j] op= v`, types shown as `[]T` `[K]V`
  `(A)R`; tests with `assert`; IMPLEMENTATION.txt section 45.
- More ideas of the owner, not done (leave as they are): `put` and `get` may become part of the
  language (`put` looks better than `print`): do not use these names in tests and examples. Array
  indexes for dictionaries, `d[['a','b','c']] = 1 2 3`, like the index arrays of arrays. Names of
  types in the language are postponed (the messages use `[]T`, `[K]V`, `(A)R`, long names; maybe
  `I F S T V` some day). The dictionary of two arrays `makedict(keys,vals)` of K is `keys#:vals`.
  Test style: `assert` lines (and `print 'ok'`) for computations, expected-output files for formats,
  errors and heap statistics.
- 10.6.1: owner changed the layout: `case [e]` is a header, `when` / `else` inside its block.
- 10.6: `case` is a parser rewriting (`case_stmt`), `Parser.when_line`; `rt_is_blank`; the lexer
  tracks the `!` of conditionals. IMPLEMENTATION.txt section 49. Found, not fixed (told the owner):
  `n$d` with a dictionary `d` compiles (items cannot be dictionaries) and prints a pointer.
- Style (owner, 10.6): short functions `\x:=x+1`, `\(x,y):=x*y` (no blank between `:` and `=`).
- 10.3.1: only documents and three messages (`print`, `$`, the item assignment: "array or
  dictionary"); the files are wrapped at about 100 columns.
- 10.4: `++` and `#:` are one parser level (`mk`), binary `@` (node `code`, the constraint `code`,
  `code_lift`), `'c'$ii` (`codes_to_string`); the levels are numbered 1 to 12 in LANGUAGE.md;
  IMPLEMENTATION.txt section 46.
- 10.4.1: `#:` is examples only (`mkdict` makes an empty dictionary, no constraint any more), `\0` is
  the node `nullfn` (constraint `nullfn`: its type variable must become a function), `!` at the
  start of a statement goes to `print_stmt`, `<<` `>>` of an int are an error (constraint `lohi`);
  `rt_dict_from` and `rt_badmk` are gone. IMPLEMENTATION.txt section 47.
- 10.5: unary nodes `pfloat` (`++s`), `fround` (`&&x`), `amp` (`&x`: float to int / strip), `ifloor`
  (`<x`), `prime` (`::n`, ints only), `sqrt` (`/x`: number, or the words of a string), `rfile` (`>x`:
  a file, or the ceiling of a float); string operators are rewritten in the checker into existing
  nodes (`strip_lift`, `remove_lift`, `find_lift`, `count_lift`, `starts_lift`, `ends_lift`,
  `number_concat`, `join_numbers`); constraints `arith` (with the node and the scope now) and
  `sbin` (`/ \ << >>`). IMPLEMENTATION.txt section 48.

- 101: dates are MJD (0 = 1858.11.17; `MJD = TJD + 40_000`); timestamps are `FILETIME \\ 10`
  (microseconds since 1601.01.01 00:00:00 UTC, >= 100_000); `?1` returns `FILETIME \\ 10`;
  `yyyy.mm.dd@HH:MM:SS[.ffffff]` literal; `rt_date` wraps `rt_date_tjd` (MJD < 100_000, ts >= 100_000
  with `4 5 6 _6`); `'@...'$x` dispatches to `rt_fmt_datetime_str`/`rt_fmt_datetime_text`;
  `KOTA_LIB` adds `\\70` (today), `\\71` (parse_ts), `\\72` (make_ts), `\\73` (parse_date),
  `\\74` (make_date). `VERSION = "101"`, `VERS_DATE = "2026.12.22"`.

- 102 - 105 (files):
  `\\80`-`\\84` ask (exists, is file, is dir, size, mdate), `\\85` lists a directory (Kota,
  over `\\4`/`\\5`),
  `\\86`/`\\87` make/remove ONE directory (the recursive ones are for the owner's `startup.ko`),
  `\\88` deletes a file, `\\89` renames (fails if the new name exists);
  code in tools/file_rt.asm.
  The emulator (tools/emu.py) knows these Windows functions, so the tests run on Linux.
- To do (from the owner's decisions):
  (1) `\\73` / `\\74` end the program on a bad string;
  think about a result that the program can test - come back to it;
  (2) `startup.ko`: a text with the human aliases of the `\\NN` functions
  and functions like `make_dir_path`, `remove_dir_tree`, read from the home directory of the user
  (`\\95(name[,default])` reads USERPROFILE/HOME, version 107);
  (3) `048_float_arithmetic` (`4.0 ^ 0.5 == 2.0` ...) fails on the Linux emulator: its x87 `pow` is not
  exact; it passed on real Windows (the owner's run).

- Compile time errors and warnings are in file `compile-errors-warnings.md`, not in `LANGUAGE.md`.
  Update that file when adding/removing/changing compilation error/warning reporting.
- Runtime errors and critical conditions are in file `runtime-errors.md`, not in `LANGUAGE.md`.
  Update that file when adding/removing/changing runtime errors.
