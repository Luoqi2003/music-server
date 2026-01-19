"""
音乐搜索下载路由
提供搜索、下载、URL 上传等功能
"""
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, BackgroundTasks
from fastapi.responses import JSONResponse

from ..models.schemas import (
    SearchRequest, SearchResponse, SearchResult,
    UploadRequest, UploadResponse, DownloadRequest,
    MusicPlatform, APIResponse
)
from ..services.qq_music import QQMusicService
from ..services.netease import NeteaseService
from ..services.transcoder import TranscoderService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["音乐搜索下载"])


@router.post("/search", response_model=SearchResponse)
async def search_music(request: SearchRequest):
    """
    搜索歌曲
    
    - **keyword**: 搜索关键词（歌曲名/歌手名）
    - **platform**: 音乐平台 (qq/netease/auto)，默认 auto 自动选择
    - **download**: 是否自动下载第一首歌曲，默认 True
    
    自动模式下优先使用 QQ 音乐，失败后尝试网易云
    """
    keyword = request.keyword.strip()
    if not keyword:
        return SearchResponse(
            code=400,
            message="搜索关键词不能为空",
            results=[]
        )
    
    results = []
    download_info = None
    
    # 根据平台搜索
    if request.platform == MusicPlatform.QQ:
        results = await QQMusicService.search_songs(keyword)
    
    elif request.platform == MusicPlatform.NETEASE:
        results = await NeteaseService.search_songs(keyword)
    
    else:  # AUTO
        # 优先 QQ 音乐
        results = await QQMusicService.search_songs(keyword)
        
        # QQ 无结果则尝试网易云
        if not results:
            results = await NeteaseService.search_songs(keyword)
    
    if not results:
        return SearchResponse(
            code=404,
            message="未找到相关歌曲",
            results=[]
        )
    
    # 自动下载第一首
    if request.download and results:
        first_song = results[0]
        download_info = await _download_song(first_song)
    
    return SearchResponse(
        code=200,
        message="success",
        results=results,
        downloaded=download_info
    )


@router.post("/download", response_model=APIResponse)
async def download_music(request: DownloadRequest):
    """
    下载指定歌曲
    
    - **song_id**: 歌曲 ID
    - **platform**: 音乐平台 (qq/netease)
    """
    song_id = request.song_id.strip()
    if not song_id:
        return APIResponse(
            code=400,
            message="歌曲 ID 不能为空"
        )
    
    # 获取播放链接
    url = None
    if request.platform == MusicPlatform.QQ:
        url = await QQMusicService.get_song_url(song_id)
    elif request.platform == MusicPlatform.NETEASE:
        url = await NeteaseService.get_song_url(song_id)
    else:
        return APIResponse(
            code=400,
            message="请指定音乐平台 (qq/netease)"
        )
    
    if not url:
        return APIResponse(
            code=404,
            message="无法获取歌曲播放链接，可能需要登录或歌曲无版权"
        )
    
    # 下载并转码
    output_path, error = await TranscoderService.download_and_transcode(
        url=url,
        output_name=song_id
    )
    
    if error:
        return APIResponse(
            code=500,
            message=f"下载失败: {error}"
        )
    
    file_info = TranscoderService.get_file_info(output_path)
    
    return APIResponse(
        code=200,
        message="下载成功",
        data=file_info
    )


@router.post("/upload", response_model=UploadResponse)
async def upload_from_url(request: UploadRequest):
    """
    从 URL 下载音频并转码
    
    - **url**: 音频文件 URL
    - **filename**: 自定义文件名（不含扩展名）
    """
    url = request.url.strip()
    if not url:
        return UploadResponse(
            code=400,
            message="URL 不能为空"
        )
    
    if not url.startswith(("http://", "https://")):
        return UploadResponse(
            code=400,
            message="无效的 URL"
        )
    
    # 下载并转码
    output_path, error = await TranscoderService.download_and_transcode(
        url=url,
        output_name=request.filename
    )
    
    if error:
        return UploadResponse(
            code=500,
            message=f"处理失败: {error}"
        )
    
    file_info = TranscoderService.get_file_info(output_path)
    
    return UploadResponse(
        code=200,
        message="上传成功",
        data=file_info
    )


@router.get("/status", response_model=APIResponse)
async def get_service_status():
    """
    获取服务状态
    
    返回各平台 SDK 可用性和登录状态
    """
    ffmpeg_ok = await TranscoderService.check_ffmpeg()
    qq_logged_in = await QQMusicService.is_logged_in() if QQMusicService.is_available() else False
    netease_logged_in = await NeteaseService.is_logged_in() if NeteaseService.is_available() else False
    
    return APIResponse(
        code=200,
        message="success",
        data={
            "ffmpeg": ffmpeg_ok,
            "qq_music": {
                "available": QQMusicService.is_available(),
                "logged_in": qq_logged_in
            },
            "netease": {
                "available": NeteaseService.is_available(),
                "logged_in": netease_logged_in
            }
        }
    )


async def _download_song(song: SearchResult) -> Optional[dict]:
    """
    下载单首歌曲
    
    Args:
        song: 搜索结果
        
    Returns:
        下载信息或 None
    """
    try:
        # 获取播放链接
        url = None
        if song.platform == "qq":
            url = await QQMusicService.get_song_url(song.id)
        elif song.platform == "netease":
            url = await NeteaseService.get_song_url(song.id)
        
        if not url:
            logger.warning(f"无法获取歌曲 URL: {song.name}")
            return {"error": "无法获取播放链接"}
        
        # 构造文件名
        filename = f"{song.name} - {song.artist}"
        
        # 下载并转码
        output_path, error = await TranscoderService.download_and_transcode(
            url=url,
            output_name=filename
        )
        
        if error:
            return {"error": error}
        
        return TranscoderService.get_file_info(output_path)
        
    except Exception as e:
        logger.error(f"下载歌曲失败: {e}")
        return {"error": str(e)}
