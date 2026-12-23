# YSJ-Tools Windows update bridge for Antigravity Language Pack 1.4.6.
# Use the original pack's CLI, app detection, recovery lock and log directory.
param(
    [Parameter(Mandatory = $true)][string]$AppDir,
    [Parameter(Mandatory = $true)][string]$DataDir,
    [string]$OldHash = 'unknown',
    [int]$ParentPid = 0,
    [string]$Relaunch = '0',
    [int]$TimeoutMinutes = 15
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'common.ps1')

function Write-UpdateLog([string]$Message) {
    Write-AgyLog $DataDir 'update.log' "YSJ-Tools: $Message"
}

function Get-ArchiveHash([string]$Path) {
    # Read one stable file under an exclusive handle. A lock or rename is transient.
    $stream = [IO.File]::Open($Path, 'Open', 'Read', 'None')
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '')
    } finally {
        $sha.Dispose()
        $stream.Dispose()
    }
}

$archive = Join-Path $AppDir 'resources\app.asar'
$settingsFile = Join-Path $DataDir 'settings.json'
$timer = [Diagnostics.Stopwatch]::StartNew()
$lastHash = $null
$stableAt = 0
$previousState = ''
# Only one update helper for this installation may schedule a relaunch.
$identity = [Text.Encoding]::UTF8.GetBytes([IO.Path]::GetFullPath($AppDir).ToUpperInvariant())
$sha = [Security.Cryptography.SHA256]::Create()
try { $key = [BitConverter]::ToString($sha.ComputeHash($identity)) } finally { $sha.Dispose() }
$created = $false
$instance = [Threading.Mutex]::new($true, "Local\ysj-update-$key", [ref]$created)
if (-not $created) {
    $instance.Dispose()
    return
}
$lock = New-Object System.Threading.Mutex($false, 'Local\agy-i18n-auto-heal')
try {
    Write-UpdateLog 'waiting for updated archive'
    if ($ParentPid -gt 0) {
        Wait-Process -Id $ParentPid -Timeout 120 -ErrorAction SilentlyContinue
    }
    while ($timer.Elapsed.TotalMinutes -lt $TimeoutMinutes) {
        Start-Sleep -Seconds 2
        if (-not (Test-Path -LiteralPath $settingsFile)) { return }
        try {
            if (@(Get-AppProcesses $AppDir).Count -gt 0) {
                $lastHash = $null
                if ($previousState -ne 'busy') { Write-UpdateLog 'waiting for app to close' }
                $previousState = 'busy'
                continue
            }
            $hash = Get-ArchiveHash $archive
            if ($hash -eq $OldHash -or ($OldHash -eq 'unknown' -and (Test-AsarPatched $archive))) {
                if ($previousState -ne 'old') { Write-UpdateLog 'original archive still present' }
                $previousState = 'old'
                $lastHash = $null
                continue
            }
            if ($lastHash -ne $hash) {
                $lastHash = $hash
                $stableAt = $timer.Elapsed.TotalSeconds
                continue
            }
            if ($timer.Elapsed.TotalSeconds - $stableAt -lt 6) { continue }
            try {
                $owned = $lock.WaitOne(0)
            } catch [System.Threading.AbandonedMutexException] {
                $owned = $true
            }
            if (-not $owned) { continue }
            try {
                $settings = Get-Content -LiteralPath $settingsFile -Raw -Encoding UTF8 | ConvertFrom-Json
                if ($settings.appDir -ne $AppDir -or -not $settings.locale) {
                    Write-UpdateLog 'settings changed; stopped'
                    return
                }
                $state = Invoke-AgyCli $DataDir $AppDir @('status')
                if (-not $state.ok -or -not $state.appVersion) { throw 'incomplete archive' }
                if (@(Get-AppProcesses $AppDir).Count -gt 0 -or (Get-ArchiveHash $archive) -ne $hash) {
                    $lastHash = $null
                    continue
                }
                if (-not $state.patched -or $state.installInfo.defaultLocale -ne $settings.locale) {
                    $result = Invoke-AgyCli $DataDir $AppDir @('apply', '--locale', $settings.locale)
                    if (-not $result.ok) { throw "patch failed: $($result.error)" }
                }
                $afterHash = Get-ArchiveHash $archive
                $after = Invoke-AgyCli $DataDir $AppDir @('status')
                if (-not $after.ok -or -not $after.patched -or $after.installInfo.defaultLocale -ne $settings.locale -or
                    $after.appVersion -ne $state.appVersion -or (Get-ArchiveHash $archive) -ne $afterHash) {
                    throw 'post-install check failed'
                }
                Write-UpdateLog "verified version=$($after.appVersion) locale=$($settings.locale)"
                # Another installer pass may replace the archive just after apply.
            } finally {
                $lock.ReleaseMutex()
            }
            Start-Sleep -Seconds 4
            if (-not (Test-Path -LiteralPath $settingsFile)) { return }
            if ((Get-ArchiveHash $archive) -ne $afterHash) {
                $lastHash = $null
                Write-UpdateLog 'archive changed after verification; checking again'
                continue
            }
            if ($Relaunch -eq '1' -and @(Get-AppProcesses $AppDir).Count -eq 0 -and
                (Get-AntigravityExe $AppDir)) {
                Start-AntigravityDetached $AppDir
                Write-UpdateLog 'relaunched'
            }
            return
        } catch {
            $lastHash = $null
            if ($previousState -ne $_.Exception.Message) {
                $previousState = $_.Exception.Message
                Write-UpdateLog "retry: $previousState"
            }
        }
    }
    Write-UpdateLog 'timeout; no restart, scheduled recovery remains available'
} catch {
    Write-UpdateLog "stopped: $($_.Exception.Message)"
} finally {
    $lock.Dispose()
    $instance.ReleaseMutex()
    $instance.Dispose()
}
