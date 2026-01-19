"""
音乐搜索下载路由
提供搜索、下载、URL 上传等功能
"""
import logging
import re
from typing import Optional

from fastapi import APIRouter, HTTPException, BackgroundTasks, Query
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
    
    # 构建文件名: 歌名-歌手名
    if request.song_name and request.artist:
        filename = f"{request.song_name}-{request.artist}"
    elif request.song_name:
        filename = request.song_name
    else:
        filename = song_id
    
    # 清理文件名中的非法字符
    filename = _sanitize_filename(filename)
    
    # 检查是否已存在同名文件
    existing_file = TranscoderService.check_existing_file(filename, "mp3")
    if existing_file:
        file_info = TranscoderService.get_file_info(existing_file)
        file_info["cached"] = True
        return APIResponse(
            code=200,
            message="文件已存在，跳过下载",
            data=file_info
        )
    
    # 下载并转码
    output_path, error = await TranscoderService.download_and_transcode(
        url=url,
        output_name=filename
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
        
        # 构造文件名: 歌名-歌手名
        filename = f"{song.name}-{song.artist}"
        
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


# ==================== ESP32 专用接口 ====================

@router.get("/esp32/download")
async def esp32_download_music(
    keyword: str = Query(..., description="搜索关键词（歌名/歌手）"),
    format: str = Query("mp3", description="输出格式: mp3/opus/wav")
):
    """
    ESP32 专用接口 - 一键搜索下载
    
    自动从 QQ 音乐和网易云搜索，选择最佳匹配，下载转码并保存
    文件名格式: 歌名-歌手.mp3
    
    - **keyword**: 搜索关键词
    - **format**: 输出音频格式 (mp3/opus/wav)
    
    返回:
    - filename: 保存的文件名
    - path: 文件完整路径  
    - size: 文件大小(字节)
    - song_name: 歌曲名
    - artist: 歌手名
    - platform: 来源平台
    """
    keyword = keyword.strip()
    if not keyword:
        return APIResponse(code=400, message="关键词不能为空")
    
    logger.info(f"ESP32 下载请求: {keyword}")
    
    # 双平台搜索
    qq_results = []
    netease_results = []
    
    if QQMusicService.is_available():
        qq_results = await QQMusicService.search_songs(keyword, limit=3)
    
    if NeteaseService.is_available():
        netease_results = await NeteaseService.search_songs(keyword, limit=3)
    
    # 选择最佳匹配
    best_song = _select_best_match(keyword, qq_results, netease_results)
    
    if not best_song:
        return APIResponse(code=404, message="未找到匹配歌曲")
    
    logger.info(f"选中歌曲: {best_song.name} - {best_song.artist} ({best_song.platform})")
    
    # 获取播放链接
    url = None
    if best_song.platform == "qq":
        url = await QQMusicService.get_song_url(best_song.id)
    else:
        url = await NeteaseService.get_song_url(best_song.id)
    
    if not url:
        # 尝试另一个平台
        fallback_results = netease_results if best_song.platform == "qq" else qq_results
        for song in fallback_results:
            if song.platform == "qq":
                url = await QQMusicService.get_song_url(song.id)
            else:
                url = await NeteaseService.get_song_url(song.id)
            if url:
                best_song = song
                break
    
    if not url:
        return APIResponse(code=404, message="无法获取播放链接，可能需要登录")
    
    # 构造安全文件名: 歌名-歌手
    safe_name = _sanitize_filename(f"{best_song.name}-{best_song.artist}")
    
    # 检查是否已存在同名文件
    existing_file = TranscoderService.check_existing_file(safe_name, format)
    if existing_file:
        file_info = TranscoderService.get_file_info(existing_file)
        file_info["song_name"] = best_song.name
        file_info["artist"] = best_song.artist
        file_info["platform"] = best_song.platform
        file_info["cached"] = True
        logger.info(f"ESP32 使用缓存文件: {file_info.get('filename')}")
        return APIResponse(code=200, message="success", data=file_info)
    
    # 下载并转码
    output_path, error = await TranscoderService.download_and_transcode(
        url=url,
        output_name=safe_name,
        output_format=format
    )
    
    if error:
        return APIResponse(code=500, message=f"下载失败: {error}")
    
    file_info = TranscoderService.get_file_info(output_path)
    file_info["song_name"] = best_song.name
    file_info["artist"] = best_song.artist
    file_info["platform"] = best_song.platform
    file_info["cached"] = False
    
    logger.info(f"ESP32 下载完成: {file_info.get('filename')}")
    
    return APIResponse(code=200, message="success", data=file_info)


def _select_best_match(keyword: str, qq_results: list, netease_results: list) -> Optional[SearchResult]:
    """
    从双平台结果中选择最佳匹配
    
    匹配策略:
    1. 关键词完全匹配歌名+歌手 > 部分匹配
    2. QQ 音乐优先（音质通常更好）
    3. 返回匹配度最高的结果
    """
    keyword_lower = keyword.lower()
    all_results = []
    
    # 计算匹配分数
    for song in qq_results + netease_results:
        score = 0
        song_name_lower = song.name.lower() if song.name else ""
        artist_lower = song.artist.lower() if song.artist else ""
        song_text = f"{song_name_lower} {artist_lower}"
        
        # 歌名完全匹配
        for word in keyword_lower.split():
            if word in song_name_lower:
                score += 20
            if word in artist_lower:
                score += 10
        
        # 完全包含关键词
        if keyword_lower in song_text:
            score += 30
        
        # QQ 音乐加分（通常音质更好）
        if song.platform == "qq":
            score += 5
        
        all_results.append((score, song))
    
    # 按分数排序
    all_results.sort(key=lambda x: x[0], reverse=True)
    
    return all_results[0][1] if all_results else None


def _sanitize_filename(name: str) -> str:
    """清理文件名，移除非法字符"""
    # 移除 Windows/Linux 非法字符
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', name)
    # 移除前后空格和点
    name = name.strip('. ')
    # 替换多余空格
    name = re.sub(r'\s+', ' ', name)
    # 限制长度
    if len(name) > 200:
        name = name[:200]
    return name or "unknown"

