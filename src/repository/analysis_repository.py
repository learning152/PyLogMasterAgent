# -*- coding: utf-8 -*-
"""AI分析结果数据仓库

负责分析结果的数据库存储、查询和统计。
"""

import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional, Dict, Any
import json

from ..models.analysis import (
    AnalysisResult,
    AnalysisStatus,
    ThreatLevel,
    BatchAnalysisSummary,
)
from ..agent.app_logger import get_logger


class AnalysisRepository:
    """AI分析结果数据仓库

    负责 AnalysisResult 的持久化存储和查询。
    使用 SQLite 数据库。
    """

    def __init__(self, db_path: Path):
        """初始化分析结果数据仓库

        Args:
            db_path: 数据库文件路径
        """
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._logger = get_logger()

        self._init_database()
        self._logger.info("AnalysisRepository初始化完成", "Repository")

    def _init_database(self) -> None:
        """初始化数据库表结构"""
        with sqlite3.connect(self.db_path) as conn:
            # 创建分析结果表
            conn.execute("""
                CREATE TABLE IF NOT EXISTS analysis_results (
                    id TEXT PRIMARY KEY,
                    event_id INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    explanation TEXT,
                    threat_info TEXT,
                    model TEXT,
                    tokens_used INTEGER DEFAULT 0,
                    duration_ms INTEGER DEFAULT 0,
                    error_message TEXT,
                    created_at TEXT,
                    metadata TEXT
                )
            """)

            # 创建索引
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_analysis_event_id
                ON analysis_results(event_id)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_analysis_status
                ON analysis_results(status)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_analysis_created
                ON analysis_results(created_at)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_analysis_threat
                ON analysis_results(event_id)
                WHERE threat_info IS NOT NULL
            """)

            # 创建批次分析摘要表
            conn.execute("""
                CREATE TABLE IF NOT EXISTS batch_analysis_summaries (
                    batch_id TEXT PRIMARY KEY,
                    total_events INTEGER NOT NULL,
                    analyzed_count INTEGER DEFAULT 0,
                    success_count INTEGER DEFAULT 0,
                    failed_count INTEGER DEFAULT 0,
                    skipped_count INTEGER DEFAULT 0,
                    threat_count INTEGER DEFAULT 0,
                    total_tokens INTEGER DEFAULT 0,
                    total_duration_ms INTEGER DEFAULT 0,
                    created_at TEXT
                )
            """)

            conn.commit()

    def save_result(self, result: AnalysisResult) -> bool:
        """保存分析结果

        Args:
            result: 分析结果对象

        Returns:
            是否保存成功
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                # 序列化复杂对象
                explanation_json = json.dumps(
                    result.explanation.to_dict()) if result.explanation else None
                threat_info_json = json.dumps(
                    result.threat_info.to_dict()) if result.threat_info else None
                metadata_json = json.dumps(result.metadata)

                cursor.execute("""
                    INSERT OR REPLACE INTO analysis_results
                    (id, event_id, status, explanation, threat_info, model,
                     tokens_used, duration_ms, error_message, created_at, metadata)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    result.id,
                    result.event_id,
                    result.status.name,
                    explanation_json,
                    threat_info_json,
                    result.model,
                    result.tokens_used,
                    result.duration_ms,
                    result.error_message,
                    result.created_at.isoformat() if result.created_at else None,
                    metadata_json,
                ))

                conn.commit()
                # 移除单个保存的DEBUG日志，减少日志冗余
                # 汇总日志在 ResultStoreNode.process_batch 中记录
                return True

        except Exception as e:
            self._logger.error(f"保存分析结果失败: {e}", "Repository", exc=e)
            return False

    def save_results(self, results: List[AnalysisResult]) -> int:
        """批量保存分析结果

        使用 executemany 优化批量插入性能。

        Args:
            results: 分析结果列表

        Returns:
            成功保存的数量
        """
        if not results:
            return 0

        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                # 准备批量数据
                data = []
                for result in results:
                    explanation_json = json.dumps(
                        result.explanation.to_dict()) if result.explanation else None
                    threat_info_json = json.dumps(
                        result.threat_info.to_dict()) if result.threat_info else None
                    metadata_json = json.dumps(result.metadata)

                    data.append((
                        result.id,
                        result.event_id,
                        result.status.name,
                        explanation_json,
                        threat_info_json,
                        result.model,
                        result.tokens_used,
                        result.duration_ms,
                        result.error_message,
                        result.created_at.isoformat() if result.created_at else None,
                        metadata_json,
                    ))

                # 批量执行
                cursor.executemany("""
                    INSERT OR REPLACE INTO analysis_results
                    (id, event_id, status, explanation, threat_info, model,
                     tokens_used, duration_ms, error_message, created_at, metadata)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, data)

                conn.commit()
                count = cursor.rowcount

                self._logger.info(
                    f"批量保存 {count} 条分析结果",
                    "Repository"
                )
                return count

        except Exception as e:
            self._logger.error(f"批量保存分析结果失败: {e}", "Repository", exc=e)
            return 0

    def get_result(self, result_id: str) -> Optional[AnalysisResult]:
        """获取单个分析结果

        Args:
            result_id: 结果ID

        Returns:
            分析结果对象，不存在返回 None
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()

                cursor.execute("""
                    SELECT * FROM analysis_results WHERE id = ?
                """, (result_id,))

                row = cursor.fetchone()
                if row:
                    return self._row_to_result(row)
                return None

        except Exception as e:
            self._logger.error(f"获取分析结果失败: {e}", "Repository", exc=e)
            return None

    def get_result_by_event_id(self, event_id: int) -> Optional[AnalysisResult]:
        """根据事件ID获取分析结果

        Args:
            event_id: 事件ID

        Returns:
            分析结果对象，不存在返回 None
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()

                cursor.execute("""
                    SELECT * FROM analysis_results WHERE event_id = ?
                    ORDER BY created_at DESC LIMIT 1
                """, (event_id,))

                row = cursor.fetchone()
                if row:
                    return self._row_to_result(row)
                return None

        except Exception as e:
            self._logger.error(f"获取事件分析结果失败: {e}", "Repository", exc=e)
            return None

    def get_results(
        self,
        status: Optional[AnalysisStatus] = None,
        event_ids: Optional[List[int]] = None,
        has_threat: Optional[bool] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[AnalysisResult]:
        """查询分析结果

        Args:
            status: 状态过滤
            event_ids: 事件ID列表过滤
            has_threat: 是否有威胁过滤
            start_time: 开始时间
            end_time: 结束时间
            limit: 返回数量限制
            offset: 偏移量

        Returns:
            分析结果列表
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()

                # 构建查询条件
                conditions = []
                params = []

                if status:
                    conditions.append("status = ?")
                    params.append(status.name)

                if event_ids:
                    placeholders = ",".join("?" * len(event_ids))
                    conditions.append(f"event_id IN ({placeholders})")
                    params.extend(event_ids)

                if has_threat is not None:
                    if has_threat:
                        conditions.append("threat_info IS NOT NULL AND threat_info != '{{}}'")
                    else:
                        conditions.append("(threat_info IS NULL OR threat_info = '{{}}')")

                if start_time:
                    conditions.append("created_at >= ?")
                    params.append(start_time.isoformat())

                if end_time:
                    conditions.append("created_at <= ?")
                    params.append(end_time.isoformat())

                where_clause = " AND ".join(conditions) if conditions else "1=1"

                cursor.execute(f"""
                    SELECT * FROM analysis_results
                    WHERE {where_clause}
                    ORDER BY created_at DESC
                    LIMIT ? OFFSET ?
                """, params + [limit, offset])

                return [self._row_to_result(row) for row in cursor.fetchall()]

        except Exception as e:
            self._logger.error(f"查询分析结果失败: {e}", "Repository", exc=e)
            return []

    def get_threat_results(
        self,
        limit: int = 100,
        offset: int = 0,
    ) -> List[AnalysisResult]:
        """获取所有威胁事件的分析结果

        Args:
            limit: 返回数量限制
            offset: 偏移量

        Returns:
            威胁事件分析结果列表
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()

                cursor.execute("""
                    SELECT * FROM analysis_results
                    WHERE threat_info IS NOT NULL AND threat_info != '{{}}'
                    ORDER BY created_at DESC
                    LIMIT ? OFFSET ?
                """, (limit, offset))

                return [self._row_to_result(row) for row in cursor.fetchall()]

        except Exception as e:
            self._logger.error(f"查询威胁结果失败: {e}", "Repository", exc=e)
            return []

    def delete_result(self, result_id: str) -> bool:
        """删除分析结果

        Args:
            result_id: 结果ID

        Returns:
            是否删除成功
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM analysis_results WHERE id = ?", (result_id,))
                conn.commit()
                return cursor.rowcount > 0

        except Exception as e:
            self._logger.error(f"删除分析结果失败: {e}", "Repository", exc=e)
            return False

    def delete_results_before(self, before_time: datetime) -> int:
        """删除指定时间之前的结果

        Args:
            before_time: 删除此时间之前的结果

        Returns:
            删除的数量
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "DELETE FROM analysis_results WHERE created_at < ?",
                    (before_time.isoformat(),)
                )
                deleted_count = cursor.rowcount
                conn.commit()
                return deleted_count

        except Exception as e:
            self._logger.error(f"批量删除失败: {e}", "Repository", exc=e)
            return 0

    def get_statistics(
        self,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """获取统计信息

        Args:
            start_time: 开始时间
            end_time: 结束时间

        Returns:
            统计信息字典
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                # 时间条件
                time_clause = ""
                params = []
                if start_time:
                    time_clause = " WHERE created_at >= ?"
                    params.append(start_time.isoformat())
                if end_time:
                    if time_clause:
                        time_clause += " AND created_at <= ?"
                    else:
                        time_clause = " WHERE created_at <= ?"
                    params.append(end_time.isoformat())

                # 总数统计
                if time_clause:
                    main_sql = f"""
                        SELECT
                            COUNT(*) as total,
                            SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END) as completed,
                            SUM(CASE WHEN status = 'FAILED' THEN 1 ELSE 0 END) as failed,
                            SUM(CASE WHEN status = 'SKIPPED' THEN 1 ELSE 0 END) as skipped,
                            SUM(tokens_used) as total_tokens,
                            SUM(duration_ms) as total_duration_ms
                        FROM analysis_results{time_clause}
                    """
                else:
                    main_sql = """
                        SELECT
                            COUNT(*) as total,
                            SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END) as completed,
                            SUM(CASE WHEN status = 'FAILED' THEN 1 ELSE 0 END) as failed,
                            SUM(CASE WHEN status = 'SKIPPED' THEN 1 ELSE 0 END) as skipped,
                            SUM(tokens_used) as total_tokens,
                            SUM(duration_ms) as total_duration_ms
                        FROM analysis_results
                    """
                cursor.execute(main_sql, params)

                row = cursor.fetchone()

                # 威胁统计
                if time_clause:
                    threat_time_clause = time_clause.replace("WHERE", "AND")
                    threat_sql = f"""
                        SELECT COUNT(*) as threat_count
                        FROM analysis_results
                        WHERE threat_info IS NOT NULL AND threat_info != '{{}}'
                        {threat_time_clause}
                    """
                else:
                    threat_sql = """
                        SELECT COUNT(*) as threat_count
                        FROM analysis_results
                        WHERE threat_info IS NOT NULL AND threat_info != '{}'
                    """
                cursor.execute(threat_sql, params)

                threat_row = cursor.fetchone()

                return {
                    "total": row[0] or 0,
                    "completed": row[1] or 0,
                    "failed": row[2] or 0,
                    "skipped": row[3] or 0,
                    "total_tokens": row[4] or 0,
                    "total_duration_ms": row[5] or 0,
                    "threat_count": threat_row[0] or 0,
                }

        except Exception as e:
            self._logger.error(f"获取统计信息失败: {e}", "Repository", exc=e)
            return {}

    def save_batch_summary(self, summary: BatchAnalysisSummary) -> bool:
        """保存批次分析摘要

        Args:
            summary: 批次摘要

        Returns:
            是否保存成功
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                cursor.execute("""
                    INSERT OR REPLACE INTO batch_analysis_summaries
                    (batch_id, total_events, analyzed_count, success_count,
                     failed_count, skipped_count, threat_count,
                     total_tokens, total_duration_ms, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    summary.batch_id,
                    summary.total_events,
                    summary.analyzed_count,
                    summary.success_count,
                    summary.failed_count,
                    summary.skipped_count,
                    summary.threat_count,
                    summary.total_tokens,
                    summary.total_duration_ms,
                    summary.created_at.isoformat() if summary.created_at else None,
                ))

                conn.commit()
                return True

        except Exception as e:
            self._logger.error(f"保存批次摘要失败: {e}", "Repository", exc=e)
            return False

    def get_batch_summary(self, batch_id: str) -> Optional[BatchAnalysisSummary]:
        """获取批次摘要

        Args:
            batch_id: 批次ID

        Returns:
            批次摘要，不存在返回 None
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()

                cursor.execute("""
                    SELECT * FROM batch_analysis_summaries WHERE batch_id = ?
                """, (batch_id,))

                row = cursor.fetchone()
                if row:
                    return BatchAnalysisSummary(
                        batch_id=row["batch_id"],
                        total_events=row["total_events"],
                        analyzed_count=row["analyzed_count"],
                        success_count=row["success_count"],
                        failed_count=row["failed_count"],
                        skipped_count=row["skipped_count"],
                        threat_count=row["threat_count"],
                        total_tokens=row["total_tokens"],
                        total_duration_ms=row["total_duration_ms"],
                        created_at=datetime.fromisoformat(row["created_at"]) if row["created_at"] else None,
                    )
                return None

        except Exception as e:
            self._logger.error(f"获取批次摘要失败: {e}", "Repository", exc=e)
            return None

    def _row_to_result(self, row: sqlite3.Row) -> AnalysisResult:
        """将数据库行转换为分析结果对象

        Args:
            row: 数据库行

        Returns:
            分析结果对象
        """
        # 解析JSON字段
        explanation = None
        if row["explanation"]:
            explanation_data = json.loads(row["explanation"])
            from ..models.analysis import EventExplanation
            explanation = EventExplanation.from_dict(explanation_data)

        threat_info = None
        if row["threat_info"]:
            threat_data = json.loads(row["threat_info"])
            from ..models.analysis import ThreatInfo
            threat_info = ThreatInfo.from_dict(threat_data)

        metadata = {}
        if row["metadata"]:
            metadata = json.loads(row["metadata"])

        # 解析状态
        try:
            status = AnalysisStatus[row["status"]]
        except KeyError:
            status = AnalysisStatus.PENDING

        return AnalysisResult(
            id=row["id"],
            event_id=row["event_id"],
            status=status,
            explanation=explanation,
            threat_info=threat_info,
            model=row["model"] or "",
            tokens_used=row["tokens_used"] or 0,
            duration_ms=row["duration_ms"] or 0,
            error_message=row["error_message"] or "",
            created_at=datetime.fromisoformat(row["created_at"]) if row["created_at"] else None,
            metadata=metadata,
        )

    def create_result_id(self, event_id: int) -> str:
        """创建分析结果ID

        Args:
            event_id: 事件ID

        Returns:
            结果ID
        """
        return f"analysis_{event_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"


# 导出
__all__ = ["AnalysisRepository"]
