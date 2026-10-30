# Fresh install + first start, N times. Writes one result line per run.
param([int]$Runs = 5, [string]$Setup = 'E:\ARIA\app\dist\ARIA-Setup-1.0.4.exe')
$dir = 'E:\ARIA\install-test'
Set-Location E:\ARIA\app
$env:CI = 'true'
for ($i = 1; $i -le $Runs; $i++) {
  # the installer stops if ARIA is still running: wait until every ARIA process has closed
  for ($w = 0; $w -lt 60; $w++) { if (-not (Get-Process -Name 'ARIA','aria-engine' -ErrorAction SilentlyContinue)) { break }; Start-Sleep -Seconds 1 }
  if (Test-Path $dir) { Remove-Item -Recurse -Force $dir -Confirm:$false }
  $p = Start-Process -FilePath $Setup -ArgumentList '/S', "/D=$dir" -PassThru -Wait
  $note = ''
  if ($p.ExitCode -ne 0) { $note = " (first install try exit $($p.ExitCode), retried after 10 s)"; Start-Sleep -Seconds 10; $p = Start-Process -FilePath $Setup -ArgumentList '/S', "/D=$dir" -PassThru -Wait }
  $env:ARIA_INSTALLED_EXE = "$dir\ARIA.exe"
  $out = npx playwright test tests/installed.spec.js --reporter=line 2>&1 | Out-String
  $res = if ($out -match '1 passed') { 'PASS' } else { 'FAIL' }
  $secs = if ($out -match 'ENGINE-READY-SECONDS (\d+)') { $Matches[1] } else { '?' }
  $log = if ($out -match 'ENGINE-LOG ([^\r\n]*)') { $Matches[1] } else { '' }
  for ($w = 0; $w -lt 60; $w++) { if (-not (Get-Process -Name 'ARIA','aria-engine' -ErrorAction SilentlyContinue)) { break }; Start-Sleep -Seconds 1 }
  $u = Get-ChildItem $dir -Filter 'Uninstall*.exe' | Select-Object -First 1
  $q = Start-Process -FilePath $u.FullName -ArgumentList '/S', "_?=$dir" -PassThru -Wait
  for ($w = 0; $w -lt 60; $w++) { if (-not (Get-Process | Where-Object { $_.ProcessName -like 'Un_*' -or $_.ProcessName -like 'Uninstall ARIA*' })) { break }; Start-Sleep -Seconds 1 }
  Start-Sleep -Seconds 3
  $left = Test-Path "$dir\ARIA.exe"
  $k = @(Get-ChildItem 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall' | Where-Object { (Get-ItemProperty $_.PSPath).DisplayName -like 'ARIA*' }).Count
  "run $i : install exit $($p.ExitCode)$note; first start $res; engine ready in $secs s; log: $log; uninstall exit $($q.ExitCode); files left $left; entries left $k"
  if ($res -eq 'FAIL') { ($out -split "`n" | Select-String -Pattern 'Error|Expected|Received|Timeout' | Select-Object -First 6) | ForEach-Object { "   " + $_.Line.Trim() } }
  if (Test-Path $dir) { Remove-Item -Recurse -Force $dir -Confirm:$false }
}
