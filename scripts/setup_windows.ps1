param(
    [string]$Components = 'all',
    [switch]$Plan,
    [switch]$Check,
    [switch]$AcceptLicenses,
    [switch]$NoSystemInstall,
    [switch]$NoDesktop
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$env:PYTHONUTF8 = '1'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ProjectRoot = Split-Path $PSScriptRoot -Parent
$Manifest = Get-Content -LiteralPath (Join-Path $ProjectRoot 'config\setup-manifest.json') -Raw | ConvertFrom-Json
if ($Plan) {
    Write-Output 'AssetFactory: Windows x64 + NVIDIA RTX 20/30/40 (perfil CUDA Turing-Hopper). Nenhum download ou instalacao neste modo.'
    Write-Output 'Etapas: Python/interface/agentes; Blender; ComfyUI/SDXL/FLUX; Hunyuan/compiladores; MIA/WSL.'
    Write-Output "Espaco recomendado: $($Manifest.minimum_free_gib) GiB livres. Pesos: aproximadamente 55 GiB."
    Write-Output 'Gates externos: acesso FLUX e Mixamo na mesma conta Hugging Face do token de leitura.'
    Write-Output 'Pode exigir UAC, WSL, reinicio do Windows e nova execucao de .\setup.'
    $Manifest.licenses | ForEach-Object { Write-Output $_ }
    exit 0
}
if (-not [Environment]::Is64BitOperatingSystem -or -not [Environment]::Is64BitProcess) { throw 'Use PowerShell x64 no Windows x64.' }
if (-not $Check -and -not $AcceptLicenses) {
    Write-Output 'O setup instala ferramentas de terceiros, baixa dezenas de GB e pode solicitar UAC.'
    $Manifest.licenses | ForEach-Object { Write-Output $_ }
    if ((Read-Host 'Leia os termos. Deseja instalar os componentes selecionados? [s/N]') -notmatch '^[sSyY]$') { exit 2 }
}

function Get-BootstrapPython {
    $Existing = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $Existing) { return $Existing }
    if ($Check) { throw 'Ambiente ausente. Execute .\setup para instalar.' }
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        $Found = & py.exe -3.10 -c 'import sys; print(sys.executable)' 2>$null
        if ($LASTEXITCODE -eq 0 -and $Found) { return ($Found | Select-Object -Last 1).Trim() }
    }
    $Managed = Join-Path $ProjectRoot 'tools\python310\python.exe'
    if (Test-Path -LiteralPath $Managed) { return $Managed }
    $Cache = Join-Path $ProjectRoot 'tools\setup\downloads'
    New-Item -ItemType Directory -Force -Path $Cache | Out-Null
    $Installer = Join-Path $Cache 'python-3.10.11-amd64.exe'
    if (-not (Test-Path -LiteralPath $Installer)) {
        Invoke-WebRequest -UseBasicParsing -Uri $Manifest.python.url -OutFile ($Installer + '.part')
        if ((Get-FileHash -LiteralPath ($Installer + '.part') -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Manifest.python.sha256) { throw 'SHA256 do Python invalido.' }
        Move-Item -LiteralPath ($Installer + '.part') -Destination $Installer
    }
    if ((Get-FileHash -LiteralPath $Installer -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Manifest.python.sha256) { throw 'Instalador Python corrompido; arquivo preservado.' }
    $Destination = Join-Path $ProjectRoot 'tools\python310'
    $Arguments = "/quiet InstallAllUsers=0 TargetDir=`"$Destination`" Include_launcher=0 Include_test=0 Shortcuts=0 PrependPath=0 AssociateFiles=0"
    $Process = Start-Process -FilePath $Installer -ArgumentList $Arguments -WindowStyle Hidden -PassThru -Wait
    if ($Process.ExitCode -notin @(0,3010)) { throw "Instalador Python retornou $($Process.ExitCode)." }
    if (-not (Test-Path -LiteralPath $Managed)) { throw 'Instalacao Python incompleta. Reinicie se solicitado e execute setup novamente.' }
    return $Managed
}

function Ensure-CppRuntime {
    $Runtime = Join-Path $env:WINDIR 'System32\vcruntime140_1.dll'
    if (Test-Path -LiteralPath $Runtime) {
        $Version = [Diagnostics.FileVersionInfo]::GetVersionInfo($Runtime)
        if ($Version.FileMajorPart -gt 14 -or ($Version.FileMajorPart -eq 14 -and $Version.FileMinorPart -ge 40)) { return }
    }
    if ($Check -or $NoSystemInstall) { throw 'Runtime Microsoft C++ ausente; execute setup permitindo instalacoes de sistema.' }
    $Cache = Join-Path $ProjectRoot 'tools\setup\downloads'
    New-Item -ItemType Directory -Force -Path $Cache | Out-Null
    $Installer = Join-Path $Cache 'VC_redist.x64.exe'
    if (-not (Test-Path -LiteralPath $Installer)) {
        Invoke-WebRequest -UseBasicParsing -Uri $Manifest.vcredist.url -OutFile ($Installer + '.part')
        if ((Get-FileHash -LiteralPath ($Installer + '.part') -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Manifest.vcredist.sha256) { throw 'SHA256 do runtime C++ invalido.' }
        Move-Item -LiteralPath ($Installer + '.part') -Destination $Installer
    }
    if ((Get-FileHash -LiteralPath $Installer -Algorithm SHA256).Hash.ToLowerInvariant() -ne $Manifest.vcredist.sha256) { throw 'Runtime C++ corrompido; arquivo preservado.' }
    $Process = Start-Process -FilePath $Installer -ArgumentList '/install /quiet /norestart' -Verb RunAs -WindowStyle Hidden -Wait -PassThru
    if ($Process.ExitCode -notin @(0,3010,1638)) { throw "Runtime C++ retornou $($Process.ExitCode)." }
    if (-not (Test-Path -LiteralPath $Runtime)) { throw 'Reinicie o Windows e execute setup novamente para concluir o runtime C++.' }
}

Push-Location -LiteralPath $ProjectRoot
try {
    Ensure-CppRuntime
    $BootstrapPython = Get-BootstrapPython
    $AppPython = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
    if (-not $Check -and (Test-Path -LiteralPath (Join-Path $ProjectRoot '.venv\.assetfactory-managed'))) {
        & $BootstrapPython -B -m scripts.setup_environment --resume
    } elseif ($Check -or (Test-Path -LiteralPath $AppPython)) {
        & $BootstrapPython -B -m scripts.setup_environment --check
    } else {
        & $BootstrapPython -B -m scripts.setup_environment
    }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $Arguments = @('-B','-m','scripts.setup_all','--components',$Components)
    if ($Check) { $Arguments += '--check' }
    if ($NoSystemInstall) { $Arguments += '--no-system-install' }
    if ($NoDesktop) { $Arguments += '--no-desktop' }
    & $AppPython @Arguments
    exit $LASTEXITCODE
} finally { Pop-Location }
