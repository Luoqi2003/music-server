"""
网易云音乐认证路由
当前 SDK 仅支持手机密码登录
"""
import logging
import hashlib
from typing import Optional

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from ..core.database import db
from ..core.credentials import CredentialManager
from ..models.schemas import (
    NeteasePhoneLoginRequest,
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
        
        # 尝试加载已保存的 cookie
        cookie = CredentialManager.get_netease_cookie_sync()
        if cookie:
            _netease_api.cookie = cookie
    
    return _netease_api


def _md5(text: str) -> str:
    """MD5 加密"""
    return hashlib.md5(text.encode()).hexdigest()


@router.post("/phone-login", response_model=APIResponse)
async def netease_phone_login(request: NeteasePhoneLoginRequest):
    """
    网易云手机密码登录
    
    使用手机号和密码登录网易云音乐
    """
    if not NETEASE_SDK_AVAILABLE:
        return APIResponse(
            code=503,
            message="网易云 SDK 不可用"
        )
    
    if not request.password:
        return APIResponse(
            code=400,
            message="请提供密码"
        )
    
    try:
        api = get_netease_api()
        if not api:
            return APIResponse(
                code=503,
                message="网易云 SDK 不可用"
            )
        
        # 使用 SDK 的 login_cellphone 方法
        # 密码需要 MD5 加密
        params = {
            "phone": request.phone,
            "countrycode": str(request.country_code),
            "md5_password": _md5(request.password)
        }
        
        result = api.login_cellphone(params)
        
        # 检查返回结果
        data = result.get("data", result)
        code = data.get("code", 500)
        
        if code == 200:
            cookie = api.cookie or ""
            
            # 获取用户信息
            profile = data.get("profile", {})
            user_id = str(profile.get("userId", ""))
            nickname = profile.get("nickname", "")
            avatar_url = profile.get("avatarUrl", "")
            
            # 保存凭证
            await CredentialManager.save_netease_credential(
                cookie=cookie,
                login_type="phone_password",
                user_id=user_id,
                nickname=nickname,
                avatar_url=avatar_url
            )
            
            logger.info(f"网易云登录成功: {nickname} ({user_id})")
            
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
            message = data.get("message", data.get("msg", "登录失败"))
            logger.warning(f"网易云登录失败: {message}")
            return APIResponse(
                code=code,
                message=message
            )
            
    except Exception as e:
        logger.error(f"网易云手机登录失败: {e}")
        return APIResponse(
            code=500,
            message=f"登录失败: {str(e)}"
        )


@router.get("/status", response_model=APIResponse)
async def get_netease_status():
    """获取网易云音乐登录状态"""
    if not NETEASE_SDK_AVAILABLE:
        return APIResponse(
            code=200,
            message="success",
            data={"logged_in": False, "available": False}
        )
    
    try:
        cred_data = await db.get_active_credential("netease")
        
        if not cred_data:
            return APIResponse(
                code=200,
                message="success",
                data={"logged_in": False, "available": True}
            )
        
        return APIResponse(
            code=200,
            message="success",
            data={
                "logged_in": True,
                "available": True,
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
    """刷新网易云登录"""
    if not NETEASE_SDK_AVAILABLE:
        return APIResponse(
            code=503,
            message="网易云 SDK 不可用"
        )
    
    try:
        api = get_netease_api()
        if not api:
            return APIResponse(
                code=503,
                message="网易云 SDK 不可用"
            )
        
        result = api.login_refresh({})
        data = result.get("data", result)
        
        if data.get("code") == 200:
            # 更新 cookie
            if api.cookie:
                cred_data = await db.get_active_credential("netease")
                if cred_data:
                    await db.update_credential("netease", {"cookie": api.cookie})
            
            return APIResponse(
                code=200,
                message="刷新成功"
            )
        else:
            return APIResponse(
                code=data.get("code", 400),
                message=data.get("message", "刷新失败，可能需要重新登录")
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
        await CredentialManager.logout("netease")
        
        # 重置 API 实例
        global _netease_api
        _netease_api = None
        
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
