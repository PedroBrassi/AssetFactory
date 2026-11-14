@echo off
setlocal

set "ROOT=%~dp0.."
set "HUNYUAN=%ROOT%\tools\Hunyuan3D\Hunyuan3D2_WinPortable"

cd /d "%HUNYUAN%\Hunyuan3D-2\hy3dgen\texgen\custom_rasterizer" || exit /b 1

"%HUNYUAN%\python_standalone\python.exe" setup.py build_ext --inplace

endlocal