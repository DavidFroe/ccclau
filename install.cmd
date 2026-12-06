@echo off
rem Windows-Installation von clau (cmd). Installiert fehlendes Git for Windows und Python per winget und startet dann install.sh in Git Bash.
rem   curl -fsSL https://raw.githubusercontent.com/DavidFroe/ccclau/main/install.cmd -o %TEMP%\ccclau.cmd && %TEMP%\ccclau.cmd
rem Am besten direkt am Windows-Rechner starten (in einer SSH-Sitzung kann Windows keine Administrator-Rueckfrage zeigen).
setlocal

call :suche_bash
if not defined GITBASH (
  echo Git for Windows fehlt - installiere es ...
  winget install --id Git.Git -e --source winget --scope user --silent --accept-package-agreements --accept-source-agreements
  call :suche_bash
)
if not defined GITBASH (
  winget install --id Git.Git -e --source winget --silent --accept-package-agreements --accept-source-agreements
  call :suche_bash
)
if not defined GITBASH (
  echo Git Bash wurde nicht gefunden. Entweder die Windows-Rueckfrage mit Ja bestaetigen bzw. cmd als Administrator starten,
  echo oder Git for Windows von https://git-scm.com installieren und dieses Skript erneut starten.
  echo In einer SSH-Sitzung ist keine Rueckfrage moeglich - dann direkt am Windows-Rechner ausfuehren.
  exit /b 1
)

python --version >nul 2>&1 || py -3 --version >nul 2>&1 || (
  echo Python fehlt - installiere es ...
  winget install --id Python.Python.3.12 -e --source winget --scope user --silent --accept-package-agreements --accept-source-agreements
  if errorlevel 1 winget install --id Python.Python.3.12 -e --source winget --silent --accept-package-agreements --accept-source-agreements
  if errorlevel 1 echo Python konnte nicht installiert werden - bitte von https://www.python.org installieren.
)

"%GITBASH%" -lc "curl -fsSL https://raw.githubusercontent.com/DavidFroe/ccclau/main/install.sh | bash"
if errorlevel 1 exit /b 1
echo.
echo Fertig. Neues Fenster oeffnen und "clau" starten. Claude Code selbst: PowerShell: irm https://claude.ai/install.ps1 ^| iex
exit /b 0

:suche_bash
set "GITBASH="
set "GITROOT="
for %%k in ("HKLM\SOFTWARE\GitForWindows" "HKCU\SOFTWARE\GitForWindows") do (
  if not defined GITROOT for /f "tokens=2,*" %%a in ('reg query %%k /v InstallPath 2^>nul ^| find "InstallPath"') do set "GITROOT=%%b"
)
if defined GITROOT if exist "%GITROOT%\bin\bash.exe" set "GITBASH=%GITROOT%\bin\bash.exe"
if not defined GITBASH if exist "%ProgramFiles%\Git\bin\bash.exe" set "GITBASH=%ProgramFiles%\Git\bin\bash.exe"
if not defined GITBASH if exist "%LOCALAPPDATA%\Programs\Git\bin\bash.exe" set "GITBASH=%LOCALAPPDATA%\Programs\Git\bin\bash.exe"
exit /b 0
