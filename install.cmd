@echo off
rem Windows-Installation von clau (cmd). Installiert fehlendes Git for Windows und Python per winget und startet dann install.sh in Git Bash.
rem   curl -fsSL https://raw.githubusercontent.com/DavidFroe/ccclau/main/install.cmd -o %TEMP%\ccclau.cmd && %TEMP%\ccclau.cmd
setlocal

call :suche_bash
if not defined GITBASH (
  echo Git for Windows fehlt - installiere es ...
  winget install --id Git.Git -e --silent --accept-package-agreements --accept-source-agreements
  if errorlevel 1 echo Die Installation von Git wurde nicht abgeschlossen. Bitte die Windows-Rueckfrage mit Ja bestaetigen oder cmd als Administrator starten.
  call :suche_bash
)
if not defined GITBASH (
  echo Git Bash wurde nicht gefunden. Bitte Git for Windows von https://git-scm.com installieren und dieses Skript erneut starten.
  exit /b 1
)

python --version >nul 2>&1 || py -3 --version >nul 2>&1 || (
  echo Python fehlt - installiere es ...
  winget install --id Python.Python.3.12 -e --silent --accept-package-agreements --accept-source-agreements
  if errorlevel 1 echo Die Installation von Python wurde nicht abgeschlossen. Bitte die Windows-Rueckfrage mit Ja bestaetigen oder cmd als Administrator starten.
)

"%GITBASH%" -lc "curl -fsSL https://raw.githubusercontent.com/DavidFroe/ccclau/main/install.sh | bash"
if errorlevel 1 exit /b 1
echo.
echo Fertig. Neues Fenster oeffnen und "clau" starten. Claude Code selbst: PowerShell: irm https://claude.ai/install.ps1 ^| iex
exit /b 0

:suche_bash
set "GITBASH="
if exist "%ProgramFiles%\Git\bin\bash.exe" set "GITBASH=%ProgramFiles%\Git\bin\bash.exe"
if not defined GITBASH if exist "%LOCALAPPDATA%\Programs\Git\bin\bash.exe" set "GITBASH=%LOCALAPPDATA%\Programs\Git\bin\bash.exe"
exit /b 0
