# Kota Runtime Errors

## Runtime errors

All built-in stubs print to real `stdout` (bypassing `print >>h` redirection) and call `ExitProcess(1)`.

| source | error |
| :--- | :--- |
| `/`, `\`, `%` (int/float divisor `0`, `0.0`, `-0.0`); `0.0 ^ negative` | `division by zero` |
| `a ^ b` (int `^` with negative exponent `b < 0`) | `negative exponent` |
| `a ^ b` (float `^` with negative base `a < 0` and fractional exponent) | `power of a negative number with a fractional exponent` |
| `/x` (unary square root with `x < 0`; `-0.0` and `NaN` do not error) | `square root of a negative number` |
| `\18(x)` (`log(x)` with `x <= 0`) | `logarithm of a number that is not above zero` |
| `?x` (random float `x <= 0.0` or `NaN`; also `?0.0`) | `bad argument of '?'` |
| int `+`, `-`, `*`, `^`, unary `-`, unary `\|` (`abs`), `\` (smallest int `-2^63` / `-1`) \*(switch `-n` / `%-n`)* | `integer overflow` |
| `++n` (int-to-float conversion when `n` is not exact as a 64-bit float) \*(switch CHECK_OVERFLOW `-n` / `%-n`)* | `the int is not exact as a float` |
| `~x`, `<x`, `>x` (float-to-int conversion on `NaN`, `Inf`, or outside `-2^63 .. 2^63-1`) | `the float does not fit into an int` |
| `+s`, `++s` (parse int or float from `str`/`text`, including overflow like `++'1e999'`) | `bad number in a string` |
| `fmt$x` (invalid format specifier or format does not fit the value type) | `bad format` |
| `fmt$x` with format type `c` (code outside `0..255` for `str`, or outside `0..0x10FFFF` / surrogate `0xD800..0xDFFF` for `text`) | `bad character code` |
| `d@k`, `ts@k`, `'@...'$d` (invalid component `k`, or the int is neither a date `0 .. 5_373_484` nor a timestamp `12_622_780_800_000_000 .. 476_891_884_799_999_999`) | `bad date or date component in '@'` |
| `\70(k)` (`k` is not 0, 1 or 2) | `bad argument of \70` |
| `\61(fg[,bg])` with something else than color letters | `bad argument of \61` |
| `\71(y,m,d)` (no such date, or outside `-4713.11.24 .. 9999.12.31`) | `bad date` |
| `\72(y,m,d[,H,M[,S[,ffffff]]])` (a part out of range, `> 4` optional args) | `bad timestamp` |
| `\72(...)`, `\74(s)` (a day that the month does not have) | `bad date` |
| `\73(s)` (`str` / `text` date parse failure, bad separator/digits, or no such date) | `bad date` |
| `\74(s)` (`str` / `text` timestamp parse failure) | `bad timestamp` |
| `\95(name[,default])` with more than two arguments | `\95 has one or two arguments` |
| `a[i]`, `a[i] = v`, `a[ii]`, `delete a[i]`, `delete a[ii]` (array index out of range) *(switch CHECK_BOUNDS `-b` / `%-b`)* | `array index out of range` |
| `s[i]`, `s[ii]`, `s@i`, `s@ii` (string/text index out of range) *(switch CHECK_BOUNDS `-b` / `%-b`)* | `string index out of range` |
| `a[i..j] = v`, `delete a[i..j]` (slice outside array bounds) *(switch CHECK_BOUNDS `-b` / `%-b`)* | `slice out of range` |
| `a[i..j] = v`, `a[ii] = v` (assigned array length differs from slice or index array) | `the assigned array has a different length than the slice or the index array` |
| element-wise array operations (arrays of different lengths) | `arrays of different lengths in an operation` |
| `a, b = expr` (unpacking assignment / return count mismatch) | `the number of values is not the number of variables` |
| `*a` in a call or a multiple assignment with a wrong number of items | `'*' gives a wrong number of values` |
| `n$x` (negative target array size `n < 0`) | `bad array size` |
| `n$x` (extending an empty array `x` to `n > 0`) | `an empty array cannot be extended` |
| `s * n` (string/text repeat with negative count `n < 0`) | `negative repeat count` |
| `&`, `\|`, `~` on strings with a non-byte value (outside `0..255`) | `a byte value must be from 0 to 255` |
| `&`, `\|`, `~` on strings of different lengths | `strings of different lengths in a bit operation` |
| `d[k]`, `delete d[k]` (key `k` not present in dictionary `d`; `d[k;default]` avoids this) | `key not found in the dictionary` |
| `<<s`, `/<<s`, `open` for reading (missing/unreadable file or path error) | `cannot read the file` |
| `>>s`, `+>>s`, `open` for writing, `print >>h` (cannot open or write file) | `cannot write the file` |
| `<<h`, `print >>h`, `close h` (closed handle, invalid handle, or wrong read/write direction) | `bad file handle` |
| opening a file when the open-handle table is full | `too many open files` |
| reading an uninitialized variable `x` *(switch `-i` / `%-i`)* | `variable 'x' is not initialized` |
| calling a function variable that is unset / ended without a result | `call of an unset function` |
| `HeapAlloc` failure, size/count overflow in allocation, closure, string, `rt_list_dir`, `rt_open`, or `rt_join` | `out of memory` |

## Other aborts & breaks (not `runtime error:` stubs)

| source | error / abort condition |
| :--- | :--- |
| `p.f` where `p` is `^0` | `runtime error: the record is ^0 (no record)` |
| `assert cond` *(switch `-a` / `%-a`)* | `assertion failed (line N): ...` (exit code 1) |
| `<<0` (`rt_readline`), `<<1` (`rt_getch`) | `Ctrl+C` (`^C`) — `ENABLE_PROCESSED_INPUT` (`0x1`) stays enabled in console mode (`rt_key` does not change the console mode), so Windows terminates the process (`STATUS_CONTROL_C_EXIT`, `0xC000013A`) |
| deep recursion | stack overflow of the 1 MB Windows thread stack (OS crash / `STATUS_STACK_OVERFLOW`) |
| `exit code[, msg]` | explicit user-triggered process termination with the given exit code |

A failed `assert` prints `assertion failed (line N): ...` (not a runtime
error, same exit code 1). When the condition of the `assert` is one comparison (`== != < <= > >=
===`) of an expression with a constant (a literal, an array or dictionary literal), the message also
shows the value of the expression: `assertion failed (line 7): a[0] + 1 == 11 (got 10)`; with a call
in the expression the call is made once; a comparison with the function literal `\0` shows no value
(a comparison with `\0` shows none). Very deep recursion overflows the 1 MB stack and crashes (also
`===` or `print` of a cycle of records; a cycle through the last field of a record loops instead).

## Notes for `try` / `catch`

* **Three mechanisms exist today in `kota.py`:**
  1. **31 shared runtime stubs** (`rt_divzero` .. `rt_manyfiles`, string table indices `1..32`, skipping `7`) — easiest to route through a shared error handler / `guard_err` flag.
  2. **Per-variable `uninit` stubs** (`stub_label`, lines 5830–5844) — emitted separately per variable name.
  3. **`KOTA_LIB` calls to `exit 1, 'runtime error: ...'`** in `\70` ... `\74` and `\95` — these currently invoke `exit` directly in Kota library code.
* **OS-level aborts** (`^C` on `<<0`/`<<1` and 1 MB stack overflow) cannot be caught by a simple `guard_err` flag alone; catching `^C` would require either clearing `ENABLE_PROCESSED_INPUT` in `rt_key` or registering a Windows `SetConsoleCtrlHandler`.
