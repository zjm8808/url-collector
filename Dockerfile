# 网址批量采集工具 - 容器镜像
FROM python:3.12-slim

WORKDIR /app

# 先复制依赖清单，利用层缓存
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制项目代码
COPY app.py .
COPY static ./static

# 容器内监听端口（群晖端口映射在 compose / Container Manager 中配置）
ENV PORT=8000
EXPOSE 8000

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
