# Library functions `\nn` (version 127)

| fn | name | does | (parameters) result |
|---|---|---|---|
| `\0` | null | the null function (literal) |  |
| `\1` | cmd-line | the command line as one str (internal) | `()𝐒` |
| `\2` | set-console | set the console (internal) | `(𝐈)𝐈` |
| `\3` | ask-console | ask the console (internal) | `(𝐈)𝐈` |
| `\4` | dir-open | open a directory search (internal) | `(𝐒)𝐈` `(𝐓)𝐈` |
| `\5` | dir-next | next name of the search (internal) | `(𝐈)𝐒` |
| `\6` | env-var | environment variable (internal) | `(𝐒)𝐒` `(𝐓)𝐒` |
| `\7` | time-zone | time zone in minutes (internal) | `()𝐈` |
| `\8` | span-cmd | start a command line (internal, for \99) | `(𝐒)𝐈` `(𝐓)𝐈` |
| `\9` | wait-cmd | run a command line and wait (internal, for \99) | `(𝐒)𝐈` `(𝐓)𝐈` |
| `\11` | `sin` | sine | `(𝐑)𝐑` |
| `\12` | `cos` | cosine | `(𝐑)𝐑` |
| `\13` | `tan` | tangent | `(𝐑)𝐑` |
| `\14` | atan2 | atan2(y,x) | `(𝐑,𝐑)𝐑` |
| `\15` | float_to_bits | the bits of a 𝐑 as an 𝐈 | `(𝐑)𝐈` |
| `\16` | bits_to_float | the 𝐑 with these bits | `(𝐈)𝐑` |
| `\17` | `exp` | e to the power x | `(𝐑)𝐑` |
| `\18` | `log` | natural logarithm | `(𝐑)𝐑` |
| `\30` | repr | repr: the value as source 𝐓 | `(any)𝐒` |
| `\60` | win_title | window title | `(𝐒)𝐈` `(𝐓)𝐈` |
| `\61` | set_color | set the colors; no argument: the colors at start | `()𝐈` `(𝐒)𝐈` `(𝐒,𝐒)𝐈` `(𝐓)𝐈` `(𝐓,𝐓)𝐈` |
| `\62` | move_r_c | move the cursor; no argument: row, column | `()𝐈,𝐈` `(𝐈,𝐈)𝐈` |
| `\63` | get_r_c | rows, columns of the window | `()𝐈,𝐈` |
| `\64` | win_clear | clear the window | `()𝐈` |
| `\70` | now | now: 0 UTC offset, 1 date, 2 timestamp | `(𝐈)𝐈` |
| `\71` | make_date | make a date (y,m,d) | `(𝐈,𝐈,𝐈)𝐈` |
| `\72` | make_ts | make a timestamp (y,m,d[,H,M,S,ffffff]) | `(𝐈,𝐈,𝐈,*𝐈)𝐈` |
| `\73` | parse_date | parse a date | `(𝐒)𝐈` `(𝐓)𝐈` |
| `\74` | parse_ts | parse a timestamp | `(𝐒)𝐈` `(𝐓)𝐈` |
| `\80` | exists | file or directory exists | `(𝐒)𝐈` `(𝐓)𝐈` |
| `\81` | is_file | is a file | `(𝐒)𝐈` `(𝐓)𝐈` |
| `\82` | is_dir | is a directory | `(𝐒)𝐈` `(𝐓)𝐈` |
| `\83` | file_size | file size, -1 | `(𝐒)𝐈` `(𝐓)𝐈` |
| `\84` | file_mdate | last-write time, -1 | `(𝐒)𝐈` `(𝐓)𝐈` |
| `\85` | dir_list | names in a directory | `(𝐒)[]𝐒` `(𝐓)[]𝐒` |
| `\86` | make_dir | make a directory | `(𝐒)𝐈` `(𝐓)𝐈` |
| `\87` | del_dir | remove an empty directory | `(𝐒)𝐈` `(𝐓)𝐈` |
| `\88` | del_file | delete a file | `(𝐒)𝐈` `(𝐓)𝐈` |
| `\89` | rename_move | rename or move | `(𝐒,𝐒)𝐈` `(𝐓,𝐓)𝐈` |
| `\90` | args | program arguments | `()[]𝐒` |
| `\91` | full_path | full path | `(𝐒)𝐒` `(𝐓)𝐒` |
| `\92` | split_path | split into directory and name | `(𝐒)𝐒,𝐒` `(𝐓)𝐓,𝐓` |
| `\93` | join_path | join path parts | `(𝐒,*𝐒)𝐒` `(𝐓,*𝐓)𝐒` |
| `\94` | curr_dir | current directory; with d: change it | `()𝐒` `(𝐒)𝐈` `(𝐓)𝐈` |
| `\95` | get_env | environment variable [with default] | `(𝐒,*𝐒)𝐒` `(𝐓,*𝐓)𝐓` |
| `\96` | prog_path | path of the running .exe | `()𝐒` |
| `\98` | sleep | sleep ms | `(𝐈)𝐈` |
| `\99` | start | start a program [args, wait] | `(𝐒)𝐈` `(𝐒,[]𝐒)𝐈` `(𝐒,[]𝐒,𝐈)𝐈` `(𝐓)𝐈` `(𝐓,[]𝐓)𝐈` `(𝐓,[]𝐓,𝐈)𝐈` |

`*T` = any number of further arguments. 𝐈- int, 𝐑 -real (float), 𝐒 - str, 𝐓 - text
