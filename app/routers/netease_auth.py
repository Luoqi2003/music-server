"""
网易云音乐认证路由
支持 5 种登录方式：二维码扫码、手机验证码、手机密码、邮箱密码、游客登录
"""
import logging
import base64
import uuid
import time
import hashlib
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Query, HTTPException
from fastapi.responses import JSONResponse

from ..core.database import db
from ..core.credentials import CredentialManager
from ..models.schemas import (
    NeteaseLoginType, NeteaseQRCodeResponse, NeteaseQRCodeCheckResponse,
    NeteasePhoneSendCodeRequest, NeteasePhoneLoginRequest, NeteaseEmailLoginRequest,
    APIResponse
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/netease", tags=["网易云音乐认证"])

# 网易云音乐 SDK
try:
    from NeteaseCloudMusic import NeteaseCloudMusicApi
    NETEASE_SDK_AVAILABLE = True
except ImportError:
    NETEASE_SDK_AVAILABLE = False
    logger.warning("NeteaseCloudMusic 模块未安装，网易云音乐登录功能不可用")

# 全局 API 实例
_netease_api: Optional['NeteaseCloudMusicApi'] = None


def get_netease_api() -> Optional['NeteaseCloudMusicApi']:
    """获取或创建网易云 API 实例"""
    global _netease_api
    
    if not NETEASE_SDK_AVAILABLE:
        return None
    
    if _netease_api is None:
        _netease_api = NeteaseCloudMusicApi()
    
    return _netease_api


def _call_netease(endpoint: str, params: dict = None) -> dict:
    """调用网易云 API"""
    api = get_netease_api()
    if not api:
        return {"code": 503, "message": "网易云 SDK 不可用"}
    
    try:
        result = api.request(endpoint, params or {})
        return result.get("data", result)
    except Exception as e:
        logger.error(f"调用网易云 API 失败: {endpoint} - {e}")
        return {"code": 500, "message": str(e)}


def _md5(text: str) -> str:
    """MD5 加密"""
    return hashlib.md5(text.encode()).hexdigest()


@router.get("/qrcode", response_model=NeteaseQRCodeResponse)
async def get_netease_qrcode():
    """
    获取网易云音乐登录二维码
    """
    if not NETEASE_SDK_AVAILABLE:
        return NeteaseQRCodeResponse(
            code=503,
            message="网易云 SDK 不可用"
        )
    
    try:
        timestamp = int(time.time() * 1000)
        
        # 1. 获取二维码 key
        key_result = _call_netease("/login/qr/key", {"timestamp": timestamp})
        
        if key_result.get("code") != 200:
            return NeteaseQRCodeResponse(
                code=500,
                message=f"获取二维码 key 失败: {key_result.get('message', 'Unknown error')}"
            )
        
        unikey = key_result.get("data", {}).get("unikey")
        if not unikey:
            return NeteaseQRCodeResponse(
                code=500,
                message="获取二维码 key 失败"
            )
        
        # 2. 生成二维码
        qr_result = _call_netease("/login/qr/create", {
            "key": unikey,
            "qrimg": True,
            "timestamp": timestamp
        })
        
        qr_data = qr_result.get("data", {})
        qr_image = qr_data.get("qrimg", "")
        qr_url = qr_data.get("qrurl", "")
        
        # 3. 保存会话
        session_id = str(uuid.uuid4())
        await db.save_qr_session(
            session_id=session_id,
            platform="netease",
            qr_type="qr",
            qr_data={"key": unikey},
            expires_at=datetime.now() + timedelta(minutes=5)
        )
        
        return NeteaseQRCodeResponse(
            code=200,
            message="success",
            data={
                "session_id": session_id,
                "key": unikey,
                "qr_image": qr_image,
                "qr_url": qr_url,
                "expires_in": 300
            }
        )
        
    except Exception as e:
        logger.error(f"获取网易云二维码失败: {e}")
        return NeteaseQRCodeResponse(
            code=500,
            message=f"获取二维码失败: {str(e)}"
        )


@router.get("/check-qrcode", response_model=NeteaseQRCodeCheckResponse)
async def check_netease_qrcode(
    key: str = Query(None, description="二维码 key（直接传）"),
    session_id: str = Query(None, description="会话 ID（可选）")
):
    """
    检查网易云二维码扫码状态
    
    状态码:
    - `800`: 二维码过期
    - `801`: 等待扫码
    - `802`: 已扫码待确认
    - `803`: 登录成功
    """
    if not NETEASE_SDK_AVAILABLE:
        return NeteaseQRCodeCheckResponse(
            code=503,
            message="网易云 SDK 不可用",
            status=800
        )
    
    # 从会话获取 key
    qr_key = key
    if not qr_key and session_id:
        session = await db.get_qr_session(session_id)
        if session:
            qr_key = session.get("qr_data", {}).get("key")
    
    if not qr_key:
        return NeteaseQRCodeCheckResponse(
            code=400,
            message="缺少 key 或 session_id",
            status=800
        )
    
    try:
        timestamp = int(time.time() * 1000)
        result = _call_netease("/login/qr/check", {
            "key": qr_key,
            "timestamp": timestamp
        })
        
        status_code = result.get("code", 800)
        message = result.get("message", "")
        
        # 登录成功
        if status_code == 803:
            api = get_netease_api()
            cookie = api.cookie if api else ""
            
            # 获取用户信息
            user_id = None
            nickname = None
            avatar_url = None
            
            try:
                status_result = _call_netease("/login/status")
                profile = status_result.get("data", {}).get("profile", {})
                user_id = str(profile.get("userId", ""))
                nickname = profile.get("nickname", "")
                avatar_url = profile.get("avatarUrl", "")
            except:
                pass
            
            # 保存凭证
            await CredentialManager.save_netease_credential(
                cookie=cookie,
                login_type="qr",
                user_id=user_id,
                nickname=nickname,
                avatar_url=avatar_url
            )
            
            # 更新会话状态
            if session_id:
                await db.update_qr_session_status(session_id, "done")
            
            return NeteaseQRCodeCheckResponse(
                code=200,
                message="登录成功",
                status=803,
                data={
                    "user_id": user_id,
                    "nickname": nickname,
                    "avatar_url": avatar_url
                }
            )
        
        return NeteaseQRCodeCheckResponse(
            code=200,
            message=message,
            status=status_code
        )
        
    except Exception as e:
        logger.error(f"检查网易云二维码状态失败: {e}")
        return NeteaseQRCodeCheckResponse(
            code=500,
            message=f"检查失败: {str(e)}",
            status=800
        )


@router.post("/send-code", response_model=APIResponse)
async def send_netease_phone_code(request: NeteasePhoneSendCodeRequest):
    """
    发送网易云手机验证码
    """
    if not NETEASE_SDK_AVAILABLE:
        return APIResponse(
            code=503,
            message="网易云 SDK 不可用"
        )
    
    try:
        result = _call_netease("/captcha/sent", {
            "phone": request.phone,
            "ctcode": str(request.country_code)
        })
        
        if result.get("code") == 200:
            return APIResponse(
                code=200,
                message="验证码发送成功"
            )
        else:
            return APIResponse(
                code=result.get("code", 500),
                message=result.get("message", "发送失败")
            )
            
    except Exception as e:
        logger.error(f"发送网易云验证码失败: {e}")
        return APIResponse(
            code=500,
            message=f"发送失败: {str(e)}"
        )


@router.post("/phone-login", response_model=APIResponse)
async def netease_phone_login(request: NeteasePhoneLoginRequest):
    """
    网易云手机登录
    
    支持两种方式：
    - 手机号 + 密码
    - 手机号 + 验证码
    """
    if not NETEASE_SDK_AVAILABLE:
        return APIResponse(
            code=503,
            message="网易云 SDK 不可用"
        )
    
    if not request.password and not request.captcha:
        return APIResponse(
            code=400,
            message="请提供密码或验证码"
        )
    
    try:
        params = {
            "phone": request.phone,
            "countrycode": str(request.country_code)
        }
        
        if request.captcha:
            # 验证码登录
            params["captcha"] = request.captcha
            login_type = "phone_captcha"
        else:
            # 密码登录（使用 MD5）
            params["md5_password"] = _md5(request.password)
            login_type = "phone_password"
        
        result = _call_netease("/login/cellphone", params)
        
        if result.get("code") == 200:
            api = get_netease_api()
            cookie = api.cookie if api else ""
            
            # 获取用户信息
            profile = result.get("profile", {})
            user_id = str(profile.get("userId", ""))
            nickname = profile.get("nickname", "")
            avatar_url = profile.get("avatarUrl", "")
            
            # 保存凭证
            await CredentialManager.save_netease_credential(
                cookie=cookie,
                login_type=login_type,
                user_id=user_id,
                nickname=nickname,
                avatar_url=avatar_url
            )
            
            return APIResponse(
                code=200,
                message="登录成功",
                data={
                    "user_id": user_id,
                    "nickname": nickname,
                    "avatar_url": avatar_url
                }
            )
        else:
            return APIResponse(
                code=result.get("code", 401),
                message=result.get("message", "登录失败")
            )
            
    except Exception as e:
        logger.error(f"网易云手机登录失败: {e}")
        return APIResponse(
            code=500,
            message=f"登录失败: {str(e)}"
        )


@router.post("/email-login", response_model=APIResponse)
async def netease_email_login(request: NeteaseEmailLoginRequest):
    """
    网易云邮箱密码登录
    
    注意：仅支持 163/126 等网易邮箱
    """
    if not NETEASE_SDK_AVAILABLE:
        return APIResponse(
            code=503,
            message="网易云 SDK 不可用"
        )
    
    try:
        result = _call_netease("/login", {
            "email": request.email,
            "md5_password": _md5(request.password)
        })
        
        if result.get("code") == 200:
            api = get_netease_api()
            cookie = api.cookie if api else ""
            
            profile = result.get("profile", {})
            user_id = str(profile.get("userId", ""))
            nickname = profile.get("nickname", "")
            avatar_url = profile.get("avatarUrl", "")
            
            await CredentialManager.save_netease_credential(
                cookie=cookie,
                login_type="email",
                user_id=user_id,
                nickname=nickname,
                avatar_url=avatar_url
            )
            
            return APIResponse(
                code=200,
                message="登录成功",
                data={
                    "user_id": user_id,
                    "nickname": nickname,
                    "avatar_url": avatar_url
                }
            )
        else:
            return APIResponse(
                code=result.get("code", 401),
                message=result.get("message", "登录失败")
            )
            
    except Exception as e:
        logger.error(f"网易云邮箱登录失败: {e}")
        return APIResponse(
            code=500,
            message=f"登录失败: {str(e)}"
        )


@router.post("/guest-login", response_model=APIResponse)
async def netease_guest_login():
    """
    网易云游客登录
    
    获取游客 Cookie，可以使用部分 API 功能
    """
    if not NETEASE_SDK_AVAILABLE:
        return APIResponse(
            code=503,
            message="网易云 SDK 不可用"
        )
    
    try:
        result = _call_netease("/register/anonimous")
        
        if result.get("code") == 200:
            api = get_netease_api()
            cookie = api.cookie if api else ""
            
            # 游客没有用户信息
            await CredentialManager.save_netease_credential(
                cookie=cookie,
                login_type="guest",
                user_id="guest",
                nickname="游客"
            )
            
            return APIResponse(
                code=200,
                message="游客登录成功",
                data={"user_id": "guest", "nickname": "游客"}
            )
        else:
            return APIResponse(
                code=result.get("code", 500),
                message=result.get("message", "登录失败")
            )
            
    except Exception as e:
        logger.error(f"网易云游客登录失败: {e}")
        return APIResponse(
            code=500,
            message=f"登录失败: {str(e)}"
        )


@router.get("/status", response_model=APIResponse)
async def get_netease_status():
    """获取网易云音乐登录状态"""
    if not NETEASE_SDK_AVAILABLE:
        return APIResponse(
            code=503,
            message="网易云 SDK 不可用"
        )
    
    try:
        cred_data = await db.get_active_credential("netease")
        
        if not cred_data:
            return APIResponse(
                code=200,
                message="success",
                data={"logged_in": False}
            )
        
        # 尝试验证 cookie 是否有效
        is_valid = False
        try:
            result = _call_netease("/login/status")
            if result.get("data", {}).get("code") == 200:
                is_valid = True
        except:
            pass
        
        return APIResponse(
            code=200,
            message="success",
            data={
                "logged_in": True,
                "valid": is_valid,
                "user_id": cred_data.get("user_id"),
                "nickname": cred_data.get("nickname"),
                "avatar_url": cred_data.get("avatar_url"),
                "login_type": cred_data.get("login_type")
            }
        )
        
    except Exception as e:
        logger.error(f"获取网易云状态失败: {e}")
        return APIResponse(
            code=500,
            message=f"获取状态失败: {str(e)}"
        )


@router.post("/refresh", response_model=APIResponse)
async def refresh_netease_login():
    """
    刷新网易云登录
    
    注意：不支持刷新二维码登录的 cookie
    """
    if not NETEASE_SDK_AVAILABLE:
        return APIResponse(
            code=503,
            message="网易云 SDK 不可用"
        )
    
    try:
        result = _call_netease("/login/refresh")
        
        if result.get("code") == 200:
            # 更新 cookie
            api = get_netease_api()
            if api and api.cookie:
                cred_data = await db.get_active_credential("netease")
                if cred_data:
                    await db.update_credential("netease", {"cookie": api.cookie})
            
            return APIResponse(
                code=200,
                message="刷新成功"
            )
        else:
            return APIResponse(
                code=result.get("code", 400),
                message=result.get("message", "刷新失败，可能需要重新登录")
            )
            
    except Exception as e:
        logger.error(f"刷新网易云登录失败: {e}")
        return APIResponse(
            code=500,
            message=f"刷新失败: {str(e)}"
        )


@router.post("/logout", response_model=APIResponse)
async def netease_logout():
    """退出网易云登录"""
    try:
        # 调用登出 API
        if NETEASE_SDK_AVAILABLE:
            _call_netease("/logout")
        
        await CredentialManager.logout("netease")
        
        return APIResponse(
            code=200,
            message="已退出登录"
        )
    except Exception as e:
        logger.error(f"退出网易云登录失败: {e}")
        return APIResponse(
            code=500,
            message=f"退出失败: {str(e)}"
        )
