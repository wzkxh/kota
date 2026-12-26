import ctypes
from ctypes import wintypes

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
k32.GetSystemTimeAsFileTime.argtypes = [ctypes.POINTER(ctypes.c_uint64)]
k32.GetSystemTimeAsFileTime.restype = None
k32.FileTimeToLocalFileTime.argtypes = [ ctypes.POINTER(ctypes.c_uint64),
                                         ctypes.POINTER(ctypes.c_uint64) ]
k32.FileTimeToLocalFileTime.restype = wintypes.BOOL

def get_tz_offset_us():
  ft_utc = ctypes.c_uint64()
  ft_loc = ctypes.c_uint64()
  k32.GetSystemTimeAsFileTime(ctypes.byref(ft_utc))
  if not k32.FileTimeToLocalFileTime(ctypes.byref(ft_utc), ctypes.byref(ft_loc)):
    raise ctypes.WinError(ctypes.get_last_error())
  return (ft_loc.value - ft_utc.value) // 10

tz_us = get_tz_offset_us()
print('tz_offset_us:', tz_us)
print('minutes:', tz_us // 60_000_000)
print('hours:', tz_us / 3_600_000_000)

