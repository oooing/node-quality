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

if (-not $existing -or $existing.HasExited) { exit 0 }

# RunDock can discover only ports owned by its own process tree. When the desktop
# was already open, report its local UI health without exposing the UI or token.
$backend = Get-CimInstance Win32_Process -Filter "ParentProcessId=$($existing.Id) AND Name='node-quality-service.exe'"
if (-not $backend -or $backend.ExecutablePath -ne (Join-Path $directory 'backend\node-quality-service.exe')) {
    throw '无法确认当前云鉴的本地服务。'
}
$service = Get-Process -Id $backend.ProcessId
$ports = @(Get-NetTCPConnection -OwningProcess $service.Id -State Listen |
    Where-Object { $_.LocalAddress -eq '127.0.0.1' })
if ($ports.Count -ne 1) { throw '无法确定当前云鉴的本地端口。' }
$clientUrl = "http://127.0.0.1:$($ports[0].LocalPort)/"

function Test-YunjianWindowService {
    if ($existing.HasExited -or $service.HasExited) { return $false }
    $request = [Net.WebRequest]::Create($clientUrl)
    $request.Proxy = $null
    $request.AllowAutoRedirect = $false
    $request.Timeout = 1200
    try {
        $response = $request.GetResponse()
        try { return $response.StatusCode -eq 200 -and $response.ContentType -like 'text/html*' }
        finally { $response.Dispose() }
    } catch [Net.WebException] { return $false }
}

$listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
$buffer = [byte[]]::new(2048)
try {
    $listener.Start()
    Write-Output '已唤起云鉴。停止这张卡片只会结束状态跟踪，原窗口仍可使用。'
    $pending = $listener.AcceptTcpClientAsync()
    while (-not $existing.HasExited) {
        if (-not $pending.Wait(1000)) { continue }
        $connection = $pending.Result
        $pending = $listener.AcceptTcpClientAsync()
        try {
            $connection.ReceiveTimeout = 1000
            $connection.SendTimeout = 1000
            $stream = $connection.GetStream()
            if ($stream.Read($buffer, 0, $buffer.Length) -eq 0) { continue }
            $status = if (Test-YunjianWindowService) { '200 OK' } else { '503 Service Unavailable' }
            $message = "HTTP/1.1 $status`r`nContent-Length: 0`r`nCache-Control: no-store`r`nConnection: close`r`n`r`n"
            $bytes = [Text.Encoding]::ASCII.GetBytes($message)
            $stream.Write($bytes, 0, $bytes.Length)
        } catch [IO.IOException] {
            # A cancelled health probe must not stop tracking the desktop.
        } finally { $connection.Dispose() }
    }
} finally { $listener.Stop() }
