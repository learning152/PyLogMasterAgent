# -*- coding: utf-8 -*-
"""工作流状态数据模型

定义工作流执行状态的数据结构。
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from typing import Any, Dict, List, Optional


class WorkflowStatus(Enum):
    """工作流状态枚举"""
    IDLE = auto()       # 空闲
    RUNNING = auto()    # 运行中
    PAUSED = auto()     # 已暂停
    STOPPING = auto()   # 停止中
    STOPPED = auto()    # 已停止
    ERROR = auto()      # 错误
    COMPLETED = auto()  # 已完成


@dataclass
class NodeExecutionInfo:
    """节点执行信息

    记录单个节点的执行状态。
    """
    name: str                           # 节点名称
    enabled: bool = True                # 是否启用
    status: str = "idle"                # 状态: idle, running, completed, error, disabled
    processed_count: int = 0            # 已处理数量
    error_count: int = 0                # 错误数量
    consecutive_errors: int = 0         # 连续错误次数
    last_error: Optional[str] = None    # 最后错误信息
    last_execution_time: Optional[str] = None  # 最后执行时间

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "name": self.name,
            "enabled": self.enabled,
            "status": self.status,
            "processed_count": self.processed_count,
            "error_count": self.error_count,
            "consecutive_errors": self.consecutive_errors,
            "last_error": self.last_error,
            "last_execution_time": self.last_execution_time,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "NodeExecutionInfo":
        """从字典创建实例"""
        return cls(
            name=data["name"],
            enabled=data.get("enabled", True),
            status=data.get("status", "idle"),
            processed_count=data.get("processed_count", 0),
            error_count=data.get("error_count", 0),
            consecutive_errors=data.get("consecutive_errors", 0),
            last_error=data.get("last_error"),
            last_execution_time=data.get("last_execution_time"),
        )


@dataclass
class WorkflowState:
    """工作流状态

    记录工作流的执行状态，用于持久化和恢复。
    """
    # 工作流标识
    workflow_id: str = "default"        # 工作流ID
    workflow_name: str = "log_analysis_pipeline"  # 工作流名称

    # 状态信息
    status: str = WorkflowStatus.IDLE.name  # 当前状态
    current_batch: int = 0              # 当前批次号
    total_batches: int = 0              # 总批次数

    # 时间追踪
    start_time: Optional[str] = None    # 开始时间
    end_time: Optional[str] = None      # 结束时间
    last_update_time: Optional[str] = None  # 最后更新时间

    # 统计信息
    total_events_collected: int = 0     # 总采集事件数
    total_events_processed: int = 0     # 总处理事件数
    total_errors: int = 0               # 总错误数

    # 节点状态
    node_states: List[NodeExecutionInfo] = field(default_factory=list)

    # 配置快照（用于恢复时验证配置一致性）
    config_snapshot: Dict[str, Any] = field(default_factory=dict)

    # 采集位置（用于恢复采集）
    collection_positions: Dict[str, Dict[str, int]] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "workflow_id": self.workflow_id,
            "workflow_name": self.workflow_name,
            "status": self.status,
            "current_batch": self.current_batch,
            "total_batches": self.total_batches,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "last_update_time": self.last_update_time,
            "total_events_collected": self.total_events_collected,
            "total_events_processed": self.total_events_processed,
            "total_errors": self.total_errors,
            "node_states": [ns.to_dict() for ns in self.node_states],
            "config_snapshot": self.config_snapshot,
            "collection_positions": self.collection_positions,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "WorkflowState":
        """从字典创建实例"""
        node_states = [
            NodeExecutionInfo.from_dict(ns) for ns in data.get("node_states", [])
        ]
        return cls(
            workflow_id=data.get("workflow_id", "default"),
            workflow_name=data.get("workflow_name", "log_analysis_pipeline"),
            status=data.get("status", WorkflowStatus.IDLE.name),
            current_batch=data.get("current_batch", 0),
            total_batches=data.get("total_batches", 0),
            start_time=data.get("start_time"),
            end_time=data.get("end_time"),
            last_update_time=data.get("last_update_time"),
            total_events_collected=data.get("total_events_collected", 0),
            total_events_processed=data.get("total_events_processed", 0),
            total_errors=data.get("total_errors", 0),
            node_states=node_states,
            config_snapshot=data.get("config_snapshot", {}),
            collection_positions=data.get("collection_positions", {}),
        )

    def update_node_state(
        self,
        node_name: str,
        status: Optional[str] = None,
        processed_count: Optional[int] = None,
        error_count: Optional[int] = None,
        consecutive_errors: Optional[int] = None,
        last_error: Optional[str] = None,
    ) -> None:
        """更新节点状态

        Args:
            node_name: 节点名称
            status: 状态
            processed_count: 已处理数量
            error_count: 错误数量
            consecutive_errors: 连续错误次数
            last_error: 最后错误信息
        """
        # 查找现有节点状态
        node_info = next((ns for ns in self.node_states if ns.name == node_name), None)

        if node_info is None:
            # 创建新节点状态
            node_info = NodeExecutionInfo(name=node_name)
            self.node_states.append(node_info)

        # 更新字段
        if status is not None:
            node_info.status = status
        if processed_count is not None:
            node_info.processed_count = processed_count
        if error_count is not None:
            node_info.error_count = error_count
        if consecutive_errors is not None:
            node_info.consecutive_errors = consecutive_errors
        if last_error is not None:
            node_info.last_error = last_error

        # 更新最后执行时间
        node_info.last_execution_time = datetime.now().isoformat()

    def get_node_state(self, node_name: str) -> Optional[NodeExecutionInfo]:
        """获取节点状态

        Args:
            node_name: 节点名称

        Returns:
            节点执行信息，不存在则返回 None
        """
        return next((ns for ns in self.node_states if ns.name == node_name), None)

    def reset_statistics(self) -> None:
        """重置统计信息"""
        self.current_batch = 0
        self.total_batches = 0
        self.total_events_collected = 0
        self.total_events_processed = 0
        self.total_errors = 0

        for node_info in self.node_states:
            node_info.processed_count = 0
            node_info.error_count = 0
            node_info.consecutive_errors = 0
            node_info.last_error = None
            node_info.status = "idle"

    def mark_running(self) -> None:
        """标记为运行中"""
        self.status = WorkflowStatus.RUNNING.name
        if self.start_time is None:
            self.start_time = datetime.now().isoformat()
        self.last_update_time = datetime.now().isoformat()

    def mark_paused(self) -> None:
        """标记为暂停"""
        self.status = WorkflowStatus.PAUSED.name
        self.last_update_time = datetime.now().isoformat()

    def mark_stopped(self) -> None:
        """标记为停止"""
        self.status = WorkflowStatus.STOPPED.name
        self.end_time = datetime.now().isoformat()
        self.last_update_time = datetime.now().isoformat()

    def mark_idle(self) -> None:
        """标记为空闲"""
        self.status = WorkflowStatus.IDLE.name
        self.last_update_time = datetime.now().isoformat()

    def mark_error(self) -> None:
        """标记为错误"""
        self.status = WorkflowStatus.ERROR.name
        self.last_update_time = datetime.now().isoformat()

    @property
    def is_running(self) -> bool:
        """是否正在运行"""
        return self.status == WorkflowStatus.RUNNING.name

    @property
    def is_paused(self) -> bool:
        """是否已暂停"""
        return self.status == WorkflowStatus.PAUSED.name

    @property
    def is_idle(self) -> bool:
        """是否空闲"""
        return self.status == WorkflowStatus.IDLE.name

    @property
    def duration_seconds(self) -> Optional[int]:
        """获取运行时长（秒）"""
        if self.start_time and self.end_time:
            start = datetime.fromisoformat(self.start_time)
            end = datetime.fromisoformat(self.end_time)
            return int((end - start).total_seconds())
        elif self.start_time and self.is_running:
            start = datetime.fromisoformat(self.start_time)
            return int((datetime.now() - start).total_seconds())
        return None


# 导出所有公共类
__all__ = [
    "WorkflowStatus",
    "NodeExecutionInfo",
    "WorkflowState",
]
