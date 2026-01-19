FROM ghcr.nju.edu.cn/xinnan-tech/xiaozhi-esp32-server:server_latest

# ========== 系统依赖安装 ==========
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    procps gcc g++ libc6-dev libffi-dev libpng-dev \
    python3-pip ffmpeg curl && \
    ln -sf /usr/bin/python3 /usr/bin/python && \
    ln -sf /usr/bin/pip3 /usr/bin/pip && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

# ========== 安装Python依赖 ==========
RUN pip install --no-cache-dir \
    fastapi==0.104.1 \
    uvicorn[standard]==0.24.0.post1 \
    jinja2==3.1.2 \
    python-multipart==0.0.6 \
    qrcode==7.4.2 \
    Pillow>=10.1.0 \
    qqmusic-api-python \
    NeteaseCloudMusic \
    requests>=2.31.0 \
    aiohttp>=3.9.5 \
    httpx>=0.27.0 \
    aiosqlite>=0.19.0 \
    websockets>=12.0

# ========== 创建目录 ==========
RUN mkdir -p /opt/music-server/cache /opt/music-server/tmp

# ========== 环境变量 ==========
ENV LANG=zh_CN.UTF-8 LC_ALL=zh_CN.UTF-8 LANGUAGE=zh_CN:zh PYTHONIOENCODING=utf-8 \
    SAVE_DIR=/opt/xiaozhi-esp32-server/music \
    DB_PATH=/opt/music-server/cache/cache.db

EXPOSE 8001
ENTRYPOINT ["/bin/bash", "/opt/music-server/start.sh"]