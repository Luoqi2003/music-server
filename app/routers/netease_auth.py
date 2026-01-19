"""
网易云音乐认证路由
使用 pyncm 库实现登录功能
支持：二维码扫码、手机密码登录
"""
import logging
import base64
import uuid
import time
import hashlib
from io import BytesIO
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from ..core.database import db
from ..core.credentials import CredentialManager
from ..models.schemas import (
    NeteaseQRCodeResponse, NeteaseQRCodeCheckResponse,
    NeteasePhoneLoginRequest,
    APIResponse
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/netease", tags=["网易云音乐认证"])

# pyncm SDK
PYNCM_AVAILABLE = False
try:
    from pyncm import apis
    from pyncm.apis import login as pyncm_login
    from pyncm import GetCurrentSession, LoadSessionFromString, DumpSessionAsString
    PYNCM_AVAILABLE = True
    logger.info("pyncm 模块加载成功")
except ImportError as e:
    logger.warning(f"pyncm 模块未安装: {e}")


# 临时存储二维码 key
_qr_cache = {}


def _md5(text: str) -> str:
    """MD5 加密"""
    return hashlib.md5(text.encode()).hexdigest()


@router.get("/qrcode", response_model=NeteaseQRCodeResponse)
async def get_netease_qrcode():
    """
    获取网易云音乐登录二维码
    """
    if not PYNCM_AVAILABLE:
        return NeteaseQRCodeResponse(
            code=503,
            message="pyncm SDK 不可用"
        )
    
    try:
        # 获取二维码 key
        key_result = pyncm_login.LoginQrcodeUnikey()
        
        if key_result.get("code") != 200:
            return NeteaseQRCodeResponse(
                code=500,
                message=f"获取二维码 key 失败: {key_result.get('message', 'Unknown error')}"
            )
        
        unikey = key_result.get("unikey")
        if not unikey:
            return NeteaseQRCodeResponse(
                code=500,
                message="获取二维码 key 失败"
            )
        
        # 生成二维码图片
        qr_url = f"https://music.163.com/login?codekey={unikey}"
        
        import qrcode
        qr = qrcode.QRCode(version=1, box_size=6, border=2)
        qr.add_data(qr_url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        
        # 转为 base64
        buffer = BytesIO()
        img.save(buffer, format='PNG')
        qr_base64 = base64.b64encode(buffer.getvalue()).decode()
        qr_image = f"data:image/png;base64,{qr_base64}"
        
        # 保存会话
        session_id = str(uuid.uuid4())
        _qr_cache[session_id] = {
            "key": unikey,
            "created_at": time.time()
        }
        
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
    key: str = Query(None, description="二维码 key"),
    session_id: str = Query(None, description="会话 ID")
):
    """
    检查网易云二维码扫码状态
    
    状态码:
    - `800`: 二维码过期
    - `801`: 等待扫码
    - `802`: 已扫码待确认
    - `803`: 登录成功
    """
    if not PYNCM_AVAILABLE:
        return NeteaseQRCodeCheckResponse(
            code=503,
            message="pyncm SDK 不可用",
            status=800
        )
    
    # 获取 key
    qr_key = key
    if not qr_key and session_id:
        if session_id in _qr_cache:
            qr_key = _qr_cache[session_id].get("key")
        else:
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
        result = pyncm_login.LoginQrcodeCheck(qr_key)
        logger.info(f"网易云二维码检查结果: {result}")
        
        status_code = result.get("code", 800)
        message = result.get("message", "")
        
        # 登录成功
        if status_code == 803:
            try:
                # 获取 session
                session_str = DumpSessionAsString(GetCurrentSession())
                logger.info(f"获取到 session，长度: {len(session_str) if session_str else 0}")
                
                user_id = ""
                nickname = ""
                avatar_url = ""
                
                # 尝试从登录结果获取用户信息
                profile = result.get("profile") or {}
                if profile:
                    user_id = str(profile.get("userId", ""))
                    nickname = profile.get("nickname", "")
                    avatar_url = profile.get("avatarUrl", "")
                    logger.info(f"从登录结果获取用户: {nickname} ({user_id})")
                
                # 如果没有用户信息，尝试调用 API 获取
                if not user_id:
                    try:
                        status_result = pyncm_login.GetCurrentLoginStatus()
                        logger.info(f"登录状态: {status_result}")
                        account = status_result.get("data", {}).get("account", {})
                        profile = status_result.get("data", {}).get("profile", {})
                        user_id = str(account.get("id", "") or profile.get("userId", ""))
                        nickname = profile.get("nickname", "用户")
                        avatar_url = profile.get("avatarUrl", "")
                    except Exception as e:
                        logger.warning(f"获取用户状态失败: {e}")
                
                # 保存凭证
                await CredentialManager.save_netease_credential(
                    cookie=session_str,
                    login_type="qr",
                    user_id=user_id,
                    nickname=nickname or "网易云用户",
                    avatar_url=avatar_url
                )
                
                logger.info(f"网易云扫码登录成功: {nickname} ({user_id})")
                
                # 清理缓存
                if session_id and session_id in _qr_cache:
                    del _qr_cache[session_id]
                
                return NeteaseQRCodeCheckResponse(
                    code=200,
                    message="登录成功",
                    status=803,
                    data={
                        "user_id": user_id,
                        "nickname": nickname or "网易云用户",
                        "avatar_url": avatar_url
                    }
                )
            except Exception as e:
                logger.error(f"处理登录成功时出错: {e}", exc_info=True)
                return NeteaseQRCodeCheckResponse(
                    code=500,
                    message=f"登录处理失败: {str(e)}",
                    status=803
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


@router.post("/phone-login", response_model=APIResponse)
async def netease_phone_login(request: NeteasePhoneLoginRequest):
    """
    网易云手机密码登录
    """
    if not PYNCM_AVAILABLE:
        return APIResponse(
            code=503,
            message="pyncm SDK 不可用"
        )
    
    if not request.password:
        return APIResponse(
            code=400,
            message="请提供密码"
        )
    
    try:
        # 使用 pyncm 登录
        result = pyncm_login.LoginViaCellphone(
            phone=request.phone,
            password=request.password,
            ctcode=request.country_code
        )
        
        code = result.get("code", 500)
        
        if code == 200:
            # 获取 session
            session_str = DumpSessionAsString(GetCurrentSession())
            
            profile = result.get("profile", {})
            user_id = str(profile.get("userId", ""))
            nickname = profile.get("nickname", "")
            avatar_url = profile.get("avatarUrl", "")
            
            # 保存凭证
            await CredentialManager.save_netease_credential(
                cookie=session_str,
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
            message = result.get("message", result.get("msg", "登录失败"))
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
    if not PYNCM_AVAILABLE:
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


@router.post("/logout", response_model=APIResponse)
async def netease_logout():
    """退出网易云登录"""
    try:
        if PYNCM_AVAILABLE:
            try:
                pyncm_login.LoginLogout()
            except:
                pass
        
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
