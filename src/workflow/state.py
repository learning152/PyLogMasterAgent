# -*- coding: utf-8 -*-
"""工作流状态管理器

提供工作流状态的内存管理和持久化功能。
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ..models.workflow_state import WorkflowState, WorkflowStatus, NodeExecutionInfo
from ..repository.workflow_state_repository import WorkflowStateRepository
from ..agent.app_logger import get_logger


class StateChangeType(Enum):
    """状态变更类型"""
    STATUS_CHANGED = auto()      # 状态改变
    BATCH_PROGRESS = auto()      # 批次进度
    NODE_STATE = auto()          # 节点状态
    ERROR_OCCURRED = auto()      # 发生错误
    STATISTICS_UPDATE = auto()   # 统计更新


@dataclass
class StateChangeEvent:
    """状态变更事件"""
    event_type: StateChangeType
    workflow_id: str
    old_value: Any = None
    new_value: Any = None
    timestamp: datetime = field(default_factory=datetime.now)
    metadata: Dict[str, Any] = field(default_factory=dict)


class StateManager:
    """工作流状态管理器

    负责工作流状态的内存管理、持久化和变更通知。
    """

    def __init__(
        self,
        workflow_id: str = "default",
        workflow_name: str = "log_analysis_pipeline",
        db_path: Optional[Path] = None,
        auto_persist: bool = True,
    ):
        """初始化状态管理器

        Args:
            workflow_id: 工作流ID
            workflow_name: 工作流名称
            db_path: 数据库路径，默认使用 data/workflow_states.db
            auto_persist: 是否自动持久化状态变更
        """
        self.workflow_id = workflow_id
        self.workflow_name = workflow_name
        self._auto_persist = auto_persist

        # 数据库路径
        if db_path is None:
            db_path = Path("data/workflow_states.db")
        self._db_path = Path(db_path)

        # 初始化日志器
        self._logger = get_logger()

        # 初始化仓库
        self._repository = WorkflowStateRepository(self._db_path)

        # 当前状态（内存中的）
        self._state = self._load_or_create_state()

        # 变更监听器
        self._listeners: List[Callable[[StateChangeEvent], None]] = []

        self._logger.info(
            f"StateManager初始化完成 | workflow_id={workflow_id}",
            "StateManager"
        )

    @property
    def state(self) -> WorkflowState:
        """获取当前状态"""
        return self._state

    @property
    def status(self) -> WorkflowStatus:
        """获取当前工作流状态"""
        return WorkflowStatus[self._state.status]

    @property
    def current_batch(self) -> int:
        """获取当前批次号"""
        return self._state.current_batch

    @property
    def total_batches(self) -> int:
        """获取总批次数"""
        return self._state.total_batches

    @property
    def is_running(self) -> bool:
        """是否正在运行"""
        return self._state.is_running

    @property
    def is_paused(self) -> bool:
        """是否已暂停"""
        return self._state.is_paused

    @property
    def is_idle(self) -> bool:
        """是否空闲"""
        return self._state.is_idle

    def add_listener(self, listener: Callable[[StateChangeEvent], None]) -> None:
        """添加状态变更监听器

        Args:
            listener: 监听器函数，接收 StateChangeEvent 参数
        """
        if listener not in self._listeners:
            self._listeners.append(listener)

    def remove_listener(self, listener: Callable[[StateChangeEvent], None]) -> None:
        """移除状态变更监听器

        Args:
            listener: 监听器函数
        """
        if listener in self._listeners:
            self._listeners.remove(listener)

    def _notify(self, event: StateChangeEvent) -> None:
        """通知所有监听器"""
        for listener in self._listeners:
            try:
                listener(event)
            except Exception as e:
                self._logger.warning(
                    f"监听器执行失败 | error={e}",
                    "StateManager"
                )

    def _load_or_create_state(self) -> WorkflowState:
        """加载或创建状态"""
        state = self._repository.load_state(self.workflow_id)

        if state is None:
            # 创建新状态
            state = WorkflowState(
                workflow_id=self.workflow_id,
                workflow_name=self.workflow_name,
                status=WorkflowStatus.IDLE.name,
            )
            self._logger.info(
                f"创建新的工作流状态 | workflow_id={self.workflow_id}",
                "StateManager"
            )
        else:
            self._logger.info(
                f"加载工作流状态 | workflow_id={self.workflow_id}, status={state.status}",
                "StateManager"
            )

        return state

    def set_status(self, status: WorkflowStatus, persist: bool = None) -> bool:
        """设置工作流状态

        Args:
            status: 新状态
            persist: 是否持久化，默认使用 auto_persist 配置

        Returns:
            是否成功
        """
        old_status = self._state.status
        if old_status == status.name:
            return True  # 状态未改变

        # 更新状态
        if status == WorkflowStatus.RUNNING:
            self._state.mark_running()
        elif status == WorkflowStatus.PAUSED:
            self._state.mark_paused()
        elif status == WorkflowStatus.STOPPED:
            self._state.mark_stopped()
        elif status == WorkflowStatus.IDLE:
            self._state.mark_idle()
        elif status == WorkflowStatus.ERROR:
            self._state.mark_error()
        elif status == WorkflowStatus.COMPLETED:
            self._state.status = status.name
            self._state.last_update_time = datetime.now().isoformat()
            if self._state.start_time:
                self._state.end_time = datetime.now().isoformat()
        else:
            self._state.status = status.name
            self._state.last_update_time = datetime.now().isoformat()

        # 持久化
        if persist is None:
            persist = self._auto_persist

        if persist:
            if not self._persist():
                return False

        # 通知
        self._notify(StateChangeEvent(
            event_type=StateChangeType.STATUS_CHANGED,
            workflow_id=self.workflow_id,
            old_value=old_status,
            new_value=status.name,
        ))

        self._logger.info(
            f"工作流状态变更 | workflow_id={self.workflow_id}, {old_status} -> {status.name}",
            "StateManager"
        )

        return True

    def update_batch_progress(
        self,
        current_batch: int,
        total_batches: Optional[int] = None,
        events_collected: Optional[int] = None,
        events_processed: Optional[int] = None,
        persist: bool = None,
    ) -> bool:
        """更新批次进度

        Args:
            current_batch: 当前批次号
            total_batches: 总批次数
            events_collected: 总采集事件数
            events_processed: 总处理事件数
            persist: 是否持久化

        Returns:
            是否成功
        """
        old_batch = self._state.current_batch

        self._state.current_batch = current_batch
        if total_batches is not None:
            self._state.total_batches = total_batches
        if events_collected is not None:
            self._state.total_events_collected = events_collected
        if events_processed is not None:
            self._state.total_events_processed = events_processed

        self._state.last_update_time = datetime.now().isoformat()

        # 持久化
        if persist is None:
            persist = self._auto_persist

        if persist:
            if not self._repository.update_batch_progress(
                self.workflow_id,
                current_batch,
                events_collected or self._state.total_events_collected,
                events_processed or self._state.total_events_processed,
            ):
                return False

        # 通知
        self._notify(StateChangeEvent(
            event_type=StateChangeType.BATCH_PROGRESS,
            workflow_id=self.workflow_id,
            old_value=old_batch,
            new_value=current_batch,
            metadata={
                "total_batches": self._state.total_batches,
                "events_collected": self._state.total_events_collected,
                "events_processed": self._state.total_events_processed,
            },
        ))

        return True

    def update_node_state(
        self,
        node_name: str,
        status: Optional[str] = None,
        processed_count: Optional[int] = None,
        error_count: Optional[int] = None,
        consecutive_errors: Optional[int] = None,
        last_error: Optional[str] = None,
        persist: bool = None,
    ) -> bool:
        """更新节点状态

        Args:
            node_name: 节点名称
            status: 节点状态
            processed_count: 已处理数量
            error_count: 错误数量
            consecutive_errors: 连续错误次数
            last_error: 最后错误信息
            persist: 是否持久化

        Returns:
            是否成功
        """
        # 获取旧状态
        old_state = self._state.get_node_state(node_name)

        self._state.update_node_state(
            node_name=node_name,
            status=status,
            processed_count=processed_count,
            error_count=error_count,
            consecutive_errors=consecutive_errors,
            last_error=last_error,
        )

        # 持久化
        if persist is None:
            persist = self._auto_persist

        if persist:
            # 先确保状态已保存（如果数据库中没有记录）
            if self._repository.load_state(self.workflow_id) is None:
                if not self._persist():
                    return False

            if not self._repository.update_node_state(
                self.workflow_id,
                node_name,
                status or (old_state.status if old_state else "idle"),
                processed_count or 0,
                error_count or 0,
                consecutive_errors or 0,
                last_error,
            ):
                return False

        # 通知
        new_state = self._state.get_node_state(node_name)
        self._notify(StateChangeEvent(
            event_type=StateChangeType.NODE_STATE,
            workflow_id=self.workflow_id,
            metadata={
                "node_name": node_name,
                "old_state": old_state.to_dict() if old_state else None,
                "new_state": new_state.to_dict() if new_state else None,
            },
        ))

        return True

    def increment_error(self, persist: bool = None) -> bool:
        """增加错误计数

        Args:
            persist: 是否持久化

        Returns:
            是否成功
        """
        self._state.total_errors += 1
        self._state.last_update_time = datetime.now().isoformat()

        if persist is None:
            persist = self._auto_persist

        if persist:
            if not self._repository.increment_error_count(self.workflow_id):
                return False

        # 通知
        self._notify(StateChangeEvent(
            event_type=StateChangeType.ERROR_OCCURRED,
            workflow_id=self.workflow_id,
            new_value=self._state.total_errors,
        ))

        return True

    def save_collection_position(
        self,
        channel: str,
        record_id: int,
        record_number: int,
        record_count: int = 0,
        persist: bool = None,
    ) -> bool:
        """保存采集位置

        Args:
            channel: 日志通道
            record_id: 记录ID
            record_number: 记录编号
            record_count: 记录数量
            persist: 是否持久化

        Returns:
            是否成功
        """
        # 内存中更新
        self._state.collection_positions[channel] = {
            "record_id": record_id,
            "record_number": record_number,
            "record_count": record_count,
        }

        if persist is None:
            persist = self._auto_persist

        if persist:
            # 先确保状态已保存
            if self._repository.load_state(self.workflow_id) is None:
                if not self._persist():
                    return False

            return self._repository.save_collection_position(
                self.workflow_id,
                channel,
                record_id,
                record_number,
                record_count,
            )

        return True

    def get_collection_position(self, channel: str) -> Optional[Dict[str, int]]:
        """获取采集位置

        Args:
            channel: 日志通道

        Returns:
            采集位置信息
        """
        return self._state.collection_positions.get(channel)

    def get_node_state(self, node_name: str) -> Optional[NodeExecutionInfo]:
        """获取节点状态

        Args:
            node_name: 节点名称

        Returns:
            节点执行信息
        """
        return self._state.get_node_state(node_name)

    def reset(self, persist: bool = None) -> bool:
        """重置状态

        Args:
            persist: 是否持久化

        Returns:
            是否成功
        """
        old_status = self._state.status

        self._state.reset_statistics()
        self._state.status = WorkflowStatus.IDLE.name
        self._state.start_time = None
        self._state.end_time = None
        self._state.last_update_time = datetime.now().isoformat()

        if persist is None:
            persist = self._auto_persist

        if persist:
            return self._persist()

        # 通知
        self._notify(StateChangeEvent(
            event_type=StateChangeType.STATUS_CHANGED,
            workflow_id=self.workflow_id,
            old_value=old_status,
            new_value=WorkflowStatus.IDLE.name,
        ))

        return True

    def _persist(self) -> bool:
        """持久化当前状态到数据库"""
        return self._repository.save_state(self._state)

    def save(self) -> bool:
        """保存当前状态"""
        return self._persist()

    def reload(self) -> bool:
        """从数据库重新加载状态"""
        state = self._repository.load_state(self.workflow_id)
        if state:
            self._state = state
            return True
        return False

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "workflow_id": self.workflow_id,
            "workflow_name": self.workflow_name,
            "state": self._state.to_dict(),
            "auto_persist": self._auto_persist,
        }


# 导出
__all__ = [
    "StateChangeType",
    "StateChangeEvent",
    "StateManager",
]
