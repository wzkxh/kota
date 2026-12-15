# encoding: utf-8
#https://github.com/tartley/colorama/tree/master/colorama
#https://github.com/lskbr/colorconsole

__doc__ = '''export:
st(title)
sc([fgcolor[,bgcolor]]) default white, colors are from 'kbgcrmywKBGCRMYW' can be '<fg><bg>'
sp([row[,col]]) 0-based, default 0
ws([str]) print arg or ' '
wl([str]) print arg and newline, or only newline'''

import ctypes,atexit

try:
  import win32console
  co_orig_cp = win32console.GetConsoleOutputCP()
  win32console.SetConsoleOutputCP(65001)
  co_stdout = win32console.GetStdHandle(win32console.STD_OUTPUT_HANDLE)
  atexit.register( lambda: win32console.SetConsoleOutputCP(co_orig_cp) )

  co_kernel32 = ctypes.windll.kernel32
  co_stdout_int = co_kernel32.GetStdHandle(win32console.STD_OUTPUT_HANDLE)

  #assert win32console.FOREGROUND_BLUE==1
  #assert win32console.FOREGROUND_GREEN==2
  #assert win32console.FOREGROUND_RED==4
  #assert win32console.FOREGROUND_INTENSITY==8
  #assert win32console.BACKGROUND_BLUE==1<<4
  #assert win32console.BACKGROUND_GREEN==2<<4
  #assert win32console.BACKGROUND_RED==4<<4
  #assert win32console.BACKGROUND_INTENSITY==8<<4

  def ws(s=' '): co_stdout.WriteConsole(s)
  def wl(s=''): co_stdout.WriteConsole(s+'\n')

  def sp( row=0, col=0 ):
    co_kernel32.SetConsoleCursorPosition( co_stdout_int, row*65536+col )

except ModuleNotFoundError: # get implementation from utils.py

  import sys
  co_kernel32 = ctypes.windll.kernel32
  _std_out_handle = ctypes.windll.kernel32.GetStdHandle(-11)
  class W32Console:
    def __init__( self ):
      self._handle = _std_out_handle
    def SetConsoleTextAttribute( self, attr ):
      ctypes.windll.kernel32.SetConsoleTextAttribute( self._handle, attr )
  co_stdout = W32Console()

  def sp( row=0, col=0, handle=_std_out_handle):
    return ctypes.windll.kernel32.SetConsoleCursorPosition( handle, row*65536+col )
  def ws(s=' '):
    sys.stdout.write(s)
    sys.stdout.flush()
  def wl(s=''):
    f = sys.stdout
    if len(s)==0:
      f.write("\n")
      return
    for e in s:
      s1=str(e)
      try:
        f.write(s1)
      except UnicodeEncodeError:
        for c in s1:
          if ord(c)<128:
            f.write(c)
          else:
            f.write('^%04X'%ord(c))
    f.flush()

def st( title:str ): co_kernel32.SetConsoleTitleW( title )

def sc( fg="w", bg="k" ):
  if len(fg)==2:
    bg=fg[1:]; fg=fg[:1]
  f = "kbgcrmywKBGCRMYW".index(fg)
  if f<0: f=7
  b = "kbgcrmywKBGCRMYW".index(bg)
  if b<0: b=0
  co_stdout.SetConsoleTextAttribute(f|(b<<4))

atexit.register( sc )

if __name__=="__main__":
  import sys
  ws('sys.version: '); wl(sys.version)
  for b in "kbgcrmywKBGCRMYW":
    wl()
    for f in "kbgcrmywKBGCRMYW":
      sc(f,b); ws("%c/%c "%(f,b))
  sc("w","k")

