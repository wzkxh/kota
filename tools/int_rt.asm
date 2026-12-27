;;; Integer runtime of Kota (version 7.4). Intel syntax, assembled with Keystone by tools/build_float_rt.py; the bytes are embedded in kota.py.
;;; Same rules as float_rt.asm: position independent, self-contained (no calls, no imports), every register except rbp and rsp may be changed.
;;;
;;; rt_isprime   in: rax = n (int)   out: rax = 1 if n is prime, else 0   (the unary operator *n)
;;;   n < 66: a table of 64 bits, bit (n - 2) is set for the primes 2..65 (0x0A08228828228A2B), n < 2 gives 0.
;;;   else: even numbers and multiples of 3 are not prime; then trial division by i and i + 2 for i = 5, 11, 17, ... while i * i <= n.
;;;   i * i is checked for signed overflow: for n near the top of the int range the square of the first i beyond the root does not fit,
;;;   and without the check the loop would go on for billions of steps (the product wraps to a negative number).
;;; rt_isprime
  cmp rax, 66
  jge big
  cmp rax, 2
  jl not_prime
  lea rcx, [rax - 2]
  mov rdx, 0x0A08228828228A2B
  shr rdx, cl
  mov eax, edx
  and eax, 1
  ret
big:
  test al, 1
  jz not_prime
  mov r8, rax                    ; n
  xor edx, edx
  mov ecx, 3
  div rcx
  test rdx, rdx
  jz not_prime
  mov r9d, 5                     ; i
next_i:
  mov rax, r9
  imul rax, r9                   ; i * i
  jo is_prime                    ; does not fit: i * i > n for sure
  cmp rax, r8
  jg is_prime
  mov rax, r8
  xor edx, edx
  div r9                         ; n is positive: the unsigned division is right
  test rdx, rdx
  jz not_prime
  lea rcx, [r9 + 2]
  mov rax, r8
  xor edx, edx
  div rcx
  test rdx, rdx
  jz not_prime
  add r9, 6
  jmp next_i
is_prime:
  mov eax, 1
  ret
not_prime:
  xor eax, eax
  ret
;;; rt_upper_str
;;; (version 7.5) the unary operator +s for a str: ASCII letters a-z become A-Z, every other byte is copied as it is.
;;;   in: rsi = source bytes, rdi = destination bytes, rcx = number of bytes (may be 0)   out: nothing (the callers allocate the destination)
  test rcx, rcx
  jz str_done
str_next:
  movzx eax, byte ptr [rsi]
  lea edx, [rax - 97]
  cmp edx, 25
  ja str_store
  sub eax, 32
str_store:
  mov byte ptr [rdi], al
  inc rsi
  inc rdi
  dec rcx
  jnz str_next
str_done:
  ret
;;; rt_upper_text
;;; (version 7.5) the unary operator +t for a text: every code point of the table below becomes its upper-case form (one code point for one), the others are copied.
;;;   in: rsi = source code points (u32), rdi = destination (u32), rcx = number of code points (may be 0)   out: nothing
;;;   table: entries of four u32 (lo, hi, delta, step): a code point c with lo <= c <= hi and (c - lo) % step == 0 becomes c + delta (step is 1 or 2); lo = 0 ends it.
;;;   Covered: ASCII, Latin-1, Latin Extended-A (U+0100..017F), Greek (U+0386..03CE), Cyrillic (U+0400..052F). Not covered: other scripts, and the letters whose
;;;   upper case has several characters (the sharp s U+00DF stays as it is).
  lea rax, [rip + upper_table]
  mov r8, rax
  test rcx, rcx
  jz text_done
text_next:
  mov eax, dword ptr [rsi]
  cmp eax, 0x61
  jb text_store
  mov r9, r8
scan:
  mov edx, dword ptr [r9]
  test edx, edx
  jz text_store
  cmp eax, edx
  jb scan_next
  cmp eax, dword ptr [r9 + 4]
  ja scan_next
  mov r10d, eax
  sub r10d, edx
  mov r11d, dword ptr [r9 + 12]
  dec r11d
  test r10d, r11d
  jnz scan_next
  add eax, dword ptr [r9 + 8]
  jmp text_store
scan_next:
  add r9, 16
  jmp scan
text_store:
  mov dword ptr [rdi], eax
  add rsi, 4
  add rdi, 4
  dec rcx
  jnz text_next
text_done:
  ret
upper_table:
  db 0x61, 0x00, 0x00, 0x00, 0x7A, 0x00, 0x00, 0x00, 0xE0, 0xFF, 0xFF, 0xFF, 0x01, 0x00, 0x00, 0x00    ; 0x61-0x7a -32 step 1: a-z
  db 0xB5, 0x00, 0x00, 0x00, 0xB5, 0x00, 0x00, 0x00, 0xE7, 0x02, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00    ; 0xb5-0xb5 +743 step 1: micro sign
  db 0xE0, 0x00, 0x00, 0x00, 0xF6, 0x00, 0x00, 0x00, 0xE0, 0xFF, 0xFF, 0xFF, 0x01, 0x00, 0x00, 0x00    ; 0xe0-0xf6 -32 step 1: Latin-1
  db 0xF8, 0x00, 0x00, 0x00, 0xFE, 0x00, 0x00, 0x00, 0xE0, 0xFF, 0xFF, 0xFF, 0x01, 0x00, 0x00, 0x00    ; 0xf8-0xfe -32 step 1: Latin-1
  db 0xFF, 0x00, 0x00, 0x00, 0xFF, 0x00, 0x00, 0x00, 0x79, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00    ; 0xff-0xff +121 step 1: y diaeresis
  db 0x01, 0x01, 0x00, 0x00, 0x2F, 0x01, 0x00, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0x02, 0x00, 0x00, 0x00    ; 0x101-0x12f -1 step 2: Latin Extended-A
  db 0x31, 0x01, 0x00, 0x00, 0x31, 0x01, 0x00, 0x00, 0x18, 0xFF, 0xFF, 0xFF, 0x01, 0x00, 0x00, 0x00    ; 0x131-0x131 -232 step 1: dotless i
  db 0x33, 0x01, 0x00, 0x00, 0x37, 0x01, 0x00, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0x02, 0x00, 0x00, 0x00    ; 0x133-0x137 -1 step 2: Latin Extended-A
  db 0x3A, 0x01, 0x00, 0x00, 0x48, 0x01, 0x00, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0x02, 0x00, 0x00, 0x00    ; 0x13a-0x148 -1 step 2: Latin Extended-A
  db 0x4B, 0x01, 0x00, 0x00, 0x77, 0x01, 0x00, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0x02, 0x00, 0x00, 0x00    ; 0x14b-0x177 -1 step 2: Latin Extended-A
  db 0x7A, 0x01, 0x00, 0x00, 0x7E, 0x01, 0x00, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0x02, 0x00, 0x00, 0x00    ; 0x17a-0x17e -1 step 2: Latin Extended-A
  db 0x7F, 0x01, 0x00, 0x00, 0x7F, 0x01, 0x00, 0x00, 0xD4, 0xFE, 0xFF, 0xFF, 0x01, 0x00, 0x00, 0x00    ; 0x17f-0x17f -300 step 1: long s
  db 0xAC, 0x03, 0x00, 0x00, 0xAC, 0x03, 0x00, 0x00, 0xDA, 0xFF, 0xFF, 0xFF, 0x01, 0x00, 0x00, 0x00    ; 0x3ac-0x3ac -38 step 1: Greek
  db 0xAD, 0x03, 0x00, 0x00, 0xAF, 0x03, 0x00, 0x00, 0xDB, 0xFF, 0xFF, 0xFF, 0x01, 0x00, 0x00, 0x00    ; 0x3ad-0x3af -37 step 1: Greek
  db 0xB1, 0x03, 0x00, 0x00, 0xC1, 0x03, 0x00, 0x00, 0xE0, 0xFF, 0xFF, 0xFF, 0x01, 0x00, 0x00, 0x00    ; 0x3b1-0x3c1 -32 step 1: Greek
  db 0xC2, 0x03, 0x00, 0x00, 0xC2, 0x03, 0x00, 0x00, 0xE1, 0xFF, 0xFF, 0xFF, 0x01, 0x00, 0x00, 0x00    ; 0x3c2-0x3c2 -31 step 1: final sigma
  db 0xC3, 0x03, 0x00, 0x00, 0xCB, 0x03, 0x00, 0x00, 0xE0, 0xFF, 0xFF, 0xFF, 0x01, 0x00, 0x00, 0x00    ; 0x3c3-0x3cb -32 step 1: Greek
  db 0xCC, 0x03, 0x00, 0x00, 0xCC, 0x03, 0x00, 0x00, 0xC0, 0xFF, 0xFF, 0xFF, 0x01, 0x00, 0x00, 0x00    ; 0x3cc-0x3cc -64 step 1: Greek
  db 0xCD, 0x03, 0x00, 0x00, 0xCE, 0x03, 0x00, 0x00, 0xC1, 0xFF, 0xFF, 0xFF, 0x01, 0x00, 0x00, 0x00    ; 0x3cd-0x3ce -63 step 1: Greek
  db 0x30, 0x04, 0x00, 0x00, 0x4F, 0x04, 0x00, 0x00, 0xE0, 0xFF, 0xFF, 0xFF, 0x01, 0x00, 0x00, 0x00    ; 0x430-0x44f -32 step 1: Cyrillic
  db 0x50, 0x04, 0x00, 0x00, 0x5F, 0x04, 0x00, 0x00, 0xB0, 0xFF, 0xFF, 0xFF, 0x01, 0x00, 0x00, 0x00    ; 0x450-0x45f -80 step 1: Cyrillic
  db 0x61, 0x04, 0x00, 0x00, 0x81, 0x04, 0x00, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0x02, 0x00, 0x00, 0x00    ; 0x461-0x481 -1 step 2: Cyrillic
  db 0x8B, 0x04, 0x00, 0x00, 0xBF, 0x04, 0x00, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0x02, 0x00, 0x00, 0x00    ; 0x48b-0x4bf -1 step 2: Cyrillic
  db 0xC2, 0x04, 0x00, 0x00, 0xCE, 0x04, 0x00, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0x02, 0x00, 0x00, 0x00    ; 0x4c2-0x4ce -1 step 2: Cyrillic
  db 0xCF, 0x04, 0x00, 0x00, 0xCF, 0x04, 0x00, 0x00, 0xF1, 0xFF, 0xFF, 0xFF, 0x01, 0x00, 0x00, 0x00    ; 0x4cf-0x4cf -15 step 1: Cyrillic palochka
  db 0xD1, 0x04, 0x00, 0x00, 0x2F, 0x05, 0x00, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0x02, 0x00, 0x00, 0x00    ; 0x4d1-0x52f -1 step 2: Cyrillic
  db 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0    ; end of the table
;;; rt_reverse_str
;;; (version 7.6) the unary operator -s for a str: the bytes in reverse order (a byte string is reversed byte by byte, also if it holds UTF-8).
;;;   in: rsi = source bytes, rdi = destination bytes, rcx = number of bytes (may be 0)   out: nothing (the callers allocate the destination)
  test rcx, rcx
  jz rev_str_done
  add rsi, rcx
  dec rsi
rev_str_next:
  mov al, byte ptr [rsi]
  mov byte ptr [rdi], al
  dec rsi
  inc rdi
  dec rcx
  jnz rev_str_next
rev_str_done:
  ret
;;; rt_reverse_text
;;; (version 7.6) the unary operator -t for a text: the code points in reverse order.
;;;   in: rsi = source code points (u32), rdi = destination (u32), rcx = number of code points (may be 0)   out: nothing
  test rcx, rcx
  jz rev_text_done
  lea rsi, [rsi + rcx*4 - 4]
rev_text_next:
  mov eax, dword ptr [rsi]
  mov dword ptr [rdi], eax
  sub rsi, 4
  add rdi, 4
  dec rcx
  jnz rev_text_next
rev_text_done:
  ret
;;; rt_lower_str
;;; (version 8.1) the unary operator <<s for a str: ASCII letters A-Z become a-z, every other byte is copied as it is.
;;;   in: rsi = source bytes, rdi = destination bytes, rcx = number of bytes (may be 0)   out: nothing (the callers allocate the destination)
  test rcx, rcx
  jz low_done
low_next:
  movzx eax, byte ptr [rsi]
  lea edx, [rax - 65]
  cmp edx, 25
  ja low_store
  add eax, 32
low_store:
  mov byte ptr [rdi], al
  inc rsi
  inc rdi
  dec rcx
  jnz low_next
low_done:
  ret
;;; rt_lower_text
;;; (version 8.1) the unary operator <<t for a text: the inverse of rt_upper_text. Same table format (lo, hi, delta, step), made from the letters of the same
;;;   ranges (ASCII, Latin-1, Latin Extended-A, Greek, Cyrillic) that have a one-character lower case whose upper case is the letter again
;;;   (U+0130 stays as it is). in: rsi = source code points (u32), rdi = destination (u32), rcx = number of code points (may be 0)   out: nothing
  lea rax, [rip + lower_table]
  mov r8, rax
  test rcx, rcx
  jz ltext_done
ltext_next:
  mov eax, dword ptr [rsi]
  cmp eax, 0x41
  jb ltext_store
  mov r9, r8
lscan:
  mov edx, dword ptr [r9]
  test edx, edx
  jz ltext_store
  cmp eax, edx
  jb lscan_next
  cmp eax, dword ptr [r9 + 4]
  ja lscan_next
  mov r10d, eax
  sub r10d, edx
  mov r11d, dword ptr [r9 + 12]
  dec r11d
  test r10d, r11d
  jnz lscan_next
  add eax, dword ptr [r9 + 8]
  jmp ltext_store
lscan_next:
  add r9, 16
  jmp lscan
ltext_store:
  mov dword ptr [rdi], eax
  add rsi, 4
  add rdi, 4
  dec rcx
  jnz ltext_next
ltext_done:
  ret
lower_table:
  db 0x41, 0x00, 0x00, 0x00, 0x5A, 0x00, 0x00, 0x00, 0x20, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00    ; 0x41-0x5a +32 step 1
  db 0xC0, 0x00, 0x00, 0x00, 0xD6, 0x00, 0x00, 0x00, 0x20, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00    ; 0xc0-0xd6 +32 step 1
  db 0xD8, 0x00, 0x00, 0x00, 0xDE, 0x00, 0x00, 0x00, 0x20, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00    ; 0xd8-0xde +32 step 1
  db 0x00, 0x01, 0x00, 0x00, 0x2E, 0x01, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x02, 0x00, 0x00, 0x00    ; 0x100-0x12e +1 step 2
  db 0x32, 0x01, 0x00, 0x00, 0x36, 0x01, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x02, 0x00, 0x00, 0x00    ; 0x132-0x136 +1 step 2
  db 0x39, 0x01, 0x00, 0x00, 0x47, 0x01, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x02, 0x00, 0x00, 0x00    ; 0x139-0x147 +1 step 2
  db 0x4A, 0x01, 0x00, 0x00, 0x76, 0x01, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x02, 0x00, 0x00, 0x00    ; 0x14a-0x176 +1 step 2
  db 0x78, 0x01, 0x00, 0x00, 0x78, 0x01, 0x00, 0x00, 0x87, 0xFF, 0xFF, 0xFF, 0x01, 0x00, 0x00, 0x00    ; 0x178-0x178 -121 step 1
  db 0x79, 0x01, 0x00, 0x00, 0x7D, 0x01, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x02, 0x00, 0x00, 0x00    ; 0x179-0x17d +1 step 2
  db 0x86, 0x03, 0x00, 0x00, 0x86, 0x03, 0x00, 0x00, 0x26, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00    ; 0x386-0x386 +38 step 1
  db 0x88, 0x03, 0x00, 0x00, 0x8A, 0x03, 0x00, 0x00, 0x25, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00    ; 0x388-0x38a +37 step 1
  db 0x8C, 0x03, 0x00, 0x00, 0x8C, 0x03, 0x00, 0x00, 0x40, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00    ; 0x38c-0x38c +64 step 1
  db 0x8E, 0x03, 0x00, 0x00, 0x8F, 0x03, 0x00, 0x00, 0x3F, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00    ; 0x38e-0x38f +63 step 1
  db 0x91, 0x03, 0x00, 0x00, 0xA1, 0x03, 0x00, 0x00, 0x20, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00    ; 0x391-0x3a1 +32 step 1
  db 0xA3, 0x03, 0x00, 0x00, 0xAB, 0x03, 0x00, 0x00, 0x20, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00    ; 0x3a3-0x3ab +32 step 1
  db 0x00, 0x04, 0x00, 0x00, 0x0F, 0x04, 0x00, 0x00, 0x50, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00    ; 0x400-0x40f +80 step 1
  db 0x10, 0x04, 0x00, 0x00, 0x2F, 0x04, 0x00, 0x00, 0x20, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00    ; 0x410-0x42f +32 step 1
  db 0x60, 0x04, 0x00, 0x00, 0x80, 0x04, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x02, 0x00, 0x00, 0x00    ; 0x460-0x480 +1 step 2
  db 0x8A, 0x04, 0x00, 0x00, 0xBE, 0x04, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x02, 0x00, 0x00, 0x00    ; 0x48a-0x4be +1 step 2
  db 0xC0, 0x04, 0x00, 0x00, 0xC0, 0x04, 0x00, 0x00, 0x0F, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00    ; 0x4c0-0x4c0 +15 step 1
  db 0xC1, 0x04, 0x00, 0x00, 0xCD, 0x04, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x02, 0x00, 0x00, 0x00    ; 0x4c1-0x4cd +1 step 2
  db 0xD0, 0x04, 0x00, 0x00, 0x2E, 0x05, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x02, 0x00, 0x00, 0x00    ; 0x4d0-0x52e +1 step 2
  db 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00    ; end
;;; rt_parse_int
;;; (version 8.4) the unary operator +s for a str or a text: the int in the string. Accepted: blanks, an optional sign (+ - _), decimal digits
;;;   with a single _ between two digits, blanks. (version 86) also #hhh, 0xhhh, 0Xhhh (hex digits) and 2#bbb (binary digits), with a single _
;;;   between two digits, of up to 64 bits: as in a program, the bit pattern is the int (#ffffffffffffffff is -1); the sign (+ - _) comes before. in: rsi = characters (bytes or u32 code points), rcx = how many (may be 0), r8 = size of a character (1 or 4)
;;;   out: rax = the value, rdx = 0 ok / 1 bad (not a number, or it does not fit into an int)
  xor r9d, r9d
  xor r10d, r10d
  xor r11d, r11d
  xor edi, edi
pi_skip1:
  test rcx, rcx
  jz pi_bad
  cmp r8d, 1
  jne aw
  movzx eax, byte ptr [rsi]
  jmp ag
aw:
  mov eax, dword ptr [rsi]
ag:
  call rt_is_blank
  jne pi_sign
  add rsi, r8
  dec rcx
  jmp pi_skip1
pi_sign:
  cmp eax, 43
  je pi_adv0
  cmp eax, 45
  je pi_neg
  cmp eax, 95
  je pi_neg
  jmp pi_prefix
pi_neg:
  mov r9d, 1
pi_adv0:
  add rsi, r8
  dec rcx
pi_prefix:
  test rcx, rcx
  jz pi_digits
  cmp r8d, 1
  jne pp_w1
  movzx eax, byte ptr [rsi]
  jmp pp_g1
pp_w1:
  mov eax, dword ptr [rsi]
pp_g1:
  cmp eax, 35
  je ph_hex1
  cmp rcx, 2
  jb pi_digits
  cmp r8d, 1
  jne pp_w2
  movzx edx, byte ptr [rsi + 1]
  jmp pp_g2
pp_w2:
  mov edx, dword ptr [rsi + 4]
pp_g2:
  cmp eax, 48
  jne pp_two
  cmp edx, 120
  je ph_hex2
  cmp edx, 88
  je ph_hex2
  jmp pi_digits
pp_two:
  cmp eax, 50
  jne pi_digits
  cmp edx, 35
  jne pi_digits
  mov r10d, 1
  jmp ph_skip2
ph_hex2:
  add rsi, r8
  dec rcx
ph_hex1:
  mov r10d, 4
  add rsi, r8
  dec rcx
  jmp ph_start
ph_skip2:
  add rsi, r8
  dec rcx
  add rsi, r8
  dec rcx
ph_start:
  or r9d, 2
ph_loop:
  test rcx, rcx
  jz pi_end
  cmp r8d, 1
  jne ph_w
  movzx eax, byte ptr [rsi]
  jmp ph_g
ph_w:
  mov eax, dword ptr [rsi]
ph_g:
  lea edx, [rax - 48]
  cmp edx, 9
  jbe ph_dig
  lea edx, [rax - 65]
  cmp edx, 5
  ja ph_lower
  add edx, 10
  jmp ph_dig
ph_lower:
  lea edx, [rax - 97]
  cmp edx, 5
  ja ph_notdigit
  add edx, 10
ph_dig:
  cmp r10d, 1
  jne ph_room
  cmp edx, 2
  jae ph_notdigit
ph_room:
  mov r11d, 1
  push rdx
  mov rdx, rdi
  cmp r10d, 4
  jne ph_b1
  shr rdx, 60
  jmp ph_chk
ph_b1:
  shr rdx, 63
ph_chk:
  test rdx, rdx
  pop rdx
  jnz pi_bad
  cmp r10d, 4
  jne ph_s1
  shl rdi, 4
  jmp ph_add
ph_s1:
  add rdi, rdi
ph_add:
  add rdi, rdx
  jmp ph_adv
ph_notdigit:
  cmp eax, 95
  jne pi_end
  cmp r11d, 1
  jne pi_bad
  mov r11d, 2
ph_adv:
  add rsi, r8
  dec rcx
  jmp ph_loop
pi_digits:
  test rcx, rcx
  jz pi_end
  cmp r8d, 1
  jne bw
  movzx eax, byte ptr [rsi]
  jmp bg
bw:
  mov eax, dword ptr [rsi]
bg:
  lea edx, [rax - 48]
  cmp edx, 9
  ja pi_notdigit
  mov rax, 0x0CCCCCCCCCCCCCCC
  cmp rdi, rax
  ja pi_bad
  jb pi_mul
  cmp edx, 8
  ja pi_bad
pi_mul:
  lea rdi, [rdi + rdi*4]
  add rdi, rdi
  add rdi, rdx
  mov r11d, 1
  inc r10
  jmp pi_adv
pi_notdigit:
  cmp eax, 95
  jne pi_end
  cmp r11d, 1
  jne pi_bad
  mov r11d, 2
pi_adv:
  add rsi, r8
  dec rcx
  jmp pi_digits
pi_end:
  cmp r11d, 1
  jne pi_bad
pi_skip2:
  test rcx, rcx
  jz pi_done
  cmp r8d, 1
  jne cw
  movzx eax, byte ptr [rsi]
  jmp cg
cw:
  mov eax, dword ptr [rsi]
cg:
  call rt_is_blank
  jne pi_bad
  add rsi, r8
  dec rcx
  jmp pi_skip2
pi_done:
  mov rax, rdi
  test r9d, 1
  jz pi_pos
  neg rax
  jmp pi_ok
pi_pos:
  test r9d, 2
  jnz pi_ok
  test rax, rax
  js pi_bad
pi_ok:
  xor edx, edx
  ret
pi_bad:
  xor eax, eax
  mov edx, 1
  ret
;;; rt_parse_float
;;; (version 8.4) the unary operator /s for a str or a text: the float in the string. Accepted: blanks, an optional sign (+ - _), digits (a single _ between two digits),
;;;   an optional . and digits, an optional e or E, an optional sign and digits, blanks. Same registers as rt_parse_int; out: rax = the bits of the float, rdx = 0 ok / 1 bad
;;;   (also a result that is inf). Up to 18 significant digits are used, the rest is dropped. The result is correctly rounded when the digits make an integer below 2^53
;;;   and the exponent is within 22 (the usual case, like 3.14 or 1.5e10); otherwise it may differ from the literal in the last digit.
  push rbx
  push r12
  push r13
  push r14
  xor r9d, r9d
  xor r11d, r11d
  xor r13d, r13d
  xor ebx, ebx
  xor edi, edi
pf_skip1:
  test rcx, rcx
  jz pf_bad
  cmp r8d, 1
  jne aw
  movzx eax, byte ptr [rsi]
  jmp ag
aw:
  mov eax, dword ptr [rsi]
ag:
  call rt_is_blank
  jne pf_sign
  add rsi, r8
  dec rcx
  jmp pf_skip1
pf_sign:
  cmp eax, 43
  je pf_adv0
  cmp eax, 45
  je pf_neg
  cmp eax, 95
  je pf_neg
  jmp pf_loop
pf_neg:
  mov r9d, 1
pf_adv0:
  add rsi, r8
  dec rcx
pf_loop:
  test rcx, rcx
  jz pf_end
  cmp r8d, 1
  jne bw
  movzx eax, byte ptr [rsi]
  jmp bg
bw:
  mov eax, dword ptr [rsi]
bg:
  lea edx, [rax - 48]
  cmp edx, 9
  ja pf_nd
  mov rax, 100000000000000000
  cmp rdi, rax
  jae pf_drop
  lea rdi, [rdi + rdi*4]
  add rdi, rdi
  add rdi, rdx
  test r13d, r13d
  jz pf_dig
  dec rbx
  jmp pf_dig
pf_drop:
  test r13d, r13d
  jnz pf_dig
  inc rbx
pf_dig:
  mov r11d, 1
  jmp pf_adv
pf_nd:
  cmp eax, 95
  jne pf_notus
  cmp r11d, 1
  jne pf_bad
  mov r11d, 2
  jmp pf_adv
pf_notus:
  cmp eax, 46
  jne pf_note
  test r13d, r13d
  jnz pf_bad
  cmp r11d, 1
  jne pf_bad
  mov r13d, 1
  xor r11d, r11d
  jmp pf_adv
pf_note:
  cmp eax, 101
  je pf_exp
  cmp eax, 69
  je pf_exp
  jmp pf_end
pf_adv:
  add rsi, r8
  dec rcx
  jmp pf_loop
pf_exp:
  cmp r11d, 1
  jne pf_bad
  add rsi, r8
  dec rcx
  xor r12d, r12d
  xor r14d, r14d
  xor r11d, r11d
  test rcx, rcx
  jz pf_bad
  cmp r8d, 1
  jne cw
  movzx eax, byte ptr [rsi]
  jmp cg
cw:
  mov eax, dword ptr [rsi]
cg:
  cmp eax, 43
  je pf_eadv0
  cmp eax, 45
  je pf_eneg
  cmp eax, 95
  je pf_eneg
  jmp pf_edig
pf_eneg:
  mov r14d, 1
pf_eadv0:
  add rsi, r8
  dec rcx
pf_edig:
  test rcx, rcx
  jz pf_eend
  cmp r8d, 1
  jne dw
  movzx eax, byte ptr [rsi]
  jmp dg
dw:
  mov eax, dword ptr [rsi]
dg:
  lea edx, [rax - 48]
  cmp edx, 9
  ja pf_end_nd
  cmp r12d, 10000
  jae pf_edg
  imul r12d, r12d, 10
  add r12d, edx
pf_edg:
  mov r11d, 1
  jmp pf_eadv
pf_end_nd:
  cmp eax, 95
  jne pf_eend
  cmp r11d, 1
  jne pf_bad
  mov r11d, 2
pf_eadv:
  add rsi, r8
  dec rcx
  jmp pf_edig
pf_eend:
  cmp r11d, 1
  jne pf_bad
  test r14d, r14d
  jz pf_epos
  neg r12d
pf_epos:
  movsxd r12, r12d
  add rbx, r12
pf_end:
  cmp r11d, 1
  jne pf_bad
pf_skip2:
  test rcx, rcx
  jz pf_conv
  cmp r8d, 1
  jne ew
  movzx eax, byte ptr [rsi]
  jmp eg
ew:
  mov eax, dword ptr [rsi]
eg:
  call rt_is_blank
  jne pf_bad
  add rsi, r8
  dec rcx
  jmp pf_skip2
pf_conv:
  test rdi, rdi
  jz pf_zero
  cvtsi2sd xmm0, rdi
  mov rax, 0x4024000000000000
  movq xmm2, rax
  mov rax, 0x3FF0000000000000
  movq xmm1, rax
  test rbx, rbx
  jz pf_chk
  js pf_negexp
  cmp rbx, 400
  jg pf_bad
  mov rcx, rbx
  cmp rbx, 22
  jg pf_mulrep
pf_p:
  mulsd xmm1, xmm2
  dec rcx
  jnz pf_p
  mulsd xmm0, xmm1
  jmp pf_chk
pf_mulrep:
  mulsd xmm0, xmm2
  dec rcx
  jnz pf_mulrep
  jmp pf_chk
pf_negexp:
  mov rcx, rbx
  neg rcx
  cmp rcx, 400
  jg pf_zero
  cmp rcx, 22
  jg pf_divrep
pf_q:
  mulsd xmm1, xmm2
  dec rcx
  jnz pf_q
  divsd xmm0, xmm1
  jmp pf_chk
pf_divrep:
  divsd xmm0, xmm2
  dec rcx
  jnz pf_divrep
pf_chk:
  movq rax, xmm0
  mov rcx, rax
  shl rcx, 1
  shr rcx, 53
  cmp ecx, 0x7FF
  je pf_bad
  jmp pf_fsign
pf_zero:
  xor eax, eax
pf_fsign:
  test r9d, r9d
  jz pf_ok
  btc rax, 63
pf_ok:
  xor edx, edx
  pop r14
  pop r13
  pop r12
  pop rbx
  ret
pf_bad:
  xor eax, eax
  mov edx, 1
  pop r14
  pop r13
  pop r12
  pop rbx
  ret
;;; rt_fmt_spec
;;; (version 8.5) parses a format of the form [0][width][,|_][.precision][type] (type: d u x X b f e g s t c). in: rsi = characters (bytes or u32), rcx = how many (may be 0),
;;;   r8 = size of a character (1 or 4), rdi = a 40-byte record   out: rax = 0 ok / 1 bad.   Record: +0 zero flag, +8 width (0..2000), +16 separator (0 none, 44 ',' or 95 '_'),
;;;   +24 precision (-1 = none; 0..99), +32 type (the character, 0 = none)
  mov qword ptr [rdi], 0
  mov qword ptr [rdi + 8], 0
  mov qword ptr [rdi + 16], 0
  mov qword ptr [rdi + 24], -1
  mov qword ptr [rdi + 32], 0
  test rcx, rcx
  jz fs_ok
  cmp r8d, 1
  jne aw
  movzx eax, byte ptr [rsi]
  jmp ag
aw:
  mov eax, dword ptr [rsi]
ag:
  cmp eax, 48
  jne fs_wl
  mov qword ptr [rdi], 1
  add rsi, r8
  dec rcx
fs_wl:
  test rcx, rcx
  jz fs_ok
  cmp r8d, 1
  jne bw
  movzx eax, byte ptr [rsi]
  jmp bg
bw:
  mov eax, dword ptr [rsi]
bg:
  lea edx, [rax - 48]
  cmp edx, 9
  ja fs_comma
  mov r9, qword ptr [rdi + 8]
  imul r9, r9, 10
  add r9, rdx
  cmp r9, 2000
  ja fs_bad
  mov qword ptr [rdi + 8], r9
  add rsi, r8
  dec rcx
  jmp fs_wl
fs_comma:
  cmp eax, 44
  je fs_sep
  cmp eax, 95
  jne fs_dot
fs_sep:
  mov qword ptr [rdi + 16], rax
  add rsi, r8
  dec rcx
  test rcx, rcx
  jz fs_ok
  cmp r8d, 1
  jne cw
  movzx eax, byte ptr [rsi]
  jmp cg
cw:
  mov eax, dword ptr [rsi]
cg:
fs_dot:
  cmp eax, 46
  jne fs_type
  add rsi, r8
  dec rcx
  mov qword ptr [rdi + 24], 0
  xor r11d, r11d
fs_pl:
  test rcx, rcx
  jz fs_pend
  cmp r8d, 1
  jne dw
  movzx eax, byte ptr [rsi]
  jmp dg
dw:
  mov eax, dword ptr [rsi]
dg:
  lea edx, [rax - 48]
  cmp edx, 9
  ja fs_pend
  mov r9, qword ptr [rdi + 24]
  imul r9, r9, 10
  add r9, rdx
  cmp r9, 99
  ja fs_bad
  mov qword ptr [rdi + 24], r9
  mov r11d, 1
  add rsi, r8
  dec rcx
  jmp fs_pl
fs_pend:
  test r11d, r11d
  jz fs_bad
  test rcx, rcx
  jz fs_ok
  cmp r8d, 1
  jne ew
  movzx eax, byte ptr [rsi]
  jmp eg
ew:
  mov eax, dword ptr [rsi]
eg:
fs_type:
  cmp eax, 100
  je fs_t
  cmp eax, 117
  je fs_t
  cmp eax, 120
  je fs_t
  cmp eax, 88
  je fs_t
  cmp eax, 98
  je fs_t
  cmp eax, 102
  je fs_t
  cmp eax, 101
  je fs_t
  cmp eax, 103
  je fs_t
  cmp eax, 115
  je fs_t
  cmp eax, 116
  je fs_t
  cmp eax, 99
  je fs_t
  jmp fs_bad
fs_t:
  mov qword ptr [rdi + 32], rax
  add rsi, r8
  dec rcx
  test rcx, rcx
  jnz fs_bad
fs_ok:
  xor eax, eax
  ret
fs_bad:
  mov eax, 1
  ret
;;; rt_fmt_str
;;; (version 8.5) a string formatted: the first `precision` characters, padded with blanks on the right to `width` characters. in: rsi = the record of rt_fmt_spec,
;;;   rax = characters, rdx = how many, r10 = size of a character (1 or 4), rdi = destination (room for max(width, min(count, precision)) characters)
;;;   out: rax = 0 ok / 1 bad (a zero flag, a comma, or a type other than s)
  cmp qword ptr [rsi], 0
  jne fm_bad
  cmp qword ptr [rsi + 16], 0
  jne fm_bad
  mov rcx, qword ptr [rsi + 32]
  test rcx, rcx
  jz fm_t
  cmp rcx, 115
  jne fm_bad
fm_t:
  mov rcx, qword ptr [rsi + 24]
  cmp rcx, -1
  je fm_np
  cmp rdx, rcx
  jle fm_np
  mov rdx, rcx
fm_np:
  mov r11, qword ptr [rsi + 8]
  mov rsi, rax
  mov r9, rdx
  imul r9, r10
  mov rcx, r9
  rep movsb
  sub r11, rdx
  jle fm_ok
fm_pad:
  cmp r10, 1
  jne fm_p4
  mov byte ptr [rdi], 32
  inc rdi
  jmp fm_pn
fm_p4:
  mov dword ptr [rdi], 32
  add rdi, 4
fm_pn:
  dec r11
  jnz fm_pad
fm_ok:
  xor eax, eax
  ret
fm_bad:
  mov eax, 1
  ret
;;; rt_fmt_num
;;; (version 8.5) a number formatted by a record of rt_fmt_spec. in: rsi = the record, r9d = 0 int / 1 float, rax = the int or the bits of the float, rdi = output buffer (>= 1200 bytes); uses 1408 bytes of stack (digits at +64 and +96, the body of the number at +192)
;;;   out: rax = number of bytes (ASCII), rdx = 0 ok / 1 bad (the type does not fit the value, a precision for an int)
;;;   int: d (signed), u x X b (the 64 bits as an unsigned number, version 95) (or f e g: converted to a float); float: f e g, or no type (like print). Digits of a float: 15 significant digits (printing's rt_fmt_float method),
;;;   rounded half up to the digits needed; 16 and 17 digits are made directly; more digits are zeros. Alignment: right (blanks, or zeros after the sign with the zero flag).
  sub rsp, 1408
  mov r15, rsp
  mov qword ptr [r15 + 56], rdi
  mov rbx, rax
  mov qword ptr [r15 + 32], 0
  mov rcx, qword ptr [rsi + 32]
  mov qword ptr [r15 + 40], rcx
  cmp r9d, 1
  je fn_float
  cmp rcx, 102
  je fn_i2f
  cmp rcx, 101
  je fn_i2f
  cmp rcx, 103
  je fn_i2f
  cmp rcx, 115
  je fn_bad
  cmp qword ptr [rsi + 24], -1
  jne fn_bad
  mov r8d, 10
  mov r9d, 87
  cmp rcx, 120
  jne fn_b1
  mov r8d, 16
  jmp fn_bd
fn_b1:
  cmp rcx, 88
  jne fn_b2
  mov r8d, 16
  mov r9d, 55
  jmp fn_bd
fn_b2:
  cmp rcx, 98
  jne fn_bd
  mov r8d, 2
fn_bd:
fn_nc:
  mov rax, rbx
  test rcx, rcx
  jz fn_sg
  cmp rcx, 100
  jne fn_ip
fn_sg:
  test rax, rax
  jns fn_ip
  neg rax
  mov qword ptr [r15 + 32], 1
fn_ip:
  lea r10, [r15 + 96]
  xor r11d, r11d
fn_dl:
  xor edx, edx
  div r8
  cmp edx, 10
  jb fn_dn
  add edx, r9d
  jmp fn_ds
fn_dn:
  add edx, 48
fn_ds:
  mov byte ptr [r10 + r11], dl
  inc r11
  test rax, rax
  jnz fn_dl
  mov r9d, 3
  cmp r8d, 10
  je fn_g3
  mov r9d, 4
fn_g3:
  lea r10, [r15 + 192]
  mov rcx, r11
  dec rcx
fn_bl:
  movzx eax, byte ptr [r15 + rcx + 96]
  mov byte ptr [r10], al
  inc r10
  test rcx, rcx
  jz fn_bdone
  cmp qword ptr [rsi + 16], 0
  je fn_bn
  mov rax, rcx
  xor edx, edx
  div r9
  test rdx, rdx
  jnz fn_bn
  mov rax, qword ptr [rsi + 16]
  mov byte ptr [r10], al
  inc r10
fn_bn:
  dec rcx
  jmp fn_bl
fn_bdone:
  jmp fn_layout
fn_i2f:
  cvtsi2sd xmm0, rbx
  movq rbx, xmm0
fn_float:
  mov rcx, qword ptr [r15 + 40]
  test rcx, rcx
  jz fn_ft
  cmp rcx, 102
  je fn_ft
  cmp rcx, 101
  je fn_ft
  cmp rcx, 103
  je fn_ft
  jmp fn_bad
fn_ft:
fn_ft2:
  mov rax, rbx
  shr rax, 63
  mov qword ptr [r15 + 32], rax
  btr rbx, 63
  mov rax, 0x7FF0000000000000
  cmp rbx, rax
  ja fn_nan
  je fn_inf
  mov rax, qword ptr [rsi + 24]
  cmp rax, -1
  jne fn_ps
  mov eax, 6
  cmp rcx, 101
  je fn_ps
  cmp rcx, 102
  je fn_ps
  mov eax, 15
fn_ps:
  mov qword ptr [r15 + 48], rax
  xor r12d, r12d
  xor r13d, r13d
  test rbx, rbx
  jz fn_have
  mov r14d, 15
  call fn_gen
fn_have:
  mov rcx, qword ptr [r15 + 40]
  cmp rcx, 102
  je fn_pf
  cmp rcx, 101
  je fn_pe
  mov r14, qword ptr [r15 + 48]
  test r14, r14
  jnz fn_pd
  mov r14d, 1
  jmp fn_pd
fn_pf:
  mov r14, r12
  inc r14
  add r14, qword ptr [r15 + 48]
  jmp fn_pd
fn_pe:
  mov r14, qword ptr [r15 + 48]
  inc r14
fn_pd:
  call fn_digits
  mov rcx, qword ptr [r15 + 40]
  cmp rcx, 102
  je fn_af
  cmp rcx, 101
  je fn_ae
  jmp fn_ag
fn_nan:
  mov qword ptr [r15 + 32], 0
  mov qword ptr [rsi], 0
  lea r10, [r15 + 192]
  mov byte ptr [r10], 110
  mov byte ptr [r10 + 1], 97
  mov byte ptr [r10 + 2], 110
  add r10, 3
  jmp fn_layout
fn_inf:
  mov qword ptr [rsi], 0
  lea r10, [r15 + 192]
  mov byte ptr [r10], 105
  mov byte ptr [r10 + 1], 110
  mov byte ptr [r10 + 2], 102
  add r10, 3
  jmp fn_layout
fn_af:
  lea r10, [r15 + 192]
  mov r8, r12
  test r8, r8
  jns fn_fi
  xor r8d, r8d
fn_fi:
  call fn_dig
  mov byte ptr [r10], al
  inc r10
  test r8, r8
  jle fn_fx
  cmp qword ptr [rsi + 16], 0
  je fn_fx
  mov rax, r8
  xor edx, edx
  mov ecx, 3
  div rcx
  test rdx, rdx
  jnz fn_fx
  mov rax, qword ptr [rsi + 16]
  mov byte ptr [r10], al
  inc r10
fn_fx:
  dec r8
  jns fn_fi
  mov r9, qword ptr [r15 + 48]
  test r9, r9
  jz fn_layout
  mov byte ptr [r10], 46
  inc r10
  mov r8, -1
  mov qword ptr [r15 + 16], 0
fn_ff:
  mov rcx, qword ptr [rsi + 16]
  test rcx, rcx
  jz fn_fs
  mov rax, qword ptr [r15 + 16]
  test rax, rax
  jz fn_fs
  xor edx, edx
  mov ecx, 3
  div rcx
  test rdx, rdx
  jnz fn_fs
  mov rax, qword ptr [rsi + 16]
  mov byte ptr [r10], al
  inc r10
fn_fs:
  inc qword ptr [r15 + 16]
  call fn_dig
  mov byte ptr [r10], al
  inc r10
  dec r8
  dec r9
  jnz fn_ff
  jmp fn_layout
fn_ae:
  lea r10, [r15 + 192]
  mov r8, r12
  call fn_dig
  mov byte ptr [r10], al
  inc r10
  mov r9, qword ptr [r15 + 48]
  test r9, r9
  jz fn_exp
  mov byte ptr [r10], 46
  inc r10
  mov r8, r12
  mov qword ptr [r15 + 16], 0
fn_ef:
  mov rcx, qword ptr [rsi + 16]
  test rcx, rcx
  jz fn_es
  mov rax, qword ptr [r15 + 16]
  test rax, rax
  jz fn_es
  xor edx, edx
  mov ecx, 3
  div rcx
  test rdx, rdx
  jnz fn_es
  mov rax, qword ptr [rsi + 16]
  mov byte ptr [r10], al
  inc r10
fn_es:
  inc qword ptr [r15 + 16]
  dec r8
  call fn_dig
  mov byte ptr [r10], al
  inc r10
  dec r9
  jnz fn_ef
  jmp fn_exp
fn_ag:
  mov r9, r14
fn_gs:
  cmp r9, 1
  jle fn_gd
  cmp byte ptr [r15 + r9 + 63], 48
  jne fn_gd
  dec r9
  jmp fn_gs
fn_gd:
  cmp r12, -4
  jl fn_gx
  cmp r12, r14
  jge fn_gx
  lea r10, [r15 + 192]
  mov r8, r12
  test r8, r8
  jns fn_gi
  xor r8d, r8d
fn_gi:
  call fn_dig
  mov byte ptr [r10], al
  inc r10
  test r8, r8
  jle fn_gn
  cmp qword ptr [rsi + 16], 0
  je fn_gn
  mov rax, r8
  xor edx, edx
  mov ecx, 3
  div rcx
  test rdx, rdx
  jnz fn_gn
  mov rax, qword ptr [rsi + 16]
  mov byte ptr [r10], al
  inc r10
fn_gn:
  dec r8
  jns fn_gi
  mov r11, r12
  sub r11, r9
  inc r11
  test r11, r11
  jns fn_gnf
  mov byte ptr [r10], 46
  inc r10
  mov r8, -1
  mov qword ptr [r15 + 16], 0
fn_gf:
  mov rcx, qword ptr [rsi + 16]
  test rcx, rcx
  jz fn_gs2
  mov rax, qword ptr [r15 + 16]
  test rax, rax
  jz fn_gs2
  xor edx, edx
  mov ecx, 3
  div rcx
  test rdx, rdx
  jnz fn_gs2
  mov rax, qword ptr [rsi + 16]
  mov byte ptr [r10], al
  inc r10
fn_gs2:
  inc qword ptr [r15 + 16]
  call fn_dig
  mov byte ptr [r10], al
  inc r10
  dec r8
  cmp r8, r11
  jge fn_gf
  jmp fn_layout
fn_gnf:
  cmp qword ptr [r15 + 40], 0
  jne fn_layout
  mov byte ptr [r10], 46
  mov byte ptr [r10 + 1], 48
  add r10, 2
  jmp fn_layout
fn_gx:
  lea r10, [r15 + 192]
  mov r8, r12
  call fn_dig
  mov byte ptr [r10], al
  inc r10
  cmp r9, 1
  jle fn_exp
  mov byte ptr [r10], 46
  inc r10
  mov r8, r12
  mov r11, r9
  dec r11
  mov qword ptr [r15 + 16], 0
fn_gxf:
  mov rcx, qword ptr [rsi + 16]
  test rcx, rcx
  jz fn_xs
  mov rax, qword ptr [r15 + 16]
  test rax, rax
  jz fn_xs
  xor edx, edx
  mov ecx, 3
  div rcx
  test rdx, rdx
  jnz fn_xs
  mov rax, qword ptr [rsi + 16]
  mov byte ptr [r10], al
  inc r10
fn_xs:
  inc qword ptr [r15 + 16]
  dec r8
  call fn_dig
  mov byte ptr [r10], al
  inc r10
  dec r11
  jnz fn_gxf
fn_exp:
  mov byte ptr [r10], 101
  inc r10
  mov rax, r12
  mov cl, 43
  test rax, rax
  jns fn_xp
  neg rax
  mov cl, 45
fn_xp:
  mov byte ptr [r10], cl
  inc r10
  mov r8d, 100
  cmp rax, r8
  jb fn_x2
  xor edx, edx
  div r8
  add al, 48
  mov byte ptr [r10], al
  inc r10
  mov rax, rdx
fn_x2:
  xor edx, edx
  mov r8d, 10
  div r8
  add al, 48
  mov byte ptr [r10], al
  inc r10
  add dl, 48
  mov byte ptr [r10], dl
  inc r10
fn_layout:
  lea rax, [r15 + 192]
  sub r10, rax
  mov r11, qword ptr [rsi + 8]
  mov rcx, qword ptr [r15 + 32]
  mov rax, r10
  add rax, rcx
  sub r11, rax
  jns fn_lp
  xor r11d, r11d
fn_lp:
  cmp qword ptr [rsi], 0
  jne fn_lz
  test r11, r11
  jz fn_ls
fn_lsp:
  mov byte ptr [rdi], 32
  inc rdi
  dec r11
  jnz fn_lsp
fn_ls:
  test rcx, rcx
  jz fn_lb
  mov byte ptr [rdi], 45
  inc rdi
  jmp fn_lb
fn_lz:
  test rcx, rcx
  jz fn_lzp
  mov byte ptr [rdi], 45
  inc rdi
fn_lzp:
  test r11, r11
  jz fn_lb
  cmp qword ptr [rsi + 16], 0
  jne fn_lzs                       ; zero fill and separators together (version 108)
fn_lzl:
  mov byte ptr [rdi], 48
  inc rdi
  dec r11
  jnz fn_lzl
  jmp fn_lb
fn_lzs:                            ; the zeros are digits of the groups: 0000_00ff, 0_001_234.50 (the width counts the separators)
  mov r8d, 3                       ; r8 = the size of a group
  mov rax, qword ptr [r15 + 40]
  cmp rax, 120
  je fn_lz4
  cmp rax, 88
  je fn_lz4
  cmp rax, 98
  jne fn_lzg
fn_lz4:
  mov r8d, 4
fn_lzg:
  xor r9d, r9d                     ; r9 = D: the digits of the integer part of the body
  xor ecx, ecx
  mov rdx, qword ptr [rsi + 16]    ; the separator
fn_lzc:
  cmp rcx, r10
  jge fn_lzd
  movzx eax, byte ptr [r15 + rcx + 192]
  cmp eax, 46
  je fn_lzd                        ; the point
  cmp eax, 101
  jne fn_lzc2
  cmp qword ptr [r15 + 40], 120
  jne fn_lzd                       ; the exponent (but e is a digit of x)
fn_lzc2:
  inc rcx
  cmp rax, rdx
  je fn_lzc                        ; a separator is not a digit
  inc r9
  jmp fn_lzc
fn_lzd:
  mov r13, r10
  sub r13, rcx                     ; r13 = the characters after the integer part
  test r9, r9
  jz fn_lb
  mov rcx, r9                      ; rcx = D': the least number of digits that makes the width
fn_lzf:
  mov rax, rcx
  dec rax
  xor edx, edx
  div r8
  add rax, rcx
  add rax, r13
  add rax, qword ptr [r15 + 32]    ; the sign
  cmp rax, qword ptr [rsi + 8]
  jge fn_lze
  inc rcx
  jmp fn_lzf
fn_lze:
  mov rax, rcx
  dec rax                          ; the index (from the right) of the first zero digit
fn_lzw:
  cmp rax, r9
  jl fn_lb
  mov byte ptr [rdi], 48
  inc rdi
  mov r12, rax
  xor edx, edx
  div r8
  mov rax, r12
  test rdx, rdx
  jnz fn_lzn
  mov rdx, qword ptr [rsi + 16]
  mov byte ptr [rdi], dl
  inc rdi
fn_lzn:
  dec rax
  jmp fn_lzw
fn_lb:
  lea rsi, [r15 + 192]
  mov rcx, r10
  rep movsb
  mov rax, rdi
  sub rax, qword ptr [r15 + 56]
  xor edx, edx
  add rsp, 1408
  ret
fn_bad:
  xor eax, eax
  mov edx, 1
  add rsp, 1408
  ret
fn_dig:
  mov rax, r12
  sub rax, r8
  js fn_dz
  cmp rax, r14
  jge fn_dz
  movzx eax, byte ptr [r15 + rax + 64]
  ret
fn_dz:
  mov eax, 48
  ret
fn_gen:
  mov word ptr [r15 + 24], 0x37F
  fldcw word ptr [r15 + 24]
  mov qword ptr [r15], rbx
  mov qword ptr [r15 + 8], 10
  mov rax, rbx
  shr rax, 52
  sub rax, 1023
  imul rax, rax, 1233
  sar rax, 12
  mov r12, rax
fn_gr:
  mov rcx, r14
  dec rcx
  sub rcx, r12
  mov r8, rcx
  test rcx, rcx
  jns fn_ka
  neg rcx
fn_ka:
  fld qword ptr [r15]
  fld1
  fild qword ptr [r15 + 8]
fn_pw:
  test rcx, rcx
  jz fn_pwd
  test cl, 1
  jz fn_pws
  fmul st(1), st
fn_pws:
  fmul st, st(0)
  shr rcx, 1
  jmp fn_pw
fn_pwd:
  fstp st(0)
  test r8, r8
  js fn_dv
  fmulp st(1), st
  jmp fn_sc
fn_dv:
  fdivp st(1), st
fn_sc:
  frndint
  fistp qword ptr [r15 + 16]
  mov r13, qword ptr [r15 + 16]
  lea rdx, [rip + fn_pow10]
  mov rax, qword ptr [rdx + r14*8]
  cmp r13, rax
  jl fn_lo
  inc r12
  jmp fn_gr
fn_lo:
  mov rax, qword ptr [rdx + r14*8 - 8]
  cmp r13, rax
  jge fn_gok
  dec r12
  jmp fn_gr
fn_gok:
  ret
fn_digits:
  cmp r14, 0
  jg fn_mp
  je fn_m0
  xor r14d, r14d
  ret
fn_m0:
  mov rax, r13
  mov rcx, 100000000000000
  xor edx, edx
  div rcx
  cmp rax, 5
  jb fn_mn
  mov byte ptr [r15 + 64], 49
  inc r12
  mov r14d, 1
  ret
fn_mn:
  xor r14d, r14d
  ret
fn_mp:
  cmp r14, 17
  jle fn_m17
  mov r14d, 17
fn_m17:
  cmp r14, 15
  jg fn_mr
  mov rcx, 15
  sub rcx, r14
  jz fn_m15
  lea rdx, [rip + fn_pow10]
  mov rax, qword ptr [rdx + rcx*8 - 8]
  imul rax, rax, 5
  add rax, r13
  mov r8, qword ptr [rdx + rcx*8]
  xor edx, edx
  div r8
  lea rdx, [rip + fn_pow10]
  cmp rax, qword ptr [rdx + r14*8]
  jb fn_mw
  mov rax, qword ptr [rdx + r14*8 - 8]
  inc r12
  jmp fn_mw
fn_m15:
  mov rax, r13
  jmp fn_mw
fn_mr:
  xor eax, eax
  test rbx, rbx
  jz fn_mw
  call fn_gen
  mov rax, r13
fn_mw:
  mov rcx, r14
fn_ml:
  xor edx, edx
  mov r8d, 10
  div r8
  add dl, 48
  dec rcx
  mov byte ptr [r15 + rcx + 64], dl
  test rcx, rcx
  jnz fn_ml
  ret
fn_pow10:
  db 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00    ; 10^0
  db 0x0A, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00    ; 10^1
  db 0x64, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00    ; 10^2
  db 0xE8, 0x03, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00    ; 10^3
  db 0x10, 0x27, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00    ; 10^4
  db 0xA0, 0x86, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00    ; 10^5
  db 0x40, 0x42, 0x0F, 0x00, 0x00, 0x00, 0x00, 0x00    ; 10^6
  db 0x80, 0x96, 0x98, 0x00, 0x00, 0x00, 0x00, 0x00    ; 10^7
  db 0x00, 0xE1, 0xF5, 0x05, 0x00, 0x00, 0x00, 0x00    ; 10^8
  db 0x00, 0xCA, 0x9A, 0x3B, 0x00, 0x00, 0x00, 0x00    ; 10^9
  db 0x00, 0xE4, 0x0B, 0x54, 0x02, 0x00, 0x00, 0x00    ; 10^10
  db 0x00, 0xE8, 0x76, 0x48, 0x17, 0x00, 0x00, 0x00    ; 10^11
  db 0x00, 0x10, 0xA5, 0xD4, 0xE8, 0x00, 0x00, 0x00    ; 10^12
  db 0x00, 0xA0, 0x72, 0x4E, 0x18, 0x09, 0x00, 0x00    ; 10^13
  db 0x00, 0x40, 0x7A, 0x10, 0xF3, 0x5A, 0x00, 0x00    ; 10^14
  db 0x00, 0x80, 0xC6, 0xA4, 0x7E, 0x8D, 0x03, 0x00    ; 10^15
  db 0x00, 0x00, 0xC1, 0x6F, 0xF2, 0x86, 0x23, 0x00    ; 10^16
  db 0x00, 0x00, 0x8A, 0x5D, 0x78, 0x45, 0x63, 0x01    ; 10^17
  db 0x00, 0x00, 0x64, 0xA7, 0xB3, 0xB6, 0xE0, 0x0D    ; 10^18
;;; rt_arr_slot
;;; (version 8.6) the address of an array item with the bounds check (indexing `a[i]`). in: rax = array (0 = empty), rcx = index (negative: counted from the end, -1 is the last item)
;;;   out: rax = address of the item, 0 if the index is out of range
  test rax, rax
  jz as_bad
  mov rdx, qword ptr [rax]
  test rcx, rcx
  jns as_pos
  add rcx, rdx
as_pos:
  cmp rcx, rdx
  jae as_bad
  mov rax, qword ptr [rax + 16]
  lea rax, [rax + rcx*8]
  ret
as_bad:
  xor eax, eax
  ret
;;; rt_arr_slot_nc
;;; (version 8.6) the same without the bounds check (CHECK_BOUNDS = False): only the negative index is turned into a position from the end
  mov rdx, qword ptr [rax]
  test rcx, rcx
  jns an_pos
  add rcx, rdx
an_pos:
  mov rax, qword ptr [rax + 16]
  lea rax, [rax + rcx*8]
  ret
;;; rt_arr_fill
;;; (version 8.6) fills a new array (the length n is set, the items are allocated) from a source array, repeating the source items in a cycle (reshape `n$x`).
;;;   in: rax = the new array, rdx = the source array (its length is above 0 when n is above 0), r8d = 1 if the items are objects (each copy gets one more reference)   out: nothing
  mov rcx, qword ptr [rax]
  test rcx, rcx
  jz af_done
  mov r9, qword ptr [rdx]
  mov rsi, qword ptr [rdx + 16]
  mov rdi, qword ptr [rax + 16]
  xor r10d, r10d
  xor r11d, r11d
af_loop:
  mov rdx, qword ptr [rsi + r11*8]
  mov qword ptr [rdi + r10*8], rdx
  test r8d, r8d
  jz af_next
  test rdx, rdx
  jz af_next
  add qword ptr [rdx - 8], 8
af_next:
  inc r10
  inc r11
  cmp r11, r9
  jb af_same
  xor r11d, r11d
af_same:
  cmp r10, rcx
  jb af_loop
af_done:
  ret
;;; rt_arr_fill1
;;; (version 8.6) fills a new array (the length n is set, the items are allocated) with n copies of one value (reshape `n$x` with a single value x).
;;;   in: rax = the new array, rdx = the value, r8d = 1 if it is an object (the count grows by n: the caller then releases its own reference)   out: nothing
  mov rcx, qword ptr [rax]
  test rcx, rcx
  jz f1_done
  mov rdi, qword ptr [rax + 16]
  test r8d, r8d
  jz f1_go
  test rdx, rdx
  jz f1_go
  lea r9, [rcx*8]
  add qword ptr [rdx - 8], r9
f1_go:
  xor r10d, r10d
f1_loop:
  mov qword ptr [rdi + r10*8], rdx
  inc r10
  cmp r10, rcx
  jb f1_loop
f1_done:
  ret
;;; rt_str_repeat
;;; (version 8.9.5) fills a new string object with n copies of a string (`s * n`, `n * s`). The new object has its length set (length of s times n) and room for the characters.
;;;   in: rax = the new object, rdx = the source object (length above 0), rcx = n (above 0), r8d = bytes of one character (1 for str, 4 for text)   out: nothing (rax is kept)
  mov r9, qword ptr [rdx]
  imul r9, r8
  lea r11, [rdx + 8]
  lea rdi, [rax + 8]
  mov r10, rcx
sr_loop:
  mov rsi, r11
  mov rcx, r9
  rep movsb
  dec r10
  jnz sr_loop
  ret
;;; rt_slice_range
;;; (version 8.10) the range of a string slice `s[lo..hi]` (like Python): negative bounds count from the end, bounds outside the string are cut to it, and an empty range gives count 0.
;;;   in: rax = length of the string, rcx = lo (0 if missing), rdx = hi (the largest int if missing)   out: rcx = start, rax = count of characters
  test rcx, rcx
  jns sl_a1
  add rcx, rax
  jns sl_a1
  xor ecx, ecx
sl_a1:
  cmp rcx, rax
  jle sl_a2
  mov rcx, rax
sl_a2:
  test rdx, rdx
  jns sl_b1
  add rdx, rax
  jns sl_b1
  xor edx, edx
sl_b1:
  cmp rdx, rax
  jle sl_b2
  mov rdx, rax
sl_b2:
  sub rdx, rcx
  jns sl_b3
  xor edx, edx
sl_b3:
  mov rax, rdx
  ret
;;; rt_str_copy
;;; (version 8.10) copies characters of a string into a new string object (slices and `s[i]`). in: rax = the new object (its length is set), rdx = the source object, rcx = index of the first character, r9 = count of characters, r8d = bytes of a character (1 str, 4 text)   out: nothing (rax is kept)
  mov r10, rcx
  imul r10, r8
  lea rsi, [rdx + 8]
  add rsi, r10
  lea rdi, [rax + 8]
  mov rcx, r9
  imul rcx, r8
  rep movsb
  ret
;;; rt_arr_iota
;;; (version 9.0) fills a new int array (the length n is set, the items are allocated) with start, start + 1, ... (the ranges `m..n`, and the index of a slice assignment).
;;;   in: rax = the new array, rdx = start   out: nothing
  mov rcx, qword ptr [rax]
  test rcx, rcx
  jz io_done
  mov rdi, qword ptr [rax + 16]
  xor r10d, r10d
io_loop:
  mov qword ptr [rdi + r10*8], rdx
  inc rdx
  inc r10
  cmp r10, rcx
  jb io_loop
io_done:
  ret
;;; rt_arr_part
;;; (version 9.0) fills a new array (the length n is set, the items are allocated) with n items of a source array from a start position (the slice `a[i..j]`).
;;;   in: rax = the new array, rdx = the source array, rcx = start (the range is inside the source), r8d = 1 if the items are objects (each copy gets one more reference)   out: nothing
  mov r9, qword ptr [rax]
  test r9, r9
  jz ap_done
  mov rsi, qword ptr [rdx + 16]
  lea rsi, [rsi + rcx*8]
  mov rdi, qword ptr [rax + 16]
  xor r10d, r10d
ap_loop:
  mov rdx, qword ptr [rsi + r10*8]
  mov qword ptr [rdi + r10*8], rdx
  test r8d, r8d
  jz ap_next
  test rdx, rdx
  jz ap_next
  add qword ptr [rdx - 8], 8
ap_next:
  inc r10
  cmp r10, r9
  jb ap_loop
ap_done:
  ret
;;; rt_slice_wr
;;; (version 9.0) the range of a slice that is assigned `a[lo..hi] = v`: negative bounds count from the end, a bound outside the array is an error (not cut as when a slice is read).
;;;   in: rax = length of the array, rcx = lo (0 if missing), rdx = hi (ignored if missing), r8d = flags: 1 hi is missing (to the end), 2 hi is included (`...`)
;;;   out: rcx = start, rax = count of items (0 if hi is below lo), r9d = 0 ok / 1 bad
  test r8d, 1
  jz sw_h1
  mov rdx, rax
  jmp sw_lo
sw_h1:
  test r8d, 2
  jz sw_h2
  inc rdx
  jnz sw_h2
  mov rdx, rax
  jmp sw_lo
sw_h2:
  test rdx, rdx
  jns sw_lo
  add rdx, rax
sw_lo:
  test rcx, rcx
  jns sw_l2
  add rcx, rax
sw_l2:
  xor r9d, r9d
  cmp rcx, rax
  ja sw_bad
  cmp rdx, rax
  ja sw_bad
  mov rax, rdx
  sub rax, rcx
  jns sw_done
  xor eax, eax
sw_done:
  ret
sw_bad:
  mov r9d, 1
  ret
;;; rt_arr_gather
;;; (version 9.0) fills a new array (the length n is set, the items are allocated) with the items of a source array that an array of indexes names (`a[idx]`).
;;;   in: rax = the new array (n = the number of indexes), rsi = the array of indexes, rdx = the source array (0 = empty), r8d = 1 if the items are objects (each copy gets one more reference), r9d = 1 to check the indexes
;;;   out: rax = 0 ok / 1 an index is out of range
  mov rcx, qword ptr [rax]
  test rcx, rcx
  jz ag_ok
  mov rdi, qword ptr [rax + 16]
  mov r11, qword ptr [rsi + 16]
  xor r12d, r12d
  xor r13d, r13d
  test rdx, rdx
  jz ag_go
  mov r12, qword ptr [rdx]
  mov r13, qword ptr [rdx + 16]
ag_go:
  xor r10d, r10d
ag_loop:
  mov rax, qword ptr [r11 + r10*8]
  test rax, rax
  jns ag_pos
  add rax, r12
ag_pos:
  test r9d, r9d
  jz ag_nc
  cmp rax, r12
  jae ag_bad
ag_nc:
  mov rdx, qword ptr [r13 + rax*8]
  mov qword ptr [rdi + r10*8], rdx
  test r8d, r8d
  jz ag_next
  test rdx, rdx
  jz ag_next
  add qword ptr [rdx - 8], 8
ag_next:
  inc r10
  cmp r10, rcx
  jb ag_loop
ag_ok:
  xor eax, eax
  ret
ag_bad:
  mov eax, 1
  ret
;;; rt_str_gather
;;; (version 9.0) fills a new string object (the length n is set, n above 0) with the characters of a source string that an array of indexes names (`s[idx]`).
;;;   in: rax = the new object, rsi = the array of indexes, rdx = the source string (0 = empty), r8d = bytes of a character (1 str, 4 text), r9d = 1 to check the indexes
;;;   out: rax = 0 ok / 1 an index is out of range
  mov rcx, qword ptr [rax]
  test rcx, rcx
  jz sg_ok
  lea rdi, [rax + 8]
  mov r11, qword ptr [rsi + 16]
  xor r12d, r12d
  xor r13d, r13d
  test rdx, rdx
  jz sg_go
  mov r12, qword ptr [rdx]
  lea r13, [rdx + 8]
sg_go:
  xor r10d, r10d
sg_loop:
  mov rax, qword ptr [r11 + r10*8]
  test rax, rax
  jns sg_pos
  add rax, r12
sg_pos:
  test r9d, r9d
  jz sg_nc
  cmp rax, r12
  jae sg_bad
sg_nc:
  cmp r8d, 4
  je sg_text
  movzx edx, byte ptr [r13 + rax]
  mov byte ptr [rdi + r10], dl
  jmp sg_next
sg_text:
  mov edx, dword ptr [r13 + rax*4]
  mov dword ptr [rdi + r10*4], edx
sg_next:
  inc r10
  cmp r10, rcx
  jb sg_loop
sg_ok:
  xor eax, eax
  ret
sg_bad:
  mov eax, 1
  ret
;;; rt_arr_put
;;; (version 9.0) stores into the items that an array of indexes names (`a[idx] = v`, and a slice `a[i..j] = v` through an array of its indexes), in the order of the indexes (the last one wins).
;;;   The value is an array of items (one for each index) or one value for all. Objects: the new item gets a reference, the old item is moved to the array `old` (the caller releases that array).
;;;   in: rax = the target array (nobody else holds it), rsi = the array of indexes, rdx = the value (an array if r10d = 1, else one item), r8d = flags: 1 the items are objects, 2 check the indexes,
;;;   r9 = the array `old` for the replaced objects (the same length as the indexes), or 0 if the items are not objects   out: rax = 0 ok / 1 an index is out of range
  test rsi, rsi
  jz pu_ok
  mov rbx, qword ptr [rsi]
  test rbx, rbx
  jz pu_ok
  test rax, rax
  jz pu_bad
  mov r11, qword ptr [rsi + 16]
  mov r12, qword ptr [rax]
  mov r13, qword ptr [rax + 16]
  mov r14, rdx
  xor r15d, r15d
  test r10d, r10d
  jz pu_scalar
  mov r15, qword ptr [rdx + 16]
  jmp pu_go
pu_scalar:
  test r8d, 1
  jz pu_go
  test rdx, rdx
  jz pu_go
  lea rcx, [rbx*8]
  add qword ptr [rdx - 8], rcx
pu_go:
  xor esi, esi
  test r9, r9
  jz pu_noold
  mov rsi, qword ptr [r9 + 16]
pu_noold:
  xor edi, edi
pu_loop:
  mov rax, qword ptr [r11 + rdi*8]
  test rax, rax
  jns pu_pos
  add rax, r12
pu_pos:
  test r8d, 2
  jz pu_nc
  cmp rax, r12
  jae pu_bad
pu_nc:
  mov rdx, r14
  test r10d, r10d
  jz pu_have
  mov rdx, qword ptr [r15 + rdi*8]
  test r8d, 1
  jz pu_have
  test rdx, rdx
  jz pu_have
  add qword ptr [rdx - 8], 8
pu_have:
  test r9, r9
  jz pu_store
  mov rcx, qword ptr [r13 + rax*8]
  mov qword ptr [rsi + rdi*8], rcx
pu_store:
  mov qword ptr [r13 + rax*8], rdx
  inc rdi
  cmp rdi, rbx
  jb pu_loop
pu_ok:
  xor eax, eax
  ret
pu_bad:
  mov eax, 1
  ret
;;; rt_split_word
;;; (version 9.1) the next word of a string (the words are separated by blanks: rt_is_blank).
;;;   in: rsi = the characters, rcx = how many remain, r8 = size of a character (1 or 4)
;;;   out: rax = the first character of the word (0 if there is no more word), rdx = the length of the word, rsi and rcx: after the word
sp_skip:
  test rcx, rcx
  jz sp_none
  cmp r8d, 1
  jne sp_w1
  movzx eax, byte ptr [rsi]
  jmp sp_g1
sp_w1:
  mov eax, dword ptr [rsi]
sp_g1:
  call rt_is_blank
  jne sp_start
  add rsi, r8
  dec rcx
  jmp sp_skip
sp_start:
  mov r10, rsi
  xor edx, edx
sp_word:
  add rsi, r8
  dec rcx
  inc rdx
  test rcx, rcx
  jz sp_end
  cmp r8d, 1
  jne sp_w2
  movzx eax, byte ptr [rsi]
  jmp sp_g2
sp_w2:
  mov eax, dword ptr [rsi]
sp_g2:
  call rt_is_blank
  jne sp_word
sp_end:
  mov rax, r10
  ret
sp_none:
  xor eax, eax
  ret
;;; rt_str_bits_fill
;;; (version 9.3) fills the new string (the length n is set) with the bytes of `a op b`, the bytes of the strings a and b: one of them may have the length 1 (its byte is used for all).
;;;   in: rax = the new string, rsi = the bytes of a, r8 = the length of a, rdx = the bytes of b, r9 = the length of b, ecx = the operation (0 and, 1 or, 2 xor)   out: nothing
  mov r11, qword ptr [rax]
  lea rdi, [rax + 8]
  xor r10d, r10d
sb_loop:
  mov rax, r10
  cmp r8, 1
  jne sb_a
  xor eax, eax
sb_a:
  movzx ebx, byte ptr [rsi + rax]
  mov rax, r10
  cmp r9, 1
  jne sb_b
  xor eax, eax
sb_b:
  movzx eax, byte ptr [rdx + rax]
  cmp ecx, 1
  je sb_or
  jb sb_and
  xor eax, ebx
  jmp sb_store
sb_or:
  or eax, ebx
  jmp sb_store
sb_and:
  and eax, ebx
sb_store:
  mov byte ptr [rdi + r10], al
  inc r10
  cmp r10, r11
  jb sb_loop
  ret
;;; rt_sep_next
;;; (version 9.4) the next piece of a string split at a separator (`s % sep`).
;;;   in: rsi = the characters, rcx = how many remain (not 0 for the empty separator), rdi = the characters of the separator, r9 = its length (0: the piece is one character), r8 = size of a character (1 or 4)
;;;   out: r10 = the first character of the piece, rdx = its length (may be 0), rsi and rcx: after the separator,
;;;        r11 = 1 if a separator ended the piece (more pieces follow), 0 if the piece is the rest of the string
;;;   Plain search from left to right: the separators do not overlap (`'aaa' % 'aa'` is `['', 'a']`, as in Python).
  mov r10, rsi
  xor edx, edx
  test r9, r9
  jnz sn_try
  mov edx, 1
  add rsi, r8
  dec rcx
  xor r11d, r11d
  test rcx, rcx
  setnz r11b
  ret
sn_try:
  cmp rcx, r9
  jb sn_rest
  mov rax, r9
  imul rax, r8
  push rsi
  push rdi
  push rcx
  mov rcx, rax
  repe cmpsb
  pop rcx
  pop rdi
  pop rsi
  je sn_found
  add rsi, r8
  dec rcx
  inc rdx
  jmp sn_try
sn_found:
  mov rax, r9
  imul rax, r8
  add rsi, rax
  sub rcx, r9
  mov r11d, 1
  ret
sn_rest:
  add rdx, rcx
  mov rax, rcx
  imul rax, r8
  add rsi, rax
  xor ecx, ecx
  xor r11d, r11d
  ret
;;; rt_join_len
;;; (version 9.4) the length of the string made by `array % sep`: all the items and the separators between them.
;;;   in: rax = the array of str or text (0 = empty), rdx = the separator (0 = empty), r8 = size of a character (not used)
;;;   out: rax = the length in characters (0 for no items); a length that cannot fit is returned as 2^62 (the caller reports `out of memory`)
  xor ecx, ecx
  test rax, rax
  jz jl_done
  mov r9, [rax]
  test r9, r9
  jz jl_done
  mov r10, [rax + 16]
  xor r11d, r11d
  test rdx, rdx
  jz jl_nosep
  mov r11, [rdx]
jl_nosep:
  mov rax, r9
  dec rax
  imul rax, r11
  jo jl_big
  mov rcx, rax
jl_loop:
  mov rax, [r10]
  add r10, 8
  test rax, rax
  jz jl_next
  add rcx, [rax]
  jo jl_big
jl_next:
  dec r9
  jnz jl_loop
jl_done:
  mov rax, rcx
  ret
jl_big:
  mov rax, 0x4000000000000000
  ret
;;; rt_join_fill
;;; (version 9.4) writes the string of `array % sep` (the length is known from rt_join_len and not 0).
;;;   in: rax = the array (not empty), rdx = the separator (0 = empty), r8 = size of a character (1 or 4), rdi = where to write the characters
  mov r9, [rax]
  mov r10, [rax + 16]
  xor r11d, r11d
  test rdx, rdx
  jz jf_loop
  mov r11, [rdx]
  imul r11, r8
  add rdx, 8
jf_loop:
  mov rsi, [r10]
  add r10, 8
  test rsi, rsi
  jz jf_item_done
  mov rcx, [rsi]
  imul rcx, r8
  add rsi, 8
  rep movsb
jf_item_done:
  dec r9
  jz jf_end
  mov rsi, rdx
  mov rcx, r11
  rep movsb
  jmp jf_loop
jf_end:
  ret
;;; rt_is_blank
;;; (version 10.6) is the character a blank? For a str (r8 = 1): 09..0D and 20; for a text (r8 = 4) also U+0085 U+00A0 U+1680 U+2000..U+200A U+2028 U+2029
;;;   U+202F U+205F U+3000. in: eax = the character, r8 = size of a character (1 or 4)   out: ZF = 1 if it is a blank; no register is changed
  cmp eax, 32
  je ib_yes
  cmp eax, 9
  jb ib_no
  cmp eax, 13
  jbe ib_yes
  cmp r8d, 4
  jne ib_no
  cmp eax, 0x85
  je ib_yes
  cmp eax, 0xA0
  je ib_yes
  cmp eax, 0x1680
  je ib_yes
  cmp eax, 0x2000
  jb ib_no
  cmp eax, 0x200A
  jbe ib_yes
  cmp eax, 0x2028
  je ib_yes
  cmp eax, 0x2029
  je ib_yes
  cmp eax, 0x202F
  je ib_yes
  cmp eax, 0x205F
  je ib_yes
  cmp eax, 0x3000
  je ib_yes
ib_no:
  test r8d, r8d                  ; r8 is 1 or 4: ZF = 0
  ret
ib_yes:
  cmp eax, eax                   ; ZF = 1
  ret
;;; rt_date_cjd
;;; (version 10.8) d@k: a component of a date. in: rax = day number (CJD, the julian day number: 0 is -4713.11.24), rdx = k: 1 year, 2 month, 3 day of month, -3 day of year,
;;;   7 day of week (1 Monday ... 7 Sunday)   out: rax. The owner's dn2ymd, proleptic Gregorian (years -4713 to 9999; before 1582.10.15 the calendar is Julian).
;;;   Another k or a day number out of range: runtime error. Changes rax rcx rdx r8-r11.
  cmp rax, 5373484               ; 9999.12.31 (unsigned: a negative number is above too)
  ja dt_bad
  cmp rdx, 7
  je dt_wday
  cmp rdx, 1
  je dt_ymd
  cmp rdx, 2
  je dt_ymd
  cmp rdx, 3
  je dt_ymd
  cmp rdx, -3
  je dt_ymd
dt_bad:
  call rt_baddate
dt_wday:
  xor edx, edx
  mov ecx, 7
  div rcx
  lea rax, [rdx+1]
  ret
dt_ymd:
  mov r8, rdx                    ; k
  add rax, 1899261               ; 13 * 146097: 5200 years later the same calendar, and all numbers below are positive
  mov r9, rax                    ; dn (shifted)
  dec rax                        ; jdi = dn - 1
  mov r10, rax
  lea rax, [rax*4 - 7468861]
  xor edx, edx
  mov ecx, 146097
  div rcx                        ; alpha
  mov r11, rax
  shr rax, 2
  sub r11, rax
  lea rax, [r10+r11+1526]
dt_b:
  mov r10, rax                   ; b
  imul rax, rax, 20
  sub rax, 2442
  xor edx, edx
  mov ecx, 7305
  div rcx
  mov r11, rax                   ; c
  imul rax, rax, 1461
  shr rax, 2                     ; d
  sub r10, rax                   ; b - d
  imul rax, r10, 10000
  xor edx, edx
  mov ecx, 306001
  div rcx                        ; e
  cmp r8, 3
  jne dt_month
  imul rax, rax, 306001
  xor edx, edx
  mov ecx, 10000
  div rcx
  sub r10, rax
  mov rax, r10                   ; day of month
  ret
dt_month:
  sub rax, 1
  cmp rax, 13
  jb dt_m
  sub rax, 12
dt_m:
  cmp r8, 2
  je dt_ret
  sub r11, 4716
  cmp rax, 2
  ja dt_y
  add r11, 1
dt_y:
  mov rax, r11                   ; year
  cmp r8, 1
  jne dt_doy
  sub rax, 5200                  ; (the shift of the day number)
  ret
dt_doy:
  lea r10, [r11+4715]            ; day of year: dn - ymd2dn(year, 1, 1) + 1 (r10 = year - 1 + 4716, not negative)
  imul r8, r10, 1461
  shr r8, 2
  sub r8, 1095                   ; 1524 - 428 (month 13) - 1 (day 1)
  lea rax, [r11-1]
  xor edx, edx
  mov ecx, 100
  div rcx
  add r8, 2
  sub r8, rax
  shr rax, 2
  add r8, rax
  mov rax, r9
  sub rax, r8
  add rax, 1
dt_ret:
  ret
;;; rt_format_value
;;; fmt $ value (rcx = the format object or 0, rdx = the value, r8d = its kind, r9d = 0 str / 1 text -> rax = a new object or 0): blanks and <texts> at
;;; the start and at the end of the format go to the result (without '<' and '>'), the rest of the format is done by rt_format_core
  test rcx, rcx
  jz rt_format_core
  push rbp
  mov rbp, rsp
  sub rsp, 0x90
  and rsp, -16
  mov [rbp - 8], rcx               ; format
  mov [rbp - 16], rdx              ; value
  mov [rbp - 24], r8               ; kind
  mov [rbp - 32], r9               ; 0 str / 1 text
  mov rdi, [rcx]                   ; n
  xor r10d, r10d                   ; the length of the front part
  xor r11d, r11d                   ; '<' and '>' in it
lead:
  cmp r10, rdi
  jae lead_done
  mov rax, r10
  test r9d, r9d
  jnz wide1
  movzx esi, byte ptr [rcx + rax + 8]
  jmp got1
wide1:
  mov esi, dword ptr [rcx + rax*4 + 8]
got1:
  cmp esi, 32
  je lead_blank
  cmp esi, 0x3C
  jne lead_done
lead_text:
  inc rax
  cmp rax, rdi
  jae lead_done
  test r9d, r9d
  jnz wide2
  movzx esi, byte ptr [rcx + rax + 8]
  jmp got2
wide2:
  mov esi, dword ptr [rcx + rax*4 + 8]
got2:
  cmp esi, 0x3C
  je lead_done
  cmp esi, 0x3E
  jne lead_text
  lea r10, [rax + 1]
  add r11, 2
  jmp lead
lead_blank:
  inc r10
  jmp lead
lead_done:
  xor edx, edx                     ; '<' and '>' in the end part, which starts at rdi
trail:
  cmp rdi, r10
  jbe trail_done
  lea rax, [rdi - 1]
  test r9d, r9d
  jnz wide3
  movzx esi, byte ptr [rcx + rax + 8]
  jmp got3
wide3:
  mov esi, dword ptr [rcx + rax*4 + 8]
got3:
  cmp esi, 32
  je trail_blank
  cmp esi, 0x3E
  jne trail_done
trail_text:
  dec rax
  cmp rax, r10
  jl trail_done
  test r9d, r9d
  jnz wide4
  movzx esi, byte ptr [rcx + rax + 8]
  jmp got4
wide4:
  mov esi, dword ptr [rcx + rax*4 + 8]
got4:
  cmp esi, 0x3E
  je trail_done
  cmp esi, 0x3C
  jne trail_text
  mov rdi, rax
  add rdx, 2
  jmp trail
trail_blank:
  dec rdi
  jmp trail
trail_done:
  mov [rbp - 40], r10              ; front part: fmt[0 : this]
  mov [rbp - 48], rdi              ; end part: fmt[this : n]
  mov [rbp - 104], r11
  mov [rbp - 112], rdx
  mov rax, [rcx]
  sub rax, rdi
  or rax, r10
  jnz parts
  mov rdx, [rbp - 16]              ; no blanks, no texts
  mov rsp, rbp
  pop rbp
  jmp rt_format_core
parts:
  mov rax, rdi
  sub rax, r10
  mov [rbp - 56], rax              ; m: the length of the format between them
  mov qword ptr [rbp - 64], 0      ; that format (0 = empty)
  test rax, rax
  jz call_core
  mov rcx, rax
  test r9d, r9d
  jz inner_size
  shl rcx, 2
inner_size:
  add rcx, 8
  call rt_alloc
  mov [rbp - 64], rax
  mov rcx, [rbp - 56]
  mov [rax], rcx
  lea rdi, [rax + 8]
  mov rsi, [rbp - 40]
  cmp qword ptr [rbp - 32], 0
  je inner_copy
  shl rsi, 2
  shl rcx, 2
inner_copy:
  add rsi, [rbp - 8]
  add rsi, 8
  rep movsb
call_core:
  mov rcx, [rbp - 64]
  mov rdx, [rbp - 16]
  mov r8, [rbp - 24]
  mov r9, [rbp - 32]
  call rt_format_core
  mov [rbp - 72], rax              ; the formatted value (0 = empty)
  mov rax, [rbp - 64]
  call rt_release
  xor eax, eax
  mov rcx, [rbp - 72]
  test rcx, rcx
  jz have_length
  mov rax, [rcx]
have_length:
  mov [rbp - 80], rax              ; its length
  add rax, [rbp - 40]
  sub rax, [rbp - 104]
  mov rcx, [rbp - 8]
  add rax, [rcx]
  sub rax, [rbp - 48]
  sub rax, [rbp - 112]
  mov [rbp - 88], rax              ; all
  mov qword ptr [rbp - 96], 0      ; the result (0 = empty: '<>' $ '')
  test rax, rax
  jz done
  mov rcx, rax
  cmp qword ptr [rbp - 32], 0
  je result_size
  shl rcx, 2
result_size:
  add rcx, 8
  call rt_alloc
  mov [rbp - 96], rax
  mov rcx, [rbp - 88]
  mov [rax], rcx
  lea rdi, [rax + 8]
  mov rax, 0
copya:
  cmp rax, qword ptr [rbp - 40]
  jae copieda
  mov rcx, [rbp - 8]
  mov r9, [rbp - 32]
  test r9d, r9d
  jnz wide5
  movzx esi, byte ptr [rcx + rax + 8]
  jmp got5
wide5:
  mov esi, dword ptr [rcx + rax*4 + 8]
got5:
  inc rax
  cmp esi, 0x3C
  je copya
  cmp esi, 0x3E
  je copya
  test r9d, r9d
  jnz puta
  mov byte ptr [rdi], sil
  inc rdi
  jmp copya
puta:
  mov dword ptr [rdi], esi
  add rdi, 4
  jmp copya
copieda:
  mov rcx, [rbp - 80]
  test rcx, rcx
  jz back
  cmp qword ptr [rbp - 32], 0
  je middle_copy
  shl rcx, 2
middle_copy:
  mov rsi, [rbp - 72]
  add rsi, 8
  rep movsb
back:
  mov rcx, [rbp - 8]
  mov rdx, [rcx]
  mov rax, qword ptr [rbp - 48]
copyb:
  cmp rax, rdx
  jae copiedb
  mov rcx, [rbp - 8]
  mov r9, [rbp - 32]
  test r9d, r9d
  jnz wide6
  movzx esi, byte ptr [rcx + rax + 8]
  jmp got6
wide6:
  mov esi, dword ptr [rcx + rax*4 + 8]
got6:
  inc rax
  cmp esi, 0x3C
  je copyb
  cmp esi, 0x3E
  je copyb
  test r9d, r9d
  jnz putb
  mov byte ptr [rdi], sil
  inc rdi
  jmp copyb
putb:
  mov dword ptr [rdi], esi
  add rdi, 4
  jmp copyb
copiedb:
done:
  mov rax, [rbp - 72]
  call rt_release
  mov rax, [rbp - 96]
  mov rsp, rbp
  pop rbp
  ret
;;; rt_replace
;;; s / a / b (rax = s, rdx = a, rcx = b, r8d = size of a character, 1 or 4; each 0 = empty) -> rax = a new string, 0 = empty. Every a in s, from the left
;;; and without overlap, becomes b. An empty a: split into characters and joined with b (done by the routines of the two operations).
  push rbp
  mov rbp, rsp
  sub rsp, 0x80
  and rsp, -16
  mov [rbp - 8], rax               ; s
  mov [rbp - 16], rdx              ; a
  mov [rbp - 24], rcx              ; b
  mov [rbp - 32], r8               ; size of a character
  test rdx, rdx
  jz empty_a
  cmp qword ptr [rdx], 0
  je empty_a
  mov r9, [rdx]
  imul r9, r8
  mov [rbp - 40], r9               ; bytes of a
  xor r9d, r9d
  test rax, rax
  jz have_s
  mov r9, [rax]
  imul r9, r8
have_s:
  mov [rbp - 48], r9               ; bytes of s
  xor r9d, r9d
  test rcx, rcx
  jz have_b
  mov r9, [rcx]
  imul r9, r8
have_b:
  mov [rbp - 56], r9               ; bytes of b
  xor r10d, r10d                   ; position in s (bytes)
  xor r11d, r11d                   ; matches
count:
  mov rax, [rbp - 48]
  sub rax, r10
  cmp rax, [rbp - 40]
  jl counted
  mov rsi, [rbp - 8]
  lea rsi, [rsi + r10 + 8]
  mov rdi, [rbp - 16]
  add rdi, 8
  mov rcx, [rbp - 40]
  repe cmpsb
  jne count_no
  inc r11
  add r10, [rbp - 40]
  jmp count
count_no:
  add r10, [rbp - 32]
  jmp count
counted:
  mov rax, [rbp - 56]
  sub rax, [rbp - 40]
  imul rax, r11
  add rax, [rbp - 48]              ; bytes of the result
  test rax, rax
  jz empty
  mov rcx, 0x1000000000
  cmp rax, rcx
  ja rt_nomem
  mov [rbp - 64], rax
  lea rcx, [rax + 8]
  call rt_alloc
  mov [rbp - 72], rax
  mov rcx, [rbp - 64]
  xor edx, edx
  cmp qword ptr [rbp - 32], 4
  jne length_done
  shr rcx, 2
length_done:
  mov [rax], rcx
  lea r8, [rax + 8]                ; where to write
  xor r10d, r10d
fill:
  cmp r10, [rbp - 48]
  jae filled
  mov rax, [rbp - 48]
  sub rax, r10
  cmp rax, [rbp - 40]
  jl copy_one
  mov rsi, [rbp - 8]
  lea rsi, [rsi + r10 + 8]
  mov rdi, [rbp - 16]
  add rdi, 8
  mov rcx, [rbp - 40]
  repe cmpsb
  jne copy_one
  mov rcx, [rbp - 56]
  test rcx, rcx
  jz skip_a
  mov rsi, [rbp - 24]
  add rsi, 8
  mov rdi, r8
  rep movsb
  mov r8, rdi
skip_a:
  add r10, [rbp - 40]
  jmp fill
copy_one:
  mov rsi, [rbp - 8]
  lea rsi, [rsi + r10 + 8]
  mov rdi, r8
  mov rcx, [rbp - 32]
  rep movsb
  mov r8, rdi
  add r10, [rbp - 32]
  jmp fill
filled:
  mov rax, [rbp - 72]
  jmp done
empty:
  xor eax, eax
  jmp done
empty_a:
  mov r8, [rbp - 32]
  call rt_split_sep                ; (rax = s, rdx = a)
  mov [rbp - 72], rax
  mov rdx, [rbp - 24]
  mov r8, [rbp - 32]
  call rt_join
  mov [rbp - 64], rax
  mov rax, [rbp - 72]
  call rt_release
  mov rax, [rbp - 64]
done:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_del_range
; delete a[lo..hi): rax = the array (only its owner; 0 = unset), rcx = lo, rdx = hi (0 <= lo, hi <= length), r8d = 1 if the items are objects
  cmp rcx, rdx
  jge dr_ret
  push rbx
  push r12
  push r13
  push r14
  mov rbx, rax
  mov r12, rcx
  mov r13, rdx
  test r8d, r8d
  jz dr_move
  mov r14, r12
dr_rel:
  mov rax, qword ptr [rbx + 16]
  mov rax, qword ptr [rax + r14*8]
  call rt_release
  inc r14
  cmp r14, r13
  jl dr_rel
dr_move:
  push rsi
  push rdi
  mov rax, qword ptr [rbx + 16]
  lea rsi, [rax + r13*8]
  lea rdi, [rax + r12*8]
  mov rcx, qword ptr [rbx]
  sub rcx, r13
  cld
  rep movsq
  pop rdi
  pop rsi
  sub r13, r12
  sub qword ptr [rbx], r13
  pop r14
  pop r13
  pop r12
  pop rbx
dr_ret:
  ret
;;; rt_del_many
; delete a[idx]: rax = the array (only its owner; 0 = unset), rsi = the array of indexes (0 = empty), rdx = an array of zeros as long as a,
; r8d = 1: the items are objects, 2: check the indexes.  out: eax = 1 for a bad index, else 0.
; The items named by the indexes are marked, then the others move down (so the order of the indexes and repeats do not matter)
  push rbx
  push r12
  push r13
  push r14
  push r15
  mov rbx, rax
  mov r12, rdx
  mov r13d, r8d
  xor r9d, r9d
  test rbx, rbx
  jz dm_n
  mov r9, qword ptr [rbx]
dm_n:
  xor r10d, r10d
  test rsi, rsi
  jz dm_mark
  mov r10, qword ptr [rsi]
  mov r11, qword ptr [rsi + 16]
dm_mark:
  test r10, r10
  jz dm_compact
  dec r10
  mov rax, qword ptr [r11 + r10*8]
  test rax, rax
  jns dm_pos
  add rax, r9
dm_pos:
  cmp rax, r9
  jae dm_range
  mov rcx, qword ptr [r12 + 16]
  mov qword ptr [rcx + rax*8], 1
  jmp dm_mark
dm_range:
  test r13d, 2
  jz dm_mark
  mov eax, 1
  jmp dm_out
dm_compact:
  test rbx, rbx
  jz dm_ok
  xor r14d, r14d                 ; the item that is read
  xor r15d, r15d                 ; the place of the next item that stays
dm_loop:
  cmp r14, qword ptr [rbx]
  jae dm_done
  mov rax, qword ptr [rbx + 16]
  mov rax, qword ptr [rax + r14*8]
  mov rcx, qword ptr [r12 + 16]
  cmp qword ptr [rcx + r14*8], 0
  jne dm_drop
  mov rcx, qword ptr [rbx + 16]
  mov qword ptr [rcx + r15*8], rax
  inc r15
  jmp dm_next
dm_drop:
  test r13d, 1
  jz dm_next
  call rt_release
dm_next:
  inc r14
  jmp dm_loop
dm_done:
  mov qword ptr [rbx], r15
dm_ok:
  xor eax, eax
dm_out:
  pop r15
  pop r14
  pop r13
  pop r12
  pop rbx
  ret
