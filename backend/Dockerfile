# 构建：在仓库根目录执行（注意 -f 指定本文件，上下文必须是仓库根）
#   docker build -f backend/Dockerfile -t clauseguard .
# 运行：
#   docker run -d -p 8000:8000 -e LLM_PROVIDER=zhipu -e ZHIPU_API_KEY=*** clauseguard
FROM python:3.11-slim

WORKDIR /srv
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/app ./backend/app
COPY frontend ./frontend

ENV LLM_PROVIDER=mock
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
