;;; File and directory runtime of Kota (version 104). Intel syntax, assembled with Keystone by tools/build_float_rt.py; the bytes are embedded in kota.py.
;;; Position independent. `call rt_x` is a call of another routine of the runtime, `call qword ptr [rip + Name]` a call of a Windows function (the
;;; displacement is put in by kota.py). Every routine has its own frame (the Windows x64 convention: 32 bytes of shadow space at rsp, rsp 16-aligned).
;;; (GetProcessHeap: the routines here ask Windows for the heap, the rest of the runtime reads the handle that the program saved at its start.
;;;  The handle is the same; it is left as it is, no fix is needed.)
;;; A file name is a text object: [rax] = number of code points, then one u32 per code point.
;;;
;;; rt_to_utf16   in: rax = text, rdi = buffer (2004 bytes: 1000 UTF-16 units and the 0)   out: eax = 1 (ok), 0 (empty name, more than 1000 code points)
;;;   rdi is left at the terminating 0 (rt_dir_open appends `\*` there).
;;; rt_create     in: rax = text, rdx = access, r8 = disposition   out: rax = Windows handle, -1 (bad name or failure)
;;; rt_path_attrs in: rax = text   out: rax = the file attributes (GetFileAttributesW), -1 (bad name or no such file)
;;; rt_file_exists, rt_is_file, rt_is_dir          (\80, \81, \82)  in: rax = text   out: rax = 1 / 0
;;; rt_file_size  (\83)  in: rax = text   out: rax = size in bytes, -1 (no such file, a directory, a bad name)
;;; rt_file_mdate (\84)  in: rax = text   out: rax = timestamp of the last write (local time, with the daylight saving of its date), -1
;;; rt_make_single_dir, rt_remove_dir, rt_delete_file (\86, \87, \88)  in: rax = text   out: rax = 1 (done) / 0
;;; rt_rename_file (\89) in: rax = old name, rdx = new name   out: rax = 1 / 0 (MoveFileW: fails if the new name exists)
;;; rt_utf16_to_str  in: rsi = zero-terminated UTF-16   out: rax = a new str (UTF-8; surrogate pairs too), 0 if it is empty
;;; rt_getenv     (\6, only for the library functions)  in: rax = text (the name)   out: rax = the value as a new str, 0 (no such variable, or empty)
;;;   (GetEnvironmentVariableW: the name is case-insensitive on Windows)
;;; rt_dir_open   (\4, only for the library functions)  in: rax = text (a directory)   out: rax = a search (a block of the heap) or 0
;;; rt_dir_next   (\5, only for the library functions)  in: rax = a search   out: rax = the next name (a new str, UTF-8), without "." and "..";
;;;   0 after the last name: then the search is closed and its block is freed (an unfinished search is not freed: the caller reads to the end).
;;; rt_to_utf16
  test rax, rax
  jz bad
  mov rcx, [rax]
  test rcx, rcx
  jz bad
  cmp rcx, 1000
  ja bad
  lea rsi, [rax + 8]
  lea r8, [rdi + 0x7d0]
next:
  cmp rdi, r8
  ja bad
  mov eax, [rsi]
  add rsi, 4
  cmp eax, 0x10000
  jb one
  sub eax, 0x10000                ; a code point above FFFF: a surrogate pair
  mov edx, eax
  shr eax, 10
  add eax, 0xd800
  mov [rdi], ax
  add rdi, 2
  and edx, 0x3ff
  add edx, 0xdc00
  mov [rdi], dx
  add rdi, 2
  jmp step
one:
  mov [rdi], ax
  add rdi, 2
step:
  dec rcx
  jnz next
  xor eax, eax
  mov [rdi], ax
  mov eax, 1
  ret
bad:
  xor eax, eax
  ret
;;; rt_create
  push rbp
  mov rbp, rsp
  sub rsp, 0x880
  and rsp, -16
  mov [rbp - 8], rdx
  mov [rbp - 16], r8
  lea rdi, [rsp + 0x40]
  call rt_to_utf16
  test eax, eax
  jz bad
  lea rcx, [rsp + 0x40]
  mov rdx, [rbp - 8]               ; access
  mov r8d, 3                       ; FILE_SHARE_READ | FILE_SHARE_WRITE
  xor r9d, r9d
  mov rax, [rbp - 16]
  mov [rsp + 0x20], rax            ; disposition
  mov qword ptr [rsp + 0x28], 0x80 ; FILE_ATTRIBUTE_NORMAL
  mov qword ptr [rsp + 0x30], 0
  call qword ptr [rip + CreateFileW]
  jmp end
bad:
  mov rax, -1
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_path_attrs
  push rbp
  mov rbp, rsp
  sub rsp, 0x880
  and rsp, -16
  lea rdi, [rsp + 0x40]
  call rt_to_utf16
  test eax, eax
  jz bad
  lea rcx, [rsp + 0x40]
  call qword ptr [rip + GetFileAttributesW]
  cmp eax, -1
  je bad
  mov eax, eax                     ; zero-extended: 0xFFFFFFFF cannot be a result
  jmp end
bad:
  mov rax, -1
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_file_exists
  call rt_path_attrs
  cmp rax, -1
  setne al
  movzx eax, al
  ret
;;; rt_is_file
  call rt_path_attrs
  cmp rax, -1
  je no
  test al, 0x10                    ; FILE_ATTRIBUTE_DIRECTORY
  sete al
  movzx eax, al
  ret
no:
  xor eax, eax
  ret
;;; rt_is_dir
  call rt_path_attrs
  cmp rax, -1
  je no
  test al, 0x10
  setne al
  movzx eax, al
  ret
no:
  xor eax, eax
  ret
;;; rt_file_size
  push rbp
  mov rbp, rsp
  sub rsp, 0x880
  and rsp, -16
  lea rdi, [rsp + 0x40]
  call rt_to_utf16
  test eax, eax
  jz bad
  lea rcx, [rsp + 0x40]
  xor edx, edx                     ; GetFileExInfoStandard
  lea r8, [rsp + 0x830]            ; WIN32_FILE_ATTRIBUTE_DATA: attributes, 3 FILETIMEs, size high (28), size low (32)
  call qword ptr [rip + GetFileAttributesExW]
  test eax, eax
  jz bad
  test dword ptr [rsp + 0x830], 0x10
  jnz bad                          ; a directory has no size
  mov eax, [rsp + 0x84c]
  shl rax, 32
  mov ecx, [rsp + 0x850]
  or rax, rcx
  jmp end
bad:
  mov rax, -1
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_file_mdate
  push rbp
  mov rbp, rsp
  sub rsp, 0x880
  and rsp, -16
  lea rdi, [rsp + 0x40]
  call rt_to_utf16
  test eax, eax
  jz bad
  lea rcx, [rsp + 0x40]
  xor edx, edx
  lea r8, [rsp + 0x830]
  call qword ptr [rip + GetFileAttributesExW]
  test eax, eax
  jz bad
  mov rax, [rsp + 0x844]           ; ftLastWriteTime (offset 20), in 100 ns, UTC
  mov [rsp + 0x858], rax
  lea rcx, [rsp + 0x858]
  lea rdx, [rsp + 0x20]            ; SYSTEMTIME in UTC
  call qword ptr [rip + FileTimeToSystemTime]
  test eax, eax
  jz bad
  xor ecx, ecx                     ; the current time zone, with the rule of that date
  lea rdx, [rsp + 0x20]
  lea r8, [rsp + 0x30]             ; SYSTEMTIME, local
  call qword ptr [rip + SystemTimeToTzSpecificLocalTime]
  test eax, eax
  jz bad
  lea rcx, [rsp + 0x30]
  lea rdx, [rsp + 0x860]
  call qword ptr [rip + SystemTimeToFileTime]
  test eax, eax
  jz bad
  mov rax, [rsp + 0x858]
  xor edx, edx
  mov ecx, 10000
  div rcx                          ; rdx = what SYSTEMTIME (milliseconds) has lost
  mov rax, [rsp + 0x860]
  add rax, rdx
  mov ecx, 10
  xor edx, edx
  div rcx                          ; microseconds since 1601
  mov rcx, 211845110400000000      ; TS_1601
  add rax, rcx
  jmp end
bad:
  mov rax, -1
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_make_single_dir
  push rbp
  mov rbp, rsp
  sub rsp, 0x880
  and rsp, -16
  lea rdi, [rsp + 0x40]
  call rt_to_utf16
  test eax, eax
  jz bad
  lea rcx, [rsp + 0x40]
  xor edx, edx                     ; no security attributes
  call qword ptr [rip + CreateDirectoryW]
  test eax, eax
  setne al
  movzx eax, al
  jmp end
bad:
  xor eax, eax
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_remove_dir
  push rbp
  mov rbp, rsp
  sub rsp, 0x880
  and rsp, -16
  lea rdi, [rsp + 0x40]
  call rt_to_utf16
  test eax, eax
  jz bad
  lea rcx, [rsp + 0x40]
  call qword ptr [rip + RemoveDirectoryW]
  test eax, eax
  setne al
  movzx eax, al
  jmp end
bad:
  xor eax, eax
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_delete_file
  push rbp
  mov rbp, rsp
  sub rsp, 0x880
  and rsp, -16
  lea rdi, [rsp + 0x40]
  call rt_to_utf16
  test eax, eax
  jz bad
  lea rcx, [rsp + 0x40]
  call qword ptr [rip + DeleteFileW]
  test eax, eax
  setne al
  movzx eax, al
  jmp end
bad:
  xor eax, eax
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_rename_file
  push rbp
  mov rbp, rsp
  sub rsp, 0x1060
  and rsp, -16
  mov [rbp - 8], rdx               ; the new name
  lea rdi, [rsp + 0x40]            ; buffer of the old name
  call rt_to_utf16
  test eax, eax
  jz bad
  mov rax, [rbp - 8]
  lea rdi, [rsp + 0x840]           ; buffer of the new name
  call rt_to_utf16
  test eax, eax
  jz bad
  lea rcx, [rsp + 0x40]
  lea rdx, [rsp + 0x840]
  call qword ptr [rip + MoveFileW]
  test eax, eax
  setne al
  movzx eax, al
  jmp end
bad:
  xor eax, eax
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_dir_open
  push rbp
  mov rbp, rsp
  sub rsp, 0x880
  and rsp, -16
  lea rdi, [rsp + 0x40]
  call rt_to_utf16
  test eax, eax
  jz bad
  movzx eax, word ptr [rdi - 2]    ; the pattern is the name, `\*` (only `*` after a `\` or `/`)
  cmp eax, 0x5c
  je star
  cmp eax, 0x2f
  je star
  mov word ptr [rdi], 0x5c
  add rdi, 2
star:
  mov word ptr [rdi], 0x2a
  mov word ptr [rdi + 2], 0
  call qword ptr [rip + GetProcessHeap]
  mov rcx, rax
  mov edx, 8                       ; HEAP_ZERO_MEMORY
  mov r8d, 608                     ; [0] handle, [8..600) WIN32_FIND_DATAW (592 bytes), [600] 1 = the first entry is not given yet
  call qword ptr [rip + HeapAlloc]
  test rax, rax
  jz bad
  mov [rbp - 8], rax
  lea rcx, [rsp + 0x40]
  lea rdx, [rax + 8]
  call qword ptr [rip + FindFirstFileW]
  mov rdx, [rbp - 8]
  cmp rax, -1
  je failed
  mov [rdx], rax
  mov qword ptr [rdx + 600], 1
  mov rax, rdx
  jmp end
failed:
  call qword ptr [rip + GetProcessHeap]
  mov rcx, rax
  xor edx, edx
  mov r8, [rbp - 8]
  call qword ptr [rip + HeapFree]
bad:
  xor eax, eax
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_utf16_to_str
  push rbp
  mov rbp, rsp
  sub rsp, 0x40
  and rsp, -16
  mov [rbp - 16], rsi
  xor r10d, r10d                   ; pass 1: the number of UTF-8 bytes
  mov rdi, rsi
count:
  movzx eax, word ptr [rdi]
  test eax, eax
  jz counted
  add rdi, 2
  cmp eax, 0x80
  jb c1
  cmp eax, 0x800
  jb c2
  cmp eax, 0xd800
  jb c3
  cmp eax, 0xdc00
  jae c3                           ; BMP above the surrogates, or a lone low surrogate
  movzx edx, word ptr [rdi]
  cmp edx, 0xdc00
  jb c3                            ; a lone high surrogate
  cmp edx, 0xe000
  jae c3
  add rdi, 2
  add r10, 4
  jmp count
c1:
  add r10, 1
  jmp count
c2:
  add r10, 2
  jmp count
c3:
  add r10, 3
  jmp count
counted:
  test r10, r10
  jz empty
  mov [rbp - 24], r10
  lea rcx, [r10 + 8]
  call rt_alloc                    ; rax = a new object (zeroed)
  mov r10, [rbp - 24]
  mov [rax], r10                   ; the length
  mov [rbp - 32], rax
  lea rdi, [rax + 8]
  mov rsi, [rbp - 16]
encode:                            ; pass 2
  movzx eax, word ptr [rsi]
  test eax, eax
  jz encoded
  add rsi, 2
  cmp eax, 0x80
  jb e1
  cmp eax, 0x800
  jb e2
  cmp eax, 0xd800
  jb e3
  cmp eax, 0xdc00
  jae e3
  movzx edx, word ptr [rsi]
  cmp edx, 0xdc00
  jb e3
  cmp edx, 0xe000
  jae e3
  add rsi, 2
  sub eax, 0xd800                  ; a surrogate pair: 10000 + (high - D800) * 400 + (low - DC00)
  shl eax, 10
  sub edx, 0xdc00
  add eax, edx
  add eax, 0x10000
  mov edx, eax
  shr edx, 18
  or edx, 0xf0
  mov [rdi], dl
  mov edx, eax
  shr edx, 12
  and edx, 0x3f
  or edx, 0x80
  mov [rdi + 1], dl
  mov edx, eax
  shr edx, 6
  and edx, 0x3f
  or edx, 0x80
  mov [rdi + 2], dl
  and eax, 0x3f
  or eax, 0x80
  mov [rdi + 3], al
  add rdi, 4
  jmp encode
e1:
  mov [rdi], al
  add rdi, 1
  jmp encode
e2:
  mov edx, eax
  shr edx, 6
  or edx, 0xc0
  mov [rdi], dl
  and eax, 0x3f
  or eax, 0x80
  mov [rdi + 1], al
  add rdi, 2
  jmp encode
e3:
  mov edx, eax
  shr edx, 12
  or edx, 0xe0
  mov [rdi], dl
  mov edx, eax
  shr edx, 6
  and edx, 0x3f
  or edx, 0x80
  mov [rdi + 1], dl
  and eax, 0x3f
  or eax, 0x80
  mov [rdi + 2], al
  add rdi, 3
  jmp encode
encoded:
  mov rax, [rbp - 32]
  jmp end
empty:
  xor eax, eax
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_getenv
  push rbp
  mov rbp, rsp
  sub rsp, 0x880
  and rsp, -16
  lea rdi, [rsp + 0x40]
  call rt_to_utf16
  test eax, eax
  jz none
  lea rcx, [rsp + 0x40]
  xor edx, edx
  xor r8d, r8d
  call qword ptr [rip + GetEnvironmentVariableW]   ; no buffer: the size with the 0 at the end, 0 if there is no such variable
  test eax, eax
  jz none
  mov eax, eax
  mov [rbp - 8], rax
  call qword ptr [rip + GetProcessHeap]
  mov rcx, rax
  mov edx, 8                       ; HEAP_ZERO_MEMORY
  mov r8, [rbp - 8]
  shl r8, 1                        ; 2 bytes per UTF-16 unit
  call qword ptr [rip + HeapAlloc]
  test rax, rax
  jz none
  mov [rbp - 16], rax
  lea rcx, [rsp + 0x40]
  mov rdx, [rbp - 16]
  mov r8, [rbp - 8]
  call qword ptr [rip + GetEnvironmentVariableW]
  mov rsi, [rbp - 16]
  call rt_utf16_to_str             ; rax = a new str, 0 if the value is empty
  mov [rbp - 24], rax
  call qword ptr [rip + GetProcessHeap]
  mov rcx, rax
  xor edx, edx
  mov r8, [rbp - 16]
  call qword ptr [rip + HeapFree]
  mov rax, [rbp - 24]
  jmp end
none:
  xor eax, eax
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_dir_next
  push rbp
  mov rbp, rsp
  sub rsp, 0x80
  and rsp, -16
  mov [rbp - 8], rax               ; the search
  test rax, rax
  jz none
again:
  mov rax, [rbp - 8]
  cmp qword ptr [rax + 600], 0
  jne given
  mov rcx, [rax]
  lea rdx, [rax + 8]
  call qword ptr [rip + FindNextFileW]
  test eax, eax
  jz finish
  jmp check
given:
  mov qword ptr [rax + 600], 0
check:
  mov rax, [rbp - 8]
  lea rsi, [rax + 8 + 44]          ; cFileName: UTF-16, 0 at the end
  movzx eax, word ptr [rsi]
  cmp eax, 0x2e
  jne name
  movzx eax, word ptr [rsi + 2]
  test eax, eax
  jz again                         ; "."
  cmp eax, 0x2e
  jne name
  movzx eax, word ptr [rsi + 4]
  test eax, eax
  jz again                         ; ".."
name:
  call rt_utf16_to_str            ; rsi = the name
  jmp end
finish:                            ; no more names: close the search, free the block
  mov rax, [rbp - 8]
  mov rcx, [rax]
  call qword ptr [rip + FindClose]
  call qword ptr [rip + GetProcessHeap]
  mov rcx, rax
  xor edx, edx
  mov r8, [rbp - 8]
  call qword ptr [rip + HeapFree]
none:
  xor eax, eax
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_abspath
;;; (\91) in: rax = text (a path)   out: rax = the full path as a new str (GetFullPathNameW), 0 = empty (an empty or too long name)
  push rbp
  mov rbp, rsp
  sub rsp, 0x880
  and rsp, -16
  lea rdi, [rsp + 0x40]
  call rt_to_utf16
  test eax, eax
  jz none
  lea rcx, [rsp + 0x40]
  xor edx, edx
  xor r8d, r8d
  xor r9d, r9d
  call qword ptr [rip + GetFullPathNameW]   ; no buffer: the size with the 0
  test eax, eax
  jz none
  mov eax, eax
  mov [rbp - 8], rax
  call qword ptr [rip + GetProcessHeap]
  mov rcx, rax
  mov edx, 8                       ; HEAP_ZERO_MEMORY
  mov r8, [rbp - 8]
  shl r8, 1
  call qword ptr [rip + HeapAlloc]
  test rax, rax
  jz none
  mov [rbp - 16], rax
  lea rcx, [rsp + 0x40]
  mov rdx, [rbp - 8]
  mov r8, [rbp - 16]
  xor r9d, r9d
  call qword ptr [rip + GetFullPathNameW]
  mov rsi, [rbp - 16]
  call rt_utf16_to_str
  mov [rbp - 24], rax
  call qword ptr [rip + GetProcessHeap]
  mov rcx, rax
  xor edx, edx
  mov r8, [rbp - 16]
  call qword ptr [rip + HeapFree]
  mov rax, [rbp - 24]
  jmp end
none:
  xor eax, eax
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_change_dir
;;; (\94) in: rax = text (a directory)   out: rax = 1 / 0 (SetCurrentDirectoryW)
  push rbp
  mov rbp, rsp
  sub rsp, 0x880
  and rsp, -16
  lea rdi, [rsp + 0x40]
  call rt_to_utf16
  test eax, eax
  jz none
  lea rcx, [rsp + 0x40]
  call qword ptr [rip + SetCurrentDirectoryW]
  test eax, eax
  jz none
  mov eax, 1
  jmp end
none:
  xor eax, eax
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_exe_path
;;; (\96) out: rax = the full path of the running .exe as a new str (GetModuleFileNameW)
  push rbp
  mov rbp, rsp
  sub rsp, 0x40
  and rsp, -16
  call qword ptr [rip + GetProcessHeap]
  mov rcx, rax
  mov edx, 8                       ; HEAP_ZERO_MEMORY
  mov r8d, 0x10000                 ; 32768 UTF-16 units: the longest path of Windows (too big for the stack)
  call qword ptr [rip + HeapAlloc]
  test rax, rax
  jz none
  mov [rbp - 8], rax
  xor ecx, ecx                     ; the program itself
  mov rdx, rax
  mov r8d, 0x7fff
  call qword ptr [rip + GetModuleFileNameW]
  mov rsi, [rbp - 8]
  call rt_utf16_to_str
  mov [rbp - 16], rax
  call qword ptr [rip + GetProcessHeap]
  mov rcx, rax
  xor edx, edx
  mov r8, [rbp - 8]
  call qword ptr [rip + HeapFree]
  mov rax, [rbp - 16]
  jmp end
none:
  xor eax, eax
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_start
;;; (\8, only for \99) in: rax = text (a command line)   out: rax = 1 (the program is started) / 0
  xor edx, edx
  jmp rt_process
;;; rt_run
;;; (\9, only for \99) in: rax = text (a command line)   out: rax = the exit code of the program (not negative), -1 (not started)
  mov edx, 1
  jmp rt_process
;;; rt_process
;;; rax = text (the command line), rdx = 1: wait for the end. CreateProcessW: the program is searched as Windows does (PATH ...); it gets the
;;; standard handles of this program. The command line (at most 32766 UTF-16 units) is on the heap, CreateProcessW may write into it.
  push rbp
  mov rbp, rsp
  sub rsp, 0x140
  and rsp, -16
  mov [rbp - 8], rax               ; the text
  mov [rbp - 16], rdx              ; wait
  mov qword ptr [rbp - 24], 0      ; the buffer
  mov rax, -1
  test rdx, rdx
  jnz failure_value
  xor eax, eax
failure_value:
  mov [rbp - 32], rax              ; the result
  cmp qword ptr [rbp - 8], 0
  je done
  call qword ptr [rip + GetProcessHeap]
  mov rcx, rax
  mov edx, 8                       ; HEAP_ZERO_MEMORY
  mov r8d, 0x10000
  call qword ptr [rip + HeapAlloc]
  test rax, rax
  jz done
  mov [rbp - 24], rax
  mov rdi, rax
  lea r8, [rax + 0xfffc]           ; 32766 units
  mov rsi, [rbp - 8]
  mov rcx, [rsi]
  add rsi, 8
next:
  cmp rdi, r8
  jae release
  mov eax, [rsi]
  add rsi, 4
  cmp eax, 0x10000
  jb one
  sub eax, 0x10000                 ; a surrogate pair
  mov edx, eax
  shr eax, 10
  add eax, 0xd800
  mov [rdi], ax
  add rdi, 2
  and edx, 0x3ff
  add edx, 0xdc00
  mov eax, edx
one:
  mov [rdi], ax
  add rdi, 2
  dec rcx
  jnz next                         ; (the zeros of the buffer end the string)
  lea rdi, [rsp + 0x60]            ; STARTUPINFOW (104 bytes), then PROCESS_INFORMATION (24)
  xor eax, eax
  mov ecx, 16
  rep stosq
  mov dword ptr [rsp + 0x60], 104  ; cb
  mov dword ptr [rsp + 0x9c], 0x100   ; dwFlags = STARTF_USESTDHANDLES
  mov ecx, -10
  call qword ptr [rip + GetStdHandle]
  mov [rsp + 0xb0], rax
  mov ecx, -11
  call qword ptr [rip + GetStdHandle]
  mov [rsp + 0xb8], rax
  mov ecx, -12
  call qword ptr [rip + GetStdHandle]
  mov [rsp + 0xc0], rax
  xor ecx, ecx                     ; the program is the first word of the command line
  mov rdx, [rbp - 24]
  xor r8d, r8d
  xor r9d, r9d
  mov qword ptr [rsp + 0x20], 1    ; inherit the handles
  mov qword ptr [rsp + 0x28], 0
  mov qword ptr [rsp + 0x30], 0
  mov qword ptr [rsp + 0x38], 0
  lea rax, [rsp + 0x60]
  mov [rsp + 0x40], rax
  lea rax, [rsp + 0xc8]
  mov [rsp + 0x48], rax
  call qword ptr [rip + CreateProcessW]
  test eax, eax
  jz release
  mov qword ptr [rbp - 32], 1
  cmp qword ptr [rbp - 16], 0
  je close
  mov rcx, [rsp + 0xc8]
  mov edx, -1                      ; INFINITE
  call qword ptr [rip + WaitForSingleObject]
  mov dword ptr [rsp + 0xe0], 0
  mov rcx, [rsp + 0xc8]
  lea rdx, [rsp + 0xe0]
  call qword ptr [rip + GetExitCodeProcess]
  mov eax, dword ptr [rsp + 0xe0]
  mov [rbp - 32], rax
close:
  mov rcx, [rsp + 0xc8]
  call qword ptr [rip + CloseHandle]
  mov rcx, [rsp + 0xd0]
  call qword ptr [rip + CloseHandle]
release:
  call qword ptr [rip + GetProcessHeap]
  mov rcx, rax
  xor edx, edx
  mov r8, [rbp - 24]
  call qword ptr [rip + HeapFree]
done:
  mov rax, [rbp - 32]
  mov rsp, rbp
  pop rbp
  ret
;;; rt_con_title
;;; (\60) in: rax = text   out: rax = 1 / 0 (SetConsoleTitleW; up to 1000 code points)
  push rbp
  mov rbp, rsp
  sub rsp, 0x880
  and rsp, -16
  lea rdi, [rsp + 0x40]
  mov word ptr [rdi], 0
  test rax, rax
  jz set
  cmp qword ptr [rax], 0
  je set
  call rt_to_utf16
  test eax, eax
  jz end
set:
  lea rcx, [rsp + 0x40]
  call qword ptr [rip + SetConsoleTitleW]
  test eax, eax
  setne al
  movzx eax, al
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_con_query
;;; (\3, only for the library) in: rax = what: 0 cursor row, 1 cursor column (both in the window), 2 rows, 3 columns of the window, 4 the colors
;;; out: rax = it, -1 if the output is not a console
  push rbp
  mov rbp, rsp
  sub rsp, 0x60
  and rsp, -16
  mov [rbp - 8], rax
  mov ecx, -11
  call qword ptr [rip + GetStdHandle]
  mov rcx, rax
  lea rdx, [rsp + 0x30]           ; CONSOLE_SCREEN_BUFFER_INFO: size 0, cursor 4, colors 8, window 10 12 14 16
  call qword ptr [rip + GetConsoleScreenBufferInfo]
  test eax, eax
  jz none
  mov rax, [rbp - 8]
  cmp rax, 1
  je column
  cmp rax, 2
  je rows
  cmp rax, 3
  je columns
  cmp rax, 4
  je colors
  movsx eax, word ptr [rsp + 0x36]
  movsx ecx, word ptr [rsp + 0x3c]
  sub eax, ecx
  jmp end
column:
  movsx eax, word ptr [rsp + 0x34]
  movsx ecx, word ptr [rsp + 0x3a]
  sub eax, ecx
  jmp end
rows:
  movsx eax, word ptr [rsp + 0x40]
  movsx ecx, word ptr [rsp + 0x3c]
  sub eax, ecx
  inc eax
  jmp end
columns:
  movsx eax, word ptr [rsp + 0x3e]
  movsx ecx, word ptr [rsp + 0x3a]
  sub eax, ecx
  inc eax
  jmp end
colors:
  movzx eax, word ptr [rsp + 0x38]
  jmp end
none:
  mov rax, -1
end:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_con_set
;;; (\2, only for the library) in: rax >= 0: move the cursor to the row rax >> 16 of the window, column rax & 0xffff; rax < 0: the colors -rax-1
;;; out: rax = 1 / 0
  push rbp
  mov rbp, rsp
  sub rsp, 0x60
  and rsp, -16
  mov [rbp - 8], rax
  mov ecx, -11
  call qword ptr [rip + GetStdHandle]
  mov [rbp - 16], rax
  cmp qword ptr [rbp - 8], 0
  jge move
  mov rdx, [rbp - 8]
  not rdx                          ; -v-1
  mov rcx, rax
  call qword ptr [rip + SetConsoleTextAttribute]
  jmp done
move:
  mov rcx, rax
  lea rdx, [rsp + 0x30]
  call qword ptr [rip + GetConsoleScreenBufferInfo]
  test eax, eax
  jz done
  mov rax, [rbp - 8]
  mov edx, eax
  shr eax, 16
  movzx ecx, word ptr [rsp + 0x3c] ; the top row of the window
  add eax, ecx
  shl eax, 16
  movzx edx, dx
  or edx, eax
  mov rcx, [rbp - 16]
  call qword ptr [rip + SetConsoleCursorPosition]
done:
  test eax, eax
  setne al
  movzx eax, al
  mov rsp, rbp
  pop rbp
  ret
;;; rt_con_clear
;;; (\64) the window is filled with blanks of the current colors, the cursor goes to its top left corner; out: rax = 1 / 0
  push rbp
  mov rbp, rsp
  sub rsp, 0x70
  and rsp, -16
  mov ecx, -11
  call qword ptr [rip + GetStdHandle]
  mov [rbp - 8], rax
  mov rcx, rax
  lea rdx, [rsp + 0x30]
  call qword ptr [rip + GetConsoleScreenBufferInfo]
  test eax, eax
  jz none
  movsx eax, word ptr [rsp + 0x40]
  movsx ecx, word ptr [rsp + 0x3c]
  sub eax, ecx
  inc eax
  movsx edx, word ptr [rsp + 0x30]
  imul eax, edx
  mov [rbp - 16], eax              ; the number of cells
  movzx eax, word ptr [rsp + 0x3c]
  shl eax, 16
  mov [rbp - 24], eax              ; COORD: column 0 of the top row of the window
  mov rcx, [rbp - 8]
  mov edx, 32
  mov r8d, [rbp - 16]
  mov r9d, [rbp - 24]
  lea rax, [rbp - 32]
  mov [rsp + 0x20], rax
  call qword ptr [rip + FillConsoleOutputCharacterW]
  mov rcx, [rbp - 8]
  movzx edx, word ptr [rsp + 0x38]
  mov r8d, [rbp - 16]
  mov r9d, [rbp - 24]
  lea rax, [rbp - 32]
  mov [rsp + 0x20], rax
  call qword ptr [rip + FillConsoleOutputAttribute]
  mov rcx, [rbp - 8]
  mov edx, [rbp - 24]
  call qword ptr [rip + SetConsoleCursorPosition]
  mov eax, 1
  jmp end
none:
  xor eax, eax
end:
  mov rsp, rbp
  pop rbp
  ret

;;; rt_sleep
; \98: rax = milliseconds (negative: 0; at most 0xfffffffe, as 0xffffffff is "for ever")   out: rax = 0
  push rbp
  mov rbp, rsp
  and rsp, -16
  sub rsp, 32
  xor ecx, ecx
  test rax, rax
  js sleep_now
  mov ecx, 0xfffffffe
  cmp rax, rcx
  ja sleep_now
  mov rcx, rax
sleep_now:
  call qword ptr [rip + Sleep]
  xor eax, eax
  mov rsp, rbp
  pop rbp
  ret

;;; rt_getch
; <<1: wait for a key   out: rax = a new str
  mov edx, 1
  jmp rt_key
;;; rt_kbhit
; <<_1: the key that <<1 would give now (it stays), else ''   out: rax = a new str, 0
  xor edx, edx
  jmp rt_key
;;; rt_key
; edx = 1: wait and take the key, 0: only look. A console: the events of the keyboard (ReadConsoleInputW), so no echo and no line input;
; a character gives itself (UTF-8), a key without a character its name (the table below), other events are dropped.
; Not a console (a pipe, a file): <<1 reads one byte, <<_1 gives ''.
; [rbp-8] handle, -16 mode / count of bytes, -24 count of events, -32 wait, -56 the event (INPUT_RECORD, 20 bytes), -72 the UTF-16 of the result
  push rbp
  mov rbp, rsp
  sub rsp, 0x80
  and rsp, -16
  mov [rbp - 32], rdx
  mov ecx, -10
  call qword ptr [rip + GetStdHandle]
  mov [rbp - 8], rax
  mov rcx, rax
  lea rdx, [rbp - 16]
  call qword ptr [rip + GetConsoleMode]
  test eax, eax
  jz no_console
next:
  mov rcx, [rbp - 8]
  lea rdx, [rbp - 56]
  mov r8d, 1
  lea r9, [rbp - 24]
  mov qword ptr [rbp - 24], 0
  cmp qword ptr [rbp - 32], 0
  je peek
  call qword ptr [rip + ReadConsoleInputW]
  jmp got
peek:
  call qword ptr [rip + PeekConsoleInputW]
got:
  test eax, eax
  jz nothing
  cmp dword ptr [rbp - 24], 0
  je nothing                       ; (only a look: no event is waiting)
  cmp word ptr [rbp - 56], 1       ; KEY_EVENT
  jne drop
  movzx eax, word ptr [rbp - 42]   ; the character
  movzx edx, word ptr [rbp - 46]   ; the virtual key
  cmp dword ptr [rbp - 52], 0      ; key down
  jne down
  cmp edx, 0x12                    ; a release of Alt brings the character typed as Alt+digits
  jne drop
  test eax, eax
  jz drop
down:
  test eax, eax
  jz special
  mov [rbp - 72], eax              ; the character and a 0
  mov ecx, eax
  and ecx, 0xfc00
  cmp ecx, 0xd800                  ; a high surrogate: the low one is in the next character event
  jne text
  cmp qword ptr [rbp - 32], 0
  je text
low:
  mov rcx, [rbp - 8]
  lea rdx, [rbp - 56]
  mov r8d, 1
  lea r9, [rbp - 24]
  call qword ptr [rip + ReadConsoleInputW]
  test eax, eax
  jz text
  cmp word ptr [rbp - 56], 1
  jne low
  cmp dword ptr [rbp - 52], 0
  je low
  movzx eax, word ptr [rbp - 42]
  test eax, eax
  jz low
  mov [rbp - 70], eax              ; the low surrogate and a 0
  jmp text
special:
  lea rsi, [rip + keys]
find:
  movzx eax, byte ptr [rsi]
  test eax, eax
  jz drop                          ; Shift, Ctrl, Alt, CapsLock ...
  add rsi, 1
  cmp eax, edx
  je found
skip:
  movzx eax, byte ptr [rsi]
  add rsi, 1
  test eax, eax
  jnz skip
  jmp find
found:
  lea rdi, [rbp - 72]
copy:
  movzx eax, byte ptr [rsi]
  mov [rdi], ax
  add rsi, 1
  add rdi, 2
  test eax, eax
  jnz copy
text:
  lea rsi, [rbp - 72]
  call rt_utf16_to_str
  jmp done
drop:                              ; an event that is not a key: take it away
  cmp qword ptr [rbp - 32], 0
  jne next                         ; (it is already taken)
  mov rcx, [rbp - 8]
  lea rdx, [rbp - 56]
  mov r8d, 1
  lea r9, [rbp - 24]
  call qword ptr [rip + ReadConsoleInputW]
  test eax, eax
  jz nothing
  jmp next
no_console:
  cmp qword ptr [rbp - 32], 0
  je nothing
  mov rcx, [rbp - 8]
  lea rdx, [rbp - 56]
  mov r8d, 1
  lea r9, [rbp - 24]
  mov qword ptr [rbp - 24], 0
  mov qword ptr [rsp + 0x20], 0
  call qword ptr [rip + ReadFile]
  test eax, eax
  jz nothing
  cmp dword ptr [rbp - 24], 0
  je nothing
  mov ecx, 16
  call rt_alloc
  mov qword ptr [rax], 1
  mov dl, byte ptr [rbp - 56]
  mov byte ptr [rax + 8], dl
  jmp done
nothing:
  xor eax, eax
done:
  mov rsp, rbp
  pop rbp
  ret
keys:                              ; virtual key, name, 0
  db 0x25, 0x6c, 0x65, 0x66, 0x74, 0          ; left
  db 0x26, 0x75, 0x70, 0          ; up
  db 0x27, 0x72, 0x69, 0x67, 0x68, 0x74, 0          ; right
  db 0x28, 0x64, 0x6f, 0x77, 0x6e, 0          ; down
  db 0x24, 0x68, 0x6f, 0x6d, 0x65, 0          ; home
  db 0x23, 0x65, 0x6e, 0x64, 0          ; end
  db 0x21, 0x70, 0x67, 0x75, 0x70, 0          ; pgup
  db 0x22, 0x70, 0x67, 0x64, 0x6e, 0          ; pgdn
  db 0x2d, 0x69, 0x6e, 0x73, 0          ; ins
  db 0x2e, 0x64, 0x65, 0x6c, 0          ; del
  db 0x70, 0x66, 0x31, 0          ; f1
  db 0x71, 0x66, 0x32, 0          ; f2
  db 0x72, 0x66, 0x33, 0          ; f3
  db 0x73, 0x66, 0x34, 0          ; f4
  db 0x74, 0x66, 0x35, 0          ; f5
  db 0x75, 0x66, 0x36, 0          ; f6
  db 0x76, 0x66, 0x37, 0          ; f7
  db 0x77, 0x66, 0x38, 0          ; f8
  db 0x78, 0x66, 0x39, 0          ; f9
  db 0x79, 0x66, 0x31, 0x30, 0          ; f10
  db 0x7a, 0x66, 0x31, 0x31, 0          ; f11
  db 0x7b, 0x66, 0x31, 0x32, 0          ; f12
  db 0
