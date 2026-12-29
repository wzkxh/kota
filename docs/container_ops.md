# Container operators (checked on version 127)

`c` a container, `x` an item. "—" is a compile error.

| operation | array | set | dictionary |
|---|---|---|---|
| `$c` number of items | ✓ | ✓ | ✓ entries |
| `!c`, `if c`, `c ? a ! b` | ✓ | ✓ | ✓ |
| `c === c2` | ✓ | ✓ | ✓ |
| `c == c2`, `!=`, `<` ... | item by item | — | — |
| `x :: c` | item | item | **key** |
| `c[i]` | item at index | — | value at key |
| `c[ii]`, `c[i..j]` | ✓ | — | — |
| `c[k;w]` | — | — | ✓ |
| `c[i] = v`, `op=` | ✓ | — | ✓ |
| `c ++ x` | append | add | — |
| `c ++ c2` | append | union | **a pair: an array of the two** |
| `c ++= x`, `c ++= c2` | ✓ | ✓ | — |
| `c // x`, `c // c2`, `//=` | ✓ | ✓ | — |
| `c & c2`, `c \| c2`, `c ~ c2` | item by item | set operations | — |
| `delete c[i]` | by index | — | by key |
| `delete c[ii]`, `c[i..j]` | ✓ | — | — |
| `delete c[..]`, `c[:]`, `c[]` | ✓ | ✓ | ✓ |
| `for x :: c` | items | items | **values** |
| `for i,x :: c` | index, item | counter, item | **key, value** |
| `[x for x :: c]`, folds | items | items | values |
| `<=c`, `>=c` | sorted items | sorted items | **sorted keys** |
| `for x :: <=c` | items | items | **keys** |
| `for k,v :: <=c` | counter, item | counter, item | key, value |
| `n $ c` | n items of `c`, repeated | n copies of `c` | n copies of `c` |
| `f(*c)` | ✓ | — | — |
| `?c` | random for each item | — | — |
| `-c`, `\|c`, `c+1` ... | item by item | — | — |
| `''+c` | item by item | — | — |
| `print c`, `\30(c)` | ✓ | ✓ | ✓ |

## Differences between the containers (nothing changed)

1. A dictionary is "keys" for `::`, `<=` `>=` and `for x::<=d`, but "values" for `for x::d` and
   comprehensions.
2. `d ++ d2` silently gives an array of two dictionaries; there is no merge, and no `d ++= ...` (TODO).
3. There is no `d // k`: a dictionary without a key can only be made by `delete` (TODO?).
4. `a // s` and `s // a` (an array and a set) are errors, so are `s ++ a` and `s | a`.
5. `d[kk]` and `delete d[kk]` (several keys) do not exist, though arrays have `a[ii]`.
6. `::`, `//`, `<=` `>=` are not implemented for arrays of arrays.
