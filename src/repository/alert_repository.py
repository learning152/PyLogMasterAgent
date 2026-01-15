# -*- coding: utf-8 -*-
"""告警数据仓库

负责告警的数据库存储、查询和统计。
集成AppLogger记录数据库操作。
"""

import sqlite3
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional, Dict, Any

from ..models.alert import Alert, AlertStatus, AlertChannel, AlertStatistics, Severity
from ..agent.app_logger import get_logger


class AlertRepository:
    """告警数据仓库

    负责Alert的持久化存储和查询。
    使用SQLite数据库。
    """

    def __init__(self, db_path: Path):
        """初始化告警数据仓库

        Args:
            db_path: 数据库文件路径
        """
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._logger = get_logger()

        self._init_database()
        self._logger.info("AlertRepository初始化完成", "Repository")

    def _init_database(self) -> None:
        """初始化数据库表结构"""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS alerts (
                    id TEXT PRIMARY KEY,
                    rule_name TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    status TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT,
                    event_id INTEGER,
                    event_timestamp TEXT,
                    channel TEXT,
                    channels_used TEXT,
                    created_at TEXT,
                    acknowledged_at TEXT,
                    resolved_at TEXT,
                    acknowledged_by TEXT,
                    resolved_by TEXT,
                    metadata TEXT
                )
            """)

            # 创建索引
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_alert_status
                ON alerts(status)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_alert_severity
                ON alerts(severity)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_alert_created
                ON alerts(created_at)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_alert_rule
                ON alerts(rule_name)
            """)

            conn.commit()

    def save_alert(self, alert: Alert) -> bool:
        """保存告警

        Args:
            alert: 告警对象

        Returns:
            是否保存成功
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                cursor.execute("""
                    INSERT OR REPLACE INTO alerts
                    (id, rule_name, severity, status, title, description,
                     event_id, event_timestamp, channel, channels_used,
                     created_at, acknowledged_at, resolved_at,
                     acknowledged_by, resolved_by, metadata)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    alert.id,
                    alert.rule_name,
                    alert.severity.name,
                    alert.status.name,
                    alert.title,
                    alert.description,
                    alert.event_id,
                    alert.event_timestamp.isoformat(),
                    alert.channel.name,
                    json.dumps([c.name for c in alert.channels_used]),
                    alert.created_at.isoformat() if alert.created_at else None,
                    alert.acknowledged_at.isoformat() if alert.acknowledged_at else None,
                    alert.resolved_at.isoformat() if alert.resolved_at else None,
                    alert.acknowledged_by,
                    alert.resolved_by,
                    json.dumps(alert.metadata)
                ))

                conn.commit()
                self._logger.info(f"保存告警: {alert.id} - {alert.title}", "Repository")
                return True

        except Exception as e:
            self._logger.error(f"保存告警失败: {e}", "Repository", exc=e)
            return False

    def query_alerts(
        self,
        status: Optional[AlertStatus] = None,
        severity: Optional[Severity] = None,
        rule_name: Optional[str] = None,
        limit: int = 100,
        offset: int = 0
    ) -> List[Alert]:
        """查询告警

        Args:
            status: 状态过滤
            severity: 严重级别过滤
            rule_name: 规则名称过滤
            limit: 返回数量限制
            offset: 偏移量

        Returns:
            告警列表
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()

                query = "SELECT * FROM alerts WHERE 1=1"
                params = []

                if status:
                    query += " AND status = ?"
                    params.append(status.name)

                if severity:
                    query += " AND severity = ?"
                    params.append(severity.name)

                if rule_name:
                    query += " AND rule_name = ?"
                    params.append(rule_name)

                query += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
                params.extend([limit, offset])

                cursor.execute(query, params)
                rows = cursor.fetchall()

                alerts = []
                for row in rows:
                    alert = Alert(
                        id=row["id"],
                        rule_name=row["rule_name"],
                        severity=Severity[row["severity"]],
                        status=AlertStatus[row["status"]],
                        title=row["title"],
                        description=row["description"] or "",
                        event_id=row["event_id"] or 0,
                        event_timestamp=datetime.fromisoformat(row["event_timestamp"]),
                        channel=AlertChannel[row["channel"]],
                        channels_used=[AlertChannel[c] for c in json.loads(row["channels_used"] or "[]")],
                        created_at=datetime.fromisoformat(row["created_at"]) if row["created_at"] else None,
                        acknowledged_at=datetime.fromisoformat(row["acknowledged_at"]) if row["acknowledged_at"] else None,
                        resolved_at=datetime.fromisoformat(row["resolved_at"]) if row["resolved_at"] else None,
                        acknowledged_by=row["acknowledged_by"],
                        resolved_by=row["resolved_by"],
                        metadata=json.loads(row["metadata"] or "{}")
                    )
                    alerts.append(alert)

                return alerts

        except Exception as e:
            self._logger.error(f"查询告警失败: {e}", "Repository", exc=e)
            return []

    def update_alert_status(
        self,
        alert_id: str,
        status: AlertStatus,
        by: str = "System"
    ) -> bool:
        """更新告警状态

        Args:
            alert_id: 告警ID
            status: 新状态
            by: 操作人

        Returns:
            是否更新成功
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                if status == AlertStatus.ACKNOWLEDGED:
                    cursor.execute("""
                        UPDATE alerts
                        SET status = ?, acknowledged_at = ?, acknowledged_by = ?
                        WHERE id = ?
                    """, (status.name, datetime.now().isoformat(), by, alert_id))
                elif status == AlertStatus.RESOLVED:
                    cursor.execute("""
                        UPDATE alerts
                        SET status = ?, resolved_at = ?, resolved_by = ?
                        WHERE id = ?
                    """, (status.name, datetime.now().isoformat(), by, alert_id))
                else:
                    cursor.execute("""
                        UPDATE alerts
                        SET status = ?
                        WHERE id = ?
                    """, (status.name, alert_id))

                conn.commit()
                self._logger.info(f"更新告警状态: {alert_id} -> {status.name}", "Repository")
                return cursor.rowcount > 0

        except Exception as e:
            self._logger.error(f"更新告警状态失败: {e}", "Repository", exc=e)
            return False

    def get_alert_stats(self, days: int = 7) -> AlertStatistics:
        """获取告警统计

        Args:
            days: 统计天数

        Returns:
            告警统计信息
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                # 总告警数
                cursor.execute("SELECT COUNT(*) FROM alerts")
                total_alerts = cursor.fetchone()[0]

                # 按状态统计
                cursor.execute("""
                    SELECT status, COUNT(*) as count
                    FROM alerts
                    GROUP BY status
                """)
                status_counts = {row[0]: row[1] for row in cursor.fetchall()}
                active_alerts = status_counts.get("ACTIVE", 0)
                acknowledged_alerts = status_counts.get("ACKNOWLEDGED", 0)
                resolved_alerts = status_counts.get("RESOLVED", 0)

                # 今日告警数
                today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
                cursor.execute(
                    "SELECT COUNT(*) FROM alerts WHERE created_at >= ?",
                    (today.isoformat(),)
                )
                today_alerts = cursor.fetchone()[0]

                # 按严重级别统计
                cursor.execute("""
                    SELECT severity, COUNT(*) as count
                    FROM alerts
                    GROUP BY severity
                """)
                alert_by_severity = {row[0]: row[1] for row in cursor.fetchall()}

                # 按规则统计
                cursor.execute("""
                    SELECT rule_name, COUNT(*) as count
                    FROM alerts
                    GROUP BY rule_name
                    ORDER BY count DESC
                """)
                alert_by_rule = {row[0]: row[1] for row in cursor.fetchall()}

                # 平均解决时间（分钟）
                since = datetime.now() - timedelta(days=days)
                cursor.execute("""
                    SELECT AVG(
                        (julianday(resolved_at) - julianday(created_at)) * 24 * 60
                    ) as avg_minutes
                    FROM alerts
                    WHERE resolved_at IS NOT NULL
                    AND resolved_at >= ?
                """, (since.isoformat(),))
                result = cursor.fetchone()
                avg_resolution_time = result[0] if result and result[0] else 0

                return AlertStatistics(
                    total=total_alerts,
                    active=active_alerts,
                    acknowledged=acknowledged_alerts,
                    resolved=resolved_alerts,
                    by_severity=alert_by_severity,
                    by_rule=alert_by_rule,
                    avg_resolution_time=avg_resolution_time
                )

        except Exception as e:
            self._logger.error(f"获取告警统计失败: {e}", "Repository", exc=e)
            return AlertStatistics()

    def get_alert(self, alert_id: str) -> Optional[Alert]:
        """获取单个告警

        Args:
            alert_id: 告警ID

        Returns:
            告警对象或None
        """
        alerts = self.query_alerts(limit=1)
        for alert in alerts:
            if alert.id == alert_id:
                return alert
        return None

    def get_recent_alerts(self, limit: int = 50) -> List[Alert]:
        """获取最近的告警

        用于 Dashboard 启动时加载历史告警。

        Args:
            limit: 返回数量限制

        Returns:
            最近告警列表，按创建时间倒序
        """
        return self.query_alerts(limit=limit)

    def get_active_alerts_from_db(self, limit: int = 100) -> List[Alert]:
        """获取活跃告警

        Args:
            limit: 返回数量限制

        Returns:
            活跃告警列表
        """
        return self.query_alerts(status=AlertStatus.ACTIVE, limit=limit)
