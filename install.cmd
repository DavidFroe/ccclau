@echo off
rem Windows-Installation von clau (cmd). Installiert fehlendes Git for Windows und Python automatisch und startet dann install.sh in Git Bash.
rem   curl -fsSL https://raw.githubusercontent.com/DavidFroe/ccclau/main/install.cmd -o %TEMP%\ccclau.cmd && %TEMP%\ccclau.cmd
rem Git wird in dieser Reihenfolge besorgt (ohne Administrator-Rechte moeglich):
rem   1. winget (nur fuer den Benutzer)  2. winget (ganzer Rechner)  3. PortableGit von GitHub (Ordner im Benutzerprofil)
rem Mit CLAU_JA=1 wird nichts gefragt.
setlocal

call :suche_bash
if defined GITBASH goto :git_ok

echo Git for Windows fehlt. Es wird fuer clau gebraucht (Git Bash).
if "%CLAU_JA%"=="1" goto :los
set "ANTW=J"
set /p "ANTW=Jetzt automatisch installieren? [J/n] "
if /i "%ANTW:~0,1%"=="n" goto :abbruch
:los
echo [1/3] winget, nur fuer diesen Benutzer ...
winget install --id Git.Git -e --source winget --scope user --silent --accept-package-agreements --accept-source-agreements
call :suche_bash
if defined GITBASH goto :git_ok

echo [2/3] winget, ganzer Rechner (Windows fragt evtl. nach Administrator-Rechten) ...
winget install --id Git.Git -e --source winget --silent --accept-package-agreements --accept-source-agreements
call :suche_bash
if defined GITBASH goto :git_ok

echo [3/3] PortableGit von GitHub (ohne Installer, ohne Administrator) ...
set "PGARCH=64-bit"
if /i "%PROCESSOR_ARCHITECTURE%"=="ARM64" set "PGARCH=arm64"
set "PGDIR=%LOCALAPPDATA%\Programs\PortableGit"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; Write-Host '  lade herunter (ca. 60 MB, das dauert etwas) ...'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; $r=Invoke-RestMethod 'https://api.github.com/repos/git-for-windows/git/releases/latest' -Headers @{'User-Agent'='clau-install'}; $a=$r.assets | Where-Object { $_.name -like 'PortableGit-*-%PGARCH%.7z.exe' } | Select-Object -First 1; if(-not $a){throw 'kein PortableGit-Archiv gefunden'}; $f=Join-Path $env:TEMP 'PortableGit.exe'; Invoke-WebRequest $a.browser_download_url -OutFile $f -UseBasicParsing; Write-Host '  entpacke (1-3 Minuten, bitte warten) ...'; & $f -o \"$env:PGDIR\" -y | Out-Null; Write-Host '  fertig.'"
call :suche_bash
if defined GITBASH goto :git_ok

echo.
echo Git Bash konnte nicht automatisch installiert werden.
echo Bitte Git for Windows von https://git-scm.com installieren (oder cmd als Administrator starten) und dieses Skript erneut starten.
exit /b 1

:abbruch
echo Abgebrochen. Git von https://git-scm.com installieren und dieses Skript erneut starten.
exit /b 1

:git_ok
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
if not defined GITBASH if exist "%LOCALAPPDATA%\Programs\PortableGit\bin\bash.exe" set "GITBASH=%LOCALAPPDATA%\Programs\PortableGit\bin\bash.exe"
exit /b 0
