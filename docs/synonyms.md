# Synonyms

**The term: _synonym_.** It is already in [LANGUAGE.md](LANGUAGE.md),
and it has no other meaning in Kota
("alias" is also used for module names in `kota.py`).

| word | synonym | word | synonym | word | synonym |
|---|---|---|---|---|---|
| `function` | `\` `λ` | `delete` | `/` `√` | `::` | `∈` |
| `return` | `=` `←`* | `print` | `!` `⊥`* | `print!` | `!!` `‼` |
| `if` | `∃` | `case` | `▸`* | `&&` | `∧` |
| `elif` | `◊`* | `when` | `•`* | `\|\|` | `∨` |
| `else` | `∄` | `assert` | `⊢` | `...` | `…` |
| `for` | `∀` | `#pi` | `π` | `<=` | `≤` |
| `while` | `ω` | `#tau` | `τ` | `>=` | `≥` |
| `break` | `↓` | `#inf` | `∞` | `!=` | `≠` |
| `continue` | `↑` | `exit` | `⇐`* | `===` | `≡` |
| `skip` | `→`* | | | | |

`*` = **not implemented yet** (the compiler says "unexpected character").

- `=` is `return`, and `/` is `delete`, only where a statement starts; `!` and `!!` likewise.
- `√` is the same token as `/`, so it is also the square root and the division.
- `∧=` `∨=` are `&&=` `||=`; `_∞` is `_#inf`.
