#!/usr/bin/env bash
# macOS / Linux 一键启动：建 venv（首次）、装依赖、起服务
cd "$(dirname "$0")/../backend" || exit 1
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
pip install -q -r requirements.txt
echo
echo "未配置 .env 时为 Mock 模式（无需模型）。本地模型请: ollama pull qwen2.5:7b 并 cp .env.example .env"
echo "打开 http://localhost:8000"
uvicorn app.main:app --reload --port 8000
