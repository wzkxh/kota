#!/usr/bin/env python3
"""
emu.py - run a Windows x64 console .exe produced by kota.py inside a CPU emulator
(Unicorn), with fake kernel32 functions. Lets the compiler be tested on Linux/macOS
(or by Claude in its sandbox). Windows itself remains the final word.

    pip install unicorn pefile
    python tools/emu.py prog.exe ["stdin text with \\n escapes"]

Library use:  stdout, exit_code, error = run_pe(path, stdin=b"...")
Faked API: CreateFileW, DeleteFileW, GetFileSizeEx, ReadFile, WriteFile, CloseHandle (files of the host), GetStdHandle, WriteFile, SetConsoleOutputCP (no-op), ExitProcess,
the console functions of \\60..\\64 (see console_call),
GetProcessHeap, HeapAlloc (bump allocator), HeapFree (checked: double free / invalid block are errors, freed memory is filled with 0xDD), GetCommandLineW (cmdline=, default `C:\\test\\prog.exe`), GetLocalTime and GetSystemTimePreciseAsFileTime (the real clock, or the fixed time
given as run_pe(..., now=datetime, unix_us=microseconds)). Checks stack alignment at every call.
"""
import os, time
import struct
import sys


def run_pe(path, stdin=b"", max_insns=400_000_000, now=None, unix_us=None, cmdline=None, console=False, keys=None):
  import pefile
  from unicorn import Uc, UC_ARCH_X86, UC_MODE_64, UC_HOOK_CODE, UcError
  from unicorn.x86_const import (UC_X86_REG_RSP, UC_X86_REG_RIP, UC_X86_REG_RAX, UC_X86_REG_RCX,
                                 UC_X86_REG_RDX, UC_X86_REG_R8, UC_X86_REG_R9)
  pe = pefile.PE(path)
  base = pe.OPTIONAL_HEADER.ImageBase
  mu = Uc(UC_ARCH_X86, UC_MODE_64)
  mu.mem_map(base, pe.OPTIONAL_HEADER.SizeOfImage)
  mu.mem_write(base, pe.header[:pe.OPTIONAL_HEADER.SizeOfHeaders])
  for s in pe.sections:
    mu.mem_write(base + s.VirtualAddress, s.get_data())
  stub = 0x7ff000000000
  mu.mem_map(stub, 0x1000)
  stack_top = 0x2f0000
  mu.mem_map(0x200000, 0x100000)
  mu.mem_map(0x10000000, 0x4000000)          # heap
  heap = [0x10000000]
  blocks = {}                                   # live heap blocks: address -> size
  apis = {}
  for entry in pe.DIRECTORY_ENTRY_IMPORT:
    for imp in entry.imports:
      addr = stub + 0x10 * (len(apis) + 1)
      apis[addr] = imp.name.decode()
      mu.mem_write(imp.address, struct.pack("<Q", addr))
  out, inp, code, problems = bytearray(), bytearray(stdin), [None], []
  # keys (not None: stdin is a console): the events of the keyboard, (event type, key down, virtual key, UTF-16 unit)
  events = list(keys or [])
  files, next_handle = {}, [1000]                # open files: handle -> file object

  start_dir = os.getcwd()                         # SetCurrentDirectoryW moves the host process: it is put back at the end

  exits = {}                                      # process handle -> exit code

  finds = {}                                      # open FindFirstFileW searches: handle -> (list of names, index, directory)

  def wstr(uc, addr):                           # a zero-terminated UTF-16 string of the emulated memory -> str of the host (\\ is /)
    raw = bytearray()
    while True:
      w = bytes(uc.mem_read(addr + len(raw), 2))
      if w == b"\0\0":
        break
      raw += w
    s = raw.decode("utf-16-le", "surrogatepass").replace("\\", "/")
    return s[2:] if s[:3].upper() == "C:/" else s      # the root of the host is shown to the program as C:\

  def filetime(sec):                            # seconds of the host -> FILETIME (100 ns since 1601)
    return int(sec * 10_000_000) + 116444736000000000

  def fill_find(uc, addr, directory, name):     # WIN32_FIND_DATAW (592 bytes): attributes, 3 times, size, reserved, name (260 wchar), short name
    full = os.path.join(directory, name) if name not in (".", "..") else directory
    st = os.stat(full)
    attr = 0x10 if os.path.isdir(full) else 0x80
    ft = filetime(st.st_mtime)
    data = struct.pack("<I3QII8x", attr, ft, ft, ft, st.st_size >> 32, st.st_size & 0xFFFFFFFF)
    data += name.encode("utf-16-le", "surrogatepass")[:518].ljust(520, b"\0") + b"\0" * 28
    uc.mem_write(addr, data)

  # the fake console of stdout: a buffer of 80 x 300 cells, the window is the rows 100..124, the cursor is at its top. A change is written into
  # the output as a mark {..} (positions are those of the buffer). console=False (the library default, as when a test on Windows captures the
  # output): stdout is not a console, the functions fail.
  screen = {"attr": 7, "x": 0, "y": 100}
  CONSOLE_APIS = ("SetConsoleTitleW", "GetConsoleScreenBufferInfo", "SetConsoleTextAttribute", "SetConsoleCursorPosition",
                  "FillConsoleOutputCharacterW", "FillConsoleOutputAttribute")

  def console_call(uc, name, rcx, rdx, r8, r9, rsp):
    if name == "SetConsoleTitleW":
      raw = bytearray()
      while True:
        w = bytes(uc.mem_read(rcx + len(raw), 2))
        if w == b"\0\0":
          break
        raw += w
      if not console:
        return 0
      out.extend(("{title " + raw.decode("utf-16-le", "replace") + "}").encode())
      return 1
    if not console or rcx & 0xffffffff != 0xfffffff5:
      return 0
    if name == "GetConsoleScreenBufferInfo":
      uc.mem_write(rdx, struct.pack("<11h", 80, 300, screen["x"], screen["y"], screen["attr"], 0, 100, 79, 124, 80, 25))
    elif name == "SetConsoleTextAttribute":
      screen["attr"] = rdx & 0xffff
      out.extend(b"{color %d}" % screen["attr"])
    elif name == "SetConsoleCursorPosition":
      x, y = rdx & 0xffff, rdx >> 16 & 0xffff
      if x >= 80 or y >= 300:
        return 0
      screen["x"], screen["y"] = x, y
      out.extend(b"{pos %d,%d}" % (y, x))
    else:                                        # the two fills: (handle, character or colors, count, start, &written)
      what = b"fill" if name == "FillConsoleOutputCharacterW" else b"fillcolor"
      out.extend(b"{%s %d x%d at %d,%d}" % (what, rdx & 0xffff, r8 & 0xffffffff, r9 >> 16 & 0xffff, r9 & 0xffff))
      uc.mem_write(struct.unpack("<Q", uc.mem_read(rsp + 0x28, 8))[0], struct.pack("<I", r8 & 0xffffffff))
    return 1

  def hook(uc, addr, size, _):
    if addr not in apis:
      return
    name = apis[addr]
    rsp = uc.reg_read(UC_X86_REG_RSP)
    if rsp % 16 != 8:
      problems.append(f"misaligned stack at call of {name}: rsp={rsp:#x}")
      uc.emu_stop()
      return
    ret = struct.unpack("<Q", uc.mem_read(rsp, 8))[0]
    rcx, rdx, r8, r9 = [uc.reg_read(r) for r in (UC_X86_REG_RCX, UC_X86_REG_RDX,
                                                 UC_X86_REG_R8, UC_X86_REG_R9)]
    rax = 1
    if name in CONSOLE_APIS:
      rax = console_call(uc, name, rcx, rdx, r8, r9, rsp)
    elif name == "GetStdHandle":
      rax = rcx & 0xffffffff
    elif name == "GetConsoleMode":                 # stdin is a console only with `keys`
      rax = 1 if keys is not None and rcx & 0xffffffff == 0xfffffff6 else 0
      if rax:
        uc.mem_write(rdx, struct.pack("<I", 7))
    elif name in ("PeekConsoleInputW", "ReadConsoleInputW"):
      if not events and name == "ReadConsoleInputW":   # Windows would wait for ever
        problems.append("ReadConsoleInputW: no more keys")
        uc.emu_stop()
        return
      if events:
        kind, down, vk, char = events[0]
        uc.mem_write(rdx, struct.pack("<HHIHHHHI", kind, 0, down, 1, vk, 0, char, 0))
        if name == "ReadConsoleInputW":
          events.pop(0)
      uc.mem_write(r9, struct.pack("<I", 1 if events or name == "ReadConsoleInputW" else 0))
    elif name == "SetConsoleMode":
      rax = 1
    elif name == "WriteFile" and rcx in files:
      try:
        files[rcx].write(bytes(uc.mem_read(rdx, r8)))
        uc.mem_write(r9, struct.pack("<I", r8))
      except OSError:
        rax = 0
    elif name == "WriteFile":
      data = bytes(uc.mem_read(rdx, r8))
      out.extend(data)
      if console and rcx == 0xfffffff5:            # the cursor of the fake console moves with what is written
        for ch in data.decode("utf-8", "replace"):
          if ch == "\n":
            screen["x"], screen["y"] = 0, screen["y"] + 1
          elif ch == "\r":
            screen["x"] = 0
          else:
            screen["x"] += 1
            if screen["x"] == 80:
              screen["x"], screen["y"] = 0, screen["y"] + 1
        screen["y"] = min(screen["y"], 299)
      uc.mem_write(r9, struct.pack("<I", r8))
    elif name == "CreateFileW":                    # the name is UTF-16; INVALID_HANDLE_VALUE if the file cannot be opened
      raw = bytearray()
      while True:
        w = bytes(uc.mem_read(rcx + len(raw), 2))
        if w == b"\0\0":
          break
        raw += w
      disposition = struct.unpack("<I", uc.mem_read(rsp + 0x28, 4))[0]
      mode = {2: "wb", 3: "rb", 4: "ab"}[disposition]     # CREATE_ALWAYS, OPEN_EXISTING, OPEN_ALWAYS (used to append)
      try:
        files[next_handle[0]] = open(raw.decode("utf-16-le", "surrogatepass"), mode, buffering=0)
        rax = next_handle[0]
        next_handle[0] += 1
      except (OSError, ValueError):
        rax = 0xFFFFFFFFFFFFFFFF
    elif name == "DeleteFileW":                    # 1 if the file of the host is deleted
      raw = bytearray()
      while True:
        w = bytes(uc.mem_read(rcx + len(raw), 2))
        if w == b"\0\0":
          break
        raw += w
      try:
        os.remove(raw.decode("utf-16-le", "surrogatepass"))
        rax = 1
      except (OSError, ValueError):
        rax = 0
    elif name == "GetEnvironmentVariableW":         # the names are case-insensitive, as on Windows; rax = the size with the 0 if the buffer is too small
      key = wstr(uc, rcx)
      val = next((v for k, v in os.environ.items() if k.upper() == key.upper()), None)
      if val is None:
        rax = 0
      else:
        raw = val.encode("utf-16-le", "surrogatepass")
        units = len(raw) // 2
        if r8 < units + 1 or rdx == 0:
          rax = units + 1
        else:
          uc.mem_write(rdx, raw + b"\0\0")
          rax = units
    elif name == "FileTimeToLocalFileTime":        # the offset of the host now (as Windows does: the current time zone and daylight saving)
      ft = struct.unpack("<Q", bytes(uc.mem_read(rcx, 8)))[0]
      uc.mem_write(rdx, struct.pack("<Q", ft + __import__("time").localtime().tm_gmtoff * 10_000_000))
    elif name == "FileTimeToSystemTime":
      import datetime
      ft = struct.unpack("<Q", bytes(uc.mem_read(rcx, 8)))[0]
      t = datetime.datetime(1601, 1, 1) + datetime.timedelta(microseconds=ft // 10)
      uc.mem_write(rdx, struct.pack("<8H", t.year, t.month, (t.weekday() + 1) % 7, t.day, t.hour, t.minute, t.second, t.microsecond // 1000))
    elif name in ("SystemTimeToTzSpecificLocalTime", "SystemTimeToFileTime"):
      import datetime, time
      src = rdx if name == "SystemTimeToTzSpecificLocalTime" else rcx
      y, m, _, d, hh, mm, ss, ms = struct.unpack("<8H", bytes(uc.mem_read(src, 16)))
      t = datetime.datetime(y, m, d, hh, mm, ss, ms * 1000)
      if name == "SystemTimeToFileTime":
        uc.mem_write(rdx, struct.pack("<Q", (t - datetime.datetime(1601, 1, 1)) // datetime.timedelta(microseconds=1) * 10))
      else:                                        # the offset of the host on that date
        t += datetime.timedelta(seconds=time.localtime(t.replace(tzinfo=datetime.timezone.utc).timestamp()).tm_gmtoff)
        uc.mem_write(r8, struct.pack("<8H", t.year, t.month, (t.weekday() + 1) % 7, t.day, t.hour, t.minute, t.second, t.microsecond // 1000))
    elif name == "CreateProcessW":
      import re
      raw = bytearray()
      while bytes(uc.mem_read(rdx + len(raw), 2)) != b"\0\0":
        raw += bytes(uc.mem_read(rdx + len(raw), 2))
      line = raw.decode("utf-16-le", "surrogatepass")
      prog = re.match(r'"([^"]*)"', line).group(1).replace("\\", "/")
      prog = prog[2:] if prog[:3].upper() == "C:/" else prog
      if prog in ("cmd", "cmd.exe"):
        status = 0
      elif os.path.isfile(prog):
        o, status, err = run_pe(prog, b"", max_insns, now, unix_us, cmdline=line)
        out.extend(o)
        if err:
          problems.append("child: " + err)
      else:
        rax = status = None
        rax = 0
      if status is not None:
        h = next_handle[0]
        next_handle[0] += 2
        exits[h] = status
        pi = struct.unpack("<Q", bytes(uc.mem_read(rsp + 0x50, 8)))[0]   # the 10th argument
        uc.mem_write(pi, struct.pack("<QQII", h, h + 1, 1, 1))
    elif name == "WaitForSingleObject":
      rax = 0
    elif name == "GetExitCodeProcess":
      uc.mem_write(rdx, struct.pack("<I", exits[rcx] & 0xFFFFFFFF))
    elif name == "GetFullPathNameW":
      import ntpath
      raw = bytearray()
      while bytes(uc.mem_read(rcx + len(raw), 2)) != b"\0\0":
        raw += bytes(uc.mem_read(rcx + len(raw), 2))
      p = raw.decode("utf-16-le", "surrogatepass")
      full = ntpath.normpath(ntpath.join("C:" + os.getcwd().replace("/", "\\"), p))
      if p.endswith(("\\", "/")) and not full.endswith("\\"):
        full += "\\"
      raw = full.encode("utf-16-le", "surrogatepass")
      if rdx < len(raw) // 2 + 1:
        rax = len(raw) // 2 + 1
      else:
        uc.mem_write(r8, raw + b"\0\0")
        rax = len(raw) // 2
    elif name == "SetCurrentDirectoryW":
      try:
        os.chdir(wstr(uc, rcx))
      except (OSError, ValueError):
        rax = 0
    elif name == "GetModuleFileNameW":
      raw = ("C:" + os.path.join(start_dir, path).replace("/", "\\")).encode("utf-16-le", "surrogatepass")
      uc.mem_write(rdx, raw + b"\0\0")
      rax = len(raw) // 2
    elif name == "GetFileAttributesW":             # FILE_ATTRIBUTE_DIRECTORY 0x10, FILE_ATTRIBUTE_NORMAL 0x80, INVALID_FILE_ATTRIBUTES 0xFFFFFFFF
      p = wstr(uc, rcx)
      rax = 0x10 if os.path.isdir(p) else 0x80 if os.path.exists(p) else 0xFFFFFFFF
    elif name == "GetFileAttributesExW":           # WIN32_FILE_ATTRIBUTE_DATA (36 bytes): attributes, 3 times, size high, size low
      p = wstr(uc, rcx)
      if os.path.exists(p):
        st = os.stat(p)
        ft = filetime(st.st_mtime)
        uc.mem_write(r8, struct.pack("<I3QII", 0x10 if os.path.isdir(p) else 0x80, ft, ft, ft, st.st_size >> 32, st.st_size & 0xFFFFFFFF))
      else:
        rax = 0
    elif name in ("CreateDirectoryW", "RemoveDirectoryW"):
      try:
        (os.mkdir if name == "CreateDirectoryW" else os.rmdir)(wstr(uc, rcx))
      except (OSError, ValueError):
        rax = 0
    elif name == "MoveFileW":                      # fails if the new name exists
      try:
        if os.path.exists(wstr(uc, rdx)):
          raise OSError
        os.rename(wstr(uc, rcx), wstr(uc, rdx))
      except (OSError, ValueError):
        rax = 0
    elif name == "FindFirstFileW":                 # the pattern is `dir\\*`: "." and ".." and then the names
      p = wstr(uc, rcx)
      d = p[:-2] if p.endswith("/*") else p
      try:
        names = [".", ".."] + sorted(os.listdir(d or "."))
        fill_find(uc, rdx, d or ".", names[0])
        finds[next_handle[0]] = [names, 1, d or "."]
        rax = next_handle[0]
        next_handle[0] += 1
      except (OSError, ValueError):
        rax = 0xFFFFFFFFFFFFFFFF
    elif name == "FindNextFileW":
      st = finds[rcx]
      if st[1] < len(st[0]):
        fill_find(uc, rdx, st[2], st[0][st[1]])
        st[1] += 1
      else:
        rax = 0
    elif name == "FindClose":
      finds.pop(rcx, None)
    elif name == "GetFileSizeEx":
      f = files[rcx]
      pos = f.tell()
      f.seek(0, 2)
      uc.mem_write(rdx, struct.pack("<Q", f.tell()))
      f.seek(pos)
    elif name == "ReadFile" and rcx in files:
      data = files[rcx].read(r8)
      uc.mem_write(rdx, data)
      uc.mem_write(r9, struct.pack("<I", len(data)))
    elif name == "CloseHandle":
      if rcx in files:
        files.pop(rcx).close()
    elif name == "ReadFile":
      data = bytes(inp[:r8])
      line = data.split(b"\n")[0] + b"\n" if b"\n" in data else data
      del inp[:len(line)]
      uc.mem_write(rdx, line)
      uc.mem_write(r9, struct.pack("<I", len(line)))
    elif name == "GetLocalTime":                  # SYSTEMTIME: year, month, weekday (0 = Sunday), day, hour, minute, second, ms
      import datetime
      t = now or datetime.datetime.now()
      uc.mem_write(rcx, struct.pack("<8H", t.year, t.month, (t.weekday() + 1) % 7, t.day, t.hour, t.minute, t.second,
                                    t.microsecond // 1000))
    elif name == "GetSystemTimePreciseAsFileTime":   # 100 ns since 1601
      import time
      us = unix_us if unix_us is not None else int(time.time() * 1_000_000)
      uc.mem_write(rcx, struct.pack("<Q", us * 10 + 116444736000000000))
    elif name == "GetCommandLineW":               # the command line (a str): the program name and the arguments as Windows gives them
      raw = (cmdline if cmdline is not None else "C:\\test\\prog.exe").encode("utf-16-le", "surrogatepass") + b"\0\0"
      rax = heap[0]
      heap[0] += (len(raw) + 15) // 16 * 16
      uc.mem_write(rax, raw)
    elif name == "Sleep":                        # milliseconds (waits at most 2 s here)
      import time
      time.sleep(min(rcx & 0xffffffff, 2000) / 1000)
    elif name == "GetProcessHeap":
      rax = 1
    elif name == "HeapAlloc":
      rax = heap[0]
      heap[0] += (r8 + 15) // 16 * 16
      blocks[rax] = r8
    elif name == "HeapSize":
      if r8 not in blocks:
        problems.append(f"HeapSize of an invalid block {r8:#x}")
        uc.emu_stop()
        return
      rax = blocks[r8]
    elif name == "HeapReAlloc":                 # always moves, so that a stale pointer is seen: the old block is poisoned
      if r8 not in blocks:
        problems.append(f"HeapReAlloc of an invalid block {r8:#x}")
        uc.emu_stop()
        return
      size, old = uc.reg_read(UC_X86_REG_R9), blocks.pop(r8)
      rax = heap[0]
      heap[0] += (size + 15) // 16 * 16
      blocks[rax] = size
      uc.mem_write(rax, bytes(uc.mem_read(r8, min(old, size))))
      uc.mem_write(r8, b"\xDD" * old)
    elif name == "HeapFree":                    # checks: the block is live (no double free, no invalid pointer); its memory is poisoned
      if r8 not in blocks:
        problems.append(f"HeapFree of an invalid or already freed block {r8:#x}")
        uc.emu_stop()
        return
      uc.mem_write(r8, b"\xDD" * blocks.pop(r8))
    elif name == "ExitProcess":
      code[0] = rcx & 0xffffffff
      uc.emu_stop()
      return
    uc.reg_write(UC_X86_REG_RAX, rax)
    uc.reg_write(UC_X86_REG_RSP, rsp + 8)
    uc.reg_write(UC_X86_REG_RIP, ret)

  mu.hook_add(UC_HOOK_CODE, hook, begin=stub, end=stub + 0x1000)
  mu.mem_write(stack_top - 8, struct.pack("<Q", stub))      # fake return address (rsp % 16 == 8)
  mu.reg_write(UC_X86_REG_RSP, stack_top - 8)
  error = None
  try:
    mu.emu_start(base + pe.OPTIONAL_HEADER.AddressOfEntryPoint, 0, count=max_insns)
  except UcError as e:
    error = f"emulator error: {e} at rip={mu.reg_read(UC_X86_REG_RIP):#x}"
  if problems:
    error = problems[0]
  if code[0] is None and error is None:
    error = "program did not call ExitProcess (instruction limit?)"
  os.chdir(start_dir)
  return bytes(out), code[0], error


if __name__ == "__main__":
  data = sys.argv[2].encode().decode("unicode_escape").encode() if len(sys.argv) > 2 else b""
  o, c, e = run_pe(sys.argv[1], data, console=True)
  sys.stdout.write(o.decode("utf-8", "replace"))
  print(f"[exit code {c}]" + (f" [{e}]" if e else ""))
