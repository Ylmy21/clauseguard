@echo off
rem Windows 一键启动：建 venv（首次）、装依赖、起服务
cd /d %~dp0..\backend
if not exist .venv python -m venv .venv
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt
echo.
echo 未配置 .env 时为 Mock 模式（无需模型）。本地模型请: ollama pull qwen2.5:7b 并 copy .env.example .env
echo 打开 http://localhost:8000
uvicorn app.main:app --reload --port 8000
