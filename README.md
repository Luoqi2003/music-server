# Music Server

音乐搜索下载服务，支持 QQ 音乐和网易云音乐双平台，专为 ESP32 智能设备设计。

## 开发目的

本项目为 [xiaozhi-esp32-server](https://github.com/xinnan-tech/xiaozhi-esp32-server) 的配套音乐服务，提供：

- **双平台支持**：同时支持 QQ 音乐和网易云音乐搜索下载
- **ESP32 集成**：提供一键下载接口，自动选择最佳音源
- **智能缓存**：相同歌曲不重复下载，节省带宽和时间
- **音频转码**：自动转码为 MP3/Opus/WAV 格式，适配不同设备
- **Docker 部署**：容器化部署，支持多 Worker 并发

## 功能特性

### 登录方式

| 平台 | 登录方式 |
|------|---------|
| QQ 音乐 | QQ 扫码、微信扫码、手机验证码 |
| 网易云 | APP 扫码、手机密码 |

### API 接口

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/search` | POST | 搜索歌曲 |
| `/api/download` | POST | 下载指定歌曲 |
| `/esp32/download` | GET | ESP32 一键下载（自动选择最佳匹配） |
| `/api/upload` | POST | 从 URL 下载音频 |
| `/api/qq/status` | GET | QQ 音乐登录状态 |
| `/api/netease/status` | GET | 网易云登录状态 |

## 快速开始

### Docker 部署（推荐）

```dockerfile
FROM ghcr.nju.edu.cn/xinnan-tech/xiaozhi-esp32-server:server_latest

# 安装依赖
RUN pip install --no-cache-dir \
    fastapi uvicorn aiosqlite httpx \
    qqmusic-api-python pyncm qrcode[pil]

# 复制音乐服务
COPY music-server /opt/music-server

# 环境变量
ENV MUSIC_SAVE_DIR=/opt/xiaozhi-esp32-server/main/xiaozhi-server/data/music
ENV MUSIC_DB_PATH=/opt/music-server/data/music.db

# 启动脚本
COPY music-server/start.sh /opt/start.sh
RUN chmod +x /opt/start.sh

CMD ["/opt/start.sh"]
```

### 本地开发

```bash
# 安装依赖
pip install -r requirements.txt

# 启动服务
python -m uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload
```

访问 http://localhost:8001 打开管理界面。

## 配置说明

### 环境变量

| 变量名 | 默认值 | 说明 |
|--------|--------|------|
| `MUSIC_SAVE_DIR` | `./music` | 音乐保存目录 |
| `MUSIC_DB_PATH` | `./data/music.db` | 数据库路径 |
| `MUSIC_HOST` | `0.0.0.0` | 监听地址 |
| `MUSIC_PORT` | `8001` | 监听端口 |
| `FFMPEG_PATH` | `ffmpeg` | FFmpeg 路径 |
| `AUDIO_BITRATE` | `128k` | 输出音频比特率 |

## ESP32 集成

### 一键下载接口

```
GET /esp32/download?keyword=歌名&format=mp3
```

**参数：**
- `keyword`：搜索关键词（歌名、歌手等）
- `format`：输出格式（mp3/opus/wav），默认 mp3

**返回示例：**
```json
{
  "code": 200,
  "message": "success",
  "data": {
    "filename": "洛天依-言和.mp3",
    "path": "/opt/music/洛天依-言和.mp3",
    "size": 3145728,
    "song_name": "洛天依",
    "artist": "言和",
    "platform": "netease",
    "cached": false
  }
}
```

### MCP 工具集成

在 xiaozhi-esp32-server 的 MCP 配置中添加音乐下载工具：

```python
@mcp_tool("download_music")
async def download_music(keyword: str) -> str:
    """下载音乐到本地"""
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            "http://localhost:8001/esp32/download",
            params={"keyword": keyword, "format": "mp3"}
        )
        data = resp.json()
        if data["code"] == 200:
            return data["data"]["filename"]
        return f"下载失败: {data['message']}"
```

## 文件命名规则

下载的文件统一使用 `歌名-歌手名.格式` 命名：

```
洛天依-言和.mp3
光年之外-邓紫棋.mp3
```

相同歌名和歌手的文件不会重复下载（智能缓存）。

## 技术栈

- **FastAPI** - Web 框架
- **qqmusic-api-python** - QQ 音乐 SDK
- **pyncm** - 网易云音乐 SDK
- **FFmpeg** - 音频转码
- **SQLite** - 凭证存储
- **Uvicorn** - ASGI 服务器

## 目录结构

```
music-server/
├── app/
│   ├── core/           # 核心模块（配置、数据库、凭证管理）
│   ├── models/         # 数据模型
│   ├── routers/        # API 路由
│   └── services/       # 业务服务（QQ音乐、网易云、转码）
├── static/             # 前端静态文件
├── data/               # 数据存储
├── requirements.txt    # Python 依赖
├── start.sh           # 启动脚本
└── README.md
```

## 注意事项

1. **登录要求**：下载高品质音乐需要登录对应平台账号
2. **版权问题**：部分歌曲因版权限制可能无法下载
3. **风控机制**：频繁请求可能触发平台安全验证，建议使用扫码登录
4. **网络要求**：需要能访问 QQ 音乐和网易云音乐的网络环境

## License

MIT License
