#!/bin/bash

# Music Server 启动脚本
# 同时启动音乐服务和主服务器

# 创建必要目录
mkdir -p "$(dirname "$DB_PATH")"
mkdir -p "$SAVE_DIR"
mkdir -p /opt/music-server/tmp

# 切换到工作目录
cd /opt/music-server

# 启动音乐服务（后台运行）
uvicorn app.main:app \
    --host "0.0.0.0" \
    --port "8001" \
    --workers "4" \
    --log-level "info" \
    --access-log \
    --proxy-headers &

# 等待音乐服务启动
sleep 2

# 启动主服务器（前台运行）
cd /opt/xiaozhi-esp32-server
exec python3 app.py
