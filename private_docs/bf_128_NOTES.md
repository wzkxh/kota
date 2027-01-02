# NOTES for Claude/Gemini (working notes on the Kota compiler)

Read this first in every new session, then LANGUAGE.md (the language), then skim `kota.py`. Reasons
behind decisions: docs/IMPLEMENTATION.txt. History: RELEASE_NOTES.md. The next tasks are given in the
chat.

**below - temporary notes** for fix on hints etc -- till line 97.

## To fix (found after 127, tried in a scratch copy, not in kota.py yet)
- **`==` / `!=` of an operand whose type is not known yet.** Must give `0 0`, stops with
  `type mismatch in '=='`:

      function f(b,i):
        n = b[i]+b[i]
        return n==3
      print f(1 2 3,0 1)

  Fix: in `lift_decision`, `if var and op not in ("==", "!="):` -> `if var:`, so `==` `!=` wait like
  the other operators (tried: 897/897 pass, also the str form `n=='aa'`). Workaround today:
  `if 0: { b = 0$0; i = 0$0 }` in the function.

## To do (tried in a scratch copy): check, but do not compile, the functions nothing calls
**Owner:** no declarations of types (the letters 𝐅 fn, 𝐈 int, 𝐑 real, 𝐒 str, 𝐓 text, 𝐍 number,
𝐕 void are reserved; only if this leads to a deadlock, another language with declarations). A function
that is not called gives no full information: check what has definite types (and syntax, names),
skip what cannot be deduced, guess nothing.

**Problem.** An uncalled function is checked with unknown types taken as int, so correct code fails
(`function f(s): return s[1..]` alone); `examples/security.ko` needs `str = ''` / `str = s` hints.

**Design** (the same for modules and the program; 897/897 passed):
1. Split the top-level functions into those reached from the top-level statements and the rest:

    def split_uncalled(ast):
      """-> (what is compiled, the top-level functions that nothing reaches)"""
      fns = {s[1].name: s for s in ast if s[0] == "fn"}
      seen, done, todo = set(), set(), [s for s in ast if s[0] != "fn"]
      while todo:
        x = todo.pop()
        if isinstance(x, Scope):
          if id(x) not in done:
            done.add(id(x))
            todo.append(x.body)
        elif isinstance(x, (tuple, list)):
          todo.extend(x)
        elif isinstance(x, dict):
          todo.extend(x.values())
        elif isinstance(x, str) and x in fns and x not in seen:
          seen.add(x)
          todo.append(fns[x][1])
      dead = [s for s in ast if s[0] == "fn" and s[1].name not in seen]
      return [s for s in ast if not (s[0] == "fn" and s[1].name not in seen)], dead

2. `compile_parsed`: `ast, dead = split_uncalled(parser.unit())`, THEN `ast += parser.library()`
   (the library's functions must not be split: 40 tests failed).
3. `Checker.run(ast, dead)`: after `self.stmts(ast, self.g)` and before `finish`:

       if dead:
         self.solve()
         waiting, prints, self.pending = self.pending, list(self.print_checks), []
         self.stmts(list(dead), self.g)
         self.solve()                    # what has definite types is checked
         self.pending, self.print_checks = waiting, prints    # the rest is dropped, nothing is defaulted

4. Remove the dead scopes from `parser.global_scope.named_fns` (else KeyError in CodeGen).
   `init.run(ast + dead)` (use-before-assignment stays checked), CodeGen gets `ast` only.

**Result.** Errors still given in an uncalled function: syntax, undefined names, wrong number of
arguments, contradictions of definite types (`n = 5` then `n[0]`, `'a'*'b'`). `<security` + `print 1`:
exe 83 KB -> 30 KB, and no hints are needed.
**Limit.** Two conditions on unknown types that contradict each other may pass until a call.
**To add:** tests (module and program) with uncalled functions, good and bad ones; then the hints of
`security.ko` can go. LANGUAGE.md: say what is checked in a function that nothing calls.

## To do (idea, not implemented): generic functions (one copy per argument types)
**Today.** A function has one type. `function f(a,b): = a+b` compiles for `f('a','b')` alone, but
`f(1,2), f(1.5,2.0)` or `f(1,2), f('a','b')` is "type mismatch in argument 1".

**Possible: monomorphization.** One checked and compiled copy per distinct argument types.
Programs that compile today should not change, as they use each function with one type.
1. Only top-level `function` definitions that capture nothing (`^` globals are fine).
2. Checker, at a direct call: do not unify with the function's own parameters; add a pending
   constraint ("inst", call, argument types, result). When the types are known: find the copy with
   that signature, or make one, check it, unify. Register it BEFORE checking its body (recursion).
3. A copy needs its own AST nodes, since `types` is keyed by `id(node)`. `copy.deepcopy` is not
   enough (it returns the same object for a tuple of constants): parse the function's tokens again,
   or rebuild every tuple. Add the copy to `ast` and `named_fns` with its own name (`f#2`), and map
   each call to its copy for CodeGen and InitCheck.
4. In `finish`, when nothing else can progress: make the copy with the still unknown types and let
   the body decide (`f([])` where the body appends a str), as today. Only then default to int.
5. A function used as a value (`g = f`, passed as an argument) gets one copy, typed by its use.
6. Stop with an error after some number of copies (`f(x)` calling `f([x])` would never end).
- Errors inside a copy must name the call and the argument types, or they will be puzzling.
- `\20`-like library functions per item type could then be ordinary Kota functions.
- Do the two items above first: an uncalled function is checked as described there, and each copy
  takes over from that with its argument types.

## Where the files are (owner, version 109)
... <the rest is removed>

