@echo off
rem Change COM3 to your serial port, and the image paths to your own disks.
cd /d "%~dp0"
python q601a_fdd.py COM3 -1 "..\blockout-q601a\BLOCKOUT_Q601A.img" -2 "..\camelforth-q601a\CAMELFORTH_Q601A.img"
pause
