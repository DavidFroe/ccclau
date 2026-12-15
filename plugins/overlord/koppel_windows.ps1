# Kopplungs-Login "ccclau" für das Leuchtfeuer (Windows). Läuft als Administrator (die Aufrufer-Seite startet es per UAC).
#   koppel_windows.ps1 -Aktion auf -RealUser <name> -PwFile <datei> -Dauer <sek> -OverlordPy <pfad> -KoppelPy <pfad> -Python <pfad>
#   koppel_windows.ps1 -Aktion ab
# HINWEIS: Auf Windows noch nicht praktisch erprobt – bitte beim ersten Einsatz die Ausgabe beobachten.
param(
  [string]$Aktion = 'ab', [string]$RealUser = '', [string]$PwFile = '', [int]$Dauer = 300,
  [string]$OverlordPy = '', [string]$KoppelPy = '', [string]$Python = ''
)
$ErrorActionPreference = 'Stop'
$Konto   = 'ccclau'
$SshDir  = Join-Path $env:ProgramData 'ssh'
$Cfg     = Join-Path $SshDir 'sshd_config'
$Vorher  = Join-Path $SshDir 'sshd_config.clau-vorher'
$Run     = Join-Path $env:ProgramData 'clau-koppeln'
$Regel   = 'OpenSSH-Server-In-TCP'

function Pruefe-Admin {
  $id = [Security.Principal.WindowsIdentity]::GetCurrent()
  if (-not (New-Object Security.Principal.WindowsPrincipal $id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Administrator-Rechte nötig (Windows fragt per Rückfrage).'
  }
}

function Abbauen {
  if (Test-Path $Vorher) { Move-Item $Vorher $Cfg -Force }
  if (Get-LocalUser -Name $Konto -ErrorAction SilentlyContinue) { Remove-LocalUser -Name $Konto }
  if (Test-Path (Join-Path $Run 'regel-neu')) { Remove-NetFirewallRule -Name $Regel -ErrorAction SilentlyContinue }
  if (Test-Path (Join-Path $Run 'sshd-war-aus')) { Stop-Service sshd -ErrorAction SilentlyContinue }
  elseif (Get-Service sshd -ErrorAction SilentlyContinue) { Restart-Service sshd -ErrorAction SilentlyContinue }
  if (Test-Path $Run) { Remove-Item $Run -Recurse -Force -ErrorAction SilentlyContinue }
}

function ClientSshd {
  Pruefe-Admin
  $c = Get-WindowsCapability -Online -Name 'OpenSSH.Server*' | Select-Object -First 1
  if ($c.State -ne 'Installed') { Write-Host 'Installiere OpenSSH-Server ...'; Add-WindowsCapability -Online -Name $c.Name | Out-Null }
  Set-Service sshd -StartupType Automatic
  Start-Service sshd
  if (-not (Get-NetFirewallRule -Name $Regel -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -Name $Regel -DisplayName 'OpenSSH Server' -Enabled True -Direction Inbound -Protocol TCP -Action Allow -LocalPort 22 -Profile Private,Domain | Out-Null
  }
  Write-Host 'OpenSSH-Server läuft. Hinweis: WireGuard/VPN-Schnittstellen gelten in Windows oft als "öffentlich" – dann Port 22 dafür freigeben.'
}

function Auf {
  Pruefe-Admin
  if ($RealUser -notmatch '^[A-Za-z0-9._ -]{1,64}$') { throw 'Benutzername ungültig' }
  if (-not (Test-Path $PwFile)) { throw 'Passwortdatei fehlt' }
  foreach ($p in @($OverlordPy, $KoppelPy, $Python)) { if (-not (Test-Path $p)) { throw "Pfad fehlt: $p" } }
  Abbauen
  New-Item -ItemType Directory -Force -Path $Run | Out-Null

  # 1. OpenSSH-Server sicherstellen
  $c = Get-WindowsCapability -Online -Name 'OpenSSH.Server*' | Select-Object -First 1
  if ($c.State -ne 'Installed') { Write-Host 'Installiere OpenSSH-Server ...'; Add-WindowsCapability -Online -Name $c.Name | Out-Null }
  $svc = Get-Service sshd
  if ($svc.Status -ne 'Running') { New-Item -ItemType File -Force -Path (Join-Path $Run 'sshd-war-aus') | Out-Null }

  # 2. Firewall (alle Netzprofile, damit auch WireGuard/VPN-Schnittstellen gehen; nur Port 22, nur für das Zeitfenster)
  if (-not (Get-NetFirewallRule -Name $Regel -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -Name $Regel -DisplayName 'OpenSSH Server (clau Kopplung)' -Enabled True -Direction Inbound `
      -Protocol TCP -Action Allow -LocalPort 22 -Profile Any | Out-Null
    New-Item -ItemType File -Force -Path (Join-Path $Run 'regel-neu') | Out-Null
  }

  # 3. Spezial-Login mit Einmal-Passwort
  $pw = (Get-Content $PwFile -Raw).Trim()
  New-LocalUser -Name $Konto -Password (ConvertTo-SecureString $pw -AsPlainText -Force) -PasswordNeverExpires `
    -UserMayNotChangePassword -Description 'clau Kopplung (zeitweilig)' | Out-Null
  # Das Konto darf nur in den Austauschordner schreiben
  icacls $Run /inheritance:r /grant "Administrators:(OI)(CI)F" /grant "SYSTEM:(OI)(CI)F" /grant "${Konto}:(OI)(CI)M" | Out-Null

  # 4. sshd: nur dieser Login, nur Passwort, nur der eine Befehl (ForceCommand)
  if (-not (Test-Path $Vorher)) { Copy-Item $Cfg $Vorher -Force }
  $py = $Python -replace '\\', '/'
  $kp = $KoppelPy -replace '\\', '/'
  $block = @"

# clau-Kopplung (zeitweilig, wird entfernt)
Match User $Konto
    PasswordAuthentication yes
    PubkeyAuthentication no
    PermitTTY no
    AllowTcpForwarding no
    ForceCommand "$py" "$kp" annehmen-win
"@
  Add-Content -Path $Cfg -Value $block -Encoding ascii
  Set-Service sshd -StartupType Manual
  Start-Service sshd
  Restart-Service sshd

  # 5. Wächter (Administrator, versteckt): Schlüssel eintragen, nach Ablauf/Erfolg abbauen
  Start-Process powershell -WindowStyle Hidden -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $PSCommandPath,
    '-Aktion', 'warten', '-RealUser', $RealUser, '-Dauer', $Dauer, '-OverlordPy', $OverlordPy, '-KoppelPy', $KoppelPy, '-Python', $Python)
  Write-Host "Kopplungs-Login '$Konto' ist für $Dauer Sekunden offen."
}

function Warten {
  $ende = (Get-Date).AddSeconds($Dauer)
  $neu = Join-Path $Run 'neu.pub'; $antwort = Join-Path $Run 'antwort.txt'
  while ((Get-Date) -lt $ende) {
    if (Test-Path $neu) {
      $key = Get-Content $neu -TotalCount 1
      Remove-Item $neu -Force
      $istAdmin = (net localgroup Administrators) -contains $RealUser
      $ziel = if ($istAdmin) { Join-Path $SshDir 'administrators_authorized_keys' } else { Join-Path $env:USERPROFILE '.ssh\authorized_keys' }
      $env:CLAU_AUTHKEYS_DATEI = $ziel
      $aus = ($key | & $Python $OverlordPy koppel-eintragen) 2>&1 | Out-String
      if ($istAdmin -and (Test-Path $ziel)) { icacls $ziel /inheritance:r /grant 'Administrators:F' /grant 'SYSTEM:F' | Out-Null }
      if ($aus -match '^OK') { Set-Content -Path $antwort -Value "OK $RealUser" -Encoding ascii; New-Item -ItemType File -Force -Path (Join-Path $Run 'fertig') | Out-Null }
      else { Set-Content -Path $antwort -Value 'FEHLER Eintragen nicht möglich' -Encoding ascii }
      Start-Sleep -Seconds 3
      break
    }
    Start-Sleep -Seconds 1
  }
  Abbauen
}

switch ($Aktion) {
  'client-sshd' { ClientSshd }
  'auf'    { Auf }
  'warten' { Warten }
  'ab'     { Pruefe-Admin; Abbauen; Write-Host 'Kopplungs-Login entfernt.' }
  default  { throw 'Aktion: auf | ab' }
}
