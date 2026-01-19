#!/bin/bash

# Music Server 启动脚本
# 支持多 worker 并发

set -e

# 环境变量默认值
export HOST=${HOST:-0.0.0.0}
export PORT=${PORT:-8001}
export WORKERS=${WORKERS:-4}
export LOG_LEVEL=${LOG_LEVEL:-INFO}
export SAVE_DIR=${SAVE_DIR:-/opt/xiaozhi-esp32-server/music}
export DB_PATH=${DB_PATH:-/opt/music-server/cache/cache.db}

# 创建必要目录
mkdir -p "$(dirname "$DB_PATH")"
mkdir -p "$SAVE_DIR"
mkdir -p /opt/music-server/tmp

echo "========================================"
echo "  Music Server v2.0.0"
echo "========================================"
echo "Host: $HOST"
echo "Port: $PORT"
echo "Workers: $WORKERS"
echo "Log Level: $LOG_LEVEL"
echo "Save Dir: $SAVE_DIR"
echo "DB Path: $DB_PATH"
echo "========================================"

# 切换到工作目录
cd /opt/music-server

# 启动服务
# 使用 uvicorn 多 worker 模式支持并发
exec uvicorn app.main:app \
    --host "$HOST" \
    --port "$PORT" \
    --workers "$WORKERS" \
    --log-level "${LOG_LEVEL,,}" \
    --access-log \
    --proxy-headers