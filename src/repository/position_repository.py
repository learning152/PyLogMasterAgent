# -*- coding: utf-8 -*-
"""位置数据仓库

负责采集位置的存储和管理，实现断点续传功能。
集成AppLogger记录数据库操作。
"""

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any

from ..agent.app_logger import get_logger


class PositionRepository:
    """位置数据仓库

    记录日志采集的位置，支持断点续传。
    按日志源（channel）分别记录位置。
    """

    def __init__(self, db_path: Path):
        """初始化位置数据仓库

        Args:
            db_path: 数据库文件路径
        """
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._logger = get_logger()

        self._init_database()
        self._logger.info("PositionRepository初始化完成", "Repository")

    def _init_database(self) -> None:
        """初始化数据库表结构"""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS collection_positions (
                    channel TEXT PRIMARY KEY,
                    record_id INTEGER,
                    record_number INTEGER,
                    last_collect_time TEXT,
                    last_record_count INTEGER,
                    updated_at TEXT
                )
            """)

            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_position_channel
                ON collection_positions(channel)
            """)

            conn.commit()

    def get_position(self, channel: str) -> Optional[Dict[str, Any]]:
        """获取采集位置

        Args:
            channel: 日志通道名称（如 System, Security, Application）

        Returns:
            位置信息字典，包含：
            - channel: 通道名称
            - record_id: 记录ID
            - record_number: 记录编号
            - last_collect_time: 最后采集时间
            - last_record_count: 最后采集的记录数
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT * FROM collection_positions WHERE channel = ?",
                    (channel,)
                )
                row = cursor.fetchone()

                if row:
                    return {
                        "channel": row["channel"],
                        "record_id": row["record_id"],
                        "record_number": row["record_number"],
                        "last_collect_time": datetime.fromisoformat(row["last_collect_time"])
                        if row["last_collect_time"] else None,
                        "last_record_count": row["last_record_count"]
                    }
                return None

        except Exception as e:
            self._logger.error(f"获取位置失败: {e}", "Repository", exc=e)
            return None

    def set_position(
        self,
        channel: str,
        record_id: int,
        record_number: Optional[int] = None,
        record_count: int = 0
    ) -> bool:
        """设置采集位置

        Args:
            channel: 日志通道名称
            record_id: 记录ID
            record_number: 记录编号（Windows事件日志中的序号）
            record_count: 本次采集的记录数

        Returns:
            是否设置成功
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                now = datetime.now().isoformat()

                cursor.execute("""
                    INSERT OR REPLACE INTO collection_positions
                    (channel, record_id, record_number, last_collect_time,
                     last_record_count, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    channel,
                    record_id,
                    record_number,
                    now,
                    record_count,
                    now
                ))

                conn.commit()

                self._logger.debug(
                    f"更新采集位置: {channel} -> record_id={record_id}",
                    "Repository"
                )
                return True

        except Exception as e:
            self._logger.error(f"设置位置失败: {e}", "Repository", exc=e)
            return False

    def get_all_positions(self) -> Dict[str, Dict[str, Any]]:
        """获取所有采集位置

        Returns:
            按通道分组的位置信息字典
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM collection_positions ORDER BY channel")
                rows = cursor.fetchall()

                positions = {}
                for row in rows:
                    positions[row["channel"]] = {
                        "record_id": row["record_id"],
                        "record_number": row["record_number"],
                        "last_collect_time": datetime.fromisoformat(row["last_collect_time"])
                        if row["last_collect_time"] else None,
                        "last_record_count": row["last_record_count"]
                    }

                return positions

        except Exception as e:
            self._logger.error(f"获取所有位置失败: {e}", "Repository", exc=e)
            return {}

    def reset_position(self, channel: str) -> bool:
        """重置采集位置

        用于重新开始全量采集。

        Args:
            channel: 日志通道名称

        Returns:
            是否重置成功
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "DELETE FROM collection_positions WHERE channel = ?",
                    (channel,)
                )
                conn.commit()

                self._logger.warning(f"重置采集位置: {channel}", "Repository")
                return True

        except Exception as e:
            self._logger.error(f"重置位置失败: {e}", "Repository", exc=e)
            return False

    def reset_all_positions(self) -> int:
        """重置所有采集位置

        Returns:
            重置的通道数量
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT COUNT(*) FROM collection_positions")
                count = cursor.fetchone()[0]

                cursor.execute("DELETE FROM collection_positions")
                conn.commit()

                self._logger.warning(f"重置所有采集位置: {count} 个通道", "Repository")
                return count

        except Exception as e:
            self._logger.error(f"重置所有位置失败: {e}", "Repository", exc=e)
            return 0

    def get_inactive_channels(self, days: int = 7) -> list:
        """获取不活跃的通道

        Args:
            days: 不活跃天数阈值

        Returns:
            通道名称列表
        """
        try:
            from datetime import timedelta

            cutoff = datetime.now() - timedelta(days=days)

            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT channel FROM collection_positions
                    WHERE last_collect_time < ?
                    ORDER BY channel
                    """,
                    (cutoff.isoformat(),)
                )
                return [row[0] for row in cursor.fetchall()]

        except Exception as e:
            self._logger.error(f"获取不活跃通道失败: {e}", "Repository", exc=e)
            return []

    def cleanup_old_positions(self, days: int = 30) -> int:
        """清理旧的位置记录

        Args:
            days: 保留天数

        Returns:
            清理的记录数
        """
        try:
            from datetime import timedelta

            cutoff = datetime.now() - timedelta(days=days)

            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    DELETE FROM collection_positions
                    WHERE last_collect_time < ?
                    """,
                    (cutoff.isoformat(),)
                )
                conn.commit()

                count = cursor.rowcount
                if count > 0:
                    self._logger.info(
                        f"清理 {count} 条旧位置记录（{days} 天前）",
                        "Repository"
                    )
                return count

        except Exception as e:
            self._logger.error(f"清理旧位置记录失败: {e}", "Repository", exc=e)
            return 0
