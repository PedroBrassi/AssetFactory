$ErrorActionPreference = "Stop"

$ROOT = Split-Path $PSScriptRoot -Parent

$H = Join-Path $ROOT "tools\Hunyuan3D\Hunyuan3D2_WinPortable"

$PYTHON = Join-Path $H "python_standalone\python.exe"

$SOURCE = Join-Path $H "Hunyuan3D-2\hy3dgen\texgen\custom_rasterizer"

$VS = "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools"

$VCVARS = Join-Path $VS "VC\Auxiliary\Build\vcvars64.bat"

$CUDA = "C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v12.4"

if (-not (Test-Path $VCVARS)) {
    throw "vcvars64.bat nao encontrado"
}

if (-not (Test-Path $PYTHON)) {
    throw "Python portatil nao encontrado"
}

if (-not (Test-Path (Join-Path $SOURCE "setup.py"))) {
    throw "setup.py nao encontrado"
}

if (-not (Test-Path (Join-Path $CUDA "bin\nvcc.exe"))) {
    throw "Compilador CUDA nao encontrado"
}

Write-Host "=== PREPARANDO COMPILACAO ==="

$env:CUDA_HOME = $CUDA
$env:CUDA_PATH = $CUDA
$env:TORCH_CUDA_ARCH_LIST = "8.6"
$env:MAX_JOBS = "2"
$env:DISTUTILS_USE_SDK = "1"
$env:MSSdk = "1"

$env:PATH = "$CUDA\bin;$env:PATH"

$LOG = Join-Path $ROOT "logs\compilacao_rasterizer.log"

# Executar em ambiente MSVC x64
$COMMAND = @"
@echo off
call "$VCVARS"
if errorlevel 1 exit /b 1
cd /d "$SOURCE"
"$PYTHON" setup.py build_ext --inplace
"@

$BAT = Join-Path $ROOT "scripts\build_rasterizer_temp.bat"

$COMMAND | Set-Content $BAT -Encoding ASCII

Write-Host "Compilando custom_rasterizer..."
Write-Host "Log: $LOG"

try {
    $process = Start-Process `
        -FilePath "cmd.exe" `
        -ArgumentList @("/d", "/c", "`"$BAT`"") `
        -Wait `
        -PassThru `
        -RedirectStandardOutput $LOG `
        -RedirectStandardError "$LOG.stderr"

    Get-Content $LOG
    Get-Content "$LOG.stderr"

    if ($process.ExitCode -ne 0) {
        throw "Falha na compilacao. Consulte $LOG"
    }

    Write-Host "`n=== COMPILACAO FINALIZADA ==="
}
finally {
    Remove-Item $BAT -Force -ErrorAction SilentlyContinue
}


