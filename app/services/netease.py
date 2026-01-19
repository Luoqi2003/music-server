"""
网易云音乐服务层
提供异步搜索、获取播放链接等功能
"""
import logging
import asyncio
from typing import Optional, List, Dict, Any, Tuple
from concurrent.futures import ThreadPoolExecutor

from ..core.credentials import CredentialManager
from ..models.schemas import SearchResult

logger = logging.getLogger(__name__)

# 线程池用于同步 API 调用
_executor = ThreadPoolExecutor(max_workers=4)

# 网易云音乐 SDK
try:
    from NeteaseCloudMusic import NeteaseCloudMusicApi
    NETEASE_SDK_AVAILABLE = True
except ImportError:
    NETEASE_SDK_AVAILABLE = False
    logger.warning("NeteaseCloudMusic 模块未安装")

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
        cookie = CredentialManager.get_netease_cookie()
        if cookie:
            _netease_api.cookie = cookie
    
    return _netease_api


def _call_netease_sync(endpoint: str, params: dict = None) -> dict:
    """同步调用网易云 API"""
    api = get_netease_api()
    if not api:
        return {"code": 503, "message": "网易云 SDK 不可用"}
    
    try:
        result = api.request(endpoint, params or {})
        return result.get("data", result)
    except Exception as e:
        logger.error(f"调用网易云 API 失败: {endpoint} - {e}")
        return {"code": 500, "message": str(e)}


async def _call_netease(endpoint: str, params: dict = None) -> dict:
    """异步调用网易云 API（通过线程池）"""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(_executor, _call_netease_sync, endpoint, params)


class NeteaseService:
    """网易云音乐服务"""
    
    @staticmethod
    async def search_songs(keyword: str, limit: int = 10) -> List[SearchResult]:
        """
        搜索歌曲
        
        Args:
            keyword: 搜索关键词
            limit: 返回数量限制
            
        Returns:
            搜索结果列表
        """
        if not NETEASE_SDK_AVAILABLE:
            logger.error("网易云 SDK 不可用")
            return []
        
        try:
            result = await _call_netease("/cloudsearch", {
                "keywords": keyword,
                "limit": limit,
                "type": 1  # 1 = 单曲
            })
            
            songs = []
            song_list = result.get("result", {}).get("songs", [])
            
            for item in song_list[:limit]:
                try:
                    song_id = str(item.get("id", ""))
                    name = item.get("name", "Unknown")
                    
                    # 处理歌手
                    artists = item.get("ar", [])
                    artist = ", ".join([a.get("name", "") for a in artists]) if artists else "Unknown"
                    
                    # 处理专辑
                    album = item.get("al", {}).get("name", "")
                    cover_url = item.get("al", {}).get("picUrl", "")
                    
                    # 时长（毫秒转秒）
                    duration = item.get("dt", 0) // 1000
                    
                    songs.append(SearchResult(
                        id=song_id,
                        name=name,
                        artist=artist,
                        album=album,
                        duration=duration,
                        platform="netease",
                        cover_url=cover_url
                    ))
                except Exception as e:
                    logger.warning(f"解析歌曲信息失败: {e}")
                    continue
            
            logger.info(f"网易云搜索 '{keyword}' 找到 {len(songs)} 首歌曲")
            return songs
            
        except Exception as e:
            logger.error(f"网易云音乐搜索失败: {e}")
            return []
    
    @staticmethod
    async def get_song_url(song_id: str, quality: str = "exhigh") -> Optional[str]:
        """
        获取歌曲播放链接
        
        Args:
            song_id: 歌曲 ID
            quality: 音质 (standard, exhigh, lossless, hires)
            
        Returns:
            播放 URL 或 None
        """
        if not NETEASE_SDK_AVAILABLE:
            return None
        
        try:
            # 检查登录状态
            cookie = CredentialManager.get_netease_cookie()
            if not cookie:
                logger.warning("网易云未登录，可能无法获取高品质音源")
            
            result = await _call_netease("/song/url/v1", {
                "id": song_id,
                "level": quality
            })
            
            data = result.get("data", [])
            if data and len(data) > 0:
                url = data[0].get("url")
                if url:
                    logger.info(f"获取到网易云歌曲 URL: {song_id}")
                    return url
            
            logger.warning(f"未获取到网易云歌曲 URL: {song_id}")
            return None
            
        except Exception as e:
            logger.error(f"获取网易云播放链接失败: {e}")
            return None
    
    @staticmethod
    async def search_and_get_url(keyword: str, quality: str = "exhigh") -> Tuple[Optional[SearchResult], Optional[str]]:
        """
        搜索并获取第一首歌曲的播放链接
        
        Args:
            keyword: 搜索关键词
            quality: 音质
            
        Returns:
            (搜索结果, 播放URL) 或 (None, None)
        """
        songs = await NeteaseService.search_songs(keyword, limit=1)
        
        if not songs:
            return None, None
        
        first_song = songs[0]
        url = await NeteaseService.get_song_url(first_song.id, quality)
        
        return first_song, url
    
    @staticmethod
    def is_available() -> bool:
        """检查 SDK 是否可用"""
        return NETEASE_SDK_AVAILABLE
    
    @staticmethod
    async def is_logged_in() -> bool:
        """检查是否已登录"""
        cookie = CredentialManager.get_netease_cookie()
        if not cookie:
            return False
        
        try:
            result = await _call_netease("/login/status")
            return result.get("data", {}).get("code") == 200
        except:
            return False
