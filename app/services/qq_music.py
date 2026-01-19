"""
QQ 音乐服务层
提供异步搜索、获取播放链接等功能
"""
import logging
import asyncio
from typing import Optional, List, Dict, Any, Tuple

from ..core.credentials import CredentialManager
from ..models.schemas import SearchResult

logger = logging.getLogger(__name__)

# QQ 音乐 SDK
QQ_SDK_AVAILABLE = False
try:
    from qqmusic_api import search, song, get_session
    from qqmusic_api.song import get_song_urls, get_detail, query_song, SongFileType
    QQ_SDK_AVAILABLE = True
    logger.info("qqmusic_api 服务模块加载成功")
except ImportError as e:
    logger.warning(f"qqmusic_api 模块未安装: {e}")
except Exception as e:
    logger.warning(f"qqmusic_api 模块初始化失败: {e}")


class QQMusicService:
    """QQ 音乐服务"""
    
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
        if not QQ_SDK_AVAILABLE:
            logger.error("QQ 音乐 SDK 不可用")
            return []
        
        try:
            # 使用快速搜索
            results = await search.quick_search(keyword)
            
            songs = []
            song_list = []
            
            # 解析搜索结果
            if isinstance(results, dict):
                # 尝试多种格式
                if "song" in results:
                    song_data = results["song"]
                    if isinstance(song_data, dict) and "itemlist" in song_data:
                        song_list = song_data["itemlist"][:limit]
                    elif isinstance(song_data, list):
                        song_list = song_data[:limit]
                elif "data" in results:
                    data = results["data"]
                    if isinstance(data, dict) and "song" in data:
                        song_list = data["song"].get("itemlist", [])[:limit]
            elif isinstance(results, list):
                song_list = results[:limit]
            
            for item in song_list:
                try:
                    song_id = str(item.get("mid", item.get("id", "")))
                    name = item.get("name", item.get("songname", "Unknown"))
                    artist = item.get("singer", item.get("singername", "Unknown"))
                    
                    # 处理歌手信息
                    if isinstance(artist, list):
                        artist = ", ".join([s.get("name", "") for s in artist])
                    
                    songs.append(SearchResult(
                        id=song_id,
                        name=name,
                        artist=artist,
                        album=item.get("album", {}).get("name") if isinstance(item.get("album"), dict) else item.get("albumname"),
                        duration=item.get("interval", 0),
                        platform="qq",
                        cover_url=item.get("cover")
                    ))
                except Exception as e:
                    logger.warning(f"解析歌曲信息失败: {e}")
                    continue
            
            logger.info(f"QQ 音乐搜索 '{keyword}' 找到 {len(songs)} 首歌曲")
            return songs
            
        except Exception as e:
            logger.error(f"QQ 音乐搜索失败: {e}")
            return []
    
    @staticmethod
    async def get_song_url(song_id: str) -> Optional[str]:
        """
        获取歌曲播放链接
        
        Args:
            song_id: 歌曲 mid
            
        Returns:
            播放 URL 或 None
        """
        if not QQ_SDK_AVAILABLE:
            return None
        
        try:
            # 检查登录状态
            credential = CredentialManager.get_qq_credential()
            if not credential:
                logger.warning("QQ 音乐未登录，可能无法获取高品质音源")
            
            # 使用 get_song_urls 函数获取播放链接
            urls = await get_song_urls([song_id])
            
            if urls and song_id in urls:
                url = urls[song_id]
                if url:
                    logger.info(f"获取到歌曲 URL: {song_id}")
                    return url
            
            logger.warning(f"未获取到歌曲 URL: {song_id}")
            return None
            
        except Exception as e:
            logger.error(f"获取 QQ 音乐播放链接失败: {e}")
            return None
    
    @staticmethod
    async def search_and_get_url(keyword: str) -> Tuple[Optional[SearchResult], Optional[str]]:
        """
        搜索并获取第一首歌曲的播放链接
        
        Args:
            keyword: 搜索关键词
            
        Returns:
            (搜索结果, 播放URL) 或 (None, None)
        """
        songs = await QQMusicService.search_songs(keyword, limit=1)
        
        if not songs:
            return None, None
        
        first_song = songs[0]
        url = await QQMusicService.get_song_url(first_song.id)
        
        return first_song, url
    
    @staticmethod
    def is_available() -> bool:
        """检查 SDK 是否可用"""
        return QQ_SDK_AVAILABLE
    
    @staticmethod
    async def is_logged_in() -> bool:
        """检查是否已登录"""
        is_logged, is_expired = await CredentialManager.check_qq_expired()
        return is_logged and not is_expired
