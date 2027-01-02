# [Kota](LANGUAGE.md) - release notes

*Kota is not yet stable.*

## Version 138
- **Fixed:** after a change of an item of a record field (`r.a[i] = v`, `r.s@i = v`, `r.s += t`)
  the next change copied the whole array, string or dictionary. Now nothing is copied.
- Total **937** programs in `tests/`, expected results in `tests/results/`. All tests passed on the
  Linux emulator and on real Windows 10 & 11.

## Version 137
- **`examples/complex.ko`:** module of complex numbers, `record Complex: re,im`.
- **`examples/rational.ko`:** module of rational numbers, `record Rational: numerator,denominator`.
  Run as programs, they test themselves.
- **`examples/zip_kota.ko`:** simple zip/unzip program, compatible with standard zip file format.

## Version 136
- **`§`** is the synonym of `record`; `::` is only membership again.
- **`print` of records:** the fields separated by a blank; arrays and dictionaries of records too.
- **`print` of functions:** `\#` and the address in hex.
- **`r === q`:** compares the contents of records, recursively; `r == q` is the same record.
- **`{}`** is allowed as a whole function body, `function f() {}`; elsewhere use `skip`.
- **Style:** C code in `LIBRARY.txt`; `kota.vim` colors record names.
- Total **936** programs in `tests/`, expected results in `tests/results/`. All tests passed on the
  Linux emulator and on real Windows 10 & 11.

## Version 135
- **Synonyms:** `←` return, `⇐` exit, `→` skip, `◊` elif, `▸` case, `•` when, `⊥` print, and `::`
  record (will be `§`).
- **Fix:** a record read from a dictionary could be freed while still in use.
- **Fix:** `===` on nested arrays or dictionaries of records stopped the compiler.
- **Examples:** linked list, doubly linked list, tree, expression calculator, LRU cache.

## Version 134
- **Records:** `record Node: data, next`; `n = Node(1,^0)`, `n.data`, `n.next = n2`. Counted
  references; fields of any type; arrays and dictionaries of records.
- `record` is now a keyword.

## Version 133
- **Changing strings:** `s@i = n`, `s@ii = nn` and `s@p = t` write into a `str` or a `text`; other
  holders of the string keep the old value.
- **Faster `s += t`:** appends in place, with spare room.

## Version 132
- **`//s`:** the lines of a `str` or a `text`.
- **`//x`:** the cube root of a number (was `/ /x`, the square root twice).

## Version 131
- **Paths in imports:** `<lib/m`, `<../m`, `<'my dir/m'`, relative to the importing file.
- **Docs:** sets and set comprehensions are no longer marked as not implemented.

## Version 130
- **`\30`:** an empty set keeps its type: `#:0`, `#:""` instead of `#{}`; also empty arrays and
  dictionaries of sets (`0$#:0` instead of `[]`).

## Version 129
- **`#:x`:** an empty set (`#:0` of ints, `#:""` of texts).
- **`k#:v`:** an ordinary operator of level 10, right to left: `0#:0#:0` and `(0)#:0` are allowed now
  (3 error tests are removed).

## Version 128
- **Functions with several types:** a top-level `function` may be called with different argument
  types; there is one version of it for each.
- **No hints needed:** a function that nothing calls is checked as far as its types are known, and
  is not compiled.
- **Fix:** `==` and `!=` with an operand whose type is not known yet no longer stop with
  `type mismatch`.
- **Tests:** 14 error tests of a second argument type are removed, as such calls are now allowed.

## Version 127
- **`a // x`, `a //= x`:** remove an item, or all items of another array or set, from an array or a set.
- **Sets:** `-` and `-=` are removed; use `//` and `//=` (also for the difference of two sets).

## Version 126
- **Keys:** `<<1` reads arrows and other keys too (`'up'`, `'left'`, `'f1'` ...); a character is UTF-8.
- **`<<_1`:** the key that is waiting, or `''`; it does not wait and does not take the key.

## Version 125
- **`delete a[]`** empties an array, dictionary or set and frees its old memory.
- **`\98(ms)`** sleeps for `ms` milliseconds.
- **Arguments:** `kota.py -e prog.ko -- a b c` (also with `-c`).
- **Messages:** `exit` without a code and calls of unknown functions are reported as such; clearer
  texts for a stray `;` and for `{}`.
- **`kota.vim`:** only the `#` of `#[` `#{` `#(` `#:` is highlighted, in cyan.

## Version 124
- **Spread `*a`:** in calls of functions with fixed parameters, in `[..]`, on both sides of a multiple
  assignment (`h,*m,z = x`).
- **`;`** only ends a statement; alone it is an error, as is `{}`. Write `skip`.
- **`\30` of float arrays** keeps `.0` on the first number, as `print` does: `1.0 2 3`.
- The console tests run on Windows: `rt.py --emu` defines `%EMU`.

## Version 123
- **Console:** `\60` title, `\61` colors, `\62` cursor, `\63` window size, `\64` clear.
- `examples/console.ko`.

## Version 122
- **Set comprehension:** `#{e for ...}`.
- **Set literals** with ints and floats give floats, as arrays do.
- **`print` of float arrays and sets:** whole numbers lose `.0`; one is kept if all are whole:
  `1.0 2 3`.
- `examples/matrices_float.ko`.

## Version 121
- **Sets:** `#{1,2,3}`, `#{}`; `++` `|` `&` `-` `~` and their `op=`, `::` (item, subset), `===`, `$`,
  `for`, `<=` `>=`, `print`, `\30`; `#{*a}` from an array, `[*s]` to an array.
- **Empty `[]` and `#[]`:** the types come from what is done with them.
- **`/x[..]`** also empties a dictionary (and a set).
- **`kota.vim`:** a `--[[ ... ]]` comment ends at its `]]`.
- Tests of the removed errors are deleted (er008, er107).

## Version 120
- **Nested arrays and dictionaries:** items and values can be arrays and dictionaries, to any depth:
  operators item by item, `m[i][j] = v` `op=` `++=` `delete`, `===`, `print` in rows, `\30`.
- **`''#:0$0`**: an empty dictionary whose values are arrays.
- **`d[k] ++= x`** appends in place.
- Tests of the removed restrictions are deleted (er014 067 096 097 101 106 290 296 413).

## Version 119
- **Delete:** `delete a[i]`, `a[ii]`, `a[i..j]`, `d[k]`; `/a[i]` is the same. `delete` is now a keyword.
- **`a ++= x` appends in place** also when the type of `x` comes from the calls (a parameter); it made
  a new array every time.

## Version 118
- **The bits of a float:** `\15(x)` float to int, `\16(n)` int to float (the same 64 bits).
- `kota.vim`: numbers with an exponent (`5e-324`), decimal points, `0x1F`, `2#101`, dates and
  timestamps are colored whole; digits in names (`a1`) are not colored.

## Version 117
- **`s/a/b` is done in one pass** (one allocation instead of one for every piece).
- **Removed:** `\31` and the prelude name `replace`. Write `s/a/b`, a chain for more pairs.

## Version 116
- **Processes:** `\99(prog[,args[,wait]])` starts a program; with `wait` it gives the exit code.
  Arguments arrive unchanged in programs that follow the C runtime rules (as `\90`).

## Version 115
- **Paths:** `\91` absolute path, `dir,name = \92(p)` split, `\93(a,b,...)` join, `\94()` current
  directory (`\94(d)` changes it), `\96()` the path of the program. `/` and `\` are read, `\` is
  written.

## Version 114
- **Texts in formats:** `'<total: >5d<% >'$n`; in date formats also between the codes. `<` and `>`
  are not printed by date formats any more.

## Version 113
- **`'@'` alone:** a date as `y4.m2.d2`, a timestamp as `y4.m2.d2 H2:M2:S2` (before: empty).
- **Blanks around a format** are copied to the result: `' d  '$10` is `' 10  '`.
- The empty format as a conversion (`''$x`, `""$x`) is documented and tested.

## Version 112
- `y4` prints a year below 0 with `_` (`_0044`), so `\73` and `\74` read it back.

## Version 111
- **Proleptic Gregorian calendar** (no Julian dates before 1582.10.15 any more); `0` is -4713.11.24.
- **Years below 0:** `_yyyy.mm.dd` and `_yyyy.mm.dd@HH:MM:SS` literals; `\73` and `\74` take `_yyyy`.
- New test `230_time_conversions` (local, UTC, Unix seconds).
- `LANGUAGE.md`: the library functions are section 9, at the end, in the order of their numbers.

## Version 110
- **Dates are CJD** (`0` = -4712.01.01 ... `5_373_484` = 9999.12.31), no more MJD. **Timestamps** are
  `(146_097 + CJD) * 86_400_000_000 + microsecond of the day` (local time). Year `0000` is allowed in
  literals; `y4` shows a year below 0 with a sign.
- `?1` is the timestamp of the current UTC time. `\84` (file time) is a local timestamp with the
  daylight saving time of its date.
- **Library:** `\70(0)` time zone in minutes, `\70(1)` local date, `\70(2)` local timestamp;
  `\71` make date (was `\74`), `\72` make timestamp, `\73` parse date, `\74` parse timestamp (was
  `\71`); `\79` is gone.
- Tests of dates and times follow; `rt159`, `rt163`, `rt164` are new cases under new names.
- Documents: the new dates; the list of compile errors is completed.

## Version 109
- Documents changes: `NOTES.md` describes where the files are; `tools/check_docs.py` checks `docs/` too.
  Removed the expected outputs of the deleted tests `rt022`, `rt028`.
- **`<=d`, `>=d`:** the keys of a dictionary as a new sorted array (ascending / descending).
- **`for k::<=d`, `for k,v::<=d`** (and `>=d`): the loop in the order of the keys. New tests
  `229_sorted_dict_keys`, `hp41_sorted_dict_keys`.

## Version 108
- **Format:** the zero flag and a separator can be used together; the zeros are digits of the groups and
  the width counts the separators: `'08_x'$255` is `000_00ff`, `'09_x'$255` is `0000_00ff`,
  `'010_d'$255` is `00_000_255`, `'012_.2f'$1234.5` is `0_001_234.50` (also text formats, `,`). The
  tests `er173`, `rt022`, `rt028` (they expected the error) are gone; new `223_format_zero_separator`.
- **`#:`:** the operands are literals (`0`, `0.0`, `''`, `""`, `\0`): a call, an index or a
  parenthesized operand is a compile error too (`er417`, `er418`, `er419`; `er116` uses literals);
  new `227_dict_make_literals`.
- **`\79()`:** the offset of the local time from UTC in minutes (+120, -300, +330). `rt_tz_minutes` in
  `tools/time_rt.asm`; new import `FileTimeToLocalFileTime`; test `228_time_zone`.
- The documentation does not mention the Windows name of the timestamp any more (only
  IMPLEMENTATION.txt and NOTES.md do).

## Version 107
- **`\95(name[,default])`:** the value of an environment variable (`\95('USERPROFILE')`, not
  case-sensitive on Windows); a str name gives a str, a text name a text; a missing (or empty)
  variable gives the default, `''` without one. Written in Kota over the new internal `\6(name)` and
  `rt_getenv` / `rt_utf16_to_str` in `tools/file_rt.asm` (the conversion of `rt_dir_next` is the same
  routine now); new import `GetEnvironmentVariableW`; the emulator knows it.
- New tests `225_getenv`, `rt167_getenv_three_args`, `hp40_getenv`.

## Version 106
- **Short date literals:** the month, the day, the hour, the minute and the second of a date or timestamp
  literal may have one digit: `1900.1.1`, `2026.1.5@7:5:3` (the lexer: `\d{1,2}`). A timestamp still
  needs all three parts of the time, so `d@3:7` (the component 3 of `d`, `:`, 7) is not a timestamp.
  New tests `224_date_literals_short`, `er414`, `er415`, `er416`.
- A leftover `if conv_pair or conv_item: pass` of `cat_lift` is gone.

## Version 105
- **Runtime pruning:** the routines of the runtime that a program cannot reach are not in the `.exe`
  (`Asm.prune`: a hello world is 6 KB instead of 30 KB, the programs of the tests 41 % of their size on
  average). `KOTA_NO_PRUNE=1` (environment) keeps the whole runtime.
- **Time routines in assembler:** `rt_time_us`, `rt_time_text`, `rt_time_str`, `rt_date`,
  `rt_fill_systemtime`, `rt_fmt_datetime_text`, `rt_fmt_datetime_str` are in `tools/time_rt.asm` (with
  `call qword ptr [rip + GetLocalTime]` and `call rt_alloc`) instead of hand-written bytes in kota.py;
  the old `rt_date` of `tools/int_rt.asm` is `rt_date_tjd` there; the emit loop does not rename it.
- Documentation checked against the release notes of 97 - 104: LANGUAGE.md (unary `<=` `>=`, the value
  of a failed `assert`, the internal `\1` .. `\9`), characters.txt and ops_table.txt (`++` with a number,
  `@` of timestamps, timestamp literals, the `'@...'$x` format, `?1`), NOTES.md, IMPLEMENTATION.txt
  (sections 80 - 82: pruning, the time routines, dates and timestamps, the file functions),
  LIBRARY.txt (time and file routines in C), README.md (file_rt.asm).

## Version 104
- **Asserts:** the "got value" of a failed `assert x == const` no longer needs a hidden variable when the
  expression has no call (it is computed again only when the assert fails), so a later change of an array
  is not copied because of an assert; `assert f != \0` with a function compiles again.
- **Sort `<=a`, `>=a`:** the gaps of Knuth (..., 40, 13, 4, 1) instead of halving: faster on long arrays.
- **`++` with conversion:** an array of `str` / `text` `++` a number, a number `++` such an array, and
  `a ++= number` turn the number into a string, as `s + n` does (before: only a pair of a string and a
  number).
- **File and directory runtime in `tools/file_rt.asm`:** `rt_create`, `rt_to_utf16` and the routines of
  `\80`-`\89` are readable assembler (built into kota.py by `tools/build_float_rt.py`, which now knows
  `call qword ptr [rip + Name]` for a Windows function) instead of hand-written bytes; the opcodes of
  `rt_create` (99 ... 94) and the duplicate `delfile` code generator are gone; `\83` and `\84` use
  `GetFileAttributesExW` (a file that is locked can have a size now).
- **`\85` list dir is written in Kota** (`KOTA_LIB`) over two internal functions, `\4(dir)` (open a
  search) and `\5(search)` (the next name; the search is closed after the last one); only the library
  can use them (numbers below 10). New `hp39_list_dir` shows that no object is left.
- **Dates:** `\71` calls `\72`; `\74` checks its date like the others (`bad date`; the last date is
  `2132.08.31`); `\72` checks the date by making it back from the timestamp, so the years up to 9999
  work; the constants of the epochs have names (`MJD_OF_1601`, `MJD_MINUS_TJD`, `MJD_CALENDAR`,
  `US_PER_DAY`) in kota.py.
- **Tests:** `213`, `214` (a long array), `216` (`===`, names with a space and non-ASCII), the new
  `220_date_borders` and ten runtime-error tests `rt157` - `rt166` for dates and timestamps.
- **`tools/emu.py`:** `GetFileAttributesW`, `GetFileAttributesExW`, `CreateDirectoryW`,
  `RemoveDirectoryW`, `MoveFileW`, `FindFirstFileW`, `FindNextFileW`, `FindClose`: the tests of the file
  functions run on the Linux emulator too.

## Version 103
- Added two tests demonstrating high-level directory functions written in Kota on top of single-level
  `\86` and `\87`:
  - `tests/218_mkdir_p.ko`: `mkdir_p(p)` parses a path and creates each missing component one by one
    with `\86`.
  - `tests/219_rmdir_tree.ko`: `rmdir_tree(p)` performs two passes (first checking via `\85`/`\82`
    that the entire tree has no files, then removing empty subdirectories bottom-up with `\87`).
- Versions 96 to 103 were built with Gemini Helium, not Claude Sonnet 5.5, fixed later by Claude.

## Version 102
- Low-level directory functions:
  - `\86(f)` make dir now creates only a single directory (the last level; direct `CreateDirectoryW`);
    returns 1 on success, 0 on failure (including if it already exists or a parent is missing).
  - `\87(f)` remove dir now removes only a single empty directory (direct `RemoveDirectoryW`);
    returns 1 on success, 0 on failure (including if missing or not empty).
  - Removed internal `\2` / `\3` and `KOTA_LIB[86]` / `KOTA_LIB[87]`; recursive mkdir/rmdir can be
    written in Kota on top of `\85`, `\86`, `\87`.
  - Updated `tests/215_file_ops.ko`, `tests/216_list_dir.ko`,
    and `LANGUAGE.md` (all `\80`–`\89` documented).

## Version 101
- Dates and timestamps:
  - Date literals (`yyyy.mm.dd`) and `d@k` now use **MJD** (`0` = `1858.11.17`,
    `MJD = TJD + 40_000`; `1968.05.24` = `40_000`, `1970.01.01` = `40_587`, `2026.12.21` = `61_395`,
    `2132.08.31` = `99_999`). Negative MJDs work back to `0001.01.01` (`-678_577`).
  - Timestamps use **FILETIME \ 10** (microseconds since `1601.01.01 00:00:00` UTC, `>= 100_000`).
    `?1` now returns `FILETIME \ 10` (`t2 - t1` elapsed time is unchanged).
  - New timestamp literal `yyyy.mm.dd@HH:MM:SS[.ffffff]` (`1601.01.01@00:00:00.100000` or later).
  - `ts@k` (`ts >= 100_000`) adds `4` hour, `5` minute, `6` second, and `_6` seconds of day
    (`ts % 1_000_000` gives microseconds).
  - New format `'@...'$x` (and `"@..."$x`) formats an MJD (`< 100_000`) or timestamp (`>= 100_000`)
    using the codes of `?'...'`.
  - New library functions (written in Kota): `\70()` today (MJD), `\71(s)` parse timestamp,
    `\72(y,m,d[,H,M[,S[,ffffff]]])` make timestamp, `\73(s)` parse date, `\74(y,m,d)` make date.
  - Cleaned up stale `annotate_tests` references and test counts in `NOTES.md`.
- Updated tests `161_dates.ko` (MJD) and `073_time.ko` (`?1`); added `217_timestamps.ko`.
- File modification time: `\84(f)` returns a file or directory's last-write time as `FILETIME\10` (UTC)
  via `GetFileAttributesExW`, or `-1` on error.

## Version 100
- File functions (step 2):
  - `\85(f)` list dir: returns `[]str` (UTF-8 names) excluding `.` and `..`, or empty array if
    missing / empty. Handles `str` and `text` paths, trailing `/` or `\`, UTF-16LE surrogate pairs,
    and dynamic buffer growth (16 -> 32 -> ...).
  - `\87(f)` remove dir is now recursive over empty subdirectories (using internal `\3` and `\85`);
    returns 0 and leaves the tree intact if any file is found inside.
  - Fixed parameter type pinning (`r = ''; r = p` / `r = ""; r = p`) in `KOTA_LIB[86]` and
    `KOTA_LIB[87]` so calling only the `str` or only the `text` version compiles cleanly.
  - New imports: `FindFirstFileW`, `FindNextFileW`, `FindClose`.
- Added test `216_list_dir` (covers missing dir, empty dir, nested dirs, trailing slashes, `text`
  path, >16 entries buffer growth, and recursive empty-tree `\87`).

## Version 99
- File functions (step 1, Windows API via `rt_create` and `MoveFileW`):
  - `\80(f)` file exists (1/0), `\81(f)` is file (1/0), `\82(f)` is dir (1/0).
  - `\83(f)` file size in bytes (-1 if missing, directory, or error).
  - `\86(f)` make dir (recursive, creates missing parents; 1/0).
  - `\87(f)` remove dir (empty dir; 1/0).
  - `\89(f, f2)` rename / move file (1/0).
  - New imports: `GetFileAttributesW`, `CreateDirectoryW`, `RemoveDirectoryW`, `MoveFileW`.
  - `\84` (mtime) and `\85` (list dir) are deferred to the next step.
- Added test `215_file_ops`.

## Version 98
- Pair with conversion: `str`/`text` `++` number and number `++` `str`/`text` convert the number
  as `s + n` does and make a 2-element array (`'ab' ++ 5` is `['ab','5']`, `5.5 ++ "xy"` is
  `["5.5","xy"]`).
- Sorted arrays: unary `<=a` and `>=a` return a new copy of array `a` sorted ascending or
  descending (Shell sort, as in `examples/sort.ko`), for int, float, str, and text arrays.
- Updated `characters.txt`, `ops_table.txt`, and `NOTES.md`.
- Added tests `213_pair_conv` and `214_sort_unary`.

## Version 97
- `assert`: when a failed assertion without a custom report is a single comparison
  (`==`, `!=`, `<`, `<=`, `>`, `>=`, `===`) between an expression and a constant (on either side),
  it now also prints the expression's value: `assertion failed (line N): expr == const (got value)`.
  The expression is evaluated once via a temporary variable; `expr1 == expr2`, `const1 == const2`,
  compound conditions, and asserts with an explicit `, report` keep the previous message.
- Added tests `rt152_assert_got_right`, `rt153_assert_got_left`, `rt154_assert_got_array`,
  `rt155_assert_got_once`, and `rt156_assert_no_got_exprs`.
- Versions 96 to 103 were built with Gemini Helium, not Claude Sonnet 5.5.

## Version 96
- Tests: converted most numbered tests to use `assert` and print `'ok'`, sharing one
  `tests/results/ok.expected` file (default in `rt.py` when `NAME.expected` is absent). Removed
  `-- =>` annotation comments from all `ok`-based tests and deleted `tools/annotate_tests.py`.
- Kept the individual `NAME.expected` schema for the 19 numbered tests that check printed output,
  exit codes, negative zero, float formatting, heap stats, stdin UTF-8 output, or importing modules
  that print on load (`001`, `012`, `027`, `036`, `053`, `054`, `065`, `072`, `074`, `081`, `150`,
  `156`, `160`, `164`, `184`, `190`, `191`, `197`, `202`), plus `hp*`, `rt*`, `er*`, and `warn_*`.
- Added 6 tests (`207_sorting_searching`, `208_array_patterns`, `209_string_patterns`,
  `210_dict_patterns`, `211_recursion_closures`, `212_border_cases`) covering sorting, binary search,
  deduplication, array/matrix ops, string patterns, memoization, BFS, closures, and border cases.

## Version 95
- Formats: the new type `u` is the unsigned decimal (0 ... 2^64-1); `x`, `X` and `b` show the 64 bits as
  an unsigned number, with no sign (`'x'$-255` is `ffffffffffffff01`, was `-ff`); `d` and the format
  without a type stay signed. Test `206_format_unsigned`; new results of `096_format` and
  `er182_format_syntax`.

## Version 94
- Library function `\88(f)`: deletes the file `f` (a str or a text); 1 if it is deleted, else 0. New
  import `DeleteFileW`; tests `205_delete_file`, `rt151_delete_then_read`. `examples/security_demo.ko`
  deletes the files that it makes. LANGUAGE.md: `\88`, a typo in the text of `\90` (`\91`), and the
  section 10 "Characters" is removed (`characters.txt` has it).

## Version 93
- Python 3.11: `kota.py` had a backslash inside an f-string expression (the message of `#:`), which
  only Python 3.12 accepts; the texts are made before the f-string now. All the Python files of the
  project compile with 3.11.
- `n$d` with a dictionary `d` is a compile error (the `reshape` constraint of the checker rejects a
  dictionary): before, it passed the checker and the program printed a pointer. Test
  `er413_reshape_dict`.
- IMPLEMENTATION.txt section 17: the statements of the versions 6 and 7 are removed or updated
  (strings have indexing and input, `>>s` `<<s` are `>s` `<s`, no `<<n` `>>n` prime neighbours,
  `minint \ -1` is a run-time error).

## Version 92
- The tests are renamed and numbered inside their groups: `err_NAME` is `erNNN_NAME` (412 tests),
  `rt_NAME` is `rtNNN_NAME` (150), `heap_N_NAME` is `hpNN_NAME` (38; the duplicate number 31 and
  `heap_repr` got their own numbers). The numbers follow the alphabetical order of the old names; the
  numbered tests and `warn_*` keep their names. `rt.py` and the other scripts, README.md, NOTES.md,
  LANGUAGE.md and IMPLEMENTATION.txt (exact names) follow; old entries below keep the old names.

## Version 91
- Unicode forms: `ω` is `while`, `↑` is `continue`, `↓` is `break`, `⊢` is `assert`, `∧` is `&&`,
  `∨` is `||` (also `∧=` `∨=`).
- Tests: `204_unicode_keywords`, `rt_assert_unicode`; short functions of several lines written with
  `function` return with `return` (8 places in 7 tests).
- `examples/security.ko`: `>>s` of version 90 is `>s`. LANGUAGE.md: the aliases, the password
  example of `<<1`, the lines of section 10 (`>>`, `*`, `::`), the import text (the long form is
  in IMPLEMENTATION.txt section 77). kota.vim: the new forms, `%+x` `%-x` `%MAIN`, binary `@`.
  characters.txt follows the current operators. README.md: `kota.ico`, `kota.reg`.

## Version 90
- `>>s` is gone: only `>s` is the upper case of a str or a text (as only `<s` is the lower case);
  `>>x` is for floats only (the ceiling). The programs that used `>>s` use `>s`.

## Version 89
- `<<s` (a str or a text) reads the file of that name (it was `<s`); `<s` and `>s` are the lower and
  upper case of a str or a text (`<<s` was the lower case); `<x` and `>x` of a float are the floor
  and the ceiling as before.
- The import and export messages: `expected a name after the comma`. tools/check_docs.py only checks the
  width of the lines and the blanks at the ends of lines (the comments at the top of kota.py are
  aligned by hand).
- All programs changed where a string stood after `<` or `<<` (55 places; 2 `<` in a row need a blank).

## Version 88
- Imports: `< item, item, ...`, an item is `m` or `*m`; the tokens are `<`, `*`, `m` with blanks
  between them or without (`< *m1, *m2`, `< m1,*m2,m3`, `<m`). The forms of the tests, examples and
  documents have a blank after `<`.
- No line of a file of the project ends with a blank (tools/check_docs.py checks it; `heap_33_cut_pad`
  and `036_tab_in_text` changed). tools/migrate_print.py is removed.

## Version 87
- The head of a print is `!`, `!!` (`‼`), `print` or `print!` (it replaces `print print`), with no
  blank inside. An output file `>>h`, `+>f`, `*>f` belongs to the print only if it follows the head
  at once: `print>>h,x` writes x to h, `print >>h,x` prints `>>h` and x. A blank is the end of the
  head, so `print !x`, `print >>s` are prints of expressions (no parentheses needed).
- All test/example programs changed (`print print` -> `print!`, `print >>h` -> `print>>h`).

## Version 86
- The include `%'file'` is removed (modules replace it).
- Symbols: `√` (`/`), `∞` (`#inf`, `_∞`), `π` (`#pi`), `τ` (`#tau`); `≡` is `===` now.
- `a === b` compares arrays and dictionaries (it was the binary `~~`, now an error; `~~x` rounds as
  before).
- `k#:v` is at level 12, the tightest.
- A comma at the end of an export or import list has a clear message.
- `+s` also reads `#hhh`, `0xhhh`, `2#bbb` (sign before, `_` inside, blanks around; 64 bits).
- repr writes int and float arrays in the J form: `1 2 _5 0`, `1 7 _9 2.0`.
- `\14(y,x)` is atan2. `> a,b` and `< m` are written with a blank; kota.vim knows the symbols.
- examples/ and performance/ follow the syntax; rt.py does not run them (EXAMPLES is empty, for now).
- Tests: 6 include tests and 1 `#:` test are gone; new `200_parse_hex_bin`, `201_atan2`, 7 `rt_parse_*`,
  3 `err_*comma*`; tools/migrate_print.py unchanged.

## Version 85
- `print a,b` puts a blank between the items (as Python). `!!`, `‼` and `print print` print without
  separators (the old `print`); a last item `..` or `...` leaves out the newline.
  `print >>h ...`, `print +>f ...`, `print *>f ...` write to a file handle, append to a file,
  replace a file. tools/migrate_print.py migrates old programs (it changed 803 statements of the
  tests, examples, performance programs; run it once per file).
- Standard input: `<<0` reads a line, `<<1` one character without echo (a console) or the next byte;
  `<0` is gone (`<` is floor and read-a-file again).
- Symbols `∃` (`if`), `∄` (`else`), `≤`, `≥`, `≠`, `‼`. kota.vim knows all the operators.
- Tests: `197_print_forms`, `198_unicode_ops`, `199_getch`, `heap_36_print_file`, 3 `rt_*`/`err_*`;
  `rt_input_mode` is gone.

## Version 84
- The prime test is `::n` (it was `*n`). The unary `*a` scatters an array in a call: `f(1,*[2,3])`,
  `f(1,*2 3)`; `f(a,*b)` takes `f(1)`, `f(1,2)`, not `f(1,[2,3])`. `replace(s,*pairs)`.
- `%MAIN`: '1' in the program, empty in a module (`if %MAIN:` is the test code of a module).
- New modules: examples/security.ko (MD5, BLAKE2s, XChaCha20, sealed data, encrypted files with a
  checksum) with examples/security_demo.ko, examples/bigint.ko (it was a program). rt.py runs them.
- Documents: wide tables are lists, no line is longer than 105 characters (tools/check_docs.py), no
  remarks "after an operand ... is ..." for unary operators.
- Tests: `196_main`, 5 `err_scatter_*` / `err_rest_array_item`, the changed `192`, `193`, `heap_35`.

## Version 83
- Functions with a variable number of arguments: the last parameter `*c` is an array of the rest.
- `replace` (`\31`) is written in Kota and takes pairs: `replace(s,a1,b1,a2,b2,...)`, a pair at a
  time; also `replace(s,[a1,b1,...])`.
- The standard names (`sin cos tan exp log replace`) come from the prelude, a text in kota.py:
  a name is bound only if the program uses it and does not define it. `-pFILE`, `-pOFF`.
- Tests: `192_varargs`, `193_replace_pairs`, `194_prelude`, `195_prelude_own`, `heap_35_varargs`,
  3 `err_*`; the CLI test checks `-p`.

## Version 82
- Modules: `>a,b` at the top of a file exports names, `<m` imports them as `m.x`, `<*m` as `x`.
  A file without `>` exports all its top-level objects. LANGUAGE.md, "Modules".
- Comments of the switches in kota.py aligned; LANGUAGE.md wrapped to 100 (table rows stay long).
- Tests: `190_modules`, `191_modules_star`, 11 `err_*`; the modules they import are `tests/mod_*.ko`.

## Version 81
- Files: `<f` reads, `s*>f` writes, `s+>f` appends; `<*f` `*>f` `+>f` open and give a handle,
  `<<h` reads, `s>>h` writes, `&h` closes. New runtime errors for them.
- Read a line of stdin: `<0` (it was `<<0`). `<*s` no longer reads a file, it opens it.
- A statement may start with a str literal (`'text' *> name`).
- Fixed: a file name of many characters beyond U+FFFF could overrun a buffer.
- Tests: `ftr_*` are now `167_*` ... `188_*`; new `189_files`, `heap_34_files`, 8 `rt_*` and 3 `err_*`;
  `rt.py` removes the `tmp_test_*.txt` files the tests write.

## Version 80
- `s/i` is called "cut or pad" (tests `166_cut_pad`, `heap_33_cut_pad`).
- Tests: `while 1` is `for:` (only `warn_while_one` keeps it); no `{` at the end of a line (only one
  "how not to" case in `039_blocks_as_statements`).

## Version 79
- Read a file: `<*s` (it was `>s`). `>x` is only the ceiling of a float now.
- Read a line: `<<0` (it was `>0`).
- New str / text operators with an int: `s/i` take or pad, `s%i` center, `s-i` drop.
- Tests and `examples/md5.ko` use the new operators; three `err_*` tests that relied on str with an int
  being an error use a float now; new `166_take_pad`, `heap_33_take_pad`.

## Version 78
- New library function `\30(x)` (repr): the value as source text (int, float, str, text, arrays,
  dictionaries). Floats have the shortest digits that give the same value.
- `exit` needs its code again: `exit rc[, msg]`.
- `1e_300` is the same as `1e-300`.
- New tests `165_repr`, `err_repr_fn`, `heap_repr`; new `tools/fuzz_repr.py`.

## Version 77
- Float literals `#inf`, `#nan`, `#pi`, `#tau` (negative: `_#inf` ...).
- The match of arrays and dictionaries is `a~~b` (it was `===`, which is gone); `≡` means `~~`.
- `exit [rc[, msg]]`: `rc` may be absent (0); the message is printed before the program ends.
- Tests use `~~`; new `164_float_names_exit`, `165_exit_bare`, `rt_exit_message`.

## Version 76
- Versions are numbered simply now: 76 follows 11.19 (= 75).
- Round to an int: `~x` of a float (it was `&x`). `~x` of an int or a str is the bitwise not, as before.
- Round to a float: the new operator `~~x` (it was `&&x`). `~~` is one token (two nots: `~ ~x`).
- Prime test: `*n` (it was `::n`). `::` is only the membership and the loop separator.
- `&x` is only the strip of a str or a text now.
- Tests, benchmarks and tools use the new operators; `err_bnot_float` became `err_amp_float`; new
  `163_round_prime_ops`.
- characters.txt and ops.xlsx (side files) are updated to the present language.

## Version 11.19 = 75
- `a, b = f()` also when `f` returns an array: the items go to the variables (the length is checked),
  as in Python; a function that returns several values (`return 1, 2`) works as before.

## Version 11.18 = 74
- `for c::string` and `[f(c) for c::string]`: the characters of a `str` or a `text`.
- `'abc' + 'def'` (two literals of the same kind) is one literal, made by the compiler (the heap
  statistics of 12 tests changed: fewer allocations, the same output).
- `a, b, c = array` and `x, y = ["xxx", "yyyyy"]`: the items of an array to the variables (the length
  is checked); `#'01020304 05ff'`: a hex string.
- `-h` explains each switch in one line with its default; the preprocessor text is in LANGUAGE.md only.

## Version 11.17 = 73
- The switches for the numbers and the memory are `-n +n` (too big numbers, the int overflow; it was
  `-t`) and `-m +m` (memory: the heap statistics; it was `-g`); the pragmas are `%-n %+n %-m %+m`.
- The lines of the `.md` and `.txt` files are at most 105 characters (the paragraphs were wrapped at 100;
  the rows of the tables cannot be wrapped).

## Version 11.16 = 72
- The arguments of the program are `\90()` (they were `\91()`); the raw command line is internal now
  (`\1()`, only in the library functions written in Kota), no longer a library function of the user.
- `while 1:` (a constant that is not 0) gets the warning "write it as 'for:'". The library source and
  the test 160_stdin use `for:`.
- The tests of the features have the prefix `ftr_` (ftr_pp_none.ko ...); `\10` is the first number of
  the library functions in all the texts; the date of the version is the real one (it was moved a day
  forward with each version since 11.13 by mistake).

## Version 11.15 = 71
- Pragmas: the statements `%-x` and `%+x` (x is `i b n a w r m`) switch a check off / on inside the
  program: for the whole program at the top level, for a function in its body. A pragma after code that
  depends on the switch is an error (too late). The command line wins over a pragma.
- `%1` and the like: the error text now also names the switches.

## Version 11.14 = 70
- Command line: the switches `-i +i` (init), `-b +b` (bounds), `-n +n` (too big numbers), `-a +a`
  (asserts), `-w +w` (warn unused), `-r +r` (round half up), `-m +m` (heap statistics); `-` is off,
  `+` is on.
- Preprocessor: `-dV` and `-dV=X` define a variable; `%V` is its value as a `str` (`''` if it is not
  defined); `if %V:` compiles its block only if V is defined.
- `x = %5` is an error again, with a new text (`%` needs the name of a variable now).

## Version 11.13 = 69
- `\91()` is the array of the arguments of the program (str, UTF-8, without the program name; the
  Windows rules for blanks, quotes and backslashes). `\90()` is the whole command line as UTF-16 bytes.
- tools/emu.py fakes GetCommandLineW (`cmdline=`); rt.py reads `tests/results/NAME.args`.

## Version 11.12.13 = 68
- Library functions are `\10` to `\99` (the error text and LANGUAGE.md said `\11`).
- tests: `^n ^r ^@` in 026_strings, a function body with `{}` only and with `:` only in
  097_array_general (asserts: the expected outputs did not change).

## Version 11.12 = 67
- Integer overflow is a runtime error (`CHECK_OVERFLOW = True` in kota.py; False: the ints wrap
  around as before): `+ - * ^` (also `+=`, ... and item by item for arrays), `-x`, `|x` and
  `-9223372036854775808 \ -1` (it was a crash of the processor). Shifts and bit operations are not
  checked. The power no longer squares the base once more than needed.
- `++n` is the int `n` as a float (`++x` of a float is `x`); with `CHECK_OVERFLOW` an int that a float
  cannot keep exactly is a runtime error.
- rt.py compiles `*wrap*.ko` and three old tests that show the wrap around (013_int_limits, 023_power,
  076_abs_length) without `CHECK_OVERFLOW`; `err_pfloat_int` now tests `++f` of a function.

## Version 11.11 = 66
- Library functions without names, `\10` to `\99`, with versions chosen by the types of the arguments.
  A name is made by assignment: `sin = \11`. Now: `\11` sin, `\12` cos, `\13` tan, `\17` exp,
  `\18` log (natural), all float -> float; `\31(s,a,b)` replace, for str and for text.
- `log` of 0 or of a negative number is a runtime error.

## Version 11.0 = 65
- Include: the statement `%"file.ko"` (or `%'file.ko'`) includes that file, found in the directory
  of the including file; every file is included once. Only at the top level of a file. Errors and
  `assert` reports in an included file say `line N in name`.
- `performance/` and `examples/`: `--]]` restored at the end of block comments, the prime test
  written `::n`.

## Version 10.9
- New operator `x ?! y`: `x` if it is true, else `y` (`y` is computed only then); `x ?!= y`.
  `?!` is one token, so "not a" in a conditional needs a blank: `c ? !a ! b`.
- LANGUAGE.md: the literals are grouped in subsections; list comprehension and fold are described
  with the expressions.

## Version 10.8
- Date literals `2026.10.29`: ints, days since 1968.05.24 (TJD); Julian before 1582.10.15.
- `d@k` gives a component of a date: 1 year, 2 month, 3 day, `_3` day of year, 7 day of week
  (1 Monday ... 7 Sunday); `d@1 2 3 _3 7` gives them all.

## Version 10.7.1
- Experimental: `>0` reads a line from the standard input (a `str` with its newline; `''` at the
  end of the input).

## Version 10.7
- `when` takes ranges with both bounds: `a..b` (b excluded) and `a...b`.
- New escape `^@`, the same as `^00`.
- Comments are now `--[[ ... ]]` (two or more brackets), inside a line or over lines, and count as a
  blank. Changed: the old inline closer `]]--` must be written `]]` (its `--` now starts a line
  comment), and text after a closing `]]` is code.

## Version 10.6.1
- `case` is a header with a block: `when` and `else` are one level in (`case x:` and indented
  lines, `case x {...}`, or all on one line).

## Version 10.6
- New statement `case [expr]:` with `when v,... block` and `else block`; without `expr` the first
  true `when` runs; no fall through. `case` and `when` are keywords now.
- `!` continues on the next line only as the `!` of `c ? a ! b`: alone it prints an empty line. (A
  line ending with the `!` of "not" is an error now.)
- Blanks for words, strip and numbers in strings: `^09` ... `^0d`, `^20`; in a `text` also the Unicode
  spaces. Words are no longer separated by other control characters; strip removes `^0b` `^0c` too.
- A byte order mark (BOM) at the start of a `str` is dropped by the conversion to `text`.
- `++` of arrays is called append and pair. LANGUAGE.md: the lists of what each type accepts are up
  to date.
- Tests: short functions are written `\x:=x+1`; new `155_case`, `156_bang_empty`, `157_blanks`,
  `heap_29_case`, `err_case_*`, `err_when_alone`, `err_bang_line_end`.

## Version 10.5.1
- New tests `153_float_to_int` and `154_float_to_int_half_up`: a table of 46 floats (ties, values next
  to 0.5, zeros, tiny numbers, whole numbers near 2^52, 2^62 and 2^63) for `&x` `<x` `>x` (int
  results) and `&&x` `<<x` `>>x` (float results), in both rounding modes, with the relations between
  the forms and uses of the int result (arithmetic, index, range, concatenation, functions).
- Fixed (found by the new test, it was there before 10.5): with `--round-half-up` the rounding of a
  tiny negative float (`-1e-300`: where `x - floor(x)` rounds to 1) gave 1 instead of 0, for `&&x`
  and `&x`.

## Version 10.5
- Unary operators moved (the old forms are errors now): the float in a string `/s` is `++s`; round
  of a float, result a float, `~x` is `&&x` (`<<x` floor and `>>x` ceiling stay); new, result an int:
  `&x` round, `<x` floor, `>x` ceiling of a float (a nan, an inf or a number that does not fit is the
  runtime error `the float does not fit into an int`); the prime test `%n` is `::n`; the words
  `%s` are `/s` (`/>'f.txt'` for a file); new `&s` strips the blanks (space, tab, newline, cr) at
  both ends of a str or a text. `~x` of a float is an error, `%x` is gone.
- Binary operators of strings: `s1 - s2` removes all the characters that are in `s2`; `s1 \ s2`
  counts `s2` in `s1`; `s1 / s2` splits (it was `%`) and `array / s` joins (it was `%`), the items
  of the array may also be ints and floats (converted as `print` shows them); `s1 % s2` is the
  position of `s2` in `s1`, -1 if there is none; `s1 << s2` and `s1 >> s2` are 1 if `s1` starts /
  ends with `s2`; `s + n` and `n + s` convert the int or float to a string and concatenate.
  An array on either side makes these item by item (an array / a string is the join).
- Tests: the old forms in `077_prime`, `078_primes`, `090_round_sqrt`, `095_string_to_number`,
  `112_split_words`, `114_read_file`, `119_split_join`, `120_array_ops`, `127_round_half_up`,
  `128_round_half_even`, `heap_8_parse`, `heap_15_split_file`, `heap_18_split_join`,
  `rt_bad_number_float_*` and several `err_*` tests are written in the new forms; new
  `151_string_ops`, `152_unary_round`, `heap_28_string_ops`, `rt_float_to_int_*`, `err_round_int`,
  `err_ifloor_int`, `err_amp_int`, `err_pfloat_int`, `err_bnot_float`, `err_unary_percent`.

## Version 10.4.1
- `!` at the start of a statement is a short `print`: `!1 2 3`, `!-1,'=',_1` (elsewhere `!` is the
  logical not; a line ending with `!` continues on the next line, so an empty print is `print`).
- `#:` only makes an empty dictionary from two examples of the types: the key `0`, `''` or `""`, the
  value `0`, `0.0`, `''`, `""` or `\0`. Removed: `keys#:values` of two arrays (and with it the
  runtime error `#: the arrays of the keys and of the values must have the same length`, the
  runtime routine `rt_dict_from`, and the function literal or the name as an example).
- New literal `\0`: the null function (false in a condition, calling it is `call of an unset
  function`); its type is found from what is done with it. It is the function example of `#:`.
- Removed: the previous / next prime `<<n` and `>>n` of an int (now a compile error); `<<` and `>>`
  stay for floats (floor, ceiling) and strings (lower, upper case). The prime test `%n` stays.
- Tests: `143_dict_make` and `148_join_dict_level` rewritten; new `149_null_function`,
  `150_print_bang`, `rt_null_function_call`, `err_null_function_type`, `err_type_lo_int`,
  `err_type_hi_int`, `err_dict_make_arrays`, `err_dict_make_function`; removed
  `091_prime_neighbours`, `rt_dict_make_length`; `heap_26_dict_features` and three `err_dict_make_*`
  tests changed.

## Version 10.4
- New precedence, the levels are numbered 1 (lowest) to 12 in LANGUAGE.md: `++` and `#:` are one
  level now, between `+ - ~ |` and the comparisons `< <= > >=`, left to right (before, `++` was
  of the level of `+ -` and `#:` had a level of its own). `a ++ 1 + 1` is `a ++ 2` now,
  `a + 1 ++ 5` is `(a + 1) ++ 5`, `a ++ b #: c` is `(a ++ b) #: c`; `a #: b ++ c` and `a #: b #: c`
  are errors (parentheses). Tests `124_array_join` and `132_precedence` have new results.
- New binary operator `@`: `s@i` is the code of the character number `i` of a `str` (a byte) or a
  `text` (a code point); `s@ii` (an array of positions) is the array of the codes. `'a'@0` is `97`.
  The level of `^` and `$`; the prefix `@name` is unchanged.
- The format `c` takes an array of codes: `'c'$97 98` is `'ab'`, `"c"$97 98` is `"ab"`.
- New tests: `147_char_code`, `148_join_dict_level`, `heap_27_char_code`, `rt_char_code_*`,
  `err_char_code_*`, `err_format_codes_other`, `err_dict_make_join`, `err_dict_make_chain`.

## Version 10.3.1
- Documents, and three messages. LIBRARY.txt has the C of the dictionary routines (section 9g:
  `rt_dict_*`, `rt_in_arr`, `rt_in_str`, `rt_print_dict`); before, it had none of them.
  IMPLEMENTATION.txt: the kinds of objects now include the dictionary (kind 6), the known limits of
  version 10 say what came later. NOTES.md: `[]T` in the notation of types, the style of the tests
  as the owner refined it. LANGUAGE.md: arrays and dictionaries where both are meant (reference
  counting, `print`, the brackets table), the loop variable of a loop or a comprehension is one
  variable (functions made in the steps see its last value). README.md: `tools/dict_rt.asm`.
- The messages of `print` (a function cannot be printed), of `$` (a scalar has no shape) and of an
  item assignment to something that is not a variable say "array or dictionary" now (seven error
  tests changed their expected text: `err_array_size_scalar`, `err_array_size_string`,
  `err_type_void_print`, `err_type_print_fn`, `err_type_recursive_print`, `err_item_assign_call`,
  `err_item_assign_expr`).
- All the md and txt documents except PLANS.md are wrapped at about 100 columns (tables and the C
  code of LIBRARY.txt are not).

## Version 10.3
- `keys#:values` makes a dictionary of two arrays of the same length (an operator between `+ - ++`
  and the comparisons); with two examples of the types, `0`, `0.0`, `''`, `""` or a function, it
  makes an empty dictionary: `0#:0.0` has int keys and float values, `''#:""` str keys and text
  values. Empty dictionaries exist now: false as a truth value, they print nothing, `for` runs 0
  times.
- `x::c` is true when `x` is an item of the array `c`, a substring of the string `c` or a key of the
  dictionary `c` (the level of `==`; `∈` too): `if a==b && a::aa || !(a::cc): ...`; `for i=m::` is
  unchanged.
- Dictionary comprehension `#[k:v for header clauses]`, with the same header and clauses as the list
  comprehension.
- `a[i..j] op= v` (and `a[ii] op= v`): `a[i..j] = a[i..j] op v` with the bounds computed once.
- The types are written `[]T`, `[K]V`, `(A,B)R` in the compiler messages (22 error tests updated).
- LANGUAGE.md says when `^` and `@` are needed: only for a plain name that is assigned (`name = e`,
  `name op= e`); items, slices and everything else work with the plain name of a global array or
  dictionary (and `^name` is always valid).
- New tests with `assert` lines and `print 'ok'`: `142_global_arrays`, `143_dict_make`,
  `144_in_operator`, `145_dict_comprehension`, `146_slice_op_assign`, `heap_26_dict_features`,
  `rt_dict_make_length`, `rt_slice_opassign_length`, `err_dict_make_*`, `err_in_*`,
  `err_dict_comp_*`, `err_slice_opassign_string`; the global cases are in `136_dict_values`;
  `err_slice_opassign` (the "not supported yet" error) is removed.

## Version 10.2.1
- Only tests changed. `133_int_math` has more cases (`gcd`/`lcm` of a number and its multiple, of
  equal numbers) and loops over a grid of values (-30 to 30) that assert the properties: symmetry,
  signs do not matter, the divisors, `gcd*lcm == |a*b|`, scaling by k
  (`gcd(k*a,k*b) == k*gcd(a,b)`), and `fact(n) == n*fact(n-1)`; its last line has `-- =>`; its line
  ends are now like in all other tests.
- The tests of dictionaries, `for`, `===` and the Unicode forms are spaced less densely than in
  10.2: no blanks around the arithmetic operators and after commas, but blanks around `=`,
  comparisons and `&&`, after `;` in a fold and after the colon of a block. Earlier tests are not
  changed.

## Version 10.2
- The default value of a dictionary item is written `d[k;w]` (it was `d[k, w]`): `d[k;w] op= v` is
  `d[k] = d[k;w] op v`. A comma inside the brackets of an index is an error: it is kept free for
  several indexes (`m[i,j]`) when multi-dimensional arrays come.
- `_` in the variables of `for` is marked experimental (it may be removed); the other `_` ideas are
  written down in NOTES.md as questions.
- The tests of dictionaries, `for`, `===` and the Unicode forms are written densely (J and K style:
  no blanks around operators and after commas). New test `err_dict_comma_default`.

## Version 10.1.1 (experimental)
- Other spellings, one character each: `∀` is `for`, `…` is `...`, `λ` is `\`, `≡` is `===`, `∈` is
  `::` (`∀ x∈a: print x`, `λx: =x*2`, `for i=1…3`). The lexer maps them to the same tokens, so they
  mix with the ASCII forms; in strings and comments they stay as they are. The constant
  `UNICODE_ALIASES` in `kota.py` switches them off. New test `141_unicode_forms`.

## Version 10.1
- `for` over a dictionary: `for k,v::d` (key and value), `for v::d` (values), `for k,_::d` (keys),
  `for _,v::d` (values), in the order of the entries; the dictionary is a value, so changing it in
  the body does not change the loop. Also in comprehensions and folds (`[k for k,_::d]`,
  `(s=0; s+v for v::d)`). `_` as a name of `for` is a placeholder: nothing is assigned (also
  `for i,_::a` for an array); elsewhere `_` is still an ordinary name.
- `d1 === d2` for dictionaries: 1 if they have the same keys with equal values, in any order (values
  compared as the items of arrays: floats as numbers, strings by contents, functions by identity).
- New tests: `139_dict_for`, `140_dict_equal`, `heap_25_dict_for`, `err_dict_eq_*`,
  `err_for_dict_same_names`; the messages of `err_array_equal_scalar`, `err_array_equal_types`,
  `err_for_not_array` changed.

## Version 10
- The fold is written with parentheses: `(v=start; e for header clauses)` (`(s=0; s+x for x::a)` is
  the sum); `[v=start; ...]` is an error that says so. In the arguments of a call a fold needs its
  own parentheses: `f((s=0; s+x for x::a))`. Tests `129_fold`, `133_int_math`, `heap_23_fold`,
  `err_fold_*` use the new form; new `err_fold_brackets`, `err_fold_no_for`, `err_fold_no_end`.
- Dictionaries, step 1: `#[k:v, k:v, ...]` (at least one pair; the keys are ints, strs or texts, the
  values anything but arrays and dictionaries; both of one type). `d[k]` reads (a missing key is the
  runtime error `key not found in the dictionary`), `d[k, w]` reads with a default, `d[k] = v` adds
  or changes, `d[k] op= v`, `d[k, w] op= v` (= `d[k] = d[k, w] op v`), chains and multiple
  assignment as for array items. `$d` is the number of entries; `print d` gives `k:v k:v` in the
  order of insertion; a dictionary is true when it has entries. A dictionary is a value like an
  array (copy on write). Not yet: an empty dictionary, deleting, asking for a key, a loop over the
  entries, `==`, sets `#{ }`.
- Machine code: `tools/dict_rt.asm` (about 1.4 kB: hash table, copy, print);
  `tools/build_float_rt.py` now also handles calls to other routines of the runtime and indirect
  calls.
- `$x`, `x[i] = v` and `x[i]` on a parameter of unknown type wait for the calls (array or
  dictionary); an array if nothing says.
- The message of a bad index operand names dictionaries too (`err_array_index_scalar`).
- New tests: `134_dict_basic`, `135_dict_strings`, `136_dict_values`, `137_dict_functions`,
  `138_dict_assign_forms`, `heap_24_dict`, `rt_dict_nokey`, `err_dict_*`.

## Version 9.9.2
- Two binary levels only: multiplicative `* / \ % << >> +> <* *> &` and additive `+ - ~ | ++`; the
  levels are numbered 1 to 10. Changed: `1 | 1 + 1` is `(1 | 1) + 1`, `1 << 2 + 1` is 5, `a & 1 + 1`
  is `(a & 1) + 1`, `a ++ 1 + 1` is `(a ++ 1) + 1`. Tests `022_bitwise`, `043_shifts`,
  `124_array_join` changed; new `132_precedence`: for every combination of the two levels (and three
  operators, comparisons, `++`) the lines show X op1 Y op2 Z, (X op1 Y) op2 Z and X op1 (Y op2 Z).

## Version 9.9.1
- `if`, `while` and `until` after the header of the `for` statement too (`for x::a if x % 2: ...`,
  `for i=1.. while i*i < 50: ...`, `for x::a until x > 2: ...`); at most one of each after any
  header, also in comprehensions and folds: a second `if` is an error again (`err_comp_two_if`,
  `err_for_two_if`, `err_comp_two_while`).
- The code of the round half up is shorter (10 instructions, no constants) and keeps `-0.0`.
- New tests: `131_for_clauses`; `127_round_half_up` and `128_round_half_even` also check `-0.0`, inf
  and nan.

## Version 9.9
- `1 ++ 2` (two items) is legal: the array `1 2`; chains work in the usual way: `0 ++ 1 ++ a`.
- `~x` of a float can round a tie up (`~2.5` is `3.0`, `~-2.5` is `-2.0`) when the compiler is built
  with `ROUND_HALF_UP = True` (a constant inside `kota.py`, no command-line option); the default
  stays round half to even. Tests `127_round_half_up` (compiled with it: the name of the test has
  `half_up`), `128_round_half_even`.
- The fold `[v=start; e for header]`: `v = start`, then `v = e` for every step; the value is `v`
  (`[s=0; s+x for x::a]` is the sum). `v` is local to the fold.
- `if`, `while` and `until` clauses after the header of a list comprehension and of a fold
  (`[x for x::a if x % 2 while x < 9 until x > 5]`); a second `if` is allowed now.
- New tests: `129_fold`, `130_comprehension_clauses`, `heap_23_fold`, `err_fold_*`; the test
  `err_comp_two_if` was removed (a second `if` is valid now).

## Version 9.8
- `x ++ a` with an item on the left and an array on the right prepends the item (`0 ++ 1 2` is
  `0 1 2`); `1 ++ 2` (two items) is an error; `x ++= a` for an item `x` is a type error. Tests
  `126_array_prepend`, `heap_22_array_prepend`, `err_cat_scalar_assign`.

## Version 9.7
- `a ++ b`, as `,` in J: joins two arrays of the same type, or appends an item (`1 2 ++ 3 4`,
  `1 2 ++ 3`); a new array. Precedence: below `+ -`, above the shifts (`a ++ 1 + 1` is
  `a ++ (1 + 1)`). `a ++= x` appends to the array of the variable when nobody else holds it,
  otherwise it is `a = a ++ x`.
- `++` is one token now: `2++3` (which was `2 + +3`) is an error, write `2 + +3` (test
  `079_unary_plus` changed).
- New tests: `123_slice_copy` (`a === a[:]`, `a === a[..]`), `124_array_join`,
  `125_array_append_in_place`, `heap_21_array_join`, `err_cat_*`.

## Version 9.6
- `a op= x`, `a op= b` and `a = a op x` for an array of ints or floats change the items of `a` in
  place (a loop on the items): no new array is allocated; an array that is shared with another
  variable is copied first, as for `a[i] = v`. Other cases (arrays of strings, `a = x op a`) work as
  before.

## Version 9.5
- Scalar operators on arrays, as in APL/J: `a + 1`, `1 + a`, `a + b` (the same length) give a new
  array; the same for `- * / \ % ^ & | ~ << >> +> <* *> == != < <= > >=` (comparisons give 0/1
  arrays), for the unary `+ - ~ / | ? << >> %` and `>`, and for arrays of str/text (`w + '!'`,
  `w * 2`, `-w`, `|w`). Arrays of different lengths:
  `runtime error: arrays of different lengths in an operation`. `a op= x` works when the result has
  the type of `a`.
- Not item by item: `!a`, `&&`, `||`, `?!`, `$`, `===`, and `%` as join/split. A parameter used only
  in `x + 1` is not decided by that use any more (it can be an array): the calls decide, so a few
  compile errors of the mistakes in the types of parameters are reported at another place.
- Tests: the old error tests of operators on arrays were removed (those programs are valid now); new
  `120_array_ops`, `121_array_ops_functions`, `heap_19_array_ops`, `rt_array_ops_length`,
  `err_array_op_*`.

## Version 9.4
- Binary `%` for strings: `array % sep` joins an array of str (or text) into a string, `s % sep`
  splits a str or a text into an array of pieces, as in Python: `['a','bb','c'] % ','` is
  `'a,bb,c'`, `"a, b, ccc, dd" % ", "` is `["a","b","ccc","dd"]`. The two sides have the same type
  (str or text, no mixing). The empty separator splits into characters (`'abc' % ''` is
  `['a','b','c']`) and joins without a separator.
- Adjacent string literals are no longer joined (`'a' 'b'` is a compile error): use `+`, or a comma
  in `print`.

## Version 9.3
- List comprehension without `if`: the result array is made once with the exact size (the number of
  steps is known before the loop); with `if` it still grows (capacity 8, doubled when full).
- Format type `c`: `'c'$97` is `'a'`, `"c"$1103` is `"я"`: the character with the code of an int; a
  str format takes 0 to 255, a text format any Unicode code point (not the surrogates); else
  `runtime error: bad character code`. The width works as for strings.
- `a === b`: 1 if two arrays have the same type, length and items (whole arrays; floats as numbers,
  strings by contents, functions by identity); scalars are a compile error. No `!==`.
- `& | ~` and unary `~` work for a str, byte by byte: the same length, or one string of length 1, or
  an int that is a byte (0 to 255); also `s &= 'a'`, `s |= 32`. Not for a text. New runtime errors:
  `a byte value must be from 0 to 255`, `strings of different lengths in a bit operation`.
- Tests: 116 to 118, `heap_17_bits_equal`, `rt_format_char_*`, `rt_bits_*`, `rt_bad_format_c_*`,
  `err_format_c_*`, `err_array_equal_*`, `err_bits_*`.

## Version 9.2
- List comprehension: `[e for header]` and `[e for header if c]` with the headers of `for` (`x::a`,
  `i,x::a`, `i=a..b`, `i=a...b`, `i=a:b`, `i=:b`; the end is required): a new array of the values of
  `e` (not an array). The loop variables are local to the comprehension. Not yet: a second `if` or
  `for`, `while`.
- Tests: `115_list_comprehension`, `heap_16_list_comprehension`, `err_comp_*`.

## Version 9.1.1
- Tests are numbered with three digits (`001_hello.ko`, ..., `114_read_file.ko`); the names inside
  the programs that read a test file are updated. The docs keep the old short numbers.
- The warning for `[m...]` now says: `'[m...]' is the same as '[m..]': use the '..' form`.

## Version 9.1
- `>s`: unary operator, the whole file named `s` (a str or a text) as a str, byte for byte; a
  missing or unreadable file, or an empty name, is the runtime error `cannot read the file`. New
  imports: CreateFileW, GetFileSizeEx, ReadFile, CloseHandle (the emulator fakes them with host
  files).
- `%s`: unary operator, splits a str or a text at blanks and control characters (0 to 32) into an
  array of the same type. `%n` of an int is still the prime test.
- Format is the binary operator `$` with the format on the left: `'08.2f'$x`, `"6d"$n`. The call
  form `fmt(x)` is removed (a str or a text is not a function now). The type letter `s` is for a str
  value, the new `t` for a text value (`'t'$t` encodes, `"s"$s` decodes; `'s'$t` is an error). The
  left operand of `$` of a type that is not known yet is an int, unless later something shows that
  it is a str or a text.
- Tests: all format calls became `fmt$value`; new 112 to 114, `heap_15_split_file`,
  `rt_read_file_*`, `rt_bad_format_*` (s, t), `err_format_*`, `err_read_file_*`.

## Version 9.0
- Ranges: in expressions `..n` is the int array 0 to n-1, `...n` is 1 to n, `m..n` is m to n-1,
  `m...n` is m to n (the lowest priority, below `c ? a ! b`); an ordinary array, no new type. In
  `for` and in `[]` the dots stay a notation of the bounds.
- `:` can be used instead of `..` in slices (`a[i:j]`, `a[:j]`, `a[i:]`, `a[:]`) and in `for`
  (`for i=m:n:`, `for i=:n:`, `for i=m::` is `for i=m: :`, no end; `::` only in this place).
- Slices of arrays: `a[i..j]`, `a[i...j]` and the forms with missing bounds are new arrays (str,
  text and arrays alike; `a[..]` and `a[:]` are all of it); `s[i...j]` for strings too (`...`
  includes `j`; `[...k]` and `[...]` are errors, `[m...]` gives a warning).
- Slice assignment: `a[i..j] = array` (the length must fit, a copy is made first, overlapping works)
  and `a[i..j] = value` (set into every item of the slice); a bound outside of the array is the
  runtime error `slice out of range`, a wrong length `the assigned array has a different length than
  the slice or the index array`. Also in chains and multiple assignment (`a[:] = b[..] = 8`).
- Index arrays: `a[3 4 _1]`, `a[idx]` (an array of ints) give the array of the picked items
  (strings: the string of the picked characters); `a[idx] = array` and `a[idx] = value` set them
  (the last repeated index wins).
- Errors: `type mismatch in the index of an array: expected an int or an array of ints`; messages of
  `for` and of slices changed; `a[i..j] op= v` is not supported yet.
- Docs: a string is an immutable value; the chain `a = b = c = e` gives `e` to every target.
- Tests: 106 to 111, `heap_14_array_slices`, `rt_slice_assign_*`, `rt_index_array_*`,
  `rt_string_index_array_*`, `warn_slice_dots_open`, `err_range_*`, `err_slice_*`, `err_for_*`;
  `tools/fuzz_slices.py`.

## Version 8.10
- Strings: `s[i]` (one character as a string, negative from the end, runtime error
  `string index out of range` with `CHECK_BOUNDS`) and slices `s[i..j]`, `s[i..]`, `s[..j]` like in
  Python (`j` not included, negative from the end, bounds cut to the string, empty if nothing is
  left, no error); no `...` for strings. Details: IMPLEMENTATION.txt 28.

## Version 8.9.5
- Strings: `s * n` and `n * s` repeat a str or a text `n` times (`'ab' * 3` is `ababab`,
  `'-' * 20`); `n = 0` gives the empty string of the same type, a negative `n` is the runtime error
  `negative repeat count`; `s *= n` works. Details: IMPLEMENTATION.txt 27.

## Version 8.9.1
- Tests only: `102_loops` and `97_array_general` no longer leave `{` or `[` at the end of a line
  (indented blocks instead); the new `103_loop_blocks` shows the block forms of the loops (one line,
  braces, a vertical brace block with a statement after the `{`). The compiler is unchanged.

## Version 8.9
- Formats: `,` and `_` also work with `x`, `X`, `b` (groups of 4 digits) and in floats the digits
  after the point are grouped too (groups of 3 from the point): `'_x'(1234567890)` is `4996_02d2`,
  `'_.5f'(1234.56789)` is `1_234.567_89`, `',f'(-1234.5)` is now `-1,234.500,000`. The separator is
  still not allowed with the zero flag or for `s`. Details: IMPLEMENTATION.txt 26.

## Version 8.8
- A chain of assignments can mix variables and items in any order: `x = a[0] = y = 1`,
  `a[0] = x = 2` (8.7 allowed items only in a chain that started with an item). Tests added to
  `101_array_assign_forms`, `rt_array_chain_mixed`.

## Version 8.7
- Arrays are values (like in J): assignment, passing and returning give copies, implemented as copy
  on write (the copy is made at the first item assignment of an array that is shared). The array of
  `a[i] = v` must be a variable.
- Item assignment: `a[f(x)] += 1` computes the index once; multiple assignment with items
  `a[1],a[2],a[3] = 7,8,9` (indexes first, then values, then stores); `a[0] = b[0] = x = 1`.
- Loops: `until cond {body}` / `until cond: body` (the body first), `for i=a...b`, `for i=a..b`
  (open bounds: `...7` is 1 to 7, `..7` is 0 to 6, `2...` and `2..` without end, wraps),
  `for s::array`, `for i,s::array`, the endless `for {body}` / `for: body`. New tokens `...` `..`
  `::`, new keywords `until` `for`. Details: LANGUAGE.md, IMPLEMENTATION.txt 25.
- Tests: `100_array_value`, `101_array_assign_forms`, `102_loops`, `heap_11_loops_arrays`,
  `rt_uninit_array_item`, `err_for_*`, `err_item_*`.

## Version 8.6
- Arrays: the general form `[e,...]` (numbers, str, text or functions of one type, items are any
  expressions, may span lines); indexing `a[i]` with negative indexes from the end and bounds check
  (`CHECK_BOUNDS` in kota.py); assignment of items `a[i] = v`, `a[i] op= v`, `a[i] = b[j] = v`;
  unary `$a` = shape (number of items); binary `n$x` = reshape (`4$2`, `2$1 2 3`, `5$8 9`, `0$x` =
  empty array), `$` has the level of `^`. New runtime errors: `array index out of range`,
  `bad array size`, `an empty array cannot be extended`. Details: IMPLEMENTATION.txt 24.
- Formats: the type `o` is removed; `_` works as the separator like `,` (`'_d'(1234567)` is
  `1_234_567`).
- `unexpected character '^t'`: the character is written with the escapes of the language (not `\t`).
- Tests: `97_array_general`, `98_array_index`, `99_array_size_reshape`, `heap_10_array_objects`,
  `rt_array_*`, `err_array_*`, `err_format_underscore_hex`, `err_backtick` (replaces `err_dollar`,
  `$` is an operator now).

## Version 8.5
- Formatting: a `str` or a `text` applied to ONE value formats it, `'08.2f'(x)`, `',d'(n)`,
  `'10s'(s)`; format `[0][width][,][.precision][type]` with the types `d x X o b f e g s`; the
  result has the type of the format; a 5 rounds up (`'.2f'(2.675)` is `2.68`). A bad format is a
  compile error for a literal, else the runtime error `bad format`. Details: IMPLEMENTATION.txt 23.
- Tests: `96_format`, `heap_9_format`, `rt_bad_format_*`, `err_format_*`; tool
  `tools/fuzz_format.py`.

## Version 8.4
- `+s` is the int and `/s` is the float in a `str` or a `text` (blanks, sign `+ - _`, digits with
  `_` between them; a float also `.digits` and an exponent). A bad string is the runtime error
  `bad number in a string`. `#hhh`, `0xhhh`, `2#bbb` are not accepted yet. Details:
  IMPLEMENTATION.txt 22.
- Tests: `95_string_to_number`, `heap_8_parse`, `rt_bad_number_*`, `err_type_plus_*`,
  `err_type_sqrt_*`; `err_type_plus_text` and `err_type_sqrt_text` are removed (the forms are legal
  now).

## Version 8.3
- Several return values: `return a, b, c` (or `= a, b, c`) and `x, y, z = f(...)`; up to 20 values
  of any types; a call that returns several values can only be unpacked or used as a statement.
  Details: IMPLEMENTATION.txt 21.
- Tests: `94_multi_return`, `heap_7_multi_return`, `err_ret_*`.

## Version 8.2
- Multiple assignment `a, b = e1, e2` (up to 20 variables): the values are computed first, then
  assigned from left to right; `a, b = b, a` swaps. Details: IMPLEMENTATION.txt 20.
- `78_primes` (shortened by the user) is an ordinary test now: it runs in the emulator; the remarks
  about its instruction limit are removed from the docs.
- Tests: `93_multi_assign`, `heap_6_multi`, `err_multi_*`.

## Version 8.1
- Unary operators moved: prime test `*n` -> `%n`; upper case `+s` -> `>>s`; new lower case `<<s`;
  floor / ceiling `<x`, `>x` -> `<<x`, `>>x` of a float; unary `*`, `<`, `>` are gone.
- New: `<<n` / `>>n` of an int are the previous / next prime; `~x` of a float rounds (nearest, ties
  to even); `/x` is the square root of an int or a float (a negative number is a runtime error).
- `x \ 1` of a float and `x / 1` of an int are compiled as a conversion (same results, faster).
- Tests: `89_upper_lower`, `90_round_sqrt`, `91_prime_neighbours`, `92_divide_by_one`,
  `rt_sqrt_negative*`, new `err_type_*`; `77`, `78`, `79`, `83`, `84`, `heap_1_strings` use the new
  operators; three obsolete error tests removed.

## Version 8.0
- **Reference counting** for strings, closures, captured-variable boxes and arrays: objects are
  freed when nothing refers to them (before, memory was never freed). Cycles (a closure that refers
  to itself through a captured variable) are still not freed. Design and reasons: IMPLEMENTATION.txt 18.
- **Arrays:** a run of number literals is an array (`1 2 _5 999 #FF`, `3.0 5.0 6`; one float makes
  all floats), type `array(int)` / `array(float)`. Assignment, passing, returning, `c ? a ! b`,
  `print` (items separated by a blank) and truth (true if the length is not 0) work; nothing else
  yet.
- **Negative literals:** `_5`, `_1.5`, `_0xFF`, `_#ff`, `_2#101`. `_` followed by a digit starts a
  number (so `_5` is no longer a name; `_2x` is a bad number).
- `DEBUG_HEAP` (kota.py) and the tests `heap_*.ko`: the program prints
  `heap: allocs=A frees=F live=L`; the emulator's `HeapFree` detects a double free and poisons freed
  memory.
- Changed: `print 1 2` prints an array (the test `err_two_statements` is now `print 1 'a'`); the
  message of a non-printable value says "only numbers, str, text and arrays can be printed".
- Tests: `86_arrays`, `87_negative_literals`, `88_array_truth`, `heap_1_strings` ..
  `heap_5_control`, `err_array_*`, `err_underscore_*`.

## Version 7.6
- `void`: a function without `return expr` (no return, or only bare `return`s) returns no value; it
  is called as a statement and cannot be assigned, printed, passed, returned, compared or used in an
  expression. `return 5` and a bare `return` in one function is an error. That a function with a
  result returns on all paths is not checked.
- Unary `<x` floor and `>x` ceiling of a float (float result; floats only).
- Unary `-s` reverses a `str` (bytes) or a `text` (characters).
- Tests: `83_floor_ceil`, `84_reverse`, `85_void`, `err_type_void_*`, `err_return_*`,
  `err_type_floor_int`, `err_type_floor_assign_int`, `err_type_ceil_text`,
  `err_type_reverse_function`; `14_functions_basic`, `30_return_shortcut`,
  `34_unused_value_no_warning` call void functions as statements now; `tools/int_rt.asm` got
  `rt_reverse_str`, `rt_reverse_text`.

## Version 7.5
- A function is a truth value (true; an unset function is false): `assert f`, `if f`, `while f`,
  `!f`, `&&`, `||`, `c ? a ! b` accept functions. `err_type_assert_function`, `err_type_condition`,
  `err_type_cond_condition` removed.
- Unary `+x`: numbers unchanged; `str` and `text` to upper case (ASCII for `str`; for `text` also
  Latin-1, Latin Extended-A, Greek, Cyrillic).
- Chained assignment `a = b = c = 1`.
- A missing (or unreadable) source file is an error message, not a Python traceback.
- Tests: `79_unary_plus`, `80_chain_assignment`, `81_negative_zero`, `82_function_truth`,
  `rt_assert_function`, `err_type_pos_function`, `err_type_chain_assign`, `err_chain_const_twice`;
  `tools/test_cli.py` checks the missing file; `tools/int_rt.asm` got `rt_upper_str`,
  `rt_upper_text`.

## Version 7.4
- Unary `*n`: the prime test (1 or 0, ints only).
- Tests: `77_prime`, `78_primes`, `err_type_prime_float`, `err_type_prime_text`; tools
  `tools/int_rt.asm`, `tools/fuzz_prime.py`.
- Test numbers 63..75 renumbered (65..77), no duplicates.
- Documents reorganised: LANGUAGE.md only for the language user, IMPLEMENTATION.txt sections
  renumbered 1-16 and holding all decisions, LIBRARY.txt completed (strings, time, prime test,
  memory errors), NOTES.md and this file shortened.

## Version 7.3
- Unary `|x`: absolute value of an int or float, length of a `str` (bytes) or a `text` (characters).
- Tests: `err_type_arg_*` (one function called with arguments of different types), `73_oop_counter`,
  `74_abs_length`, `err_type_abs_function`.

## Version 7.2
- `assert condition[, report]`; compiler constant `CHECK_ASSERTS`; `assert` is a keyword.
- Tests: `72_assert`, `rt_assert_*`, `err_type_assert_function`.

## Version 7.1
- Command line: `-e` (compile, run, delete the .exe), `-k` (keep .exe), `-c "text"` (compile source
  text from the command line, run & delete .exe).
- Dev test `tools/test_cli.py`.

## Version 7.0 - Kota
- The language is renamed Ka -> Kota: files `.ko`, compiler `kota.py`, module `kota`; docs, sources,
  tools, tests and benchmarks renamed. Nothing else changed.

## Version 6.9
- `?1` is the time in microseconds since 1970 (UTC); it was a runtime error in earlier versions.
- `?'format'` and `?"format"`: the local time as a `str` / `text` (codes
  `y2 y4 m1 m2 d1 d2 H1 H2 M1 M2 S1 S2 F1 F2 F3 w1 w2 w3`).
- So `?` accepts strings; `?x` has the type of `x`.
- Tests: `71_time`; `rt_rand_one` removed. New: `tools/time_rt.asm`, `tools/fuzz_time.py`; the build
  script handles several asm files.

## Version 6.8.1
- Printing a `text` uses a buffer (one `WriteFile` per buffer, not per character). Test
  `70_long_text_print`.

## Version 6.8
- Strings are values: `str` (`'...'`) and `text` (`"..."`): assignment, parameters, results,
  closures, constants, `print`, `+` / `+=`, comparisons (also chained); the empty string is false in
  conditions.
- `rt_alloc` checks `HeapAlloc`: runtime error `out of memory`.
- `print 'a' + x` works (a print item can be any expression).
- Strings by Gemini on top of 6.3, merged into 6.4. Tests: Gemini's `63`-`68` and its string
  `err_*`, `69_string_truth_and_more`; `err_string_value` removed.

## Version 6.4
- A variable must be assigned before it is read: a compile error when certainly wrong, a runtime
  error `variable 'x' is not initialized` in the unclear cases. Variables do not start as 0.
- Constants (upper-case letters) are variables assigned once where written (any expression); named
  functions are constants.
- `!` ends a one-line function body inside `c ? a ! b`.
- `?1`, `?0.0`, negative floats and NaN are runtime errors. The "value not used" warning is off by
  default.
- New `LIBRARY.txt` (the runtime as C). Tests: 13 more.

## Version 6.3
- Random numbers: unary `?x`. Tests `62_random`, `err_const_random`, `err_type_random_function`.

## Version 6.2.1 (no change to the compiler)
- `tests/` holds only the programs; expected results are in `tests/results/`.
- `tools/annotate_tests.py --check` verifies the `-- =>` comments.
- `performance/cs.ka` fixed (`n \ 2`).

## Version 6.2
- Floored division and modulo: `a \ b` is floor(a / b), `a % b` has the sign of `b` (incompatible
  for negative operands).
- Fixed: float `\` was off by one in rare cases.
- `# ` comments and `0x` literals documented as compatibility forms. `--version` removed.

## Version 6.1
- Hex literals `0xFF`; comments `# text`; clearer error messages for ill-formed numbers. Tests: 10
  more.

## Version 6
- `/` is always float division; `\` is integer division (incompatible: old int divisions must use
  `\`); `\=` added.
- A negative shift count shifts the other way.
- Constants may be defined inside function bodies.
- `\` is no longer a statement boundary.
- All tests got `-- =>` comments; `tools/annotate_tests.py`; docs split into LANGUAGE,
  IMPLEMENTATION, NOTES, RELEASE_NOTES, README.

## Version 5 - floats
- 64-bit floats: literals, `+ - * / % ^`, comparisons, truth values, `?:`, mixing with ints inside
  operators, `print` with 15 significant digits.
- Float runtime in machine code (`tools/float_rt.asm`, `tools/fuzz_float.py`). Runtime errors for
  float division by zero and negative base with a fractional exponent. Tests: 169.

## Version 4
- Binary literals `2#0001_1011`; compound assignments; shifts and rotates `<< >> +> <* *>`;
  constants (capital names, top level). Tests: 133.

## Version 3
- `function` keyword and synonym `\`; one parameter without parentheses; `@x`; `{ ... }` as a
  statement; `skip`; conditional `c ? a ! b`; unary operators tighter than `^`; bit operators
  between `+` and comparisons; 2-space indentation. Tests: 107.

## Version 2 - Ka
- Renamed Tiny -> Ka (`ka.py`, `.ka`); the language reworked by the user (comments `--`, `elif`,
  `&& || !`, globals `^x`, string literals with `^` escapes, `_` in numbers, `#hex`, static types,
  bit operators, chained comparisons, `=` as `return`). Tests: 95.

## Version 1 - Tiny
- The first language "Tiny" (`.tiny`), compiled to a PE `.exe` by `tinyc.py`; closures. Tests: 49.
