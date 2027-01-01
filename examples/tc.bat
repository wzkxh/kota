@echo off
rem Test compilation
if "%~1"=="" goto run_sequence

REM Executed when an argument is provided
kota.py %1.ko
if errorlevel 1 echo ERROR in %1.ko
del %1.exe
goto :eof

:run_sequence
call "%~f0" bigint
call "%~f0" binary_search
call "%~f0" blake2s
call "%~f0" calc
call "%~f0" console
call "%~f0" containers
call "%~f0" count_down
call "%~f0" dates
call "%~f0" dirsizes
call "%~f0" div-mod
call "%~f0" double_list
call "%~f0" e_spigot
call "%~f0" format_sample
call "%~f0" hex_dump
call "%~f0" lines
call "%~f0" linked_list
call "%~f0" lru_cache
call "%~f0" mandelbrot
call "%~f0" mandelbrot_ppm
call "%~f0" matrices_float
call "%~f0" matrices_int
call "%~f0" md5
call "%~f0" pi_spigot
call "%~f0" security
call "%~f0" security_demo
call "%~f0" sort
call "%~f0" test_getch
call "%~f0" tetris
call "%~f0" tree
call "%~f0" walkdirs
call "%~f0" xchacha20
call "%~f0" life\life1
call "%~f0" life\life2_mp4
call "%~f0" life\life3_aging_mp4
call "%~f0" life\life4_text
call "%~f0" rosettacode\10001th_prime
goto :eof

