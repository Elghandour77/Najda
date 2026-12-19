# NAJDA SMS link: check / flash / test the ESP32 SMS alerter from this Windows laptop.
#   powershell -ExecutionPolicy Bypass -File tools\sms_link.ps1 -Phase info|flash|serial|test|firewall
# Everything is logged to _sms_link.log in the project folder. Nothing here prints secrets.
param([string]$Phase = "info", [string]$Port = "", [string]$Fqbn = "esp32:esp32:esp32", [int]$Seconds = 25)

$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
$Log = Join-Path $Root "_sms_link.log"
$Sketch = Join-Path $Root "firmware\najda_sms_alert"
function W([string]$s) { $line = "[{0}] {1}" -f (Get-Date -Format "HH:mm:ss"), $s; Write-Host $line; Add-Content -Path $Log -Value $line -Encoding UTF8 }
if ($Phase -eq "net") { $Log = Join-Path $Root "_sms_net.log" }
if ($Phase -ne "firewall") { Set-Content -Path $Log -Value "===== $Phase $(Get-Date) =====" -Encoding UTF8 }

function Get-HwToken {
  $envFile = Join-Path $Root ".env"
  if (-not (Test-Path $envFile)) { return "" }
  foreach ($l in Get-Content $envFile) { if ($l -match '^\s*NAJDA_HW_TOKEN\s*=\s*(.+?)\s*$') { return $Matches[1].Trim('"') } }
  return ""
}
function Get-SecretsValue([string]$name) {
  $f = Join-Path $Sketch "secrets.h"
  if (-not (Test-Path $f)) { return "" }
  $m = Select-String -Path $f -Pattern ('#define\s+' + $name + '\s+"([^"]*)"')
  if ($m) { return $m.Matches[0].Groups[1].Value } else { return "" }
}
$CliHome = Join-Path $env:LOCALAPPDATA "najda-arduino"
function Find-ArduinoCli {
  $c = @((Join-Path $CliHome "arduino-cli.exe"),"$env:LOCALAPPDATA\Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe",
         "$env:ProgramFiles\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe",
         "${env:ProgramFiles(x86)}\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe")
  foreach ($p in $c) { if ($p -and (Test-Path $p)) { return $p } }
  $g = Get-Command arduino-cli -ErrorAction SilentlyContinue
  if ($g) { return $g.Source }
  return ""
}
function Get-CliArgs {
  $cfg = Join-Path $env:USERPROFILE ".arduinoIDE\arduino-cli.yaml"
  if (Test-Path $cfg) { return @("--config-file", $cfg) } else { return @() }
}
function Find-EspPort {
  $ports = Get-CimInstance Win32_PnPEntity -ErrorAction SilentlyContinue | Where-Object { $_.Name -match '\(COM\d+\)' }
  foreach ($p in $ports) { W ("  serial: " + $p.Name) }
  $esp = $ports | Where-Object { $_.Name -match 'CP210|CH34|CH9102|USB-SERIAL|USB Serial|UART|JTAG|ESP' } | Select-Object -First 1
  if (-not $esp) { $esp = $ports | Where-Object { $_.Name -notmatch 'Bluetooth' } | Select-Object -First 1 }
  if ($esp -and $esp.Name -match '\((COM\d+)\)') { return $Matches[1] }
  return ""
}
function Get-WifiInfo {
  $o = netsh wlan show interfaces 2>$null
  $r = @{}
  foreach ($l in $o) {
    if ($l -match '^\s*SSID\s*:\s*(.*)$') { $r.ssid = $Matches[1].Trim() }
    if ($l -match '^\s*State\s*:\s*(.*)$') { $r.state = $Matches[1].Trim() }
    if ($l -match '^\s*Band\s*:\s*(.*)$') { $r.band = $Matches[1].Trim() }
    if ($l -match '^\s*Channel\s*:\s*(.*)$') { $r.channel = $Matches[1].Trim() }
    if ($l -match '^\s*Radio type\s*:\s*(.*)$') { $r.radio = $Matches[1].Trim() }
  }
  return $r
}
function Get-WifiIp {
  $a = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
       Where-Object { $_.InterfaceAlias -match 'Wi-?Fi|Wireless|WLAN' -and $_.IPAddress -notmatch '^169\.254' } | Select-Object -First 1
  return $a
}
function Scan-Port([string]$ip, [int]$prefix, [int]$port) {
  $b = [System.Net.IPAddress]::Parse($ip).GetAddressBytes()
  [Array]::Reverse($b); $n = [BitConverter]::ToUInt32($b, 0)
  if ($prefix -lt 24) { $prefix = 24 }
  $mask = [uint32]([math]::Pow(2, 32) - [math]::Pow(2, 32 - $prefix)); $net = $n -band $mask; $count = [math]::Pow(2, 32 - $prefix) - 2
  $tasks = @{}
  for ($i = 1; $i -le $count; $i++) {
    $h = [BitConverter]::GetBytes([uint32]($net + $i)); [Array]::Reverse($h); $addr = ([System.Net.IPAddress]$h).ToString()
    if ($addr -eq $ip) { continue }
    $cl = New-Object System.Net.Sockets.TcpClient
    $tasks[$addr] = @($cl, $cl.ConnectAsync($addr, $port))
  }
  Start-Sleep -Milliseconds 1500
  $found = @()
  foreach ($k in $tasks.Keys) { $t = $tasks[$k]; if ($t[1].Status -eq 'RanToCompletion' -and $t[0].Connected) { $found += $k }; $t[0].Close() }
  return $found
}
function Http([string]$method, [string]$url, [string]$body = "", [hashtable]$headers = @{}) {
  try {
    $p = @{ Uri = $url; Method = $method; TimeoutSec = 6; UseBasicParsing = $true; Headers = $headers }
    if ($body) { $p.Body = [Text.Encoding]::UTF8.GetBytes($body); $p.ContentType = "application/json" }
    $r = Invoke-WebRequest @p
    return @{ code = [int]$r.StatusCode; text = [Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray()) }
  } catch {
    $code = 0; if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
    return @{ code = $code; text = $_.Exception.Message }
  }
}
function Read-Serial([string]$port, [int]$secs, [scriptblock]$during = $null) {
  try {
    $sp = New-Object System.IO.Ports.SerialPort $port, 115200
    $sp.ReadTimeout = 200; $sp.DtrEnable = $false; $sp.RtsEnable = $false
    $sp.Open()
  } catch {
    W "  cannot open $port ($($_.Exception.Message)) - close the Serial Monitor to see the board's log here"
    if ($during) { & $during; Start-Sleep -Seconds ([math]::Max(10, $secs - 40)) }
    return
  }
  $end = (Get-Date).AddSeconds($secs); $buf = ""; $ran = $false
  while ((Get-Date) -lt $end) {
    try { $buf += $sp.ReadExisting() } catch {}
    while ($buf.Contains("`n")) { $i = $buf.IndexOf("`n"); $ln = $buf.Substring(0, $i).TrimEnd("`r"); $buf = $buf.Substring($i + 1); if ($ln) { W ("  ESP32> " + $ln) } }
    if ($during -and -not $ran -and ((Get-Date) -gt $end.AddSeconds(-$secs + 3))) { $ran = $true; & $during }
    Start-Sleep -Milliseconds 100
  }
  $sp.Close()
}

switch ($Phase) {
  "net" {
    $ipa = Get-WifiIp; W ("laptop " + $ipa.IPAddress + "/" + $ipa.PrefixLength)
    $b = $ipa.IPAddress.Split('.'); $base = "$($b[0]).$($b[1]).$($b[2])."
    $first = 1; $last = 254
    if ($ipa.PrefixLength -ge 28) { $first = ([int]$b[3] -band 0xF0) + 1; $last = $first + 13 }
    $jobs = @(); for ($i = $first; $i -le $last; $i++) { $pg = New-Object System.Net.NetworkInformation.Ping; $jobs += ,@("$base$i", $pg.SendPingAsync("$base$i", 800)) }
    Start-Sleep -Milliseconds 1200
    foreach ($j in $jobs) { if ($j[1].Status -eq 'RanToCompletion' -and $j[1].Result.Status -eq 'Success') { W ("  ping reply: " + $j[0]) } }
    arp -a | Select-String ([regex]::Escape($base)) | ForEach-Object { W ("  arp: " + ($_.ToString().Trim() -replace '\s+', ' ')) }
    foreach ($port in 8082, 8080, 80) {
      $f = Scan-Port $ipa.IPAddress $ipa.PrefixLength $port
      W ("  open :" + $port + " -> " + $(if ($f) { $f -join ", " } else { "none" }))
    }
    W "NET DONE"
  }
  "install" {
    $cli = Find-ArduinoCli
    if (-not $cli) {
      New-Item -ItemType Directory -Force -Path $CliHome | Out-Null
      $zip = Join-Path $CliHome "arduino-cli.zip"
      W "downloading arduino-cli (about 15 MB) from downloads.arduino.cc ..."
      [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
      $ProgressPreference = "SilentlyContinue"
      Invoke-WebRequest -UseBasicParsing -Uri "https://downloads.arduino.cc/arduino-cli/arduino-cli_latest_Windows_64bit.zip" -OutFile $zip
      Expand-Archive -Force -Path $zip -DestinationPath $CliHome
      Remove-Item $zip
      $cli = Find-ArduinoCli
    }
    if (-not $cli) { W "INSTALL FAILED: arduino-cli missing"; break }
    W ("arduino-cli: " + (& $cli version 2>&1 | Out-String).Trim())
    $a = Get-CliArgs
    $url = "https://espressif.github.io/arduino-esp32/package_esp32_index.json"
    W "updating board index ..."
    & $cli @a core update-index --additional-urls $url 2>&1 | Select-Object -Last 3 | ForEach-Object { W "  $_" }
    W "installing the ESP32 core (the big download, several minutes) ..."
    & $cli @a core install esp32:esp32 --additional-urls $url --no-color 2>&1 | Where-Object { $_ -notmatch '^\s*$' -and $_ -notmatch '%' } | ForEach-Object { W "  $_" }
    W ("cores:`n" + (& $cli @a core list 2>&1 | Out-String).Trim())
    if ((& $cli @a core list 2>&1 | Out-String) -match 'esp32:esp32') { W "INSTALL DONE" } else { W "INSTALL FAILED" }
  }
  "info" {
    $wifi = Get-WifiInfo
    W ("Wi-Fi: ssid='{0}' state={1} band={2} channel={3} radio={4}" -f $wifi.ssid, $wifi.state, $wifi.band, $wifi.channel, $wifi.radio)
    $ipa = Get-WifiIp
    if ($ipa) { W ("Laptop Wi-Fi IPv4: {0}/{1} on {2}" -f $ipa.IPAddress, $ipa.PrefixLength, $ipa.InterfaceAlias) } else { W "Laptop has no Wi-Fi IPv4" }
    $gw = (Get-NetRoute -DestinationPrefix "0.0.0.0/0" -ErrorAction SilentlyContinue | Sort-Object RouteMetric | Select-Object -First 1).NextHop
    W "Default gateway: $gw"
    $prof = Get-NetConnectionProfile -ErrorAction SilentlyContinue | ForEach-Object { "$($_.Name)=$($_.NetworkCategory)" }
    W ("Network profiles: " + ($prof -join ", "))
    W "Serial ports:"; $port = Find-EspPort; W "ESP32 port guess: $port"
    $cli = Find-ArduinoCli; W "arduino-cli: $cli"
    if ($cli) {
      $a = Get-CliArgs
      $cores = & $cli @a core list 2>&1 | Out-String; W ("cores:`n" + $cores.Trim())
      $bl = & $cli @a board list 2>&1 | Out-String; W ("board list:`n" + $bl.Trim())
      $lib = & $cli @a config dump 2>&1 | Select-String "data:|user:" | Out-String; W ("dirs: " + $lib.Trim())
    }
    $py = Get-Command python -ErrorAction SilentlyContinue; W ("python: " + $(if ($py) { $py.Source } else { "not found" }))
    $rule = netsh advfirewall firewall show rule name="NAJDA backend 8000" 2>$null | Select-String "Enabled|Profiles|LocalPort" | Out-String
    W ("firewall rule: " + $(if ($rule.Trim()) { $rule.Trim() -replace "\s+", " " } else { "none" }))
    $tok = Get-HwToken; W ("NAJDA_HW_TOKEN in .env: " + $(if ($tok.Length -ge 16) { "yes (" + $tok.Length + " chars)" } else { "MISSING" }))
    W ("secrets.h token matches .env: " + ((Get-SecretsValue "NAJDA_HW_TOKEN") -eq $tok))
    W ("secrets.h wifi ssid: '" + (Get-SecretsValue "NAJDA_WIFI_SSID") + "'  backend: " + (Get-SecretsValue "NAJDA_BACKEND_URL") + "  gateway: " + (Get-SecretsValue "NAJDA_SMS_GATEWAY_URL"))
    $h = Http "GET" "http://127.0.0.1:8000/api/state"; W ("backend on :8000 -> " + $h.code)
    if ($ipa) {
      W "Scanning the hotspot for the SMS gateway (port 8082)..."
      $f = Scan-Port $ipa.IPAddress $ipa.PrefixLength 8082
      W ("SMS gateway candidates: " + $(if ($f) { $f -join ", " } else { "NONE (is Traccar Local service ON and the phone on this hotspot?)" }))
    }
    W "INFO DONE"
  }
  "firewall" {
    $me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
      W "asking Windows for admin to open port 8000 for the ESP32 and phones..."
      Start-Process powershell -Verb RunAs -Wait -ArgumentList "-ExecutionPolicy Bypass -File `"$PSCommandPath`" -Phase firewall"
      W "FIREWALL DONE (see line above from the admin window)"; break
    }
    netsh advfirewall firewall delete rule name="NAJDA backend 8000" | Out-Null
    $r = netsh advfirewall firewall add rule name="NAJDA backend 8000" dir=in action=allow protocol=TCP localport=8000 profile=any | Out-String
    W ("admin: firewall rule added: " + $r.Trim())
  }
  "flash" {
    $cli = Find-ArduinoCli; if (-not $cli) { W "arduino-cli not found (install Arduino IDE 2)"; W "FLASH FAILED"; break }
    $a = Get-CliArgs
    if (-not $Port) { $Port = Find-EspPort }; if (-not $Port) { W "no ESP32 serial port found"; W "FLASH FAILED"; break }
    W "compiling for $Fqbn ..."
    $out = & $cli @a compile --fqbn $Fqbn $Sketch 2>&1 | Out-String; W $out.Trim()
    if ($LASTEXITCODE -ne 0) { W "COMPILE FAILED"; break }
    W "uploading to $Port ..."
    $out = & $cli @a upload -p $Port --fqbn $Fqbn $Sketch 2>&1 | Out-String; W $out.Trim()
    if ($LASTEXITCODE -ne 0) { W "UPLOAD FAILED"; break }
    W "upload OK, reading the board for $Seconds s"
    Read-Serial $Port $Seconds
    W "FLASH DONE"
  }
  "build" {
    $cli = Find-ArduinoCli; $a = Get-CliArgs
    W "compiling for $Fqbn ..."
    $out = & $cli @a compile --fqbn $Fqbn $Sketch 2>&1 | Out-String; W $out.Trim()
    if ($LASTEXITCODE -ne 0) { W "COMPILE FAILED" } else { W "BUILD DONE" }
  }
  "esptool" {
    if (-not $Port) { $Port = Find-EspPort }
    $et = Get-ChildItem -Path (Join-Path $env:LOCALAPPDATA "Arduino15\packages\esp32\tools") -Recurse -Filter esptool.exe -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    $bin = Get-ChildItem -Path (Join-Path $env:LOCALAPPDATA "arduino\sketches") -Recurse -Filter "najda_sms_alert.ino.merged.bin" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    W ("esptool: " + $et.FullName); W ("image: " + $bin.FullName + " (" + $bin.LastWriteTime + ")")
    if (-not $et -or -not $bin) { W "UPLOAD FAILED: esptool or build missing"; break }
    W "writing with the ROM loader (no stub, 115200) - slow but robust, ~2 min ..."
    $out = & $et.FullName --chip esp32 --port $Port --baud 115200 --before default-reset --after hard-reset --no-stub write-flash --flash-mode dio --flash-freq 40m 0x0 $bin.FullName 2>&1 | Where-Object { $_ -notmatch 'Writing at' } | Out-String
    W $out.Trim()
    if ($LASTEXITCODE -ne 0) { W "UPLOAD FAILED"; break }
    W "upload OK"
    Read-Serial $Port $Seconds
    W "FLASH DONE"
  }
  "upload" {
    $cli = Find-ArduinoCli; $a = Get-CliArgs
    if (-not $Port) { $Port = Find-EspPort }
    W "uploading the last build to $Port (board must be in download mode: hold BOOT, tap EN, release BOOT) ..."
    $out = & $cli @a upload -p $Port --fqbn $Fqbn $Sketch 2>&1 | Out-String; W $out.Trim()
    if ($LASTEXITCODE -ne 0) { W "UPLOAD FAILED"; break }
    W "upload OK. If nothing prints below, press EN (reset) on the board once."
    Read-Serial $Port $Seconds
    W "FLASH DONE"
  }
  "serial" {
    if (-not $Port) { $Port = Find-EspPort }
    Read-Serial $Port $Seconds
    W "SERIAL DONE"
  }
  "test" {
    $tok = Get-HwToken; $H = @{ "X-Najda-Token" = $tok }
    $b = "http://127.0.0.1:8000"
    $r = Http "GET" "$b/api/hardware/alert" "" $H; W ("hardware endpoint with token -> {0} '{1}'" -f $r.code, $r.text)
    $r = Http "GET" "$b/api/hardware/alert" "" @{ "X-Najda-Token" = "wrong" }; W ("hardware endpoint with WRONG token -> {0} (want 401)" -f $r.code)
    if (-not $Port) { $Port = Find-EspPort }
    $trigger = {
      W "reset + trigger scenario"
      $null = Http "POST" "$b/api/reset"; Start-Sleep 2
      $t = Http "POST" "$b/api/scenario/trigger"; W ("trigger -> " + $t.code)
      for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep 1
        $s = (Http "GET" "$b/api/state").text | ConvertFrom-Json
        if ($s.incident -and $s.incident.status -eq "awaiting_approval") { break }
      }
      W ("incident " + $s.incident.incident_id + " status " + $s.incident.status)
      $al = Http "GET" "$b/api/hardware/alert" "" $H; W ("before approval the board gets: '" + $al.text + "' (want empty)")
      $ap = Http "POST" "$b/api/operator/approve"; W ("operator approve -> " + $ap.code)
    }
    Read-Serial $Port $Seconds $trigger
    $s = (Http "GET" "$b/api/state").text | ConvertFrom-Json
    $hw = $s.thoughts | Where-Object { $_.agent -eq "hardware" }
    if ($hw) { foreach ($x in $hw) { W ("DASHBOARD LINE: " + $x.text_ar) }; W "TEST PASSED" } else { W "no hardware line in the dashboard yet"; W "TEST FAILED" }
  }
}
