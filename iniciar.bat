@echo off
chcp 65001 >nul
setlocal

set "ROOT=%~dp0"
set "CLOUDFLARED=C:\Program Files (x86)\cloudflared\cloudflared.exe"

echo.
echo ============================================================
echo  LibroIA - iniciando servicios
echo ============================================================
echo.

where python >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python no esta en el PATH.
  pause
  exit /b 1
)
where npm >nul 2>&1
if errorlevel 1 (
  echo [ERROR] npm no esta en el PATH.
  pause
  exit /b 1
)

echo [1/3] Backend FastAPI en http://127.0.0.1:8000
start "LibroIA - Backend" cmd /k "cd /d "%ROOT%app\backend" && python -m uvicorn main:app --host 0.0.0.0 --port 8000"

echo [2/3] Frontend Vite en http://127.0.0.1:5173
start "LibroIA - Frontend" cmd /k "cd /d "%ROOT%app\frontend" && npm run dev"

echo [3/3] Tunel HTTPS para el movil
if exist "%CLOUDFLARED%" (
  if exist "%ROOT%tunnel.log" del "%ROOT%tunnel.log" /q >nul 2>&1
  start "LibroIA - Tunel" cmd /k ""%CLOUDFLARED%" tunnel --url http://127.0.0.1:5173 --logfile "%ROOT%tunnel.log""
) else (
  echo [AVISO] No se encontro cloudflared en "%CLOUDFLARED%".
  echo         Puedes instalarlo con: winget install --id Cloudflare.cloudflared
)

echo.
echo Esperando a que arranquen...
timeout /t 12 /nobreak >nul

echo.
echo Comprobando estado:
python -c "import httpx; r=httpx.get('http://127.0.0.1:8000/api/health',timeout=10); print('backend:',r.status_code,r.json().get('keys'))" 2>nul
python -c "import httpx; r=httpx.get('http://127.0.0.1:5173/',timeout=10); print('frontend:',r.status_code)" 2>nul

echo.
echo URL publica para el movil:
python "%ROOT%actualizar_acceso.py"
if exist "%ROOT%ACCESO-MOVIL.txt" type "%ROOT%ACCESO-MOVIL.txt"
echo.
echo Escanea "%ROOT%acceso-movil-qr.png" desde el telefono, o abre esa URL en Chrome.
echo No la compartas si la entrevista es confidencial.
echo.
pause
