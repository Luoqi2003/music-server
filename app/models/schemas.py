"""
Pydantic 数据模型
定义 API 请求和响应的数据结构
"""
from pydantic import BaseModel, Field
from typing import Optional, List, Literal
from enum import Enum


# ==================== 通用响应 ====================

class APIResponse(BaseModel):
    """通用 API 响应"""
    code: int = Field(200, description="状态码")
    message: str = Field("success", description="消息")
    data: Optional[dict] = Field(None, description="数据")


class ErrorResponse(BaseModel):
    """错误响应"""
    code: int = Field(..., description="错误码")
    message: str = Field(..., description="错误信息")
    detail: Optional[str] = Field(None, description="详细信息")


# ==================== QQ 音乐相关 ====================

class QQLoginType(str, Enum):
    """QQ 音乐登录类型"""
    QQ = "qq"
    WX = "wx"
    MOBILE = "mobile"
    PHONE = "phone"


class QQQRCodeResponse(BaseModel):
    """QQ 音乐二维码响应"""
    code: int
    message: str
    data: Optional[dict] = None
    
    class Config:
        json_schema_extra = {
            "example": {
                "code": 200,
                "message": "success",
                "data": {
                    "session_id": "abc123",
                    "qr_image": "base64...",
                    "qr_type": "qq"
                }
            }
        }


class QQQRCodeCheckResponse(BaseModel):
    """QQ 音乐二维码状态检查响应"""
    code: int
    message: str
    status: str = Field(..., description="scan|conf|timeout|done|refuse|other")
    data: Optional[dict] = None


class QQPhoneSendCodeRequest(BaseModel):
    """QQ 音乐发送验证码请求"""
    phone: str = Field(..., description="手机号")
    country_code: int = Field(86, description="国家区号")


class QQPhoneSendCodeResponse(BaseModel):
    """QQ 音乐发送验证码响应"""
    code: int
    message: str
    need_captcha: bool = Field(False, description="是否需要滑块验证")
    captcha_url: Optional[str] = Field(None, description="滑块验证 URL")


class QQPhoneLoginRequest(BaseModel):
    """QQ 音乐手机验证码登录请求"""
    phone: str = Field(..., description="手机号")
    auth_code: str = Field(..., description="验证码")
    country_code: int = Field(86, description="国家区号")


# ==================== 网易云音乐相关 ====================

class NeteaseLoginType(str, Enum):
    """网易云音乐登录类型"""
    QR = "qr"
    PHONE = "phone"
    EMAIL = "email"
    GUEST = "guest"


class NeteaseQRCodeResponse(BaseModel):
    """网易云二维码响应"""
    code: int
    message: str
    data: Optional[dict] = None
    
    class Config:
        json_schema_extra = {
            "example": {
                "code": 200,
                "message": "success",
                "data": {
                    "key": "abc123",
                    "qr_image": "base64...",
                    "qr_url": "https://..."
                }
            }
        }


class NeteaseQRCodeCheckResponse(BaseModel):
    """网易云二维码状态检查响应"""
    code: int
    message: str
    status: int = Field(..., description="800=过期,801=等待,802=待确认,803=成功")
    data: Optional[dict] = None


class NeteasePhoneSendCodeRequest(BaseModel):
    """网易云发送验证码请求"""
    phone: str = Field(..., description="手机号")
    country_code: int = Field(86, description="国家区号")


class NeteasePhoneLoginRequest(BaseModel):
    """网易云手机登录请求"""
    phone: str = Field(..., description="手机号")
    password: Optional[str] = Field(None, description="密码（与验证码二选一）")
    captcha: Optional[str] = Field(None, description="验证码（与密码二选一）")
    country_code: int = Field(86, description="国家区号")


class NeteaseEmailLoginRequest(BaseModel):
    """网易云邮箱登录请求"""
    email: str = Field(..., description="邮箱地址")
    password: str = Field(..., description="密码")


# ==================== 音乐搜索下载相关 ====================

class MusicPlatform(str, Enum):
    """音乐平台"""
    QQ = "qq"
    NETEASE = "netease"
    AUTO = "auto"  # 自动选择


class SearchRequest(BaseModel):
    """搜索歌曲请求"""
    keyword: str = Field(..., description="搜索关键词（歌曲名/歌手名）")
    platform: MusicPlatform = Field(MusicPlatform.AUTO, description="音乐平台")
    download: bool = Field(True, description="是否自动下载")


class SearchResult(BaseModel):
    """搜索结果"""
    id: str = Field(..., description="歌曲 ID")
    name: str = Field(..., description="歌曲名")
    artist: str = Field(..., description="歌手名")
    album: Optional[str] = Field(None, description="专辑名")
    duration: Optional[int] = Field(None, description="时长（秒）")
    platform: str = Field(..., description="来源平台")
    cover_url: Optional[str] = Field(None, description="封面图 URL")


class SearchResponse(BaseModel):
    """搜索响应"""
    code: int
    message: str
    results: List[SearchResult] = Field(default_factory=list)
    downloaded: Optional[dict] = Field(None, description="下载信息（如果 download=True）")


class UploadRequest(BaseModel):
    """URL 上传请求"""
    url: str = Field(..., description="音频文件 URL")
    filename: Optional[str] = Field(None, description="自定义文件名（不含扩展名）")


class UploadResponse(BaseModel):
    """上传响应"""
    code: int
    message: str
    data: Optional[dict] = None
    
    class Config:
        json_schema_extra = {
            "example": {
                "code": 200,
                "message": "success",
                "data": {
                    "filename": "song.mp3",
                    "path": "/opt/xiaozhi-esp32-server/music/song.mp3",
                    "size": 4567890
                }
            }
        }


class DownloadRequest(BaseModel):
    """下载歌曲请求"""
    song_id: str = Field(..., description="歌曲 ID")
    platform: MusicPlatform = Field(..., description="音乐平台")
    song_name: Optional[str] = Field(None, description="歌曲名称")
    artist: Optional[str] = Field(None, description="歌手名称")


# ==================== 登录状态相关 ====================

class PlatformStatus(BaseModel):
    """单平台登录状态"""
    logged_in: bool = Field(..., description="是否已登录")
    expired: Optional[bool] = Field(None, description="是否已过期")
    user_id: Optional[str] = Field(None, description="用户 ID")
    nickname: Optional[str] = Field(None, description="昵称")
    avatar_url: Optional[str] = Field(None, description="头像 URL")
    login_type: Optional[str] = Field(None, description="登录方式")


class LoginStatusResponse(BaseModel):
    """登录状态响应"""
    code: int = 200
    message: str = "success"
    qq: PlatformStatus
    netease: PlatformStatus
