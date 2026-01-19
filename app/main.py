"""
Music Server - FastAPI 应用入口
支持 QQ 音乐和网易云音乐双平台搜索下载
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from .core.config import STATIC_DIR, LOG_LEVEL, LOG_FORMAT
from .core.database import db
from .core.credentials import CredentialManager

# 配置日志
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL),
    format=LOG_FORMAT
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    # 启动时
    logger.info("Music Server 启动中...")
    
    # 初始化数据库
    await db.init()
    
    # 加载已保存的凭证
    await CredentialManager.load_all_credentials()
    
    logger.info("Music Server 启动完成")
    
    yield
    
    # 关闭时
    logger.info("Music Server 关闭中...")
    await db.close()
    logger.info("Music Server 已关闭")


# 创建 FastAPI 应用
app = FastAPI(
    title="Music Server",
    description="音乐搜索下载服务 - 支持 QQ 音乐和网易云音乐",
    version="2.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc"
)

# CORS 中间件
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# 全局异常处理
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"未处理的异常: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"code": 500, "message": "服务器内部错误", "detail": str(exc)}
    )


# 注册路由
from .routers import qq_auth, netease_auth, music

app.include_router(qq_auth.router)
app.include_router(netease_auth.router)
app.include_router(music.router)


# 静态文件服务
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# 首页路由
@app.get("/", include_in_schema=False)
async def index():
    """返回前端页面"""
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return {"message": "Music Server API", "docs": "/docs"}


# 健康检查
@app.get("/health", tags=["系统"])
async def health_check():
    """健康检查"""
    return {"status": "ok", "version": "2.0.0"}


# ESP32 别名路由（兼容不带 /api 前缀的请求）
@app.get("/esp32/download", include_in_schema=False)
async def esp32_download_alias(
    keyword: str,
    format: str = "mp3"
):
    """ESP32 下载别名路由（转发到 /api/esp32/download）"""
    from .routers.music import esp32_download_music
    return await esp32_download_music(keyword=keyword, format=format)


# 登录状态统一接口
@app.get("/api/auth/status", tags=["认证"])
async def get_all_login_status():
    """获取所有平台登录状态"""
    status = await CredentialManager.get_login_status()
    return {"code": 200, "message": "success", "data": status}


if __name__ == "__main__":
    import uvicorn
    from .core.config import HOST, PORT
    
    uvicorn.run(
        "app.main:app",
        host=HOST,
        port=PORT,
        reload=True
    )
