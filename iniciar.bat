@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Ambiente virtual ausente. Consulte o README.md para instalar as dependencias.
    pause
    exit /b 1
)
if not exist ".env" (
    echo Copie .env.example para .env e configure o PostgreSQL.
    pause
    exit /b 1
)
.venv\Scripts\python.exe -m scripts.importar_tudo --verificar
if errorlevel 1 (
    echo Confira o banco e os dados. Consulte o README.md.
    pause
    exit /b 1
)
echo Aplicacao: http://localhost:8000
echo API: http://localhost:8000/docs
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
