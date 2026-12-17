@echo off
setlocal
cd /d "%~dp0"
set "RUNTIME=%CD%\.runtime"
set "UV_PYTHON_INSTALL_DIR=%RUNTIME%\python"
set "UV_CACHE_DIR=%RUNTIME%\cache"
set "UV=%RUNTIME%\uv.exe"
if exist "%UV%" goto start_app
if not exist "%RUNTIME%" mkdir "%RUNTIME%"
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; $base=$env:RUNTIME; $asset='uv-x86_64-pc-windows-msvc'; $zip=Join-Path $base 'uv.zip'; Invoke-WebRequest ('https://github.com/astral-sh/uv/releases/download/0.9.24/'+$asset+'.zip') -OutFile $zip; Expand-Archive -Force $zip $base; $exe=Get-ChildItem -Path $base -Recurse -Filter 'uv.exe' | Select-Object -First 1; if (!$exe) { throw 'uv.exe bulunamadi' }; if ($exe.FullName -ne $env:UV) { Move-Item -Force $exe.FullName $env:UV }"
if errorlevel 1 goto failed
:start_app
"%UV%" run --no-project --python 3.11 --managed-python standalone.py "%UV%"
if errorlevel 1 goto failed
exit /b 0
:failed
echo Meshtyic baslatilamadi. Yukaridaki hata ayrintisina bak.
pause
exit /b 1
