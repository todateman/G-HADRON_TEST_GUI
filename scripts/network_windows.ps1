# G-HADRON をつないだ有線アダプタに固定 IP を設定する (管理者権限が必要)
#   network_windows.bat          アダプタを選んで設定
#   network_windows.bat -Undo    DHCP (自動取得) に戻す
param([switch]$Undo, [string]$PcIp = "192.168.144.100")
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$me = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "Reopening as administrator. Choose Yes in the confirmation dialog."
    $a = "-NoProfile -ExecutionPolicy Bypass -NoExit -File `"$PSCommandPath`" -PcIp $PcIp"
    if ($Undo) { $a += " -Undo" }
    Start-Process powershell.exe -Verb RunAs -ArgumentList $a
    exit 0
}

$nics = @(Get-NetAdapter -Physical | Where-Object { $_.MediaType -eq "802.3" } | Sort-Object ifIndex)
if ($nics.Count -eq 0) { Write-Host "No wired adapter found."; exit 1 }
$defaultIf = @(Get-NetRoute -DestinationPrefix "0.0.0.0/0" -ErrorAction SilentlyContinue | ForEach-Object { $_.ifIndex })

Write-Host "Select the wired adapter connected to the G-HADRON (not the one used for Internet access):"
for ($i = 0; $i -lt $nics.Count; $i++) {
    $n = $nics[$i]
    $ips = @(Get-NetIPAddress -InterfaceIndex $n.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
             ForEach-Object { $_.IPAddress }) -join ", "
    Write-Host ("  {0}) {1} - {2}  status: {3}  IP: {4}" -f ($i + 1), $n.Name, $n.InterfaceDescription, $n.Status, $ips)
}
$num = 0
if (-not [int]::TryParse((Read-Host "Number"), [ref]$num) -or $num -lt 1 -or $num -gt $nics.Count) {
    Write-Host "Cancelled."; exit 1
}
$nic = $nics[$num - 1]
if ($defaultIf -contains $nic.ifIndex) {
    if ((Read-Host "$($nic.Name) is used for Internet access. Change it anyway? [y/N]") -notmatch '^[yY]') {
        Write-Host "Cancelled."; exit 1
    }
}

if ($Undo) {
    netsh interface ipv4 set address name="$($nic.Name)" source=dhcp
} else {
    netsh interface ipv4 set address name="$($nic.Name)" source=static address=$PcIp mask=255.255.255.0
}
if ($LASTEXITCODE -ne 0) { Write-Host "Could not change the setting."; exit 1 }
if ($Undo) { Write-Host "$($nic.Name) is back to automatic (DHCP)." }
else { Write-Host "$($nic.Name) is now set to $PcIp. To revert, run network_windows.bat -Undo" }
