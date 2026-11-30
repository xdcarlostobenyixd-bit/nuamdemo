@echo off
setlocal
cd /d "%~dp0"

powershell.exe -NoProfile -Command "try { $r=Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:3000/api/health' -TimeoutSec 1; if ($r.StatusCode -eq 200) { exit 0 } } catch { exit 1 }; exit 1"
if not errorlevel 1 goto open_app

where py >nul 2>nul
if not errorlevel 1 (
  set "PYTHON=py"
  goto python_found
)

where python >nul 2>nul
if not errorlevel 1 (
  set "PYTHON=python"
  goto python_found
)

echo No se encontro Python. Instala Python 3 y habilita el comando py o python.
pause
exit /b 1

:python_found
echo Preparando la base de datos...
%PYTHON% server.py --migrate
if errorlevel 1 goto failed

%PYTHON% server.py --seed
if errorlevel 1 goto failed

echo Iniciando NUAM DJ1948...
start "" /b powershell.exe -NoProfile -Command "$deadline=(Get-Date).AddSeconds(15); do { try { $r=Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:3000/api/health' -TimeoutSec 1; if ($r.StatusCode -eq 200) { Start-Process 'http://127.0.0.1:3000'; exit 0 } } catch { Start-Sleep -Milliseconds 500 } } while ((Get-Date) -lt $deadline)"
%PYTHON% server.py
exit /b %errorlevel%

:open_app
start "" "http://127.0.0.1:3000"
exit /b 0

:failed
echo No se pudo preparar NUAM. Revisa el error anterior.
pause
exit /b 1
