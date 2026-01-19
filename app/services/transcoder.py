"""
音频转码服务
使用 FFmpeg 进行音频转码
"""
import logging
import asyncio
import os
import tempfile
import shutil
from pathlib import Path
from typing import Optional, Tuple
import httpx

from ..core.config import SAVE_DIR, TMP_DIR, FFMPEG_PATH, AUDIO_BITRATE, AUDIO_CODEC

logger = logging.getLogger(__name__)


class TranscoderService:
    """音频转码服务"""
    
    @staticmethod
    async def download_file(url: str, filename: str = None) -> Optional[Path]:
        """
        下载文件到临时目录
        
        Args:
            url: 文件 URL
            filename: 自定义文件名（可选）
            
        Returns:
            下载后的文件路径或 None
        """
        try:
            # 确定文件名
            if not filename:
                # 从 URL 提取文件名
                from urllib.parse import urlparse, unquote
                parsed = urlparse(url)
                filename = unquote(Path(parsed.path).name)
                if not filename or filename == "/":
                    filename = "audio_download"
            
            # 确保临时目录存在
            TMP_DIR.mkdir(parents=True, exist_ok=True)
            
            # 下载文件
            temp_path = TMP_DIR / filename
            
            async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client:
                async with client.stream("GET", url) as response:
                    response.raise_for_status()
                    
                    with open(temp_path, "wb") as f:
                        async for chunk in response.aiter_bytes(chunk_size=8192):
                            f.write(chunk)
            
            logger.info(f"文件下载完成: {temp_path}")
            return temp_path
            
        except Exception as e:
            logger.error(f"下载文件失败: {e}")
            return None
    
    @staticmethod
    async def transcode_audio(
        input_path: Path,
        output_name: str = None,
        bitrate: str = None,
        output_format: str = "mp3",
        delete_source: bool = True
    ) -> Optional[Path]:
        """
        将音频文件转码为指定格式
        
        Args:
            input_path: 输入文件路径
            output_name: 输出文件名（不含扩展名）
            bitrate: 比特率（如 "192k"）
            output_format: 输出格式 (mp3/opus/wav)
            delete_source: 是否删除源文件
            
        Returns:
            转码后的文件路径或 None
        """
        try:
            if not input_path.exists():
                logger.error(f"输入文件不存在: {input_path}")
                return None
            
            # 确定输出文件名
            if not output_name:
                output_name = input_path.stem
            
            # 清理文件名（保留中文和基本字符）
            safe_name = "".join([c for c in output_name if c.isalnum() or c in " .-_" or '\u4e00' <= c <= '\u9fff'])
            if not safe_name:
                safe_name = "audio"
            
            # 确保保存目录存在
            SAVE_DIR.mkdir(parents=True, exist_ok=True)
            
            # 格式配置
            format_config = {
                "mp3": {"ext": "mp3", "codec": "libmp3lame", "bitrate": bitrate or "192k"},
                "opus": {"ext": "opus", "codec": "libopus", "bitrate": bitrate or "128k"},
                "wav": {"ext": "wav", "codec": "pcm_s16le", "bitrate": None},
            }
            
            config = format_config.get(output_format.lower(), format_config["mp3"])
            
            output_path = SAVE_DIR / f"{safe_name}.{config['ext']}"
            
            # 如果文件已存在，添加序号
            counter = 1
            while output_path.exists():
                output_path = SAVE_DIR / f"{safe_name}_{counter}.{config['ext']}"
                counter += 1
            
            # 构建 FFmpeg 命令
            cmd = [
                FFMPEG_PATH,
                "-y",  # 覆盖输出文件
                "-i", str(input_path),
                "-codec:a", config["codec"],
                "-map", "a",  # 只保留音频流
            ]
            
            # 添加比特率（wav 不需要）
            if config["bitrate"]:
                cmd.extend(["-b:a", config["bitrate"]])
            
            cmd.append(str(output_path))
            
            logger.info(f"开始转码: {input_path} -> {output_path}")
            
            # 执行转码
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            stdout, stderr = await process.communicate()
            
            if process.returncode != 0:
                logger.error(f"FFmpeg 转码失败: {stderr.decode()}")
                return None
            
            # 删除源文件
            if delete_source and input_path.exists():
                try:
                    input_path.unlink()
                except:
                    pass
            
            logger.info(f"转码完成: {output_path}")
            return output_path
            
        except Exception as e:
            logger.error(f"转码失败: {e}")
            return None
    
    # 保留旧方法名兼容
    @staticmethod
    async def transcode_to_mp3(
        input_path: Path,
        output_name: str = None,
        bitrate: str = None,
        delete_source: bool = True
    ) -> Optional[Path]:
        """兼容旧接口"""
        return await TranscoderService.transcode_audio(
            input_path=input_path,
            output_name=output_name,
            bitrate=bitrate,
            output_format="mp3",
            delete_source=delete_source
        )
    
    @staticmethod
    async def download_and_transcode(
        url: str,
        output_name: str = None,
        bitrate: str = None,
        output_format: str = "mp3"
    ) -> Tuple[Optional[Path], Optional[str]]:
        """
        下载并转码音频文件
        
        Args:
            url: 音频文件 URL
            output_name: 输出文件名（不含扩展名）
            bitrate: 比特率
            output_format: 输出格式 (mp3/opus/wav)
            
        Returns:
            (输出文件路径, 错误信息) 或 (None, 错误信息)
        """
        # 下载文件
        temp_file = await TranscoderService.download_file(url)
        if not temp_file:
            return None, "下载文件失败"
        
        # 转码
        output_path = await TranscoderService.transcode_audio(
            input_path=temp_file,
            output_name=output_name,
            bitrate=bitrate,
            output_format=output_format,
            delete_source=True
        )
        
        if not output_path:
            return None, "转码失败"
        
        return output_path, None
    
    @staticmethod
    async def check_ffmpeg() -> bool:
        """检查 FFmpeg 是否可用"""
        try:
            process = await asyncio.create_subprocess_exec(
                FFMPEG_PATH, "-version",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            await process.communicate()
            return process.returncode == 0
        except:
            return False
    
    @staticmethod
    def get_file_info(path: Path) -> Optional[dict]:
        """获取文件信息"""
        if not path.exists():
            return None
        
        stat = path.stat()
        return {
            "filename": path.name,
            "path": str(path),
            "size": stat.st_size,
            "size_mb": round(stat.st_size / 1024 / 1024, 2)
        }
    
    @staticmethod
    def check_existing_file(filename: str, output_format: str = "mp3") -> Optional[Path]:
        """
        检查是否已存在同名文件
        
        Args:
            filename: 文件名（不含扩展名）
            output_format: 输出格式
            
        Returns:
            如果存在则返回文件路径，否则返回 None
        """
        target_file = SAVE_DIR / f"{filename}.{output_format}"
        if target_file.exists():
            logger.info(f"文件已存在，跳过下载: {target_file.name}")
            return target_file
        return None
    
    @staticmethod
    async def cleanup_tmp():
        """清理临时目录"""
        try:
            if TMP_DIR.exists():
                for file in TMP_DIR.iterdir():
                    if file.is_file():
                        try:
                            file.unlink()
                        except:
                            pass
            logger.info("临时目录清理完成")
        except Exception as e:
            logger.error(f"清理临时目录失败: {e}")
