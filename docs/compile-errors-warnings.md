## Compile errors and warnings

`file: error: line N: message`, `file: warning: line N: message` (a line of a module:
`line N in name.ko`). The texts are fixed by `tests/er*.ko` and their `tests/results/er*.error`
files (`.warn` for warnings).

### Errors

- *lexical:* `unexpected character '^t'`, `'for' needs at least one bound`,
  `expected '...', '..' or ':' after the first bound of 'for'`, `'[...]' is not allowed`,
  `'[...k]' is not allowed`, `a range in an expression needs its end`,
  `a list comprehension needs an end`, `type mismatch in '===': expected an array, a dictionary, a set or a record`,
  `bad format 'c' for a float: the type 'c' is for an int`,
  `a variable of a list comprehension has no ^ or @`, `a slice of a string cannot be assigned`,
  `'+=' on a slice is not supported yet`, `a str is not a function (a format is used as fmt$value)`,
  `bad format 's' for a text: the type 's' is for a str`,
  `type mismatch in operand of '>' (a file name)`, `the two variables of 'for' must be different`,
  `'delete' needs an item or a slice of a variable: delete a[i] (or /a[i])`,
  `'delete' takes d[k], without a default value`,
  `a character of a string cannot be deleted`, `the array or dictionary of 'delete' must be a variable`,
  `type mismatch in the index of 'delete'`,
  `'::' on an array of arrays or dictionaries is not implemented yet`,
  `in the index of an item that is changed: expected an int`, `in the item before '++='`,
  `the array of an item assignment must be a variable` (the character is written with the escapes of
  strings: `^t`, `^r`, `^'`, `^^`, `^01` for the other controls), `string is not closed`,
  `bad escape ^q`, `bad unicode escape`, `comment '--[[' is never closed` (with its brackets),
  `bad number '12ab'` (with a hint for `1__0` and `0b101`), `bad hex literal` (`#` and `0x` forms),
  `hex literal too large`, `bad binary literal`, `binary literal too large`,
  `bad number '1.5abc...'`, `a float needs digits after the dot` / `before the dot`,
  `float literal too large`, `integer literal too large`.
- *dates and hex strings:* `there is no date 2026.02.29` (also before `_4713.11.24`), `bad timestamp '2026.1.5@24:0:0'`,
  `bad hex string #'zz' (...)`, `bad hex string #'0': an odd number of hex digits (...)`,
  `a hex string is written with single quotes: ...`.
- *formats:* `bad format '...' for <type>: <reason>` (a literal format: an unknown form or type, a
  type that does not fit the value, a zero flag or a separator for a str or a character, a
  precision for an int, a width above 2000).
- *dictionaries, folds, `for`:* `an item of a dictionary with a default value cannot be assigned:
  write d[k] = v`, `a comma in an index is not supported (...)`, `expected ':' after the key of ...`, `a dictionary comprehension needs an end: ...`,
  `a fold is written with parentheses, ...`, `a fold needs
  an end: ...`, `a fold needs 'for': ...`, `a fold needs ';' after the start value: ...`, `the
  variable 'x' of the fold is also a variable of its 'for'`, `constant 'N' cannot be the variable of
  'for'`, `expected '=' or '::' after the variable of 'for', found ':'`.
- *several values and rest parameters:* `expected a name after the comma`, `the comma at the end of
  the line continues the list on the next line`, `2 variables but 3 values in a multiple
  assignment`, `too many variables in a multiple assignment (at most 20)`, `too many values in a
  'return' (at most 20)`, `'return' with 1 value, but the function returns 2 values (line N)`,
  `a function that returns several values can only be used in ...`, `the parameter '*a' must be the
  last one`, `argument 2 is an array, but the rest parameter takes items: ...`, `'*a' can only stand
  in the place of the rest parameter '*c'`, `'*a' (the items of an array as arguments) can only
  stand in a call ...`, `only one '*a' in a call of a function without a rest parameter '*c'`,
  `'*a' needs an array`, `'*a' needs a function with one number of parameters`, `'*a': the number of
  the parameters of the function is not known here`, `only one '*' variable in a multiple
  assignment`, `only one '*' among the values of a multiple assignment`.
- *library functions:* `there is no library function \47 (...)`, `no version for (int); the versions
  are (float)float`, `in the call of \30 (repr):
  a function has no literal form`, `the null function must have a function type, found int`.
- *switches and preprocessor:* `'%-n' can only be written directly at the top level of the program
  or of a function`, `'%+m' works on the whole program: it cannot be inside a function`, `'%-n' is
  too late: code that depends on this switch was compiled at line N`, `expected a switch (%+x or
  %-x, ...) after '%'`, `expected the name of a preprocessor variable after '%'`.
- *modules:* `cannot read the module 'x' (x.ko): <reason>`, `the modules import each other: a -> b
  -> a`, `an export '>names' is only allowed at the top of a file`, `'x' is exported but not
  defined`, `'x' is imported from both 'a' and 'b'`, `'m.x': no module 'm' is imported here`, `the
  module 'm' does not export 'x'`, `inside a function write '^m.x'`, `constant 'm.X' is already
  defined`.
- *layout / syntax:* `';' separates statements: to do nothing use the 'skip' statement`,
  `an empty block {} is not allowed (use 'skip' as an empty statement)` (a function body may be `{}`),
  `'exit' needs an exit code: exit rc[, message]`, `unexpected indentation`, `inconsistent indentation`,
  `expected an indented block after ':'`, `'(' is never closed`, `'{' is never closed`,
  `unmatched '}'`, `unmatched ')'`, `expected end of statement, found ...`,
  `unexpected end of line in expression`, `unexpected 'else'`,
  `expected '{' or ':' after the parameters`, `expected '(' or a parameter name`, `expected '!'`,
  `'case' needs a 'when'`, `expected '{' or ':' after 'case'`,
  `expected 'when' or 'else' in 'case'`, `'else' must be the last in 'case'`,
  `a range in 'when' needs both bounds: 'm..n' or 'm...n'`,
  `a range in 'when' needs a 'case' value`, `unexpected 'when'`, `'break' outside of a loop`,
  `'return' outside of a function`, `'=' (return) needs a value`, `duplicate parameter 'a'`,
  `too many parameters (at most 20)`, `function 'f' is already defined in this scope`.
- *names:* `undefined variable 'x'`, `undefined global variable 'x'`, `undefined function 'f'`,
  `undefined global function 'f'` (the unknown name is called),
  `variable 'x' used before assignment`, `variable 'x' is local to function 'f' and used before
  assignment (use '^x' ...)`, `'x' is already local to 'f', it cannot also be used as '^x'`, `'x' is
  used as '^x' in 'f', so it cannot also be a local variable there`,
  `'@x' needs an enclosing function`, `'@x': no variable 'x' in an enclosing function`,
  `'f' is a function (defined with 'function') and cannot be assigned`.
- *constants:* `constant 'X' can only be defined directly at the top level of the program or of a
  function (not inside an 'if', a loop or another block)`, `constant 'X' cannot be written as ^X (a
  constant belongs to the scope where it is defined)`, `constant 'X' is already defined (line N)`,
  `constant 'X' cannot be changed`, `'@X': a constant cannot be an enclosing function's variable`,
  `parameter 'N' looks like a constant`,
- *void and return:* `'return' with a value, but the function has a 'return' without a value (line
  N)`, `'return' without a value, but the function returns a value (line N)`,
  `expected a value, found void` (`in assignment to 'x'`, `in argument 1 of the call`,
  `in 'return'`), `expected a number, found void`, `a void value is not a function`.
- *sets:* `a set comprehension needs an end: ...`,
  `in item 2 of the set` (a literal),
  `an item of a set must be an int,
  a float, a str or a text`, `in an item of a set (all items of a set have the same type)`,
  `in right operand of '++' (an item of the set, or a set)`, `in right operand of '&': expected a set`
  (also `|` `~`), `both sets must have items of the same type`, `sets are compared with ===`,
  `an item of a set is removed by s //= e (a set has no indexes)`, `'-' is not defined for sets:
  items are removed by '//'`.
- *remove:* `'//' removes from an array or a set: the characters of a str are removed by '-'`,
  `'//' on an array of arrays or dictionaries is not implemented yet`.
- *types:* `type mismatch <where>: expected T, found U` (`in assignment to 'x'`,
  `in argument 2 of the call`, `in left operand of '+'`, `in the condition of 'if'`, `in 'print'
  (only numbers, str, text, arrays, dictionaries, records and functions
  can be printed)`,
  `in 'return' (all returns of a function must agree)`, ...), `the result is float, expected int`,
`wrong number of arguments: the function takes N, called with M`, `an int is not a function` (or
  `a float ...`), `expected a number, found fn()`, `expected int, found float` (the
  operand of `*`), `cannot mix text and str`, `cannot compare str and int`, `in item 2 of the array`
  (`expected a number, found str`; `expected str, found text`; `expected a number, found []int`),
  `in indexing` / `in the index of an array` / `in assignment to an array item`,
  `in operand of '$' (only an array or a dictionary has a shape)`,
  `in right operand of '/': expected a str or a text (the separator)` /
  `in left operand of '-': expected a str or a text`, `in the left operand of '$' (the size)`,
  `an array (a dictionary) of arrays or dictionaries of functions cannot be printed`, 
  `in operand of '+'`, `in operand of '|'`, `in operand of '*'`, `in 'assert'`,
  `in 'when' (its value must have the type of the 'case' value, or both be numbers)`,
  `in the condition of 'when'`,
  `in 'c ? a ! b' (both branches must have the same type, or both be numbers)`,
  `in '?!' (both sides must have the same type, or both be numbers)`, `in the condition of '?'`.

- *functions with several types:* an error inside a version of a function ends with
  `(in 'f' called in line N with (str, int))`; `more than 50 versions of 'f' are needed (a
  recursion that changes the types of its arguments?)`.

- *module paths:* `a module path is made of names, '..' and '/' (...)`, `the path 'p' must end with
  the name of a module`, `the last part of the path 'p' must be the name of a module`, `the
  directories of a module path are separated by '/'`.

- *records:* `the record 'R' has no field 'f'`, `the record 'R' has N fields, M values given`,
  `'R' is a record: create one with R(...)`, `the record 'R' is declared twice`, `nothing says
  which record '.f' belongs to`, type mismatches that name `record R`.

### Warnings

- the value of this expression is not used
- '[m...]' is the same as '[m..]': use the '..' form
- 'while 1' is an endless loop: write it as 'for:' (leave it with 'break')

