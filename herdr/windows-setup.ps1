# The Windows side of the desktop: WSL limits, the tasks that keep WSL running, and the SSH server.
# Without -Apply it changes nothing and only reports. Safe to run again.
#   powershell -ExecutionPolicy Bypass -File windows-setup.ps1                  report
#   powershell -ExecutionPolicy Bypass -File windows-setup.ps1 -Apply           change (as administrator)
#   ... -Apply -AuthorizeKey "ssh-ed25519 AAAA... laptop"                       also let this key in
param([switch]$Apply, [string]$Distro = "Ubuntu", [int]$MemoryGB = 0, [string]$AuthorizeKey = "")
$ErrorActionPreference = "Stop"

function Report($state, $fact) { Write-Output ("{0,-9} {1}" -f $state, $fact) }

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if ($Apply -and -not $admin) { throw "Open PowerShell as administrator, then run this again with -Apply." }

# Windows itself needs about 9 GB while the agents work. Two processors stay free for it.
$total = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
if ($MemoryGB -eq 0) { $MemoryGB = [math]::Max(8, $total - 9) }
$limits = [ordered]@{
  "networkingMode"  = "mirrored"   # without it, SSH from WSL to the laptop stops after the TCP connection
  "vmIdleTimeout"   = "-1"
  "memory"          = "${MemoryGB}GB"
  "processors"      = "$([math]::Max(2, [Environment]::ProcessorCount - 2))"
  "swap"            = "16GB"
  "guiApplications" = "false"
}
$file = Join-Path $env:USERPROFILE ".wslconfig"
$lines = [Collections.Generic.List[string]]@()
if (Test-Path $file) { $lines.AddRange([string[]]@(Get-Content $file)) }
$changed = $false
foreach ($key in $limits.Keys) {
  $current = $lines | Where-Object { $_ -match "^\s*$key\s*=\s*(.+?)\s*$" } | Select-Object -First 1
  if ($current) {
    # A value that is already there stays, because Phillip tunes it.
    Report "ok" ".wslconfig $($current.Trim())"
    continue
  }
  if (-not $Apply) { Report "MISSING" ".wslconfig $key=$($limits[$key])"; continue }
  $section = $lines.FindIndex([Predicate[string]] { param($l) $l.Trim() -eq "[wsl2]" })
  if ($section -lt 0) { $lines.Insert(0, "[wsl2]"); $section = 0 }
  $lines.Insert($section + 1, "$key=$($limits[$key])")
  $changed = $true
  Report "ok" ".wslconfig $key=$($limits[$key]) (new)"
}
if ($changed) {
  if (Test-Path $file) { Copy-Item $file "$file.bak-$(Get-Date -Format yyyyMMddHHmmss)" }
  [IO.File]::WriteAllLines($file, $lines)
  Write-Output "NOTE: the new limits need 'wsl --shutdown'. That stops every agent in WSL."
}

# When no Windows process uses WSL, WSL stops, and every agent stops with it.
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
$tasks = @(
  @{ Name = "WSL keepalive"; Trigger = { New-ScheduledTaskTrigger -AtStartup }; Password = $true
     Action = { New-ScheduledTaskAction -Execute "wsl.exe" -Argument "-d $Distro --exec /bin/sleep infinity" } },
  @{ Name = "WSL keep-alive"; Trigger = { New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME" }; Password = $false
     Action = { New-ScheduledTaskAction -Execute "$env:WINDIR\System32\conhost.exe" -Argument "--headless $env:WINDIR\System32\wsl.exe -d $Distro --exec /bin/sleep infinity" } }
)
foreach ($task in $tasks) {
  $found = Get-ScheduledTask -TaskName $task.Name -ErrorAction SilentlyContinue
  if (-not $found -and $Apply) {
    $arguments = @{ TaskName = $task.Name; Trigger = (& $task.Trigger); Action = (& $task.Action); Settings = $settings }
    if ($task.Password) {
      # A task that runs before the login needs the Windows password. Only Phillip types it.
      $login = Get-Credential -UserName "$env:USERDOMAIN\$env:USERNAME" -Message "Windows password for the task '$($task.Name)'"
      $arguments.User = $login.UserName
      $arguments.Password = $login.GetNetworkCredential().Password
    }
    Register-ScheduledTask @arguments | Out-Null
    Start-ScheduledTask -TaskName $task.Name
    Start-Sleep -Seconds 2
    $found = Get-ScheduledTask -TaskName $task.Name
  }
  if (-not $found) { Report "MISSING" "task '$($task.Name)'" }
  elseif ($found.State -eq "Running") { Report "ok" "task '$($task.Name)' runs" }
  else { Report "DIFFERENT" "task '$($task.Name)' is $($found.State), not Running" }
}

$sshd = Get-Service sshd -ErrorAction SilentlyContinue
if (-not $sshd -and $Apply) {
  Add-WindowsCapability -Online -Name "OpenSSH.Server~~~~0.0.1.0" | Out-Null
  $sshd = Get-Service sshd
}
if ($sshd -and $Apply -and ($sshd.StartType -ne "Automatic" -or $sshd.Status -ne "Running")) {
  Set-Service sshd -StartupType Automatic
  Start-Service sshd
  $sshd = Get-Service sshd
}
if (-not $sshd) { Report "MISSING" "SSH server" }
elseif ($sshd.Status -eq "Running" -and $sshd.StartType -eq "Automatic") { Report "ok" "SSH server runs" }
else { Report "DIFFERENT" "SSH server is $($sshd.Status), start type $($sshd.StartType)" }

if ($AuthorizeKey -and $Apply) {
  if ($AuthorizeKey -notmatch "^(ssh-|ecdsa-)\S+ \S+") { throw "-AuthorizeKey needs a public key line, for example the content of id_ed25519.pub." }
  # Windows reads this file, not the one in the user folder, for an administrator.
  $keys = Join-Path $env:ProgramData "ssh\administrators_authorized_keys"
  if (-not (Test-Path $keys) -or -not (Select-String -Path $keys -SimpleMatch $AuthorizeKey.Trim() -Quiet)) {
    Add-Content -Path $keys -Value $AuthorizeKey.Trim() -Encoding ascii
  }
  icacls $keys /inheritance:r /grant "*S-1-5-32-544:F" /grant "*S-1-5-18:F" | Out-Null
  Report "ok" "SSH key added"
}
