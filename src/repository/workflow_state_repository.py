# -*- coding: utf-8 -*-
"""工作流状态数据仓库

负责工作流执行状态的存储、加载和恢复。
集成 AppLogger 记录数据库操作。
"""

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional
from abc import abstractmethod

from ..agent.app_logger import get_logger
from ..models.workflow_state import WorkflowState, WorkflowStatus, NodeExecutionInfo
from .base import BaseRepository, DatabaseConfig


class WorkflowStateRepository(BaseRepository):
    """工作流状态数据仓库

    负责 WorkflowState 的持久化存储和查询。
    使用 SQLite 数据库，继承 BaseRepository 获得性能优化配置。
    """

    def __init__(self, db_path: Path):
        """初始化工作流状态数据仓库

        Args:
            db_path: 数据库文件路径
        """
        super().__init__(db_path)
        self._logger.info("WorkflowStateRepository初始化完成", "Repository")

    def _get_create_sql(self) -> str:
        """获取创建表的 SQL 语句"""
        return """
            CREATE TABLE IF NOT EXISTS workflow_states (
                workflow_id TEXT PRIMARY KEY,
                workflow_name TEXT NOT NULL,
                status TEXT NOT NULL,
                current_batch INTEGER DEFAULT 0,
                total_batches INTEGER DEFAULT 0,
                start_time TEXT,
                end_time TEXT,
                last_update_time TEXT,
                total_events_collected INTEGER DEFAULT 0,
                total_events_processed INTEGER DEFAULT 0,
                total_errors INTEGER DEFAULT 0,
                node_states TEXT NOT NULL,
                config_snapshot TEXT NOT NULL,
                collection_positions TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """

    def _get_index_sql(self) -> list:
        """获取创建索引的 SQL 语句列表"""
        return [
            """
            CREATE INDEX IF NOT EXISTS idx_workflow_status
            ON workflow_states(status)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_workflow_update_time
            ON workflow_states(last_update_time)
            """
        ]


    def save_state(self, state: WorkflowState) -> bool:
        """保存工作流状态

        Args:
            state: 工作流状态对象

        Returns:
            是否保存成功
        """
        from datetime import datetime

        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                now = datetime.now().isoformat()

                # 序列化复杂字段
                node_states_data = [ns.to_dict() for ns in state.node_states]

                cursor.execute("""
                    INSERT OR REPLACE INTO workflow_states
                    (workflow_id, workflow_name, status, current_batch, total_batches,
                     start_time, end_time, last_update_time,
                     total_events_collected, total_events_processed, total_errors,
                     node_states, config_snapshot, collection_positions, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    state.workflow_id,
                    state.workflow_name,
                    state.status,
                    state.current_batch,
                    state.total_batches,
                    state.start_time,
                    state.end_time,
                    state.last_update_time or now,
                    state.total_events_collected,
                    state.total_events_processed,
                    state.total_errors,
                    json.dumps(node_states_data, ensure_ascii=False),
                    json.dumps(state.config_snapshot, ensure_ascii=False),
                    json.dumps(state.collection_positions, ensure_ascii=False),
                    now,  # created_at
                    now,  # updated_at
                ))

                conn.commit()
                self._logger.info(f"保存工作流状态: {state.workflow_id} | status={state.status}", "Repository")
                return True

        except Exception as e:
            self._logger.error(f"保存工作流状态失败: {e}", "Repository", exc=e)
            return False

    def load_state(self, workflow_id: str = "default") -> Optional[WorkflowState]:
        """加载工作流状态

        Args:
            workflow_id: 工作流ID

        Returns:
            工作流状态对象，不存在则返回 None
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT * FROM workflow_states WHERE workflow_id = ?",
                    (workflow_id,)
                )
                row = cursor.fetchone()

                if row:
                    return self._row_to_state(row)
                return None

        except Exception as e:
            self._logger.error(f"加载工作流状态失败: {e}", "Repository", exc=e)
            return None

    def get_all_states(self) -> List[WorkflowState]:
        """获取所有工作流状态

        Returns:
            工作流状态列表
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT * FROM workflow_states
                    ORDER BY last_update_time DESC
                """)
                rows = cursor.fetchall()

                states = []
                for row in rows:
                    state = self._row_to_state(row)
                    if state:
                        states.append(state)

                return states

        except Exception as e:
            self._logger.error(f"获取所有工作流状态失败: {e}", "Repository", exc=e)
            return []

    def delete_state(self, workflow_id: str) -> bool:
        """删除工作流状态

        Args:
            workflow_id: 工作流ID

        Returns:
            是否删除成功
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "DELETE FROM workflow_states WHERE workflow_id = ?",
                    (workflow_id,)
                )
                conn.commit()

                if cursor.rowcount > 0:
                    self._logger.info(f"删除工作流状态: {workflow_id}", "Repository")
                    return True
                return False

        except Exception as e:
            self._logger.error(f"删除工作流状态失败: {e}", "Repository", exc=e)
            return False

    def update_status(
        self,
        workflow_id: str,
        status: WorkflowStatus,
    ) -> bool:
        """更新工作流状态

        Args:
            workflow_id: 工作流ID
            status: 新状态

        Returns:
            是否更新成功
        """
        from datetime import datetime

        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                now = datetime.now().isoformat()

                # 根据状态更新不同字段
                if status == WorkflowStatus.RUNNING:
                    # 运行中，更新 start_time
                    cursor.execute("""
                        UPDATE workflow_states
                        SET status = ?, start_time = COALESCE(start_time, ?),
                            last_update_time = ?, updated_at = ?
                        WHERE workflow_id = ?
                    """, (status.name, now, now, now, workflow_id))
                elif status in (WorkflowStatus.STOPPED, WorkflowStatus.COMPLETED):
                    # 停止/完成，更新 end_time
                    cursor.execute("""
                        UPDATE workflow_states
                        SET status = ?, end_time = ?,
                            last_update_time = ?, updated_at = ?
                        WHERE workflow_id = ?
                    """, (status.name, now, now, now, workflow_id))
                else:
                    # 其他状态，仅更新状态和时间
                    cursor.execute("""
                        UPDATE workflow_states
                        SET status = ?, last_update_time = ?, updated_at = ?
                        WHERE workflow_id = ?
                    """, (status.name, now, now, workflow_id))

                conn.commit()

                if cursor.rowcount > 0:
                    self._logger.info(
                        f"更新工作流状态: {workflow_id} -> {status.name}",
                        "Repository"
                    )
                    return True
                return False

        except Exception as e:
            self._logger.error(f"更新工作流状态失败: {e}", "Repository", exc=e)
            return False

    def update_batch_progress(
        self,
        workflow_id: str,
        current_batch: int,
        total_events_collected: int = 0,
        total_events_processed: int = 0,
    ) -> bool:
        """更新批次进度

        Args:
            workflow_id: 工作流ID
            current_batch: 当前批次号
            total_events_collected: 总采集事件数
            total_events_processed: 总处理事件数

        Returns:
            是否更新成功
        """
        from datetime import datetime

        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                now = datetime.now().isoformat()

                cursor.execute("""
                    UPDATE workflow_states
                    SET current_batch = ?, total_events_collected = ?,
                        total_events_processed = ?, last_update_time = ?, updated_at = ?
                    WHERE workflow_id = ?
                """, (
                    current_batch,
                    total_events_collected,
                    total_events_processed,
                    now,
                    now,
                    workflow_id
                ))

                conn.commit()
                return True

        except Exception as e:
            self._logger.error(f"更新批次进度失败: {e}", "Repository", exc=e)
            return False

    def update_node_state(
        self,
        workflow_id: str,
        node_name: str,
        status: str,
        processed_count: int = 0,
        error_count: int = 0,
        consecutive_errors: int = 0,
        last_error: Optional[str] = None,
    ) -> bool:
        """更新节点状态

        Args:
            workflow_id: 工作流ID
            node_name: 节点名称
            status: 节点状态
            processed_count: 已处理数量
            error_count: 错误数量
            consecutive_errors: 连续错误次数
            last_error: 最后错误信息

        Returns:
            是否更新成功
        """
        try:
            # 先加载当前状态
            state = self.load_state(workflow_id)
            if state is None:
                return False

            # 更新节点状态
            state.update_node_state(
                node_name=node_name,
                status=status,
                processed_count=processed_count,
                error_count=error_count,
                consecutive_errors=consecutive_errors,
                last_error=last_error,
            )

            # 保存更新后的状态
            return self.save_state(state)

        except Exception as e:
            self._logger.error(f"更新节点状态失败: {e}", "Repository", exc=e)
            return False

    def increment_error_count(self, workflow_id: str) -> bool:
        """增加错误计数

        Args:
            workflow_id: 工作流ID

        Returns:
            是否更新成功
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE workflow_states
                    SET total_errors = total_errors + 1, updated_at = datetime('now')
                    WHERE workflow_id = ?
                """, (workflow_id,))
                conn.commit()
                return True

        except Exception as e:
            self._logger.error(f"增加错误计数失败: {e}", "Repository", exc=e)
            return False

    def save_collection_position(
        self,
        workflow_id: str,
        channel: str,
        record_id: int,
        record_number: int,
        record_count: int = 0,
    ) -> bool:
        """保存采集位置

        Args:
            workflow_id: 工作流ID
            channel: 日志通道
            record_id: 记录ID
            record_number: 记录编号
            record_count: 记录数量

        Returns:
            是否保存成功
        """
        try:
            state = self.load_state(workflow_id)
            if state is None:
                return False

            state.collection_positions[channel] = {
                "record_id": record_id,
                "record_number": record_number,
                "record_count": record_count,
            }

            return self.save_state(state)

        except Exception as e:
            self._logger.error(f"保存采集位置失败: {e}", "Repository", exc=e)
            return False

    def get_collection_position(
        self,
        workflow_id: str,
        channel: str,
    ) -> Optional[Dict[str, int]]:
        """获取采集位置

        Args:
            workflow_id: 工作流ID
            channel: 日志通道

        Returns:
            采集位置信息，不存在则返回 None
        """
        try:
            state = self.load_state(workflow_id)
            if state is None:
                return None

            return state.collection_positions.get(channel)

        except Exception as e:
            self._logger.error(f"获取采集位置失败: {e}", "Repository", exc=e)
            return None

    def cleanup_old_states(self, days: int = 30) -> int:
        """清理旧的工作流状态记录

        使用 Python 计算截止时间，避免在 WHERE 子句中使用函数，
        提升索引利用率和查询性能。

        Args:
            days: 保留天数

        Returns:
            清理的记录数
        """
        try:
            # 在 Python 中计算截止时间
            cutoff = datetime.now() - timedelta(days=days)

            with self._get_connection() as conn:
                cursor = conn.cursor()
                # 直接比较 ISO 格式时间字符串，可以使用索引
                cursor.execute("""
                    DELETE FROM workflow_states
                    WHERE last_update_time < ?
                """, (cutoff.isoformat(),))
                conn.commit()

                count = cursor.rowcount
                if count > 0:
                    self._logger.info(f"清理 {count} 条旧工作流状态记录 (>{days}天)", "Repository")
                return count

        except Exception as e:
            self._logger.error(f"清理旧状态记录失败: {e}", "Repository", exc=e)
            return 0

    def _row_to_state(self, row: sqlite3.Row) -> Optional[WorkflowState]:
        """将数据库行转换为 WorkflowState 对象

        Args:
            row: 数据库行

        Returns:
            WorkflowState 对象或 None
        """
        try:
            # 反序列化复杂字段
            node_states_data = json.loads(row["node_states"])
            node_states = [NodeExecutionInfo.from_dict(ns) for ns in node_states_data]

            return WorkflowState(
                workflow_id=row["workflow_id"],
                workflow_name=row["workflow_name"],
                status=row["status"],
                current_batch=row["current_batch"],
                total_batches=row["total_batches"],
                start_time=row["start_time"],
                end_time=row["end_time"],
                last_update_time=row["last_update_time"],
                total_events_collected=row["total_events_collected"],
                total_events_processed=row["total_events_processed"],
                total_errors=row["total_errors"],
                node_states=node_states,
                config_snapshot=json.loads(row["config_snapshot"]),
                collection_positions=json.loads(row["collection_positions"]),
            )

        except Exception as e:
            self._logger.error(f"转换工作流状态失败: {e}", "Repository")
            return None


# 导出
__all__ = ["WorkflowStateRepository"]
