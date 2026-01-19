"""
环境变量配置模块
所有配置通过环境变量管理，支持 Docker 部署
"""
import os
from pathlib import Path
from typing import Optional

# 基础路径
BASE_DIR = Path(__file__).resolve().parent.parent.parent
CACHE_DIR = Path(os.getenv("CACHE_DIR", str(BASE_DIR / "cache")))
TMP_DIR = Path(os.getenv("TMP_DIR", str(BASE_DIR / "tmp")))
STATIC_DIR = Path(os.getenv("STATIC_DIR", str(BASE_DIR / "static")))

# 音频保存目录
SAVE_DIR = Path(os.getenv("SAVE_DIR", "/opt/xiaozhi-esp32-server/music"))

# 数据库路径
DB_PATH = Path(os.getenv("DB_PATH", str(CACHE_DIR / "cache.db")))

# 服务配置
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8001"))
WORKERS = int(os.getenv("WORKERS", "4"))
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# API 配置
API_KEY: Optional[str] = os.getenv("API_KEY", None)  # 可选 API Key 保护

# FFmpeg 配置
FFMPEG_PATH = os.getenv("FFMPEG_PATH", "ffmpeg")
AUDIO_BITRATE = os.getenv("AUDIO_BITRATE", "192k")
AUDIO_CODEC = os.getenv("AUDIO_CODEC", "libmp3lame")

# 创建必要目录
CACHE_DIR.mkdir(parents=True, exist_ok=True)
TMP_DIR.mkdir(parents=True, exist_ok=True)
SAVE_DIR.mkdir(parents=True, exist_ok=True)

# 日志配置
LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
