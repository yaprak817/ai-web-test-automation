@echo off
setlocal
docker compose up --build -d
if errorlevel 1 (
  echo Docker Compose baslatilamadi. Docker Desktop durumunu kontrol edin.
  exit /b 1
)
echo SiteScope hazir: http://localhost:8001
endlocal
