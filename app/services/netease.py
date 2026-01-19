"""
网易云音乐服务层
使用 pyncm 库提供异步搜索、获取播放链接等功能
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

# pyncm SDK
NETEASE_SDK_AVAILABLE = False
try:
    from pyncm import apis, GetCurrentSession, LoadSessionFromString
    from pyncm.apis import cloudsearch, track
    NETEASE_SDK_AVAILABLE = True
    logger.info("pyncm 模块加载成功")
except ImportError as e:
    logger.warning(f"pyncm 模块未安装: {e}")


def _restore_session():
    """从保存的凭证恢复 pyncm 会话"""
    if not NETEASE_SDK_AVAILABLE:
        return False
    
    try:
        session_str = CredentialManager.get_netease_cookie()
        if session_str:
            LoadSessionFromString(session_str)
            logger.debug("已恢复 pyncm 会话")
            return True
    except Exception as e:
        logger.warning(f"恢复 pyncm 会话失败: {e}")
    
    return False


def _search_songs_sync(keyword: str, limit: int = 10) -> List[dict]:
    """同步搜索歌曲"""
    if not NETEASE_SDK_AVAILABLE:
        return []
    
    try:
        _restore_session()
        result = cloudsearch.GetSearchResult(keyword, stype=1, limit=limit)
        return result.get("result", {}).get("songs", [])
    except Exception as e:
        logger.error(f"pyncm 搜索失败: {e}")
        return []


def _get_song_url_sync(song_id: str, quality: str = "exhigh") -> Optional[str]:
    """同步获取歌曲 URL"""
    if not NETEASE_SDK_AVAILABLE:
        return None
    
    # 音质映射 (bitrate)
    bitrate_map = {
        "standard": 128000,
        "exhigh": 320000, 
        "lossless": 999000,
        "hires": 999000
    }
    bitrate = bitrate_map.get(quality, 320000)
    
    try:
        _restore_session()
        result = track.GetTrackAudio([int(song_id)], bitrate=bitrate)
        data = result.get("data", [])
        if data and len(data) > 0:
            return data[0].get("url")
    except Exception as e:
        logger.error(f"pyncm 获取 URL 失败: {e}")
    
    return None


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
            logger.error("pyncm SDK 不可用")
            return []
        
        try:
            loop = asyncio.get_event_loop()
            song_list = await loop.run_in_executor(_executor, _search_songs_sync, keyword, limit)
            
            songs = []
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
            loop = asyncio.get_event_loop()
            url = await loop.run_in_executor(_executor, _get_song_url_sync, song_id, quality)
            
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
        session_str = CredentialManager.get_netease_cookie()
        return session_str is not None and len(session_str) > 0
