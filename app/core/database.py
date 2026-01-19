"""
SQLite 数据库管理模块
使用 aiosqlite 支持异步操作
"""
import aiosqlite
import json
import logging
from datetime import datetime
from typing import Optional, Dict, Any, List
from pathlib import Path

from .config import DB_PATH

logger = logging.getLogger(__name__)

# 数据库初始化 SQL
INIT_SQL = """
CREATE TABLE IF NOT EXISTS credentials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT NOT NULL,              -- 'qq' | 'netease'
    login_type TEXT,                     -- 'qr_qq' | 'qr_wx' | 'qr_mobile' | 'phone' | 'email' | 'guest'
    user_id TEXT,                        -- QQ号/网易云UID
    nickname TEXT,
    avatar_url TEXT,
    credential_json TEXT NOT NULL,       -- JSON 格式完整凭证
    expires_at DATETIME,
    is_active BOOLEAN DEFAULT 1,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_platform ON credentials(platform);
CREATE INDEX IF NOT EXISTS idx_platform_active ON credentials(platform, is_active);

-- QR Code 临时存储表（用于二维码登录流程）
CREATE TABLE IF NOT EXISTS qr_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT UNIQUE NOT NULL,     -- 会话标识
    platform TEXT NOT NULL,              -- 'qq' | 'netease'
    qr_type TEXT,                        -- QQ: 'qq' | 'wx' | 'mobile', 网易: 'qr'
    qr_data TEXT,                        -- 二维码相关数据 JSON
    status TEXT DEFAULT 'pending',       -- 'pending' | 'scanned' | 'confirmed' | 'expired' | 'done'
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    expires_at DATETIME
);

CREATE INDEX IF NOT EXISTS idx_qr_session ON qr_sessions(session_id);
"""


class Database:
    """异步数据库管理器"""
    
    _instance: Optional['Database'] = None
    _db: Optional[aiosqlite.Connection] = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    async def init(self):
        """初始化数据库连接和表结构"""
        if self._db is None:
            DB_PATH.parent.mkdir(parents=True, exist_ok=True)
            self._db = await aiosqlite.connect(str(DB_PATH))
            self._db.row_factory = aiosqlite.Row
            await self._db.executescript(INIT_SQL)
            await self._db.commit()
            logger.info(f"数据库初始化完成: {DB_PATH}")
    
    async def close(self):
        """关闭数据库连接"""
        if self._db:
            await self._db.close()
            self._db = None
            logger.info("数据库连接已关闭")
    
    @property
    def db(self) -> aiosqlite.Connection:
        if self._db is None:
            raise RuntimeError("数据库未初始化，请先调用 init()")
        return self._db
    
    # ==================== 凭证操作 ====================
    
    async def save_credential(
        self,
        platform: str,
        credential: Dict[str, Any],
        login_type: str = None,
        user_id: str = None,
        nickname: str = None,
        avatar_url: str = None,
        expires_at: datetime = None
    ) -> int:
        """
        保存凭证，自动将同平台其他凭证设为非活跃
        """
        async with self.db.execute(
            "UPDATE credentials SET is_active = 0, updated_at = ? WHERE platform = ?",
            (datetime.now(), platform)
        ):
            pass
        
        cursor = await self.db.execute(
            """
            INSERT INTO credentials 
            (platform, login_type, user_id, nickname, avatar_url, credential_json, expires_at, is_active)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1)
            """,
            (platform, login_type, user_id, nickname, avatar_url, 
             json.dumps(credential, ensure_ascii=False), expires_at)
        )
        await self.db.commit()
        logger.info(f"保存 {platform} 凭证成功，用户: {nickname or user_id}")
        return cursor.lastrowid
    
    async def get_active_credential(self, platform: str) -> Optional[Dict[str, Any]]:
        """获取指定平台的活跃凭证"""
        async with self.db.execute(
            """
            SELECT * FROM credentials 
            WHERE platform = ? AND is_active = 1 
            ORDER BY updated_at DESC LIMIT 1
            """,
            (platform,)
        ) as cursor:
            row = await cursor.fetchone()
            if row:
                return {
                    "id": row["id"],
                    "platform": row["platform"],
                    "login_type": row["login_type"],
                    "user_id": row["user_id"],
                    "nickname": row["nickname"],
                    "avatar_url": row["avatar_url"],
                    "credential": json.loads(row["credential_json"]),
                    "expires_at": row["expires_at"],
                    "updated_at": row["updated_at"]
                }
        return None
    
    async def update_credential(self, platform: str, credential: Dict[str, Any]) -> bool:
        """更新活跃凭证"""
        cursor = await self.db.execute(
            """
            UPDATE credentials 
            SET credential_json = ?, updated_at = ?
            WHERE platform = ? AND is_active = 1
            """,
            (json.dumps(credential, ensure_ascii=False), datetime.now(), platform)
        )
        await self.db.commit()
        return cursor.rowcount > 0
    
    async def deactivate_credential(self, platform: str) -> bool:
        """停用指定平台凭证（退出登录）"""
        cursor = await self.db.execute(
            "UPDATE credentials SET is_active = 0, updated_at = ? WHERE platform = ? AND is_active = 1",
            (datetime.now(), platform)
        )
        await self.db.commit()
        return cursor.rowcount > 0
    
    # ==================== QR 会话操作 ====================
    
    async def save_qr_session(
        self,
        session_id: str,
        platform: str,
        qr_type: str,
        qr_data: Dict[str, Any],
        expires_at: datetime = None
    ) -> None:
        """保存二维码会话"""
        await self.db.execute(
            """
            INSERT OR REPLACE INTO qr_sessions 
            (session_id, platform, qr_type, qr_data, status, expires_at)
            VALUES (?, ?, ?, ?, 'pending', ?)
            """,
            (session_id, platform, qr_type, json.dumps(qr_data, ensure_ascii=False), expires_at)
        )
        await self.db.commit()
    
    async def get_qr_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        """获取二维码会话"""
        async with self.db.execute(
            "SELECT * FROM qr_sessions WHERE session_id = ?",
            (session_id,)
        ) as cursor:
            row = await cursor.fetchone()
            if row:
                return {
                    "session_id": row["session_id"],
                    "platform": row["platform"],
                    "qr_type": row["qr_type"],
                    "qr_data": json.loads(row["qr_data"]) if row["qr_data"] else {},
                    "status": row["status"],
                    "expires_at": row["expires_at"]
                }
        return None
    
    async def update_qr_session_status(self, session_id: str, status: str) -> bool:
        """更新二维码会话状态"""
        cursor = await self.db.execute(
            "UPDATE qr_sessions SET status = ? WHERE session_id = ?",
            (status, session_id)
        )
        await self.db.commit()
        return cursor.rowcount > 0
    
    async def cleanup_expired_qr_sessions(self) -> int:
        """清理过期的二维码会话"""
        cursor = await self.db.execute(
            "DELETE FROM qr_sessions WHERE expires_at < ?",
            (datetime.now(),)
        )
        await self.db.commit()
        return cursor.rowcount


# 全局数据库实例
db = Database()
