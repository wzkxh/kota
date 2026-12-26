;;; Time and text runtime of Kota (version 6.9). Intel syntax, assembled with Keystone by tools/build_float_rt.py; the bytes are embedded in kota.py.
;;; Same rules as float_rt.asm: position independent, self-contained (no calls, no imports), every register except rbp and rsp may be changed.
;;; The first three routines only compute, on buffers that exist already. The routines from rt_time_us on call Windows (`call qword ptr [rip + Name]`) or
;;; allocate (`call rt_alloc`): rt_time_us, rt_time_text, rt_time_str, rt_date (dates and timestamps: day number and parts; in: rax = CJD or timestamp,
;;; rdx = component code), rt_fill_systemtime, rt_fmt_datetime_text, rt_fmt_datetime_str ('@...' formats).
;;;
;;; rt_utf8_to_text   in: rsi = bytes, rcx = number of bytes, rdi = u32 buffer, rdx = room (code points)   out: rax = code points written
;;;   Decodes UTF-8. A byte that is not part of a valid sequence (a stray continuation byte, a truncated or overlong sequence, a surrogate, above 10FFFF)
;;;   becomes U+DC00 + byte (like Python's surrogateescape), so that rt_text_to_utf8 gives the same byte back.
;;; rt_text_to_utf8   in: rsi = u32 code points, rcx = how many, rdi = byte buffer (4 bytes per code point)   out: rax = number of bytes
;;;   Encodes UTF-8; U+DC80..U+DCFF (made by rt_utf8_to_text) become the single byte 80..FF.
;;; rt_time_format    in: rsi = format (u32 code points), rcx = how many, rdx = SYSTEMTIME, rdi = u32 buffer for 64 code points   out: rax = code points written (<= 64)
;;;   A format code is a letter and a digit: y2 y4 m1 m2 d1 d2 H1 H2 M1 M2 S1 S2 F1 F2 F3 w1 w2 w3 (LANGUAGE.md). Everything else is copied.
;;;   A code that does not fit in the 64 code points ends the result.
;;; rt_utf8_to_text
  xor r8d, r8d                   ; code points written
next_byte:
  test rcx, rcx
  jz done
  cmp r8, rdx
  jae done
  movzx eax, byte ptr [rsi]
  mov r11d, 1                    ; bytes used
  cmp eax, 0x80
  jb store
  cmp eax, 0xC2
  jb bad
  cmp eax, 0xE0
  jb two
  cmp eax, 0xF0
  jb three
  cmp eax, 0xF5
  jb four
  jmp bad
two:
  cmp rcx, 2
  jb bad
  and eax, 0x1F
  movzx r9d, byte ptr [rsi + 1]
  mov r10d, r9d
  and r10d, 0xC0
  cmp r10d, 0x80
  jne bad_restore
  and r9d, 0x3F
  shl eax, 6
  or eax, r9d
  mov r11d, 2
  jmp store
three:
  cmp rcx, 3
  jb bad
  and eax, 0x0F
  movzx r9d, byte ptr [rsi + 1]
  mov r10d, r9d
  and r10d, 0xC0
  cmp r10d, 0x80
  jne bad_restore
  and r9d, 0x3F
  shl eax, 6
  or eax, r9d
  movzx r9d, byte ptr [rsi + 2]
  mov r10d, r9d
  and r10d, 0xC0
  cmp r10d, 0x80
  jne bad_restore
  and r9d, 0x3F
  shl eax, 6
  or eax, r9d
  cmp eax, 0x800                 ; shorter forms are not allowed
  jb bad_restore
  cmp eax, 0xD800                ; no surrogates
  jb three_ok
  cmp eax, 0xE000
  jb bad_restore
three_ok:
  mov r11d, 3
  jmp store
four:
  cmp rcx, 4
  jb bad
  and eax, 0x07
  movzx r9d, byte ptr [rsi + 1]
  mov r10d, r9d
  and r10d, 0xC0
  cmp r10d, 0x80
  jne bad_restore
  and r9d, 0x3F
  shl eax, 6
  or eax, r9d
  movzx r9d, byte ptr [rsi + 2]
  mov r10d, r9d
  and r10d, 0xC0
  cmp r10d, 0x80
  jne bad_restore
  and r9d, 0x3F
  shl eax, 6
  or eax, r9d
  movzx r9d, byte ptr [rsi + 3]
  mov r10d, r9d
  and r10d, 0xC0
  cmp r10d, 0x80
  jne bad_restore
  and r9d, 0x3F
  shl eax, 6
  or eax, r9d
  cmp eax, 0x10000
  jb bad_restore
  cmp eax, 0x110000
  jae bad_restore
  mov r11d, 4
  jmp store
bad_restore:
bad:
  movzx eax, byte ptr [rsi]
  add eax, 0xDC00
  mov r11d, 1
store:
  mov dword ptr [rdi + r8 * 4], eax
  inc r8
  add rsi, r11
  sub rcx, r11
  jmp next_byte
done:
  mov rax, r8
  ret
;;; rt_text_to_utf8
  mov r8, rdi                    ; start of the output
next_cp:
  test rcx, rcx
  jz done
  mov eax, dword ptr [rsi]
  add rsi, 4
  dec rcx
  cmp eax, 0x80
  jb one
  cmp eax, 0x800
  jb two
  cmp eax, 0x10000
  jb three
  mov r9d, eax                   ; four bytes
  shr r9d, 18
  or r9d, 0xF0
  mov byte ptr [rdi], r9b
  mov r9d, eax
  shr r9d, 12
  and r9d, 0x3F
  or r9d, 0x80
  mov byte ptr [rdi + 1], r9b
  mov r9d, eax
  shr r9d, 6
  and r9d, 0x3F
  or r9d, 0x80
  mov byte ptr [rdi + 2], r9b
  and eax, 0x3F
  or eax, 0x80
  mov byte ptr [rdi + 3], al
  add rdi, 4
  jmp next_cp
three:
  cmp eax, 0xDC80                ; an escaped byte
  jb three_normal
  cmp eax, 0xDCFF
  ja three_normal
  mov byte ptr [rdi], al         ; the low byte of DC80..DCFF is the original byte
  inc rdi
  jmp next_cp
three_normal:
  mov r9d, eax
  shr r9d, 12
  or r9d, 0xE0
  mov byte ptr [rdi], r9b
  mov r9d, eax
  shr r9d, 6
  and r9d, 0x3F
  or r9d, 0x80
  mov byte ptr [rdi + 1], r9b
  and eax, 0x3F
  or eax, 0x80
  mov byte ptr [rdi + 2], al
  add rdi, 3
  jmp next_cp
two:
  mov r9d, eax
  shr r9d, 6
  or r9d, 0xC0
  mov byte ptr [rdi], r9b
  and eax, 0x3F
  or eax, 0x80
  mov byte ptr [rdi + 1], al
  add rdi, 2
  jmp next_cp
one:
  mov byte ptr [rdi], al
  inc rdi
  jmp next_cp
done:
  mov rax, rdi
  sub rax, r8
  ret
;;; rt_time_format
  mov r12, rdx                   ; SYSTEMTIME: year 0, month 2, weekday 4 (0 = Sunday), day 6, hour 8, minute 10, second 12, milliseconds 14
  xor r8d, r8d                   ; code points written
next_cp:
  test rcx, rcx
  jz done
  cmp r8, 64
  jae done
  mov eax, dword ptr [rsi]
  cmp eax, 0x3E                  ; '>' is never printed
  je skip
  cmp eax, 0x3C                  ; '<': a text up to '>', no codes in it
  jne code
text:
  add rsi, 4
  dec rcx
  jz done
  mov eax, dword ptr [rsi]
  cmp eax, 0x3E
  je skip
  cmp r8, 64
  jae done
  mov dword ptr [rdi + r8 * 4], eax
  inc r8
  jmp text
skip:
  add rsi, 4
  dec rcx
  jmp next_cp
code:
  cmp rcx, 2
  jb literal
  mov r9d, dword ptr [rsi + 4]   ; the character after the letter must be a digit 1..4
  sub r9d, 0x31
  cmp r9d, 3
  ja literal                     ; (below '1' wraps around to a big number)
  cmp eax, 0x79                  ; 'y'
  je code_y
  cmp eax, 0x6D                  ; 'm'
  je code_m
  cmp eax, 0x64                  ; 'd'
  je code_d
  cmp eax, 0x48                  ; 'H'
  je code_h
  cmp eax, 0x4D                  ; 'M'
  je code_minute
  cmp eax, 0x53                  ; 'S'
  je code_s
  cmp eax, 0x46                  ; 'F'
  je code_f
  cmp eax, 0x77                  ; 'w'
  je code_w
literal:
  mov dword ptr [rdi + r8 * 4], eax
  inc r8
  add rsi, 4
  dec rcx
  jmp next_cp
code_y:
  cmp r9d, 1
  je y2
  cmp r9d, 3
  jne literal
  movsx r10d, word ptr [r12]     ; y4 (the year of a date may be negative: -4712 ...)
  mov r11d, 4
  test r10d, r10d
  jns number
  neg r10d
  cmp r8, 59
  ja done                        ; sign and four digits do not fit
  mov dword ptr [rdi + r8 * 4], 0x5F   ; '_', as in the literals
  inc r8
  jmp number
y2:
  movsx eax, word ptr [r12]
  test eax, eax
  jns y2_digits
  neg eax
y2_digits:
  xor edx, edx
  mov r10d, 100
  div r10d
  mov r10d, edx
  mov r11d, 2
  jmp number
code_m:
  movzx r10d, word ptr [r12 + 2]
  jmp one_or_two
code_d:
  movzx r10d, word ptr [r12 + 6]
  jmp one_or_two
code_h:
  movzx r10d, word ptr [r12 + 8]
  jmp one_or_two
code_minute:
  movzx r10d, word ptr [r12 + 10]
  jmp one_or_two
code_s:
  movzx r10d, word ptr [r12 + 12]
one_or_two:                      ; r9d = 0 (no leading zero) or 1 (two digits); other digits are not codes
  cmp r9d, 1
  ja literal
  lea r11d, [r9 + 1]
  jmp number
code_f:
  cmp r9d, 2
  ja literal
  movzx eax, word ptr [r12 + 14]
  xor edx, edx
  mov r10d, 100                  ; F1: milliseconds / 100
  cmp r9d, 0
  je f_divide
  mov r10d, 10                   ; F2: milliseconds / 10
  cmp r9d, 1
  je f_divide
  mov r10d, eax                  ; F3: milliseconds
  lea r11d, [r9 + 1]
  jmp number
f_divide:
  div r10d
  mov r10d, eax
  lea r11d, [r9 + 1]
  jmp number
code_w:
  cmp r9d, 2
  ja literal
  movzx eax, word ptr [r12 + 4]
  test eax, eax
  jnz weekday_ok
  mov eax, 7                     ; Sunday is 7
weekday_ok:
  cmp r9d, 0
  jne weekday_name
  mov r10d, eax                  ; w1: 1..7
  mov r11d, 1
  jmp number
weekday_name:                    ; w2: Mo Tu We Th Fr Sa Su    w3: Mon Tue Wed Thu Fri Sat Sun
  dec eax
  lea eax, [rax + rax * 2]       ; 3 bytes per name
  mov r10d, eax
  mov r13d, r9d
  inc r13d                       ; number of letters: 2 or 3
  mov eax, r8d
  add eax, r13d
  cmp eax, 64
  ja done
  lea rax, [rip + names]
  add rax, r10
  xor edx, edx
copy_name:
  movzx r10d, byte ptr [rax + rdx]
  mov dword ptr [rdi + r8 * 4], r10d
  inc r8
  inc rdx
  cmp edx, r13d
  jb copy_name
  add rsi, 8
  sub rcx, 2
  jmp next_cp
number:                          ; r10d = value (0..9999), r11d = least number of digits (zeros in front)
  mov r13d, r11d
  cmp r10d, 10
  jb width_1
  cmp r13d, 2
  jae width_1
  mov r13d, 2
width_1:
  cmp r10d, 100
  jb width_2
  cmp r13d, 3
  jae width_2
  mov r13d, 3
width_2:
  cmp r10d, 1000
  jb width_3
  cmp r13d, 4
  jae width_3
  mov r13d, 4
width_3:
  mov eax, r8d
  add eax, r13d
  cmp eax, 64
  ja done                        ; does not fit
  mov eax, r10d
  mov r11, r8
  shl r11, 2
  add r11, rdi                   ; where the first digit goes
  mov r10d, 10
  mov r9d, r13d
digit:                           ; the digits are made from the end
  xor edx, edx
  div r10d
  add edx, 0x30
  mov dword ptr [r11 + r9 * 4 - 4], edx
  dec r9d
  jnz digit
  add r8, r13
  add rsi, 8
  sub rcx, 2
  jmp next_cp
done:
  mov rax, r8
  ret
names:
  db 0x4D, 0x6F, 0x6E, 0x54, 0x75, 0x65, 0x57, 0x65, 0x64, 0x54, 0x68, 0x75, 0x46, 0x72, 0x69, 0x53, 0x61, 0x74, 0x53, 0x75, 0x6E
;;; rt_time_us
  push rbp
  mov rbp, rsp
  sub rsp, 0x30
  and rsp, -16
  lea rcx, [rsp + 0x20]
  call qword ptr [rip + GetSystemTimePreciseAsFileTime]
  mov rax, [rsp + 0x20]            ; FILETIME: 100 ns since 1601.01.01
  mov ecx, 10
  xor edx, edx
  div rcx                          ; microseconds since 1601
  mov rcx, 211845110400000000      ; TS_1601: the timestamp of 1601.01.01
  add rax, rcx
  mov rsp, rbp
  pop rbp
  ret
;;; rt_time_text
  push rbp
  mov rbp, rsp
  sub rsp, 0x160                   ; SYSTEMTIME at rsp+0x20, 64 code points of result at rsp+0x30
  and rsp, -16
  mov [rbp - 8], rax               ; the format
  lea rcx, [rsp + 0x20]
  call qword ptr [rip + GetLocalTime]
  mov rax, [rbp - 8]
  xor ecx, ecx                     ; no format
  test rax, rax
  jz skip
  mov rcx, [rax]                   ; number of code points
  lea rsi, [rax + 8]
skip:
  lea rdx, [rsp + 0x20]
  lea rdi, [rsp + 0x30]
  call rt_time_format              ; rax = number of code points
  test rax, rax
  jz empty
  mov [rbp - 16], rax
  mov rcx, rax
  shl rcx, 2
  add rcx, 8
  call rt_alloc
  mov rcx, [rbp - 16]
  mov [rax], rcx                   ; length
  lea rsi, [rsp + 0x30]
  lea rdi, [rax + 8]
  rep movsd dword ptr [rdi], dword ptr [rsi]
  jmp end
empty:
  xor eax, eax
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_time_str
  push rbp
  mov rbp, rsp
  sub rsp, 0x460                   ; SYSTEMTIME rsp+0x20, format as text rsp+0x30 (512 bytes), result as text rsp+0x230 (256), UTF-8 result rsp+0x330 (256)
  and rsp, -16
  mov [rbp - 8], rax               ; the format
  lea rcx, [rsp + 0x20]
  call qword ptr [rip + GetLocalTime]
  mov rax, [rbp - 8]
  xor ecx, ecx                     ; no format
  test rax, rax
  jz skip
  mov rcx, [rax]                   ; number of bytes
  lea rsi, [rax + 8]
  lea rdi, [rsp + 0x30]
  mov edx, 128                     ; at most 128 code points of the format: enough for 64 result characters
  call rt_utf8_to_text             ; rax = number of code points
  mov rcx, rax
skip:
  lea rsi, [rsp + 0x30]            ; the format as text
  lea rdx, [rsp + 0x20]            ; SYSTEMTIME
  lea rdi, [rsp + 0x230]           ; the result as text
  call rt_time_format              ; rax = number of code points
  test rax, rax
  jz empty
  mov rcx, rax
  lea rsi, [rsp + 0x230]
  lea rdi, [rsp + 0x330]           ; the result as UTF-8
  call rt_text_to_utf8             ; rax = number of bytes
  mov [rbp - 16], rax
  lea rcx, [rax + 8]
  call rt_alloc
  mov rcx, [rbp - 16]
  mov [rax], rcx                   ; length
  lea rsi, [rsp + 0x330]
  lea rdi, [rax + 8]
  rep movsb
  jmp end
empty:
  xor eax, eax
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_date
  mov rcx, 12622780800000000       ; TS_MIN: a number in TS_MIN ... TS_MAX is a timestamp,
  mov r8, rax
  sub r8, rcx
  mov rcx, 464269103999999999      ; TS_MAX - TS_MIN
  cmp r8, rcx
  jbe ts
  jmp rt_date_cjd                  ; else it must be a date (0 ... 5_373_484: rt_date_cjd checks)
ts:
  mov r9, rdx                      ; the code
  mov rcx, 86400000000             ; US_PER_DAY
  xor edx, edx
  div rcx                          ; rax = days since TS 0, rdx = microseconds of the day
  mov r8, rdx
  cmp r9, -6
  je daysecs
  cmp r9, 4
  je hour
  cmp r9, 5
  je minute
  cmp r9, 6
  je second
  sub rax, 146097                  ; -> CJD
  mov rdx, r9
  jmp rt_date_cjd
daysecs:
  mov rax, r8
  mov ecx, 1000000
  xor edx, edx
  div rcx
  ret
hour:
  mov rax, r8
  mov rcx, 3600000000
  xor edx, edx
  div rcx
  ret
minute:
  mov rax, r8
  mov ecx, 60000000
  xor edx, edx
  div rcx                          ; minutes of the day
  mov ecx, 60
  xor edx, edx
  div rcx
  mov rax, rdx
  ret
second:
  mov rax, r8
  mov ecx, 1000000
  xor edx, edx
  div rcx                          ; seconds of the day
  mov ecx, 60
  xor edx, edx
  div rcx
  mov rax, rdx
  ret
;;; rt_fill_systemtime
  push rbp
  mov rbp, rsp
  sub rsp, 0x40
  and rsp, -16
  mov [rbp - 8], rdi
  xor ecx, ecx
  mov [rdi], rcx
  mov [rdi + 8], rcx
  mov rcx, 12622780800000000       ; TS_MIN
  mov rdx, rax
  sub rdx, rcx
  mov rcx, 464269103999999999      ; TS_MAX - TS_MIN
  cmp rdx, rcx
  jbe ts
  mov [rbp - 16], rax              ; a date (CJD)
  jmp ymd
ts:
  mov rcx, 86400000000
  xor edx, edx
  div rcx
  sub rax, 146097                  ; -> CJD
  mov [rbp - 16], rax
  mov rax, rdx                     ; microseconds of the day
  mov ecx, 1000
  xor edx, edx
  div rcx                          ; milliseconds of the day
  mov ecx, 1000
  xor edx, edx
  div rcx                          ; rax = seconds of the day, rdx = milliseconds
  mov rdi, [rbp - 8]
  mov [rdi + 14], dx               ; wMilliseconds
  mov ecx, 60
  xor edx, edx
  div rcx                          ; rax = minutes of the day, rdx = seconds
  mov [rdi + 12], dx               ; wSecond
  mov ecx, 60
  xor edx, edx
  div rcx                          ; rax = hour, rdx = minute
  mov [rdi + 10], dx               ; wMinute
  mov [rdi + 8], ax                ; wHour
ymd:
  mov rax, [rbp - 16]
  mov edx, 1                       ; year
  call rt_date_cjd
  mov rdi, [rbp - 8]
  mov [rdi], ax
  mov rax, [rbp - 16]
  mov edx, 2                       ; month
  call rt_date_cjd
  mov rdi, [rbp - 8]
  mov [rdi + 2], ax
  mov rax, [rbp - 16]
  mov edx, 7                       ; weekday 1 (Monday) .. 7 (Sunday)
  call rt_date_cjd
  cmp eax, 7
  jne wd
  xor eax, eax                     ; Sunday is 0 in SYSTEMTIME
wd:
  mov rdi, [rbp - 8]
  mov [rdi + 4], ax
  mov rax, [rbp - 16]
  mov edx, 3                       ; day
  call rt_date_cjd
  mov rdi, [rbp - 8]
  mov [rdi + 6], ax
  mov rsp, rbp
  pop rbp
  ret
;;; rt_fmt_datetime_text
  push rbp
  mov rbp, rsp
  sub rsp, 0x1a0
  and rsp, -16
  mov [rbp - 8], rcx               ; the format (a text that starts with '@')
  mov rax, rdx                     ; the value
  mov [rbp - 24], rdx
  lea rdi, [rsp + 0x20]
  call rt_fill_systemtime
  mov rax, [rbp - 8]
  mov rcx, [rax]
  dec rcx                          ; without the '@'
  jz default
  lea rsi, [rax + 12]
format:
  lea rdx, [rsp + 0x20]
  lea rdi, [rsp + 0x30]
  call rt_time_format              ; rax = number of code points
  test rax, rax
  jz empty
  mov [rbp - 16], rax
  mov rcx, rax
  shl rcx, 2
  add rcx, 8
  call rt_alloc
  mov rcx, [rbp - 16]
  mov [rax], rcx
  lea rsi, [rsp + 0x30]
  lea rdi, [rax + 8]
  rep movsd dword ptr [rdi], dword ptr [rsi]
  jmp end
empty:
  xor eax, eax
end:
  mov rsp, rbp
  pop rbp
  ret
default:                           ; a bare '@': y4.m2.d2, for a timestamp y4.m2.d2 H2:M2:S2
  mov dword ptr [rsp + 0x140], 0x79
  mov dword ptr [rsp + 0x144], 0x34
  mov dword ptr [rsp + 0x148], 0x2e
  mov dword ptr [rsp + 0x14c], 0x6d
  mov dword ptr [rsp + 0x150], 0x32
  mov dword ptr [rsp + 0x154], 0x2e
  mov dword ptr [rsp + 0x158], 0x64
  mov dword ptr [rsp + 0x15c], 0x32
  mov dword ptr [rsp + 0x160], 0x20
  mov dword ptr [rsp + 0x164], 0x48
  mov dword ptr [rsp + 0x168], 0x32
  mov dword ptr [rsp + 0x16c], 0x3a
  mov dword ptr [rsp + 0x170], 0x4d
  mov dword ptr [rsp + 0x174], 0x32
  mov dword ptr [rsp + 0x178], 0x3a
  mov dword ptr [rsp + 0x17c], 0x53
  mov dword ptr [rsp + 0x180], 0x32
  lea rsi, [rsp + 0x140]
  mov ecx, 8                       ; the date only
  mov rax, 12622780800000000      ; TS_MIN
  cmp [rbp - 24], rax
  jb format
  mov ecx, 17
  jmp format

;;; rt_fmt_datetime_str
  push rbp
  mov rbp, rsp
  sub rsp, 0x460
  and rsp, -16
  mov [rbp - 8], rcx               ; the format (a str that starts with '@')
  mov rax, rdx
  mov [rbp - 24], rdx              ; the value
  lea rdi, [rsp + 0x20]
  call rt_fill_systemtime
  mov rax, [rbp - 8]
  mov rcx, [rax]
  dec rcx                          ; without the '@'
  jz default
  lea rsi, [rax + 9]
  lea rdi, [rsp + 0x30]
  mov edx, 128
  call rt_utf8_to_text             ; rax = number of code points
  mov rcx, rax
format:
  lea rsi, [rsp + 0x30]
  lea rdx, [rsp + 0x20]
  lea rdi, [rsp + 0x230]
  call rt_time_format
  test rax, rax
  jz empty
  mov rcx, rax
  lea rsi, [rsp + 0x230]
  lea rdi, [rsp + 0x330]
  call rt_text_to_utf8             ; rax = number of bytes
  mov [rbp - 16], rax
  lea rcx, [rax + 8]
  call rt_alloc
  mov rcx, [rbp - 16]
  mov [rax], rcx
  lea rsi, [rsp + 0x330]
  lea rdi, [rax + 8]
  rep movsb
  jmp end
empty:
  xor eax, eax
end:
  mov rsp, rbp
  pop rbp
  ret
default:                           ; a bare '@': y4.m2.d2, for a timestamp y4.m2.d2 H2:M2:S2
  mov dword ptr [rsp + 0x30], 0x79
  mov dword ptr [rsp + 0x34], 0x34
  mov dword ptr [rsp + 0x38], 0x2e
  mov dword ptr [rsp + 0x3c], 0x6d
  mov dword ptr [rsp + 0x40], 0x32
  mov dword ptr [rsp + 0x44], 0x2e
  mov dword ptr [rsp + 0x48], 0x64
  mov dword ptr [rsp + 0x4c], 0x32
  mov dword ptr [rsp + 0x50], 0x20
  mov dword ptr [rsp + 0x54], 0x48
  mov dword ptr [rsp + 0x58], 0x32
  mov dword ptr [rsp + 0x5c], 0x3a
  mov dword ptr [rsp + 0x60], 0x4d
  mov dword ptr [rsp + 0x64], 0x32
  mov dword ptr [rsp + 0x68], 0x3a
  mov dword ptr [rsp + 0x6c], 0x53
  mov dword ptr [rsp + 0x70], 0x32
  mov ecx, 8                       ; the date only
  mov rax, 12622780800000000      ; TS_MIN
  cmp [rbp - 24], rax
  jb format
  mov ecx, 17
  jmp format

;;; rt_tz_minutes
  push rbp
  mov rbp, rsp
  sub rsp, 0x40
  and rsp, -16
  lea rcx, [rsp + 0x20]
  call qword ptr [rip + GetSystemTimePreciseAsFileTime]
  lea rcx, [rsp + 0x20]            ; the time in UTC
  lea rdx, [rsp + 0x28]            ; the same time as local time
  call qword ptr [rip + FileTimeToLocalFileTime]
  mov rax, [rsp + 0x28]
  sub rax, [rsp + 0x20]            ; the difference in 100 ns, signed
  cqo
  mov rcx, 600000000               ; 60 * 10_000_000: 100 ns in a minute
  idiv rcx                         ; signed minutes: +120, +180, -300 ...
  mov rsp, rbp
  pop rbp
  ret
