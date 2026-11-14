param(
    [string]$DesktopDirectory = [Environment]::GetFolderPath('DesktopDirectory')
)
$ErrorActionPreference = 'Stop'
$ProjectRoot = (Resolve-Path -LiteralPath (Split-Path $PSScriptRoot -Parent)).Path
$BootstrapPython = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $BootstrapPython -PathType Leaf)) {
    throw 'Prepare o ambiente .venv do projeto antes de criar o lançador.'
}
Push-Location -LiteralPath $ProjectRoot
try {
    $ConfiguredPython = & $BootstrapPython -B -c 'from services.settings import get_settings; print(get_settings().app_python)'
    if ($LASTEXITCODE -ne 0) { throw 'Não foi possível ler a configuração da aplicação.' }
} finally { Pop-Location }
$ConfiguredPython = ($ConfiguredPython | Select-Object -Last 1).Trim()
if (-not (Test-Path -LiteralPath $ConfiguredPython -PathType Leaf)) { throw 'Python configurado não encontrado.' }
$Pythonw = Join-Path (Split-Path $ConfiguredPython -Parent) 'pythonw.exe'
if (Test-Path -LiteralPath $Pythonw -PathType Leaf) { $ConfiguredPython = $Pythonw }
$Compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $Compiler -PathType Leaf)) {
    $Compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
}
if (-not (Test-Path -LiteralPath $Compiler -PathType Leaf)) { throw 'Compilador .NET Framework não encontrado no Windows.' }
if (-not (Test-Path -LiteralPath $DesktopDirectory -PathType Container)) { throw 'Área de Trabalho não encontrada.' }
$DesktopDirectory = (Resolve-Path -LiteralPath $DesktopDirectory).Path
$DesktopExecutable = Join-Path $DesktopDirectory 'AssetFactory.exe'
if (Test-Path -LiteralPath $DesktopExecutable) {
    $Info = [Diagnostics.FileVersionInfo]::GetVersionInfo($DesktopExecutable)
    if ($Info.ProductName -ne 'AssetFactory' -or $Info.FileDescription -ne 'AssetFactory Launcher') {
        throw 'Já existe um AssetFactory.exe diferente no destino. Ele foi preservado.'
    }
}
$OutputDirectory = Join-Path $ProjectRoot 'tools\desktop'
New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
$IconPath = Join-Path $OutputDirectory 'AssetFactory.ico'
Add-Type -AssemblyName System.Drawing
$Bitmap = [Drawing.Bitmap]::new(64, 64)
$Graphics = [Drawing.Graphics]::FromImage($Bitmap)
$Graphics.SmoothingMode = [Drawing.Drawing2D.SmoothingMode]::AntiAlias
$Graphics.Clear([Drawing.ColorTranslator]::FromHtml('#151C26'))
$Font = [Drawing.Font]::new('Segoe UI', 25, [Drawing.FontStyle]::Bold, [Drawing.GraphicsUnit]::Pixel)
$Brush = [Drawing.SolidBrush]::new([Drawing.ColorTranslator]::FromHtml('#61D6C5'))
$Format = [Drawing.StringFormat]::new()
$Format.Alignment = [Drawing.StringAlignment]::Center
$Format.LineAlignment = [Drawing.StringAlignment]::Center
$Graphics.DrawString('AF', $Font, $Brush, [Drawing.RectangleF]::new(0, 0, 64, 64), $Format)
$IconHandle = $Bitmap.GetHicon()
$Icon = [Drawing.Icon]::FromHandle($IconHandle)
$Stream = [IO.File]::Create($IconPath)
try { $Icon.Save($Stream) } finally {
    $Stream.Dispose(); $Icon.Dispose(); $Graphics.Dispose(); $Bitmap.Dispose(); $Font.Dispose(); $Brush.Dispose(); $Format.Dispose()
}
$SourcePath = Join-Path $OutputDirectory 'AssetFactory.launcher.g.cs'
$Template = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'desktop_launcher.cs'))
$Source = $Template.Replace('@@PROJECT_ROOT@@', $ProjectRoot.Replace('"', '""')).Replace('@@PYTHON@@', $ConfiguredPython.Replace('"', '""'))
[IO.File]::WriteAllText($SourcePath, $Source, [Text.UTF8Encoding]::new($false))
$Executable = Join-Path $OutputDirectory 'AssetFactory.exe'
& $Compiler /nologo /target:winexe /optimize+ /reference:System.Windows.Forms.dll "/win32icon:$IconPath" "/out:$Executable" $SourcePath
if ($LASTEXITCODE -ne 0) { throw 'Não foi possível compilar o lançador.' }
Copy-Item -LiteralPath $Executable -Destination $DesktopExecutable -Force
Write-Output "Aplicativo criado: $DesktopExecutable"
