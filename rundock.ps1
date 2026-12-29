$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$directory = Join-Path $env:LOCALAPPDATA 'Programs\NodeQuality'
$client = Join-Path $directory 'node-quality.exe'
if (-not (Test-Path -LiteralPath $client -PathType Leaf)) {
    throw "请先将云鉴安装到默认目录 $directory"
}

# A second launch asks Tauri to restore the first window, even from the tray.
$existing = Get-Process -Name 'node-quality' -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -eq $client } | Select-Object -First 1
$process = Start-Process -FilePath $client -WorkingDirectory $directory -PassThru
$process.WaitForExit()
if ($process.ExitCode -ne 0) {
    exit $process.ExitCode
}

# Follow the original instance without taking ownership of it.
if ($existing -and -not $existing.HasExited) {
    Write-Output '已唤起云鉴。停止这张卡片只会结束状态跟踪，原窗口仍可使用。'
    $existing.WaitForExit()
}
