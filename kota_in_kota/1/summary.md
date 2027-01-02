## Summarized technical conversion of ka.py into ka.ko.

Overall, Kota handled a real compiler much better than expected—the `record` + `^0` + `#'...'` hex blob + mutable `str` combination maps surprisingly directly onto a bytecode/native compiler. The friction was mostly ergonomic rather than conceptual.

### Hardest parts

-   **Records can't be dict keys**: `ka.py` indexes metadata directly by AST/object identity. In `ka.ko`, types had to move onto `Expr.ty` directly and captured variables onto a linear `free_refs` array on `Scope`. Small change for 6.2, worth planning up front for full `kota.py`.

-   **No exceptions for control flow**: `CompileError` maps cleanly to `exit 1` via `die()`, but `Mismatch` in the unifier had to become explicit `1`/`0` return values (`unify_raw`) threaded through callers.

-   **Typing empty globals & recursive records**: Starting globals with `0$^0` or `^0` meant Kota couldn't always infer which record a field belonged to across call order (e.g., `fn_ty(g_fns[-1])` failing until `g_fns` had a concrete element type). A single `if 0:` block assigning dummy values to the globals fixed it all at once—and you'll definitely want that same trick in a 685 KB self-host.

-   **Strict** `**^**` **global marking**: Any global mutated inside a function—including with `++=`—needs `^`, and mixing `g_pending` with `^g_pending` in the same function is an error. That was the single most common fix when going from "parsed" to "compiled."


### Missing features

-   **Regex (**`**re**`**)**: Writing ASCII loops (`is_digit`, `is_alpha`, `is_word`, `is_const_name`, `is_dec_digits_only`, `parse_digits_u64`) was actually straightforward and arguably clearer than regexes, just more verbose.

-   `**struct.pack**` **/** `**struct.unpack**`: `\15(...)` covered float-to-bits cleanly, and 4 tiny helpers (`b1`, `p16`, `p32`, `p64`) using `'c'$...` covered little-endian packing. Built-in LE pack/unpack intrinsics would be nice sugar if you self-host `kota.py`, though not a blocker.


### Inconvenient / error-prone spots

-   `**^**` **doing double duty in strings and error messages**: Because `^` is both the escape character and a source-level operator (for globals), error messages quoting `^` inside `'...'` (like `'bad escape ^^'` or `'^'' + name + '^''`) are genuinely easy to get wrong—`^^'` vs `^'` caused almost all of the initial compile failures.

-   **Single-type local names in long functions**: Reusing `v` (int then float) or `kind` (int then str) inside `tokenize()` failed type checking; renaming to `fv` / `tkind` fixed it, just something to watch in long functions like lexers and codegen.

-   `**'c'$...**` **for single bytes**: It works nicely once you get the direction and types right (`'c'$cp`, `'c'$[(v & #ff), ...]`), though `src[pos]` is cleaner for copying a single character from a `str`.

-   **Binary buffers via mutable** `**str**`: `s@pos = ...` and `s@off = blob` actually felt fine for PE32+ and x86-64 emission—less ergonomic than `bytearray`, mostly because of manually packing ints into bytes, but completely usable.

-   **Python 3.11 compatibility in** `**kota.py**`: Unrelated to Kota itself, line 3778 of `kota.py` has nested same-quotes in an f-string expression, so it requires Python 3.12+ unless patched.


For scaling up to full `kota.py`, the biggest quality-of-life wins would be an `if 0:` global-typing block from day one, consistent `^` on all mutated globals (or a convention like a single `g` record holding compiler state if that reduces `^` boilerplate), and slightly clearer multi-line `record` conventions so you never accidentally drop a `:`.

