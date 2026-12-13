# Plan: modules (`import` / `export`) and the preamble

For the next instance of Claude that implements this. Written at version 11.19 (kota1119.zip).
Nothing of this is implemented. Read NOTES.md first (rules of work, the owner's preferences).

## 1. What the owner decided (in his words, shortened)

- A module is an ordinary `.ko` file; it **can also be run as a program**. The statement
  `export a, b, c` lists the names that an importer may see; nothing else is visible.
- `import ...` loads the module (once) and exposes only the exported names. **Modules replace
  `%file` includes**: remove the include (`%'file'`), keep the pragmas `%+x` / `%-x`.
- Two independent choices at the import:
  1. all exported names **or** only selected ones;
  2. seen as `m.x` **or** populated to the global namespace (plain `x`).
  His examples: `import m: *` merge all names into the main namespace; `import m: x,y,z` makes only
  these visible, as `m.x`, `m.y`, `m.z`. "Maybe the syntax will be different" - see 3.
- The path form: `import dir/module` (not a string: names and `/`). Support only this for now
  (a path of names separated by `/`, the last name is the module name used in `m.x`).
- Preprocessor variable **`%MAIN`**: defined (`'1'`) in the main file, empty in imported modules, so
  `if %MAIN: ...` holds the test code of a module (the compiler drops it when imported).
- An importer **may assign** an exported *variable* (`m.x = 5`). Exported **constants and functions
  cannot be assigned** (the existing rules already forbid it, check they work with the new names).
- Pragmas in a module (`%-n` at its top level): do whatever is simplest (it will mean the whole
  program, as now; write that in the docs).
- A **preamble**: a file with lines like `sin = \11; cos = \12; replace = \31`, loaded at the start
  of every program by default, looked for in the directory of `kota.py` or in the user's home
  directory ("something like that"). It is imported as if by `import preamble: *`.

## 2. The main idea: rename tokens, change nothing else

The type checker and the code generator know nothing about files, so **do not touch them**. All
names are strings, and a program means the same if *every* identifier of a file is consistently
renamed (alpha conversion; local variables and parameters are renamed together with their uses,
shadowing stays as it was). So a module is handled at the **token level**, before its tokens reach
the `Parser`:

- Give every module a unique internal prefix `P` (derive it from the path, not from the last name:
  `a/util` and `b/util` must differ). Rename **every identifier token** of the module `x` to
  `P.x`, except:
  - keywords (token kind `kw`), numbers, strings (not `id` tokens anyway);
  - an id right after the operator `%` (`%V` preprocessor variable, `%+n` pragma letter);
  - names that are global by import: the preamble names, and names brought into this module by its
    own `import n: *` (they are renamed to the other module's internal name, see below);
  - the internal names of the compiler (`%N` hidden variables are made by the parser later, not
    in the token list: nothing to do).
- In the **importing file** (also the main file): an id token `m.x` (a dotted name, see 4) is looked
  up: `m` is an alias made by an `import`, `x` must be in the export list of that module (and in the
  selected list if `import m: x,y` was used) else a compile error. The token is rewritten to the
  internal name `P.x`. A plain id `x` that was inserted by `import m: *` (or `: *x`) is rewritten to
  `P.x` the same way. The main file's own names are **not** prefixed (old programs keep working).
- Because it is a pure renaming, `m.x = 5` for a variable is an assignment to the same variable, a
  function that the module defined as `P.f` is hoisted as before, and a name defined twice is the
  usual error.

Why this is safe to try first: write a throw-away script that renames all ids of a test program
(prefix `zz.`) and run the whole test suite on the renamed sources through `rt.py`. If it passes,
the idea holds (except the places below that look at the spelling of a name).

## 3. Syntax (proposal; the owner said it may change - ask him before fixing it)

```
export a, b, c                  -- in a module: the visible names (variables, constants, functions)
import util/strings             -- all exports, seen as strings.x   (last name of the path)
import util/strings: x, y       -- only x and y, seen as strings.x, strings.y
import util/strings: *          -- all exports, populated to the global namespace: x, y, ...
import util/strings: *x, *y     -- only these, populated to the global namespace (proposal)
```

The four combinations of the owner's two choices: (all | selected) x (`m.x` | global). The first
three are his; the fourth has no spelling yet: `*name` ("star = merge into the namespace") is only a
proposal; the owner could prefer another form. `import m: x, *y` (mixed) falls out for free.
Later and optional: `import m as n`. Rules to enforce:
- `import` and `export` are statements at the **top of the file** (before every other statement),
  so that all the renaming can be decided before the rest of the tokens are read. Anywhere else:
  a compile error.
- The same module imported twice (also from different files) is loaded **once** (key: the real path,
  as in `Parser.include`: `os.path.normcase(os.path.realpath(path))`); each importing file has its
  own alias table. An import cycle is a compile error (list the chain).
- The names merged to a namespace must not clash: two modules that export the same name merged as
  `*` is an error ("x is already imported from a/b").
- `export` of a name that the module does not define is an error (check after parsing it: top-level
  names of the global scope: variables, constants, `named_fns`).
- A module runs its top-level statements **at the place of the import** (as in Python), once.

## 4. Where to change the code (kota.py, names as of 11.19)

- **Lexer** (`TOKEN_RE`, group `id`, line ~156): allow one dot between two identifiers as **one id
  token**: `[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)?`. Safe: `a..b` (a dot must be followed by a letter),
  floats and dates start with a digit. Check `1..n`, `i...n`, `x.y` in strings/comments.
- **New keywords** `import`, `export` in `KEYWORDS` (line ~143) - or recognize them only in the
  header pre-pass and never give them to the parser (simpler: strip the header statements from the
  token list in the loader, record them, and let the parser see none).
- **Loader**: reuse `Parser.parse_text(text, name, directory, library=False)` (it already swaps the
  token list, keeps `self.files` / `LINE_STEP` line numbers, `cur_dir`) and `Parser.include`
  (path, once-only set `self.included`). Add a function `localize_tokens(tokens, file_info)` called
  in `parse_text` after `tokenize` (and for the main file in `compile_source`) that does the
  renaming of section 2. Resolve `dir/module` against `self.cur_dir` of the importing file; add
  `.ko`. Modules found by the library path: not now.
- **`%MAIN`**: `Parser.defines` is one dict for the whole compile. In `parse_text` for a module, remove
  `MAIN` while parsing it and restore afterwards; `compile_source` sets `MAIN='1'` for the main file.
  `-dMAIN=` on the command line stays possible (nothing special).
- **Include removal**: delete `Parser.include`'s use of `%'file'` in `program()` and the message
  in `pragma()` ("expected a file name in quotes or a switch..."): `%` at the start of a statement is
  then only a pragma. Convert the tests `ftr_inc_basic`, `ftr_inc_a_line`, `tests/inc/*`,
  `err_include_*` to modules (put modules into `tests/mod/`; `rt.py` reads only `tests/*.ko`).
- **Constants**: `is_const_name(name)` (line ~454) looks at the spelling: `P.WIDTH` must still be a
  constant: test the part after the last dot. Search for other places that look at the spelling
  of a name (names starting with `_`, `%`, `kota_lib`, the `^`/`@` forms, `self.renames` of the
  comprehensions, hidden names). The error messages will show `P.x`: make `localize()` or the
  message code print the plain name, or accept it first.
- **Library functions written in Kota** (`Parser.library`, `KOTA_LIB`): their source must **not**
  be renamed (parse them with a flag); the name `kota_lib90` is global.
- **Pragmas** inside a module: nothing to do now (they set the switch of the whole program or of
  the function they are in, as today). Document it.
- **Checking the exports**: the export list of a module is known when its header is read; a name
  used by the importer that is not in it is an error at the renaming step (the message names the
  file and line: tokens carry their line numbers already).

## 5. The preamble

- File name proposal: `preamble.ko`. Search: the directory of `kota.py`, then the user's home
  directory (decide the exact place with the owner; keep the list in one constant). If found, behave
  as if the main file started with `import preamble: *` (its exports are the whole file: or it may
  use `export` too). Cache nothing.
- A switch to turn it off: a new on/off switch letter (free letters: `f j l p q s u x y z`; `p` for
  preamble is natural; default on), also as a pragma? (No: it is a file-level matter, command line
  only.) Keep it in `DEFAULTS` / `FLAG_NAMES`-like tables only if it follows the same pattern.
- What if the program defines a name that the preamble has (`sin = 5`)? It is the same variable
  (alias), so a type error appears. Better: a preamble name is only a *default*: if the program
  assigns or defines it, the program's own definition wins and the preamble name is dropped. This
  needs a pre-scan of the main file's top-level names; if it is hard, make it an error with a clear
  message and ask the owner.
- Modules must see the preamble names too (do not prefix them: the exclusion list of section 2).
- `rt.py` / `tools/test_cli.py`: **switch the preamble off for the tests** (they must not depend on
  the files of the machine), and add tests with a preamble given explicitly (a path switch or a
  constant that `rt.py` can set, e.g. `kota.PREAMBLE_DIRS = [...]`).
- Move the lines `sin = \11 ...` into a `preamble.ko` that is delivered with the project (in the
  directory of `kota.py`), write what is in it in LANGUAGE.md.

## 6. Tests to write (prefix `ftr_`, see NOTES.md; asserts, `print 'ok'`)

- module with exports used as `m.x` (variable, constant, function), as `import m: x,y`, `: *`, `: *x`;
- assignment `m.x = 5` works for a variable, is an error for a constant and for a function;
- not exported name: error; name not in the selected list: error; export of an undefined name: error;
- the same name in two modules; the same module imported from two files (runs once); a cycle (error);
- `import dir/module` (a subdirectory); a module imported from a module (relative to the module);
- `%MAIN`: a module with test code that runs only as the main program; run it both ways;
- a module that uses the preamble names; the program that defines a preamble name;
- an `import` that is not at the top: error; `%'file'` is gone: error message;
- the heap statistics tests must not change (no new allocations);
- run `rt.py` on all old tests with the preamble off: **all must pass unchanged**.

## 7. Documents

LANGUAGE.md: a section "Modules" (the syntax, the 4 combinations, `%MAIN`, the order of running,
what is visible) - only the language, not the implementation. IMPLEMENTATION.txt: the section with the
decisions above (token renaming, why it is safe, the places that look at the spelling of names).
RELEASE_NOTES.md: the entry (keep the owner's wording of "Current state", change only the count);
README.md / NOTES.md: the preamble and the removal of `%file`. Rewrap to 100 +- 5 characters
(`/tmp/wrap/wrap.py` is gone: write the check again or wrap by hand; table rows may stay long).

## 8. Questions to ask the owner before or while coding

1. The spelling of "selected names, merged/joined/populated to the global namespace" (section 3).
   (owner: whatever is used in IT: inject, pull, insert, scatter, merge, join, populate, add).
2. The exact search places and the name of the preamble file; the switch letter.
   (owner: where kota.py; -p to ignore it; later something to point to it...)
3. A program that defines a name that the preamble has: its own wins, or an error?
   (owner: like in normal text, one goes after another, i guess it's an error?)
4. Are `import` / `export` allowed only at the top of the file (the plan assumes yes)?
   (owner: if it's simpler, yes)
5. Should a module's own error messages show the plain names (`x`) or the qualified ones (`m.x`)?
   (owner: must be understandable that it's from module `m`)

## 9. Estimate

The renaming and the loader: a few hundred lines of Python (the lexer change is one regex, the
parser changes are small). About 25 tests, the removal of the include tests, the docs. The
risky part is the preamble defaults (3) and every place that looks at the spelling of a name
(constants first). Start with a prototype of the renaming on the existing tests (section 2): if
the suite passes with all names renamed, the rest is plumbing.


## 10. owner addition

in human words: import introduces one level (indent or {}), it imports modules.
comma is not necessary
    import: m1,m2
    import {m1,m2 m3}
    import: m1 m2
      m3,m4
      m5
    import {m1
    m2,m3}
colon is necessary only when level is introduced, one line is ok w/o it
    import m1,m2
    import m1 m2 m3
modules with a * populate global name space, without it - quilified names
    import m1,\*m2 -- from m1: m1.a,m1.b, from m2: c,d.
can have path before them, let's limit them to relative paths + path where kota.py + home dir
    import ../m1,dir1/m2,m3
can have renaming
    import m1->newm1, \*m2->newm2 -- although why for \*? - they all in global
it was for importing all what is exported. selective import - new level
    import m1: n1,n2
    import m1 {n1,n2} m2 {n3}
    import:
      m1: n1 n2
      m2, m3
      m4: n5
names also can have renaming
    import m1->newm1: n1->newn1
    import m1:
      n1,n2
      n3->newn3

syntax, but not yet exactly right:

import-stmt::
  import: module-items -- separated with blank, comma and/or NL, ending at the same indent
  import {module-items} -- ending at }

module-item::
  [\*] [path-component /]... module-name[->new-module-name] [items]

path-component:: name | ..

items::
  : name[->new-name] ... -- one-line and/or till same indent
  { name[->new-name] ... }

Only some subset can be implemented to see if it works.
e.g. preamble where kota.py. if not found, go ahead without it.
modules in the same dir as source, and maybe one dir (inc/m1).
extension .ko is added for file name.
do just import m and import \*m (in space m and in global space).
without all the module lists and name lists and renamings.

it was a question, but i answered it myself. in m1, import \*m2. - are they
seen when importing m1. answer: no. because export is defined in `export`.
even if not defined in `export`, by default it's all defined inside that module
(m1) and only there. i.e. by default export list is fixed and it contains only
objects from that module.
