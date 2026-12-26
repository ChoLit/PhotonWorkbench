@echo off
setlocal
where matlab.exe >nul 2>&1
if errorlevel 1 (
 echo MATLAB not found. Open MATLAB, change to this directory and run photon_workbench.
 pause
 exit /b 1
)
start "" matlab.exe -nosplash -desktop -sd "%~dp0." -r "photon_workbench"
