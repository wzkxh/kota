" Vim syntax file
" Language:         Kota
" Extensions:       *.ko, *.kota
" Add to vimrc:
"   au BufNewFile,BufRead *.ko,*.kota setf kota

" autocmd BufNewFile,BufRead *.ko set filetype=kota
" autocmd BufNewFile,BufRead *.ko map <F5> :w<CR>:!C:\BIN\kota.py -e %<CR><CR>
" autocmd BufNewFile,BufRead *.ko imap <F5> <ESC>:w<CR>:!C:\BIN\kota.py -e %<CR><CR>

scriptencoding utf-8

if version < 600
  syntax clear
elseif exists("b:current_syntax")
  finish
endif

syn case match

" Keywords
syn keyword kotaConditional if elif else case when
syn keyword kotaRepeat      while until for
syn keyword kotaStatement   skip break continue return exit
syn keyword kotaStatement   print assert delete
syn keyword kotaStatement   record nextgroup=kotaRecordName skipwhite
syn match   kotaStatement   "\%(print\)\@<=!"

syn keyword kotaKeyword     function nextgroup=kotaFunction skipwhite

" '\' as synonym of 'function' (when starting a statement/operand, not integer division)
syn match   kotaKeyword     "\%(^\|\s\|[(,:=?!{;]\)\@<=\\\%(\s*[A-Za-z_(]\)\@=" nextgroup=kotaFunction skipwhite

" Function name in definitions (including 'function f(x)' and 'function f x')
syn match   kotaFunction    "\<[A-Za-z_][A-Za-z0-9_]*\>" contained

" Constants (all uppercase + digits + '_', with at least one uppercase letter)
syn match   kotaConstant    "\<_*[A-Z][A-Z0-9_]*\>"

" Name of a record in 'record Node: x,y' and '§ Node: x,y'
syn match   kotaRecordName  "\<[A-Za-z_][A-Za-z0-9_]*\>" contained

" Global (^name) and enclosing (@name) variable prefixes
" (not after an operand: `s@i` is the operator @, `x^n` is the power)
syn match   kotaScopeVar    "\%([A-Za-z0-9_)\]'\"]\)\@<![\^@][A-Za-z_][A-Za-z0-9_]*"

" Strings ('...' byte str, "..." unicode text) with '^' escapes
" Invalid '^' escape inside strings
syn match   kotaEscapeError contained "\^."
" Group 1: ^@ ^n ^r ^t
syn match   kotaEscapeCtrl  contained "\^[@nrt]"
" Group 2: ^^ ^' ^"
syn match   kotaEscapePunct contained "\^[\^'\"]"
" Group 3: ^xx (2 hex digits)
syn match   kotaEscapeHex2  contained "\^[0-9a-fA-F]\{2}"
" Group 4: ^uxxxx (4 hex digits)
syn match   kotaEscapeHex4  contained "\^u[0-9a-fA-F]\{4}"
" Group 5: ^Uxxxxxx (6 hex digits)
syn match   kotaEscapeHex6  contained "\^U[0-9a-fA-F]\{6}"

let s:escape_groups = "kotaEscapeCtrl,kotaEscapePunct,kotaEscapeHex2,kotaEscapeHex4,kotaEscapeHex6,kotaEscapeError"
execute 'syn region kotaString start=+' . "'" . '+ end=+' . "'" . '+ oneline contains=' . s:escape_groups . ',@Spell'
execute 'syn region kotaString start=+"+ end=+"+ oneline contains=' . s:escape_groups . ',@Spell'

" Numbers (decimal, float, #hex, 0xhex, 2#bin, with optional leading '_' negative sign and '_' separators)
" of rules that start at the same place the last one wins: the plain integer comes first
" Decimal integers: 1_000_000, _5, or before non-ASCII like 1ω
syn match   kotaNumber      "\%([0-9A-Za-z_]\)\@<!_\=\d\%(_\=\d\)*\%([0-9_]\)\@!"
" Floats
syn match   kotaNumber      "\<_\=\d\%(_\=\d\)*\.\d\%(_\=\d\)*\%([eE][+\-_]\=\d\%(_\=\d\)*\)\=\>"
syn match   kotaNumber      "\<_\=\d\%(_\=\d\)*[eE][+\-_]\=\d\%(_\=\d\)*\>"
" Dates and timestamps: 2026.12.26, _0044.03.15, 2026.1.5@7:5:3.25
syn match   kotaNumber      "\<_\=\d\{4}\.\d\{1,2}\.\d\{1,2}\%(@\d\{1,2}:\d\{1,2}:\d\{1,2}\%(\.\d\{1,6}\)\=\)\=\>"
" Binary: 2#0001_1011 or _2#101
syn match   kotaNumber      "\<_\=2#[01]\%(_\=[01]\)*\>"
" Hexadecimal: #ff, _#FF_FF, 0xff, _0XFF_FF
syn match   kotaNumber      "\%(\w\)\@<!_\=#[0-9a-fA-F]\%(_\=[0-9a-fA-F]\)*\>"
syn match   kotaNumber      "\<_\=0[xX][0-9a-fA-F]\%(_\=[0-9a-fA-F]\)*\>"
" Named floats: #inf #nan #pi #tau
syn match   kotaNumber      "\%(\w\)\@<!_\=#\%(inf\|nan\|pi\|tau\)\>"

" Operators and ranges (do not match '-' when starting a '--' comment)
syn match   kotaOperator    "\.\.\.\="
syn match   kotaOperator    "::"

" Unicode forms: ∀ for   ω while     ∞ #inf  ⊢ assert  ≠ !=  ≡ ===  ‼ !!
"                ∃ if    ↓ break     π #pi   ∧ &&      ≤ <=  … ...  λ \
"                ∄ else  ↑ continue  τ #tau  ∨ ||      ≥ >=  ∈ ::   √ /
"                ← return  ⇐ exit  → skip  ◊ elif  ▸ case  • when  ⊥ print  § record
syn match   kotaRepeat      "[∀ω]"
syn match   kotaConditional "[∃∄◊▸•]"
syn match   kotaStatement   "[⊢↑↓←⇐→⊥]"
syn match   kotaStatement   "§" nextgroup=kotaRecordName skipwhite
syn match   kotaKeyword     "λ" nextgroup=kotaFunction skipwhite
syn match   kotaOperator    "[…≡∈≤≥≠√∧∨]"
syn match   kotaNumber      "_\=[∞πτ]"
syn match   kotaStatement   "‼"

" Multi-char operators first
syn match   kotaOperator    "[?]!\|[+][+]\|[~][~]\|[+]>\|<\*\|\*>\|<<\|>>\|===\|&&\|||\|==\|!=\|<=\|>="
" Standalone '=' and compound assignments like '+=', '-=', etc. (excluding '==' and '--')
syn match   kotaOperator    "\%(==\)\@!\%([+\-*/\\%^&|~?!$]\)\@<!="
syn match   kotaOperator    "\%(--\)\@![-+*/\\%^&|~?!$]="
syn match   kotaOperator    "\%(--\)\@![-+*/\\%^&|~?!$<>=]"

" The '#' of #[ ... ] (dictionaries), #{ ... } (sets), #( and keys#:values; not of #ff, 2#101 or a '# ' comment
syn match   kotaHash        "#[(\[{:]\@="

" '!' at the start of a statement is a short 'print', '!!' prints without the blanks between the items
syn match   kotaStatement   "\%(^\s*\|[;:{}]\s*\)\@<=!!\="

" Binary @ (code of a character, date part): after an operand, or with blanks around it
syn match   kotaOperator    "\%([A-Za-z0-9_)\]'\"]\)\@<=@"
syn match   kotaOperator    "\s\@<=@\s\@="

" '/' at the start of a statement is a short 'delete'
syn match   kotaStatement   "\%(^\s*\|[;{:}]\s*\)\@<=/\%([@^]\=\h\)\@="

" Pragmas %+x %-x and preprocessor variables %MAIN %V at the start of a statement or an operand
syn match   kotaPreProc     "\%(^\s*\|[;:{]\s*\)\@<=%[-+][A-Za-z]\>"
syn match   kotaPreProc     "\%(^\s*\|\<\%(if\|elif\|while\|until\)\s\+\|[;:{(,=!&|]\s*\)\@<=%[A-Za-z_][A-Za-z0-9_]*"

" Comments (placed after the operators so that '--' takes precedence over '-')
syn keyword kotaTodo         contained TODO FIXME XXX NOTE NOTES BUG
syn cluster kotaCommentGroup contains=kotaTodo

" Of the items that start at the same place the one defined LAST wins (the way lua.vim does it):
" so the plain '--' comes first, then the multi-line block, then the one-line block.
" -- to end of line
syn match   kotaComment     "--.*$" contains=@kotaCommentGroup,@Spell
" # followed by space or EOL (does not match #ff hex or 2#101 binary)
syn match   kotaComment     "\%(^\|\s\)#\%(\s.*\|$\)" contains=@kotaCommentGroup,@Spell
" Block comment, inside a line or over several lines: two or more '[', closed by the first run of as many ']'
" (the text after it is code again). For 2 to 8 brackets; of the rules that match, the last (the longest) one wins.
for s:n in range(2, 8)
  execute 'syn region kotaComment start="--' . repeat('\[', s:n) . '" end="' . repeat('\]', s:n) . '" contains=@kotaCommentGroup,@Spell fold'
endfor

" Highlight links and escape group colors (red hues on yellow hues)
if version >= 508 || !exists("did_kota_syn_inits")
  if version < 508
    let did_kota_syn_inits = 1
    command -nargs=+ HiLink hi link <args>
  else
    command -nargs=+ HiLink hi def link <args>
  endif

  HiLink kotaComment     Comment
  HiLink kotaTodo        Todo
  HiLink kotaConditional Conditional
  HiLink kotaRepeat      Repeat
  HiLink kotaStatement   Statement
  HiLink kotaKeyword     Keyword
  HiLink kotaFunction    Function
  HiLink kotaRecordName  Type
  HiLink kotaConstant    Constant
  HiLink kotaScopeVar    Identifier
  HiLink kotaString      String
  HiLink kotaEscapeError Error
  HiLink kotaNumber      Number
  HiLink kotaOperator    Operator
  HiLink kotaHash        Special
  HiLink kotaPreProc     PreProc

  " Distinct red-on-yellow hues per escape group
  hi kotaEscapeCtrl  guifg=#0000ff guibg=#fff080 ctermfg=124 ctermbg=229
  hi kotaEscapePunct guifg=#6600ff guibg=#fff080 ctermfg=160 ctermbg=222
  hi kotaEscapeHex2  guifg=#c000ff guibg=#fff080 ctermfg=125 ctermbg=221
  hi kotaEscapeHex4  guifg=#e000ff guibg=#fff080 ctermfg=161 ctermbg=220
  hi kotaEscapeHex6  guifg=#f000ff guibg=#fff080 ctermfg=88  ctermbg=214
  " '#' of #[ #{ #( #: in cyan
  hi kotaHash        guifg=#00ccee ctermfg=37
  " and make constants more blue
  hi kotaConstant    guifg=#8000FF ctermfg=214 cterm=bold gui=bold

  delcommand HiLink
endif

let b:current_syntax = "kota"

" vim:set sw=2 sts=2 ts=8:
