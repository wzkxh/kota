# Synonyms

| word | synonym | word | synonym | word | synonym |
|---|---|---|---|---|---|
| `function` | `\` `λ`  | `delete` | `/` `√`  | `::`   | `∈` |
| `return`   | `=` `←`* | `print`  | `!` `⊥`* | `&&`   | `∧` |
| `exit`     | `⇐`*     | `print!` | `!!` `‼` | `\|\|` | `∨` |
| `if`       | `∃`      | `case`   | `▸`*     | `<=`   | `≤` |
| `elif`     | `◊`*     | `when`   | `•`*     | `>=`   | `≥` |
| `else`     | `∄`      | `skip`   | `→`*     | `!=`   | `≠` |
| `for`      | `∀`      | `assert` | `⊢`      | `===`  | `≡` |
| `while`    | `ω`      | `#inf`   | `∞`      | `...`  | `…` |
| `break`    | `↓`      | `#tau`   | `τ`      |        |     |
| `continue` | `↑`      | `#pi`    | `π`      |        |     |

`*` = **not implemented yet** (the compiler says "unexpected character").

- `=` is `return`, and `/` is `delete`, only where a statement starts; `!` and `!!` likewise.
- `√` is the same token as `/`, so it is also the square root and the division.
- `∧=` `∨=` are `&&=` `||=`; `_∞` is `_#inf`.

<small><small>The term is _synonym_.
_alias_ is also used for module names in `kota.py`.</small></small>

