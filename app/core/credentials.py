"""
凭证管理模块
负责加载、保存、刷新各平台登录凭证
"""
import logging
from typing import Optional, Dict, Any, Tuple
from datetime import datetime

from .database import db

logger = logging.getLogger(__name__)

# 全局凭证缓存
_qq_credential = None
_netease_cookie = None


class CredentialManager:
    """统一凭证管理器"""
    
    # ==================== QQ 音乐凭证 ====================
    
    @staticmethod
    async def save_qq_credential(
        credential_dict: Dict[str, Any],
        login_type: str,
        user_id: str = None,
        nickname: str = None,
        avatar_url: str = None
    ) -> bool:
        """
        保存 QQ 音乐凭证并注入到 SDK
        
        Args:
            credential_dict: Credential.as_dict() 返回的字典
            login_type: 登录类型 ('qr_qq', 'qr_wx', 'qr_mobile', 'phone')
            user_id: QQ 号或微信号
            nickname: 昵称
            avatar_url: 头像 URL
        """
        global _qq_credential
        
        try:
            # 保存到数据库
            await db.save_credential(
                platform="qq",
                credential=credential_dict,
                login_type=login_type,
                user_id=user_id,
                nickname=nickname,
                avatar_url=avatar_url
            )
            
            # 注入到 SDK
            await CredentialManager._inject_qq_credential(credential_dict)
            return True
            
        except Exception as e:
            logger.error(f"保存 QQ 音乐凭证失败: {e}")
            return False
    
    @staticmethod
    async def _inject_qq_credential(credential_dict: Dict[str, Any]) -> bool:
        """将凭证注入到 QQ 音乐 SDK"""
        global _qq_credential
        
        try:
            from qqmusic_api import Credential, get_session
            
            _qq_credential = Credential(
                openid=credential_dict.get("openid", ""),
                refresh_token=credential_dict.get("refresh_token", ""),
                access_token=credential_dict.get("access_token", ""),
                expired_at=credential_dict.get("expired_at", 0),
                musicid=credential_dict.get("musicid", 0),
                musickey=credential_dict.get("musickey", ""),
                unionid=credential_dict.get("unionid", ""),
                str_musicid=credential_dict.get("str_musicid", ""),
                refresh_key=credential_dict.get("refresh_key", ""),
                encrypt_uin=credential_dict.get("encrypt_uin", ""),
                login_type=credential_dict.get("login_type", 0),
            )
            
            get_session().credential = _qq_credential
            logger.info(f"QQ 音乐凭证已注入，用户ID: {_qq_credential.musicid}")
            return True
            
        except ImportError:
            logger.warning("qqmusic_api 模块未安装")
            return False
        except Exception as e:
            logger.error(f"注入 QQ 音乐凭证失败: {e}")
            return False
    
    @staticmethod
    async def load_qq_credential() -> Optional[Dict[str, Any]]:
        """从数据库加载 QQ 音乐凭证并注入 SDK"""
        cred_data = await db.get_active_credential("qq")
        if cred_data:
            await CredentialManager._inject_qq_credential(cred_data["credential"])
            return cred_data
        return None
    
    @staticmethod
    async def refresh_qq_credential() -> bool:
        """刷新 QQ 音乐凭证"""
        global _qq_credential
        
        if _qq_credential is None:
            logger.warning("无 QQ 音乐凭证可刷新")
            return False
        
        try:
            if await _qq_credential.can_refresh():
                success = await _qq_credential.refresh()
                if success:
                    # 更新数据库
                    await db.update_credential("qq", _qq_credential.as_dict())
                    logger.info("QQ 音乐凭证刷新成功")
                    return True
            return False
        except Exception as e:
            logger.error(f"刷新 QQ 音乐凭证失败: {e}")
            return False
    
    @staticmethod
    async def check_qq_expired() -> Tuple[bool, bool]:
        """
        检查 QQ 音乐凭证是否过期
        
        Returns:
            (is_logged_in, is_expired)
        """
        global _qq_credential
        
        if _qq_credential is None:
            return (False, True)
        
        try:
            is_expired = await _qq_credential.is_expired()
            return (True, is_expired)
        except Exception as e:
            logger.error(f"检查 QQ 音乐凭证状态失败: {e}")
            return (True, True)
    
    @staticmethod
    def get_qq_credential():
        """获取当前 QQ 音乐凭证对象"""
        return _qq_credential
    
    # ==================== 网易云音乐凭证 ====================
    
    @staticmethod
    async def save_netease_credential(
        cookie: str,
        login_type: str,
        user_id: str = None,
        nickname: str = None,
        avatar_url: str = None
    ) -> bool:
        """
        保存网易云音乐凭证
        
        Args:
            cookie: Cookie 字符串
            login_type: 登录类型 ('qr', 'phone', 'email', 'guest')
        """
        global _netease_cookie
        
        try:
            await db.save_credential(
                platform="netease",
                credential={"cookie": cookie},
                login_type=login_type,
                user_id=user_id,
                nickname=nickname,
                avatar_url=avatar_url
            )
            
            await CredentialManager._inject_netease_cookie(cookie)
            return True
            
        except Exception as e:
            logger.error(f"保存网易云凭证失败: {e}")
            return False
    
    @staticmethod
    async def _inject_netease_cookie(cookie: str) -> bool:
        """将 Cookie 注入到网易云 SDK"""
        global _netease_cookie
        
        try:
            from NeteaseCloudMusic import NeteaseCloudMusicApi
            
            # 获取或创建全局实例
            _netease_cookie = cookie
            
            # 注入到全局 API 实例（如果存在）
            from ..services.netease import get_netease_api
            api = get_netease_api()
            if api:
                api.cookie = cookie
                logger.info("网易云凭证已注入")
            
            return True
            
        except ImportError:
            logger.warning("NeteaseCloudMusic 模块未安装")
            return False
        except Exception as e:
            logger.error(f"注入网易云凭证失败: {e}")
            return False
    
    @staticmethod
    async def load_netease_credential() -> Optional[Dict[str, Any]]:
        """从数据库加载网易云凭证"""
        cred_data = await db.get_active_credential("netease")
        if cred_data and cred_data.get("credential"):
            cookie = cred_data["credential"].get("cookie", "")
            if cookie:
                await CredentialManager._inject_netease_cookie(cookie)
                return cred_data
        return None
    
    @staticmethod
    def get_netease_cookie() -> Optional[str]:
        """获取当前网易云 Cookie"""
        return _netease_cookie
    
    @staticmethod
    def get_netease_cookie_sync() -> Optional[str]:
        """同步获取网易云 Cookie（用于 SDK 初始化）"""
        return _netease_cookie
    
    # ==================== 通用操作 ====================
    
    @staticmethod
    async def load_all_credentials():
        """启动时加载所有平台凭证"""
        logger.info("开始加载已保存的凭证...")
        
        qq_cred = await CredentialManager.load_qq_credential()
        if qq_cred:
            logger.info(f"已加载 QQ 音乐凭证: {qq_cred.get('nickname', qq_cred.get('user_id', 'Unknown'))}")
        
        netease_cred = await CredentialManager.load_netease_credential()
        if netease_cred:
            logger.info(f"已加载网易云凭证: {netease_cred.get('nickname', netease_cred.get('user_id', 'Unknown'))}")
    
    @staticmethod
    async def logout(platform: str) -> bool:
        """退出登录"""
        global _qq_credential, _netease_cookie
        
        success = await db.deactivate_credential(platform)
        
        if platform == "qq":
            _qq_credential = None
            try:
                from qqmusic_api import get_session
                get_session().credential = None
            except:
                pass
        elif platform == "netease":
            _netease_cookie = None
            try:
                from ..services.netease import get_netease_api
                api = get_netease_api()
                if api:
                    api.cookie = None
            except:
                pass
        
        logger.info(f"{platform} 已退出登录")
        return success
    
    @staticmethod
    async def get_login_status() -> Dict[str, Any]:
        """获取所有平台登录状态"""
        qq_cred = await db.get_active_credential("qq")
        netease_cred = await db.get_active_credential("netease")
        
        qq_logged_in, qq_expired = await CredentialManager.check_qq_expired()
        
        return {
            "qq": {
                "logged_in": qq_cred is not None,
                "expired": qq_expired if qq_cred else True,
                "user_id": qq_cred.get("user_id") if qq_cred else None,
                "nickname": qq_cred.get("nickname") if qq_cred else None,
                "avatar_url": qq_cred.get("avatar_url") if qq_cred else None,
                "login_type": qq_cred.get("login_type") if qq_cred else None,
            },
            "netease": {
                "logged_in": netease_cred is not None,
                "user_id": netease_cred.get("user_id") if netease_cred else None,
                "nickname": netease_cred.get("nickname") if netease_cred else None,
                "avatar_url": netease_cred.get("avatar_url") if netease_cred else None,
                "login_type": netease_cred.get("login_type") if netease_cred else None,
            }
        }
