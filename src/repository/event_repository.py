# -*- coding: utf-8 -*-
"""事件数据仓库

负责日志事件的数据库存储、查询和统计。
集成AppLogger记录数据库操作。
"""

import sqlite3
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional, Dict, Any, Tuple

from ..models.log_event import LogEvent
from ..models.filter_criteria import FilterCriteria
from ..models.stats import SystemStats
from ..agent.app_logger import get_logger


class EventRepository:
    """事件数据仓库

    负责LogEvent的持久化存储和查询。
    使用SQLite数据库。
    """

    def __init__(self, db_path: Path):
        """初始化事件数据仓库

        Args:
            db_path: 数据库文件路径
        """
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._logger = get_logger()

        self._init_database()
        self._logger.info("EventRepository初始化完成", "Repository")

    def _init_database(self) -> None:
        """初始化数据库表结构"""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS log_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    event_id INTEGER NOT NULL,
                    level TEXT NOT NULL,
                    source TEXT NOT NULL,
                    task_category TEXT,
                    description TEXT,
                    raw_xml TEXT,
                    computer TEXT,
                    user TEXT,
                    channel TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # 创建索引提高查询性能
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_timestamp
                ON log_events(timestamp)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_event_id
                ON log_events(event_id)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_level
                ON log_events(level)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_source
                ON log_events(source)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_channel
                ON log_events(channel)
            """)

            conn.commit()

    def save_events(self, events: List[LogEvent]) -> int:
        """批量保存事件

        Args:
            events: 事件列表

        Returns:
            保存的记录数
        """
        if not events:
            return 0

        start_time = datetime.now()

        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                data = [
                    (
                        e.timestamp.isoformat(),
                        e.event_id,
                        e.level,
                        e.source,
                        e.task_category,
                        e.description,
                        e.raw_xml,
                        e.computer,
                        e.user,
                        e.channel
                    )
                    for e in events
                ]

                cursor.executemany(
                    """
                    INSERT INTO log_events
                    (timestamp, event_id, level, source, task_category,
                     description, raw_xml, computer, user, channel)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    data
                )

                conn.commit()
                count = cursor.rowcount

            duration_ms = (datetime.now() - start_time).total_seconds() * 1000
            self._logger.info(f"保存 {count} 条事件, 耗时 {duration_ms:.1f}ms", "Repository")

            return count

        except Exception as e:
            duration_ms = (datetime.now() - start_time).total_seconds() * 1000
            self._logger.error(
                f"保存事件失败: {e}",
                "Repository",
                exc=e
            )
            return 0

    def query_events(
        self,
        criteria: Optional[FilterCriteria] = None,
        limit: int = 100,
        offset: int = 0
    ) -> List[LogEvent]:
        """查询事件

        Args:
            criteria: 过滤条件
            limit: 返回数量限制
            offset: 偏移量

        Returns:
            事件列表
        """
        start_time = datetime.now()

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()

                # 构建查询
                query = "SELECT * FROM log_events WHERE 1=1"
                params = []

                if criteria:
                    if criteria.start_time:
                        query += " AND timestamp >= ?"
                        params.append(criteria.start_time.isoformat())

                    if criteria.end_time:
                        query += " AND timestamp <= ?"
                        params.append(criteria.end_time.isoformat())

                    if criteria.event_ids:
                        placeholders = ','.join('?' * len(criteria.event_ids))
                        query += f" AND event_id IN ({placeholders})"
                        params.extend(criteria.event_ids)

                    if criteria.levels:
                        # 处理级别映射（包括Security日志的Success/Failure）
                        all_levels = list(criteria.levels)
                        for level in criteria.levels:
                            if level in FilterCriteria.LEVEL_MAPPING:
                                # 展开映射的级别
                                mapped = FilterCriteria.LEVEL_MAPPING[level]
                                all_levels.extend(mapped)
                        # 去重并过滤空值
                        unique_levels = set(str(l) for l in all_levels if l)
                        if unique_levels:
                            placeholders = ','.join('?' * len(unique_levels))
                            query += f" AND level IN ({placeholders})"
                            params.extend(unique_levels)

                    if criteria.log_channels:
                        # 检查 channel、task_category 和 source 字段
                        # - channel: 新数据存储日志通道名称
                        # - task_category: 历史数据存储日志通道名称
                        # - source: 具体事件源名称（如 "DCOM"），不是通道名称
                        placeholders = ','.join('?' * len(criteria.log_channels))
                        query += f" AND (channel IN ({placeholders}) OR task_category IN ({placeholders}))"
                        params.extend(criteria.log_channels)
                        params.extend(criteria.log_channels)

                    if criteria.keywords:
                        for kw in criteria.keywords:
                            query += " AND description LIKE ?"
                            params.append(f"%{kw}%")

                query += " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
                params.extend([limit, offset])

                cursor.execute(query, params)
                rows = cursor.fetchall()

                events = []
                for row in rows:
                    event = LogEvent(
                        db_id=row["id"],  # 数据库主键
                        timestamp=datetime.fromisoformat(row["timestamp"]),
                        event_id=row["event_id"],
                        level=row["level"],
                        source=row["source"],
                        task_category=row["task_category"] or "",
                        description=row["description"] or "",
                        raw_xml=row["raw_xml"] or "",
                        computer=row["computer"],
                        user=row["user"],
                        channel=row["channel"] or ""
                    )
                    events.append(event)

            duration_ms = (datetime.now() - start_time).total_seconds() * 1000
            self._logger.debug(
                f"查询事件: 返回 {len(events)} 条, 耗时 {duration_ms:.1f}ms",
                "Repository"
            )

            return events

        except Exception as e:
            self._logger.error(f"查询事件失败: {e}", "Repository", exc=e)
            return []

    def get_stats(self, days: int = 1) -> SystemStats:
        """获取统计信息

        Args:
            days: 统计天数

        Returns:
            统计信息
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                # 总事件数
                cursor.execute("SELECT COUNT(*) FROM log_events")
                total_events = cursor.fetchone()[0]

                # 今日事件数
                today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
                cursor.execute(
                    "SELECT COUNT(*) FROM log_events WHERE timestamp >= ?",
                    (today.isoformat(),)
                )
                today_events = cursor.fetchone()[0]

                # 按级别分组
                cursor.execute("""
                    SELECT level, COUNT(*) as count
                    FROM log_events
                    GROUP BY level
                """)
                event_by_level = {row[0]: row[1] for row in cursor.fetchall()}

                # 按来源分组
                cursor.execute("""
                    SELECT source, COUNT(*) as count
                    FROM log_events
                    GROUP BY source
                    ORDER BY count DESC
                """)
                event_by_source = {row[0]: row[1] for row in cursor.fetchall()}

                # 按通道分组
                cursor.execute("""
                    SELECT channel, COUNT(*) as count
                    FROM log_events
                    WHERE channel IS NOT NULL AND channel != ''
                    GROUP BY channel
                    ORDER BY count DESC
                """)
                event_by_channel = {row[0]: row[1] for row in cursor.fetchall()}

                # Top 10 事件ID
                cursor.execute("""
                    SELECT event_id, COUNT(*) as count
                    FROM log_events
                    GROUP BY event_id
                    ORDER BY count DESC
                    LIMIT 10
                """)
                top_event_ids = [(row[0], row[1]) for row in cursor.fetchall()]

                # 每小时平均事件数（最近24小时）
                since = datetime.now() - timedelta(hours=24)
                cursor.execute(
                    "SELECT COUNT(*) FROM log_events WHERE timestamp >= ?",
                    (since.isoformat(),)
                )
                last_24h_count = cursor.fetchone()[0]
                avg_events_per_hour = last_24h_count / 24

                # 高峰时段
                cursor.execute("""
                    SELECT CAST(strftime('%H', timestamp) AS INTEGER) as hour,
                           COUNT(*) as count
                    FROM log_events
                    WHERE timestamp >= ?
                    GROUP BY hour
                    ORDER BY count DESC
                    LIMIT 1
                """, (since.isoformat(),))
                peak_row = cursor.fetchone()
                peak_hour = peak_row[0] if peak_row else None

                return SystemStats(
                    total_events=total_events,
                    today_events=today_events,
                    event_by_level=event_by_level,
                    event_by_source=event_by_source,
                    event_by_channel=event_by_channel,
                    top_event_ids=top_event_ids,
                    avg_events_per_hour=avg_events_per_hour,
                    peak_hour=peak_hour
                )

        except Exception as e:
            self._logger.error(f"获取统计失败: {e}", "Repository", exc=e)
            return SystemStats()

    def cleanup_old_events(self, retention_days: int) -> int:
        """清理过期数据

        Args:
            retention_days: 保留天数

        Returns:
            删除的记录数
        """
        cutoff = datetime.now() - timedelta(days=retention_days)

        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                cursor.execute(
                    "DELETE FROM log_events WHERE timestamp < ?",
                    (cutoff.isoformat(),)
                )

                conn.commit()
                count = cursor.rowcount

            self._logger.info(
                f"清理 {count} 条过期事件（保留 {retention_days} 天）",
                "Repository"
            )

            return count

        except Exception as e:
            self._logger.error(f"清理过期数据失败: {e}", "Repository", exc=e)
            return 0

    def get_event_count(self) -> int:
        """获取事件总数"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT COUNT(*) FROM log_events")
                return cursor.fetchone()[0]
        except Exception:
            return 0

    def get_latest_event_time(self) -> Optional[datetime]:
        """获取最新事件时间"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT MAX(timestamp) FROM log_events"
                )
                result = cursor.fetchone()[0]
                return datetime.fromisoformat(result) if result else None
        except Exception:
            return None

    def get_recent_events(self, limit: int = 1000) -> List[LogEvent]:
        """获取最近的事件

        Args:
            limit: 返回数量限制

        Returns:
            事件列表（按时间倒序）
        """
        return self.query_events(criteria=None, limit=limit, offset=0)

    def delete_event(self, event_id: int) -> bool:
        """删除单条事件

        Args:
            event_id: 事件ID（数据库主键id，非event_id字段）

        Returns:
            是否删除成功
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "DELETE FROM log_events WHERE id = ?",
                    (event_id,)
                )
                conn.commit()
                success = cursor.rowcount > 0

            if success:
                self._logger.debug(f"删除事件 | id={event_id}", "Repository")

            return success

        except Exception as e:
            self._logger.error(f"删除事件失败: {e}", "Repository", exc=e)
            return False

    def delete_events(self, event_ids: List[int]) -> int:
        """批量删除事件

        Args:
            event_ids: 事件ID列表（数据库主键id，非event_id字段）

        Returns:
            成功删除的数量
        """
        if not event_ids:
            return 0

        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                # 使用参数化查询的 IN 子句
                placeholders = ','.join('?' * len(event_ids))
                cursor.execute(
                    f"DELETE FROM log_events WHERE id IN ({placeholders})",
                    event_ids
                )
                conn.commit()
                count = cursor.rowcount

            self._logger.info(f"批量删除事件 | count={count}", "Repository")

            return count

        except Exception as e:
            self._logger.error(f"批量删除事件失败: {e}", "Repository", exc=e)
            return 0
