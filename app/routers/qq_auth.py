"""
QQ 音乐认证路由
支持 4 种登录方式：QQ 扫码、微信扫码、QQ 音乐 APP 扫码、手机验证码
"""
import logging
import base64
import uuid
import asyncio
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import JSONResponse

from ..core.database import db
from ..core.credentials import CredentialManager
from ..models.schemas import (
    QQLoginType, QQQRCodeResponse, QQQRCodeCheckResponse,
    QQPhoneSendCodeRequest, QQPhoneSendCodeResponse, QQPhoneLoginRequest,
    APIResponse
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/qq", tags=["QQ音乐认证"])

# QQ 音乐登录模块
QQ_SDK_AVAILABLE = False
try:
    from qqmusic_api.login import (
        get_qrcode, check_qrcode,
        send_authcode, phone_authorize,
        QRLoginType as QQMusicQRLoginType,
        QRCodeLoginEvents, PhoneLoginEvents
    )
    from qqmusic_api import Credential, get_session
    QQ_SDK_AVAILABLE = True
    logger.info("qqmusic_api 模块加载成功")
except ImportError as e:
    logger.warning(f"qqmusic_api 模块未安装: {e}")
except Exception as e:
    logger.warning(f"qqmusic_api 模块初始化失败: {e}")


# 临时存储 QR 对象（内存缓存，用于二维码检查）
_qr_cache = {}


def _map_qr_type(qr_type: str) -> 'QQMusicQRLoginType':
    """映射登录类型"""
    type_map = {
        "qq": QQMusicQRLoginType.QQ,
        "wx": QQMusicQRLoginType.WX,
    }
    return type_map.get(qr_type, QQMusicQRLoginType.QQ)


def _map_event_status(event: 'QRCodeLoginEvents') -> str:
    """映射事件状态"""
    status_map = {
        QRCodeLoginEvents.SCAN: "scan",
        QRCodeLoginEvents.CONF: "conf",
        QRCodeLoginEvents.TIMEOUT: "timeout",
        QRCodeLoginEvents.DONE: "done",
        QRCodeLoginEvents.REFUSE: "refuse",
        QRCodeLoginEvents.OTHER: "other"
    }
    return status_map.get(event, "other")


@router.get("/qrcode", response_model=QQQRCodeResponse)
async def get_qq_qrcode(
    type: str = Query("qq", description="登录类型: qq, wx")
):
    """
    获取 QQ 音乐登录二维码
    
    - **type**: 登录类型
      - `qq`: QQ 扫码登录
      - `wx`: 微信扫码登录  
      - `mobile`: QQ 音乐 APP 扫码登录
    """
    if not QQ_SDK_AVAILABLE:
        return QQQRCodeResponse(
            code=503,
            message="QQ 音乐 SDK 不可用"
        )
    
    try:
        qr_type = _map_qr_type(type)
        qr = await get_qrcode(qr_type)
        
        # 生成会话 ID
        session_id = str(uuid.uuid4())
        
        # 缓存 QR 对象
        _qr_cache[session_id] = {
            "qr": qr,
            "type": type,
            "created_at": datetime.now(),
            "expires_at": datetime.now() + timedelta(minutes=5)
        }
        
        # 保存到数据库
        await db.save_qr_session(
            session_id=session_id,
            platform="qq",
            qr_type=type,
            qr_data={"identifier": qr.identifier},
            expires_at=datetime.now() + timedelta(minutes=5)
        )
        
        # 编码二维码图片
        qr_image_base64 = base64.b64encode(qr.data).decode()
        
        return QQQRCodeResponse(
            code=200,
            message="success",
            data={
                "session_id": session_id,
                "qr_image": f"data:{qr.mimetype};base64,{qr_image_base64}",
                "qr_type": type,
                "expires_in": 300  # 5 分钟
            }
        )
        
    except Exception as e:
        logger.error(f"获取 QQ 音乐二维码失败: {e}")
        return QQQRCodeResponse(
            code=500,
            message=f"获取二维码失败: {str(e)}"
        )


@router.get("/check-qrcode", response_model=QQQRCodeCheckResponse)
async def check_qq_qrcode(
    session_id: str = Query(..., description="会话 ID")
):
    """
    检查 QQ/微信 扫码状态（HTTP 轮询）
    
    返回状态:
    - `scan`: 等待扫码
    - `conf`: 已扫码待确认
    - `timeout`: 二维码过期
    - `done`: 登录成功
    - `refuse`: 拒绝登录
    """
    if not QQ_SDK_AVAILABLE:
        return QQQRCodeCheckResponse(
            code=503,
            message="QQ 音乐 SDK 不可用",
            status="other"
        )
    
    # 从缓存获取 QR 对象
    qr_data = _qr_cache.get(session_id)
    if not qr_data:
        return QQQRCodeCheckResponse(
            code=404,
            message="会话不存在或已过期",
            status="timeout"
        )
    
    # 检查是否过期
    if datetime.now() > qr_data["expires_at"]:
        _qr_cache.pop(session_id, None)
        return QQQRCodeCheckResponse(
            code=200,
            message="二维码已过期",
            status="timeout"
        )
    
    # APP 扫码使用 WebSocket，这里只处理 QQ/微信扫码
    if qr_data["type"] == "mobile":
        return QQQRCodeCheckResponse(
            code=400,
            message="APP 扫码请使用 WebSocket 接口 /api/qq/check-mobile",
            status="other"
        )
    
    try:
        qr = qr_data["qr"]
        event, credential = await check_qrcode(qr)
        status = _map_event_status(event)
        
        if event == QRCodeLoginEvents.DONE and credential:
            # 登录成功，保存凭证
            cred_dict = credential.as_dict()
            
            # 获取用户信息
            user_id = str(credential.musicid) if credential.musicid else None
            nickname = None
            avatar_url = None
            
            try:
                # 尝试获取用户信息
                from qqmusic_api import get_session
                get_session().credential = credential
                # 可以在这里调用获取用户信息的 API
            except:
                pass
            
            # 保存凭证
            login_type = f"qr_{qr_data['type']}"
            await CredentialManager.save_qq_credential(
                credential_dict=cred_dict,
                login_type=login_type,
                user_id=user_id,
                nickname=nickname,
                avatar_url=avatar_url
            )
            
            # 清理缓存
            _qr_cache.pop(session_id, None)
            await db.update_qr_session_status(session_id, "done")
            
            return QQQRCodeCheckResponse(
                code=200,
                message="登录成功",
                status="done",
                data={
                    "user_id": user_id,
                    "nickname": nickname
                }
            )
        
        return QQQRCodeCheckResponse(
            code=200,
            message=f"状态: {status}",
            status=status
        )
        
    except Exception as e:
        logger.error(f"检查 QQ 音乐二维码状态失败: {e}")
        return QQQRCodeCheckResponse(
            code=500,
            message=f"检查失败: {str(e)}",
            status="other"
        )


@router.websocket("/check-mobile")
async def check_mobile_qr_websocket(websocket: WebSocket):
    """
    QQ 音乐 APP 扫码状态检查（WebSocket 推送）
    
    注意：此功能在当前 SDK 版本中不支持
    """
    await websocket.accept()
    await websocket.send_json({
        "code": 501,
        "message": "APP 扫码功能在当前 SDK 版本中不支持，请使用 QQ 或微信扫码",
        "status": "other"
    })
    await websocket.close()


@router.post("/send-code", response_model=QQPhoneSendCodeResponse)
async def send_qq_phone_code(request: QQPhoneSendCodeRequest):
    """
    发送 QQ 音乐手机验证码
    
    注意：可能需要滑块验证，返回 `need_captcha=true` 时需要用户完成验证
    """
    if not QQ_SDK_AVAILABLE:
        return QQPhoneSendCodeResponse(
            code=503,
            message="QQ 音乐 SDK 不可用",
            need_captcha=False
        )
    
    try:
        phone = int(request.phone)
        event, info = await send_authcode(phone, request.country_code)
        
        if event == PhoneLoginEvents.SEND:
            return QQPhoneSendCodeResponse(
                code=200,
                message="验证码发送成功",
                need_captcha=False
            )
        
        elif event == PhoneLoginEvents.CAPTCHA:
            return QQPhoneSendCodeResponse(
                code=200,
                message="需要滑块验证",
                need_captcha=True,
                captcha_url=info
            )
        
        elif event == PhoneLoginEvents.FREQUENCY:
            return QQPhoneSendCodeResponse(
                code=429,
                message="操作过于频繁，请稍后再试",
                need_captcha=False
            )
        
        else:
            return QQPhoneSendCodeResponse(
                code=500,
                message=f"发送失败: {info}",
                need_captcha=False
            )
            
    except Exception as e:
        logger.error(f"发送 QQ 音乐验证码失败: {e}")
        return QQPhoneSendCodeResponse(
            code=500,
            message=f"发送失败: {str(e)}",
            need_captcha=False
        )


@router.post("/phone-login", response_model=APIResponse)
async def qq_phone_login(request: QQPhoneLoginRequest):
    """
    QQ 音乐手机验证码登录
    """
    if not QQ_SDK_AVAILABLE:
        return APIResponse(
            code=503,
            message="QQ 音乐 SDK 不可用"
        )
    
    try:
        phone = int(request.phone)
        auth_code = int(request.auth_code)
        
        credential = await phone_authorize(phone, auth_code, request.country_code)
        
        if credential:
            cred_dict = credential.as_dict()
            user_id = str(credential.musicid) if credential.musicid else str(phone)
            
            await CredentialManager.save_qq_credential(
                credential_dict=cred_dict,
                login_type="phone",
                user_id=user_id
            )
            
            return APIResponse(
                code=200,
                message="登录成功",
                data={"user_id": user_id}
            )
        else:
            return APIResponse(
                code=401,
                message="登录失败，验证码可能错误"
            )
            
    except Exception as e:
        logger.error(f"QQ 音乐手机登录失败: {e}")
        return APIResponse(
            code=500,
            message=f"登录失败: {str(e)}"
        )


@router.get("/status", response_model=APIResponse)
async def get_qq_status():
    """获取 QQ 音乐登录状态"""
    try:
        is_logged_in, is_expired = await CredentialManager.check_qq_expired()
        cred_data = await db.get_active_credential("qq")
        
        return APIResponse(
            code=200,
            message="success",
            data={
                "logged_in": cred_data is not None,
                "expired": is_expired,
                "user_id": cred_data.get("user_id") if cred_data else None,
                "nickname": cred_data.get("nickname") if cred_data else None,
                "avatar_url": cred_data.get("avatar_url") if cred_data else None,
                "login_type": cred_data.get("login_type") if cred_data else None
            }
        )
    except Exception as e:
        logger.error(f"获取 QQ 音乐状态失败: {e}")
        return APIResponse(
            code=500,
            message=f"获取状态失败: {str(e)}"
        )


@router.post("/refresh", response_model=APIResponse)
async def refresh_qq_credential():
    """刷新 QQ 音乐凭证"""
    if not QQ_SDK_AVAILABLE:
        return APIResponse(
            code=503,
            message="QQ 音乐 SDK 不可用"
        )
    
    try:
        success = await CredentialManager.refresh_qq_credential()
        if success:
            return APIResponse(
                code=200,
                message="凭证刷新成功"
            )
        else:
            return APIResponse(
                code=400,
                message="凭证刷新失败，可能需要重新登录"
            )
    except Exception as e:
        logger.error(f"刷新 QQ 音乐凭证失败: {e}")
        return APIResponse(
            code=500,
            message=f"刷新失败: {str(e)}"
        )


@router.post("/logout", response_model=APIResponse)
async def qq_logout():
    """退出 QQ 音乐登录"""
    try:
        await CredentialManager.logout("qq")
        return APIResponse(
            code=200,
            message="已退出登录"
        )
    except Exception as e:
        logger.error(f"退出 QQ 音乐登录失败: {e}")
        return APIResponse(
            code=500,
            message=f"退出失败: {str(e)}"
        )
