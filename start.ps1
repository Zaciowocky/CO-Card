$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$Host.UI.RawUI.WindowTitle = 'CO Card'
function Find-Python {
    foreach ($c in @('py', 'python', 'python3')) {
        $cmd = Get-Command $c -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        try {
            if ($c -eq 'py') { $v = & py -3 -c "import sys;print(sys.version_info>=(3,8))" 2>$null; if ($v -eq 'True') { return @('py', '-3') } }
            else { $v = & $c -c "import sys;print(sys.version_info>=(3,8))" 2>$null; if ($v -eq 'True') { return @($c) } }
        } catch {}
    }
    return $null
}
$py = Find-Python
if (-not $py) {
    Write-Host '没有找到 Python 3.8 以上版本。请从 https://www.python.org/downloads/ 安装，安装时勾选 Add Python to PATH。' -ForegroundColor Red
    exit 1
}
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    Write-Host '提示：没有找到 Node.js，随包的 Icarus 工具链不可用（仍可使用 ISE ISim）。安装地址：https://nodejs.org/' -ForegroundColor Yellow
}
$exe = $py[0]; $pre = @(); if ($py.Length -gt 1) { $pre = $py[1..($py.Length-1)] }
if (-not (Test-Path 'p6\tests') -or -not (Test-Path 'p5\tests') -or -not (Test-Path 'p7\tests')) {
    Write-Host '首次启动：正在生成 P5 / P6 / P7 测试点（几秒钟）……'
    & $exe @pre -u prepare_data.py
    if ($LASTEXITCODE -ne 0) { Write-Host '测试点生成失败' -ForegroundColor Red; exit 1 }
}
& $exe @pre -u server.py
