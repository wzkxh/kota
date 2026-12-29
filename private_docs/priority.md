# Operator priority

Highest first. Binary operators are left-associative unless noted.

| level | operators | kind | associativity |
|---:|---|---|---|
| 12 | `f(args)` `a[i]` `a[i..j]` `d[k;w]` `k#:v` | call, index, slice, empty dictionary | `#:` does not chain |
| 11 | `+` `-` `~` `!` `?` `\|` `/` `<` `>` `<=` `>=` `<<` `>>` `<*` `*>` `+>` `&` `~~` `++` `::` `*` `$` `^x` `@x` `%V` | unary | right to left |
| 10 | `^` `$` `@` | power, reshape/format, code/date part | right |
| 9 | `*` `/` `\` `%` `<<` `>>` `+>` `<*` `*>` `&` | multiply, divide, shift, and | left |
| 8 | `+` `-` `~` `\|` | add, subtract, xor, or | left |
| 7 | `++` `//` | append/pair, remove | left |
| 6 | `<` `<=` `>` `>=` | order | chained |
| 5 | `==` `!=` | equality | chained |
| 5 | `===` `::` | whole equality, membership | no chain |
| 4 | `&&` | logical and | left, short-circuit |
| 3 | `\|\|` | logical or | left, short-circuit |
| 2 | `c ? a ! b` `x ?! y` | conditional, first true | right |
| 1 | `..n` `...n` `m..n` `m...n` | range | no chain |

- `-2^2` is 4: unary operators bind tighter than `^`.
- `//x` before a value is `/ /x`, not a separate operator.
- Assignments (`=`, `op=`) are statements and have no level.
