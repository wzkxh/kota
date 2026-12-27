;;; Dictionary runtime of Kota (version 10). Intel syntax, assembled with Keystone by tools/build_float_rt.py; the bytes are embedded in kota.py (DICT_RT).
;;; Unlike the other blocks these routines call other routines of the runtime (rt_alloc, rt_release, rt_comp_grow, rt_print_str) and each other:
;;; a label that is not in the routine itself is left to kota.py (the list `relocs`). Position independent, every register except rbp and rsp may be changed.
;;;
;;; A dictionary is an object with the header kind 6 and the body (all words of 8 bytes):
;;;   +0 the array of the keys (an ordinary array: kind 4 for int keys, kind 5 for str / text keys)    +8 the array of the values (kind 4: ints and floats, kind 5: objects)
;;;   +16 the table of the positions: an object (kind 0) of `capacity` words, 0 = empty, else the number of the entry + 1     +24 the capacity of the table (a power of 2, at least twice the number of entries)
;;;   +32 the kind of the keys: 0 int, 1 str, 2 text
;;; The entries are in the order of insertion (that is the order of printing); a key is found by its hash and linear probing in the table; the arrays grow like those of a list comprehension.
;;;
;;; rt_dict_hash     in: rsi = key (an int, or a str / text object, 0 = empty), edx = key kind   out: rax = hash
;;; rt_dict_keyeq    in: rsi = key a, rdi = key b, edx = key kind   out: eax = 1 if they are the same, else 0
;;; rt_dict_find     in: rdi = dictionary, rsi = key (not consumed)   out: rax = number of the entry, or -1; r10 = the position in the table (of the key, or the empty one where it would go); r11 = the dictionary
;;; rt_dict_get      in: rdi = dictionary, rsi = key (not consumed)   out: rax = the value (no new reference), edx = 1 found / 0 not found
;;; rt_dict_newarr   in: ecx = 1 if the items are objects, rdx = capacity   out: rax = a new empty array
;;; rt_dict_new      in: ecx = key kind, edx = 1 if the values are objects   out: rax = a new empty dictionary
;;; rt_dict_rehash   in: rdi = dictionary   out: nothing (the table gets twice the capacity)
;;; rt_dict_set      in: rdi = dictionary (only its owner), rsi = key (owned: the dictionary keeps it or releases it), rdx = value (owned: the dictionary keeps it)   out: nothing
;;; rt_dict_copyarr  in: rax = array   out: rax = a copy (the objects get one more reference)
;;; rt_dict_copy     in: rdi = dictionary   out: rax = a copy of it, with its own arrays and table
;;; rt_dict_eq       in: rax = dictionary a, rdx = dictionary b, r8d = kind of the values (0 int, 1 float, 2 str, 3 text, 4 function)   out: rax = 1 if both have the same keys with equal values (in any order), else 0
;;; rt_in_arr        in: rax = array (0 = empty), rdx = the item looked for, r8d = kind of the items (0 int and function, 1 float, 2 str, 3 text)   out: eax = 1 if it is an item, else 0
;;; rt_in_str        in: rax = str or text (0 = empty), rdx = the substring (the same kind), r8d = 1 for str, 2 for text   out: eax = 1 if it is in the string (the empty one always is), else 0
;;; rt_print_dict    in: rax = dictionary, rdx = the routine that prints a key (rax = key), r8 = the routine that prints a value   out: nothing; `k:v k:v`
;;; rt_dict_hash
  test edx, edx
  jnz hs
  mov rax, rsi
  mov rcx, 0x9E3779B97F4A7C15
  imul rax, rcx
  mov rcx, rax
  shr rcx, 32
  xor rax, rcx
  ret
hs:
  mov rax, 0xcbf29ce484222325    ; FNV-1a over the bytes (str) or the code points (text)
  mov rcx, 0x100000001b3
  test rsi, rsi
  jz hd
  mov r8, qword ptr [rsi]
  lea r9, [rsi + 8]
  cmp edx, 2
  je ht
hb:
  test r8, r8
  jz hd
  movzx edx, byte ptr [r9]
  xor rax, rdx
  imul rax, rcx
  inc r9
  dec r8
  jmp hb
ht:
  test r8, r8
  jz hd
  mov edx, dword ptr [r9]
  xor rax, rdx
  imul rax, rcx
  add r9, 4
  dec r8
  jmp ht
hd:
  mov rcx, rax
  shr rcx, 32
  xor rax, rcx
  ret
;;; rt_dict_keyeq
  cmp rsi, rdi
  je ke_yes
  test edx, edx
  jz ke_no
  xor ecx, ecx
  test rsi, rsi
  jz ke_a
  mov rcx, qword ptr [rsi]
ke_a:
  xor r8d, r8d
  test rdi, rdi
  jz ke_b
  mov r8, qword ptr [rdi]
ke_b:
  cmp rcx, r8
  jne ke_no
  test rcx, rcx
  jz ke_yes
  cmp edx, 2
  jne ke_cmp
  shl rcx, 2
ke_cmp:
  add rsi, 8
  add rdi, 8
  repe cmpsb
  jne ke_no
ke_yes:
  mov eax, 1
  ret
ke_no:
  xor eax, eax
  ret
;;; rt_dict_find
  push rbx
  push r12
  push r13
  mov rbx, rdi
  mov r12, rsi
  mov edx, dword ptr [rbx + 32]
  call rt_dict_hash
  mov rcx, qword ptr [rbx + 24]
  dec rcx
  and rax, rcx
  mov r13, rax
fd_probe:
  mov rax, qword ptr [rbx + 16]
  mov rax, qword ptr [rax + r13*8]
  test rax, rax
  jz fd_miss
  dec rax
  mov rdx, qword ptr [rbx]
  mov rdx, qword ptr [rdx + 16]
  push rax
  mov rdi, qword ptr [rdx + rax*8]
  mov rsi, r12
  mov edx, dword ptr [rbx + 32]
  call rt_dict_keyeq
  test eax, eax
  pop rax
  jnz fd_hit
  mov rcx, qword ptr [rbx + 24]
  dec rcx
  inc r13
  and r13, rcx
  jmp fd_probe
fd_miss:
  mov rax, -1
fd_hit:
  mov r10, r13
  mov r11, rbx
  pop r13
  pop r12
  pop rbx
  ret
;;; rt_dict_get
  call rt_dict_find
  test rax, rax
  js dg_miss
  mov rcx, qword ptr [r11 + 8]
  mov rcx, qword ptr [rcx + 16]
  mov rax, qword ptr [rcx + rax*8]
  mov edx, 1
  ret
dg_miss:
  xor eax, eax
  xor edx, edx
  ret
;;; rt_dict_newarr
  push rbx
  push r12
  mov ebx, ecx
  mov r12, rdx
  lea rcx, [rdx*8 + 24]
  call rt_alloc
  mov ecx, 12                    ; header: count 1 (8) | kind 4
  test ebx, ebx
  jz na_k
  mov ecx, 13                    ; kind 5
na_k:
  mov qword ptr [rax - 8], rcx
  mov qword ptr [rax], 0
  mov qword ptr [rax + 8], r12
  lea rdx, [rax + 24]
  mov qword ptr [rax + 16], rdx
  pop r12
  pop rbx
  ret
;;; rt_dict_new
  push rbx
  push r12
  push r13
  mov ebx, ecx
  mov r12d, edx
  mov ecx, 40
  call rt_alloc
  mov r13, rax
  mov qword ptr [r13 - 8], 14    ; header: count 1 (8) | kind 6
  mov qword ptr [r13 + 32], rbx
  mov qword ptr [r13 + 24], 16
  mov ecx, 128
  call rt_alloc
  mov qword ptr [r13 + 16], rax
  xor ecx, ecx
  test ebx, ebx
  setne cl
  mov edx, 8
  call rt_dict_newarr
  mov qword ptr [r13], rax
  mov ecx, r12d
  mov edx, 8
  call rt_dict_newarr
  mov qword ptr [r13 + 8], rax
  mov rax, r13
  pop r13
  pop r12
  pop rbx
  ret
;;; rt_dict_rehash
  push rbx
  push r12
  push r13
  push r14
  push r15
  mov rbx, rdi
  mov rcx, qword ptr [rbx + 24]
  shl rcx, 1
  mov r12, rcx                   ; the new capacity
  shl rcx, 3
  call rt_alloc
  mov r13, rax                   ; the new table (zeroed)
  xor r14d, r14d
  mov r15, qword ptr [rbx]
  mov r15, qword ptr [r15]       ; the number of entries
rh_loop:
  cmp r14, r15
  jae rh_done
  mov rax, qword ptr [rbx]
  mov rax, qword ptr [rax + 16]
  mov rsi, qword ptr [rax + r14*8]
  mov edx, dword ptr [rbx + 32]
  call rt_dict_hash
  lea rcx, [r12 - 1]
  and rax, rcx
rh_probe:
  cmp qword ptr [r13 + rax*8], 0
  je rh_put
  inc rax
  and rax, rcx
  jmp rh_probe
rh_put:
  lea rdx, [r14 + 1]
  mov qword ptr [r13 + rax*8], rdx
  inc r14
  jmp rh_loop
rh_done:
  mov rax, qword ptr [rbx + 16]
  mov qword ptr [rbx + 16], r13
  mov qword ptr [rbx + 24], r12
  call rt_release                ; the old table
  pop r15
  pop r14
  pop r13
  pop r12
  pop rbx
  ret
;;; rt_dict_set
  push rbx
  push r12
  push r13
  push r14
  push r15
  mov rbx, rdi
  mov r12, rsi
  mov r13, rdx
  call rt_dict_find
  test rax, rax
  js ds_new
  mov rcx, qword ptr [rbx + 8]   ; the key exists: the new value replaces the old one
  mov rdx, qword ptr [rcx + 16]
  lea r14, [rdx + rax*8]
  mov rax, qword ptr [r14]
  mov qword ptr [r14], r13
  mov rcx, qword ptr [rcx - 8]
  and ecx, 7
  cmp ecx, 5
  jne ds_dup
  call rt_release                ; the old value
ds_dup:
  cmp qword ptr [rbx + 32], 0
  je ds_done
  mov rax, r12
  call rt_release                ; the key of the call is a copy of the key that is there
  jmp ds_done
ds_new:
  mov r15, r10                   ; the empty position
  mov rax, qword ptr [rbx]
  mov rax, qword ptr [rax]
  inc rax
  add rax, rax
  cmp rax, qword ptr [rbx + 24]
  jbe ds_room
  mov rdi, rbx
  call rt_dict_rehash
  mov rdi, rbx
  mov rsi, r12
  call rt_dict_find
  mov r15, r10
ds_room:
  mov rax, qword ptr [rbx]
  mov rcx, qword ptr [rax]
  cmp rcx, qword ptr [rax + 8]
  jb ds_kok
  xor r8d, r8d
  cmp qword ptr [rbx + 32], 0
  setne r8b
  call rt_comp_grow
  mov qword ptr [rbx], rax
ds_kok:
  mov rax, qword ptr [rbx]
  mov r14, qword ptr [rax]       ; the number of the new entry
  mov rdx, qword ptr [rax + 16]
  mov qword ptr [rdx + r14*8], r12
  lea rcx, [r14 + 1]
  mov qword ptr [rax], rcx
  mov rax, qword ptr [rbx + 8]
  mov rcx, qword ptr [rax]
  cmp rcx, qword ptr [rax + 8]
  jb ds_vok
  mov r8, qword ptr [rax - 8]
  and r8d, 7
  cmp r8d, 5
  sete r8b
  call rt_comp_grow
  mov qword ptr [rbx + 8], rax
ds_vok:
  mov rax, qword ptr [rbx + 8]
  mov rdx, qword ptr [rax + 16]
  mov qword ptr [rdx + r14*8], r13
  lea rcx, [r14 + 1]
  mov qword ptr [rax], rcx
  mov rax, qword ptr [rbx + 16]
  mov qword ptr [rax + r15*8], rcx
ds_done:
  pop r15
  pop r14
  pop r13
  pop r12
  pop rbx
  ret
;;; rt_dict_copyarr
  push rbx
  push r12
  mov rbx, rax
  mov rdx, qword ptr [rbx + 8]
  mov rcx, qword ptr [rbx - 8]
  and ecx, 7
  cmp ecx, 5
  sete cl
  movzx ecx, cl
  mov r12d, ecx
  call rt_dict_newarr
  mov rcx, qword ptr [rbx]
  mov qword ptr [rax], rcx
  mov rsi, qword ptr [rbx + 16]
  mov rdi, qword ptr [rax + 16]
  xor edx, edx
ca_loop:
  cmp rdx, rcx
  jae ca_done
  mov r8, qword ptr [rsi + rdx*8]
  mov qword ptr [rdi + rdx*8], r8
  test r12d, r12d
  jz ca_next
  test r8, r8
  jz ca_next
  add qword ptr [r8 - 8], 8
ca_next:
  inc rdx
  jmp ca_loop
ca_done:
  pop r12
  pop rbx
  ret
;;; rt_dict_copy
  push rbx
  push r12
  mov rbx, rdi
  mov ecx, 40
  call rt_alloc
  mov r12, rax
  mov qword ptr [r12 - 8], 14
  mov rax, qword ptr [rbx + 32]
  mov qword ptr [r12 + 32], rax
  mov rax, qword ptr [rbx + 24]
  mov qword ptr [r12 + 24], rax
  mov rcx, rax
  shl rcx, 3
  call rt_alloc
  mov qword ptr [r12 + 16], rax
  mov rdi, rax
  mov rsi, qword ptr [rbx + 16]
  mov rcx, qword ptr [rbx + 24]
  rep movsq
  mov rax, qword ptr [rbx]
  call rt_dict_copyarr
  mov qword ptr [r12], rax
  mov rax, qword ptr [rbx + 8]
  call rt_dict_copyarr
  mov qword ptr [r12 + 8], rax
  mov rax, r12
  pop r12
  pop rbx
  ret
;;; rt_print_dict
  push rbp
  mov rbp, rsp
  sub rsp, 0x50
  and rsp, -16
  mov qword ptr [rbp - 8], rax
  mov qword ptr [rbp - 16], rdx
  mov qword ptr [rbp - 24], r8
  mov qword ptr [rbp - 32], 0
pd_loop:
  mov rax, qword ptr [rbp - 8]
  mov rcx, qword ptr [rbp - 32]
  mov rdx, qword ptr [rax]
  cmp rcx, qword ptr [rdx]
  jae pd_done
  test rcx, rcx
  jz pd_key
  mov byte ptr [rbp - 40], 0x20
  lea rcx, [rbp - 40]
  mov edx, 1
  call rt_print_str
pd_key:
  mov rax, qword ptr [rbp - 8]
  mov rcx, qword ptr [rbp - 32]
  mov rdx, qword ptr [rax]
  mov rdx, qword ptr [rdx + 16]
  mov rax, qword ptr [rdx + rcx*8]
  call qword ptr [rbp - 16]
  mov byte ptr [rbp - 40], 0x3A
  lea rcx, [rbp - 40]
  mov edx, 1
  call rt_print_str
  mov rax, qword ptr [rbp - 8]
  mov rcx, qword ptr [rbp - 32]
  mov rdx, qword ptr [rax + 8]
  mov rdx, qword ptr [rdx + 16]
  mov rax, qword ptr [rdx + rcx*8]
  call qword ptr [rbp - 24]
  inc qword ptr [rbp - 32]
  jmp pd_loop
pd_done:
  mov rsp, rbp
  pop rbp
  ret
;;; rt_dict_eq
  push rbx
  push r12
  push r13
  push r14
  push r15
  mov rbx, rax
  mov r12, rdx
  mov r13d, r8d
  cmp r13d, 1
  je eq_cnt
  cmp rbx, r12
  je eq_yes
eq_cnt:
  mov rax, qword ptr [rbx]
  mov rax, qword ptr [rax]
  mov rdx, qword ptr [r12]
  mov rdx, qword ptr [rdx]
  cmp rax, rdx
  jne eq_no
  mov r15, rax
  xor r14d, r14d
eq_loop:
  cmp r14, r15
  jae eq_yes
  mov rax, qword ptr [rbx]
  mov rax, qword ptr [rax + 16]
  mov rsi, qword ptr [rax + r14*8]
  mov rdi, r12
  call rt_dict_find
  test rax, rax
  js eq_no
  mov rcx, qword ptr [r12 + 8]
  mov rcx, qword ptr [rcx + 16]
  mov rdx, qword ptr [rcx + rax*8]
  mov rcx, qword ptr [rbx + 8]
  mov rcx, qword ptr [rcx + 16]
  mov rsi, qword ptr [rcx + r14*8]
  cmp r13d, 1
  je eq_float
  cmp r13d, 2
  je eq_str
  cmp r13d, 3
  je eq_text
  cmp rsi, rdx
  jne eq_no
  jmp eq_next
eq_float:
  movq xmm0, rsi
  movq xmm1, rdx
  ucomisd xmm0, xmm1
  jne eq_no
  jp eq_no
  jmp eq_next
eq_str:
  mov rdi, rdx
  mov edx, 1
  call rt_dict_keyeq
  test eax, eax
  jz eq_no
  jmp eq_next
eq_text:
  mov rdi, rdx
  mov edx, 2
  call rt_dict_keyeq
  test eax, eax
  jz eq_no
eq_next:
  inc r14
  jmp eq_loop
eq_yes:
  mov eax, 1
  jmp eq_end
eq_no:
  xor eax, eax
eq_end:
  pop r15
  pop r14
  pop r13
  pop r12
  pop rbx
  ret
;;; rt_in_arr
  test rax, rax
  jz ia_no
  push rbx
  push r12
  push r13
  push r14
  mov rbx, rax
  mov r12, rdx
  mov r13d, r8d
  xor r14d, r14d
  cmp r13d, 2
  jae ia_str
  cmp r13d, 1
  je ia_float
ia_int:
  cmp r14, qword ptr [rbx]
  jae ia_nope
  mov rax, qword ptr [rbx + 16]
  cmp qword ptr [rax + r14*8], r12
  je ia_yes
  inc r14
  jmp ia_int
ia_float:
  movq xmm0, r12
ia_floop:
  cmp r14, qword ptr [rbx]
  jae ia_nope
  mov rax, qword ptr [rbx + 16]
  movq xmm1, qword ptr [rax + r14*8]
  ucomisd xmm0, xmm1
  jne ia_fnext
  jp ia_fnext
  jmp ia_yes
ia_fnext:
  inc r14
  jmp ia_floop
ia_str:
  cmp r14, qword ptr [rbx]
  jae ia_nope
  mov rax, qword ptr [rbx + 16]
  mov rdi, qword ptr [rax + r14*8]
  mov rsi, r12
  lea edx, [r13 - 1]
  call rt_dict_keyeq
  test eax, eax
  jnz ia_yes
  inc r14
  jmp ia_str
ia_yes:
  mov eax, 1
  jmp ia_end
ia_nope:
  xor eax, eax
ia_end:
  pop r14
  pop r13
  pop r12
  pop rbx
  ret
ia_no:
  xor eax, eax
  ret
;;; rt_in_str
  xor ecx, ecx
  test rax, rax
  jz is_h
  mov rcx, qword ptr [rax]
is_h:
  xor r9d, r9d
  test rdx, rdx
  jz is_n
  mov r9, qword ptr [rdx]
is_n:
  test r9, r9
  jz is_yes
  cmp r9, rcx
  ja is_no
  mov r10, rcx
  sub r10, r9
  inc r10
  mov r11d, 1
  cmp r8d, 2
  jne is_sz
  mov r11d, 4
is_sz:
  lea r8, [rdx + 8]
  lea rax, [rax + 8]
  imul r9, r11
is_loop:
  test r10, r10
  jz is_no
  mov rsi, rax
  mov rdi, r8
  mov rcx, r9
  repe cmpsb
  je is_yes
  add rax, r11
  dec r10
  jmp is_loop
is_yes:
  mov eax, 1
  ret
is_no:
  xor eax, eax
  ret
;;; rt_dict_del
; delete d[k]: rdi = the dictionary (only its owner; 0 = unset), rsi = the key (not consumed).  out: eax = 1 if it is deleted, 0 if there is no such key.
; The later entries move down (the order stays), then the table of positions is filled again
  xor eax, eax
  test rdi, rdi
  jz dd_ret
  push rbx
  push r12
  push r13
  push r14
  push r15
  mov rbx, rdi
  call rt_dict_find
  test rax, rax
  js dd_miss
  mov r12, rax                   ; the number of the entry
  cmp qword ptr [rbx + 32], 0
  je dd_value
  mov rax, qword ptr [rbx]
  mov rax, qword ptr [rax + 16]
  mov rax, qword ptr [rax + r12*8]
  call rt_release                ; the key
dd_value:
  mov rax, qword ptr [rbx + 8]
  mov rcx, qword ptr [rax - 8]
  and ecx, 7
  cmp ecx, 5
  jne dd_shift
  mov rax, qword ptr [rax + 16]
  mov rax, qword ptr [rax + r12*8]
  call rt_release                ; the value
dd_shift:
  mov rdx, qword ptr [rbx]
  call dd_close
  mov rdx, qword ptr [rbx + 8]
  call dd_close
  mov rcx, qword ptr [rbx + 24]
  mov rdi, qword ptr [rbx + 16]
  xor eax, eax
  cld
  rep stosq                      ; an empty table
  mov r12, qword ptr [rbx + 24]
  mov r13, qword ptr [rbx + 16]
  xor r14d, r14d
  mov r15, qword ptr [rbx]
  mov r15, qword ptr [r15]
dd_loop:
  cmp r14, r15
  jae dd_done
  mov rax, qword ptr [rbx]
  mov rax, qword ptr [rax + 16]
  mov rsi, qword ptr [rax + r14*8]
  mov edx, dword ptr [rbx + 32]
  call rt_dict_hash
  lea rcx, [r12 - 1]
  and rax, rcx
dd_probe:
  cmp qword ptr [r13 + rax*8], 0
  je dd_put
  inc rax
  and rax, rcx
  jmp dd_probe
dd_put:
  lea rdx, [r14 + 1]
  mov qword ptr [r13 + rax*8], rdx
  inc r14
  jmp dd_loop
dd_close:                        ; rdx = the array of the keys or of the values: the item r12 is taken out
  mov rax, qword ptr [rdx + 16]
  lea rdi, [rax + r12*8]
  lea rsi, [rdi + 8]
  mov rcx, qword ptr [rdx]
  dec rcx
  mov qword ptr [rdx], rcx
  sub rcx, r12
  cld
  rep movsq
  ret
dd_done:
  mov eax, 1
  jmp dd_out
dd_miss:
  xor eax, eax
dd_out:
  pop r15
  pop r14
  pop r13
  pop r12
  pop rbx
dd_ret:
  ret
