# Lifting over arrays (checked on version 127)

"Lifted" means: item by item, at any depth; `array op scalar`, `scalar op array`, `array op array`
(different lengths are a runtime error). Sets and dictionaries are never lifted.

## Binary

| operators | lifted | instead |
|---|---|---|
| `+` `-` `*` `/` `\` `%` `^` | yes | |
| `&` `\|` `~` `<<` `>>` `+>` `<*` `*>` | yes | on two sets `& \| ~` are set operations |
| `<` `<=` `>` `>=` `==` `!=` | yes | a chain `0<a<3` is **not** (compile error) |
| string forms `s+n` `s*n` `s-t` `s/t` `s\t` `s%t` `s<<t` `s>>t` `s&t` | yes | |
| `&&` `\|\|` | **no** | the whole array is one truth value: the result is one 0 or 1 |
| `?!` | **no** | whole values |
| `c ? a ! b` | **no** | `c` is one truth value |
| `@` (string code, date part) | **no** | `s@ii` takes an index array; `dates@1` is an error |
| `$` (reshape, format) | **no** | `n$a` reshapes; `'d'$a` is an error |
| `..` `...` | **no** | bounds are ints |
| `++` `//` `::` `===` | no | container operators |

## Unary

Unary operators **are lifted** too.

| operators | lifted | notes |
|---|---|---|
| `+` `-` `~` `\|` `/` `?` `::` `~~` `<` `>` `<<` `>>` `++` | yes | for the item types that the scalar form takes |
| `&` | yes | on strings (strip); on int arrays (close handles) the error message is unclear |
| `!` | **no** | "is empty" of the whole container |
| `$` | no | the number of items |
| `<=` `>=` | no | a sorted copy |
| `*` | no | `f(*a)`: the items as arguments |

## Things to decide (nothing changed)

1. `&&` `||` `?!` are not lifted, while `&` `|` and the comparisons are.
2. Chains and `case`/`when` comparisons are for scalars only.
3. `if a==b:` on arrays is true whenever the result is not empty, also if all items are 0. `===` is the
   whole comparison.
4. `@` and the format `$` take one value, not an array.
5. `print &a` on an int array says "type mismatch in a list comprehension": a poor message.
