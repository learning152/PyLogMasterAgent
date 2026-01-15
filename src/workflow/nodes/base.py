# -*- coding: utf-8 -*-
"""工作流节点基类

定义工作流节点的抽象接口和执行上下文。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from typing import Any, Dict, List, Optional

from ...models.log_event import LogEvent


class NodeStatus(Enum):
    """节点状态枚举"""
    IDLE = auto()       # 空闲
    RUNNING = auto()    # 运行中
    COMPLETED = auto()  # 已完成
    ERROR = auto()      # 错误
    DISABLED = auto()   # 已禁用
    PAUSED = auto()     # 已暂停


@dataclass
class NodeContext:
    """节点执行上下文

    在节点执行过程中传递的状态和数据。
    """

    # 执行统计
    processed_count: int = 0          # 已处理数量
    error_count: int = 0              # 错误数量
    skipped_count: int = 0            # 跳过数量

    # 时间追踪
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None

    # 共享数据 - 节点间传递的数据
    shared_data: Dict[str, Any] = field(default_factory=dict)

    # 节点配置
    config: Dict[str, Any] = field(default_factory=dict)

    # 批次信息
    batch_number: int = 0             # 当前批次号
    total_batches: int = 0            # 总批次数

    @property
    def duration_ms(self) -> Optional[int]:
        """获取执行时长（毫秒）"""
        if self.start_time and self.end_time:
            delta = self.end_time - self.start_time
            return int(delta.total_seconds() * 1000)
        return None

    @property
    def is_running(self) -> bool:
        """是否正在运行"""
        return self.start_time is not None and self.end_time is None

    def start(self) -> None:
        """开始执行"""
        self.start_time = datetime.now()

    def complete(self) -> None:
        """完成执行"""
        self.end_time = datetime.now()

    def reset(self) -> None:
        """重置上下文"""
        self.processed_count = 0
        self.error_count = 0
        self.skipped_count = 0
        self.start_time = None
        self.end_time = None
        self.batch_number = 0

    def get_shared(self, key: str, default: Any = None) -> Any:
        """获取共享数据"""
        return self.shared_data.get(key, default)

    def set_shared(self, key: str, value: Any) -> None:
        """设置共享数据"""
        self.shared_data[key] = value

    def get_config(self, key: str, default: Any = None) -> Any:
        """获取配置项"""
        return self.config.get(key, default)

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "processed_count": self.processed_count,
            "error_count": self.error_count,
            "skipped_count": self.skipped_count,
            "start_time": self.start_time.isoformat() if self.start_time else None,
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "duration_ms": self.duration_ms,
            "batch_number": self.batch_number,
            "total_batches": self.total_batches,
        }


@dataclass
class NodeResult:
    """节点执行结果"""

    success: bool                    # 是否成功
    processed: int = 0               # 处理数量
    errors: int = 0                  # 错误数量
    skipped: int = 0                 # 跳过数量
    message: str = ""                # 结果消息
    data: Dict[str, Any] = field(default_factory=dict)  # 额外数据

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "success": self.success,
            "processed": self.processed,
            "errors": self.errors,
            "skipped": self.skipped,
            "message": self.message,
            "data": self.data,
        }


class WorkflowNode(ABC):
    """工作流节点抽象基类

    定义工作流节点的通用接口和行为。
    注意：继承 QObject 时可能与 QThread 元类冲突，因此使用普通抽象基类。
    """

    # 类变量：最大连续错误次数
    DEFAULT_MAX_ERRORS = 3

    def __init__(self, name: str, config: Optional[Dict[str, Any]] = None):
        """初始化节点

        Args:
            name: 节点名称
            config: 节点配置
        """
        self.name = name
        self._config = config or {}
        self._status = NodeStatus.IDLE
        self._enabled = True
        self._paused = False

        # 错误处理
        self._error_count = 0
        self._consecutive_errors = 0
        self._max_errors = self._config.get("max_errors", self.DEFAULT_MAX_ERRORS)
        self._last_error: Optional[Exception] = None

        # 执行统计
        self._total_processed = 0
        self._total_errors = 0

        # 上下文
        self._context = NodeContext(config=self._config)

    @property
    def status(self) -> NodeStatus:
        """获取节点状态"""
        return self._status

    @property
    def enabled(self) -> bool:
        """是否启用"""
        return self._enabled

    @property
    def paused(self) -> bool:
        """是否暂停"""
        return self._paused

    @property
    def error_count(self) -> int:
        """获取累计错误次数"""
        return self._error_count

    @property
    def consecutive_errors(self) -> int:
        """获取连续错误次数"""
        return self._consecutive_errors

    @property
    def last_error(self) -> Optional[Exception]:
        """获取最后一次错误"""
        return self._last_error

    @property
    def context(self) -> NodeContext:
        """获取执行上下文"""
        return self._context

    @property
    def statistics(self) -> Dict[str, int]:
        """获取统计信息"""
        return {
            "total_processed": self._total_processed,
            "total_errors": self._total_errors,
            "error_count": self._error_count,
            "consecutive_errors": self._consecutive_errors,
        }

    def enable(self) -> None:
        """启用节点"""
        self._enabled = True
        if self._status == NodeStatus.DISABLED:
            self._status = NodeStatus.IDLE

    def disable(self) -> None:
        """禁用节点"""
        self._enabled = False
        self._status = NodeStatus.DISABLED

    def pause(self) -> None:
        """暂停节点"""
        self._paused = True
        if self._status == NodeStatus.RUNNING:
            self._status = NodeStatus.PAUSED

    def resume(self) -> None:
        """恢复节点"""
        self._paused = False
        if self._status == NodeStatus.PAUSED:
            self._status = NodeStatus.RUNNING

    def reset(self) -> None:
        """重置节点状态"""
        self._status = NodeStatus.IDLE
        self._error_count = 0
        self._consecutive_errors = 0
        self._last_error = None
        self._context.reset()

    def can_execute(self) -> bool:
        """检查是否可以执行

        Returns:
            是否可以执行。节点必须启用、未暂停、且连续错误未超过阈值
        """
        if not self._enabled:
            return False

        if self._paused:
            return False

        if self._consecutive_errors >= self._max_errors:
            return False

        return True

    def on_error(self, error: Exception) -> None:
        """错误处理

        Args:
            error: 发生的错误
        """
        self._error_count += 1
        self._consecutive_errors += 1
        self._last_error = error
        self._total_errors += 1

        # 如果连续错误超过阈值，自动禁用节点
        if self._consecutive_errors >= self._max_errors:
            self.disable()

    def on_success(self) -> None:
        """成功处理后的回调"""
        self._consecutive_errors = 0  # 重置连续错误计数

    @abstractmethod
    def execute(self, events: List[LogEvent]) -> NodeResult:
        """执行节点处理逻辑

        Args:
            events: 待处理的事件列表

        Returns:
            处理结果
        """
        raise NotImplementedError("子类必须实现execute方法")

    def process(self, events: List[LogEvent]) -> NodeResult:
        """处理事件（包装方法，包含状态管理和错误处理）

        Args:
            events: 待处理的事件列表

        Returns:
            处理结果
        """
        # 检查是否可执行
        if not self.can_execute():
            return NodeResult(
                success=False,
                message=f"节点 {self.name} 无法执行: 启用={self._enabled}, 暂停={self._paused}"
            )

        # 更新状态
        self._status = NodeStatus.RUNNING
        self._context.start()

        try:
            # 执行具体逻辑
            result = self.execute(events)

            # 更新统计
            self._total_processed += result.processed

            if result.success:
                self._status = NodeStatus.COMPLETED
                self._context.processed_count += result.processed
                self._context.error_count += result.errors
                self.on_success()
            else:
                self._status = NodeStatus.ERROR
                self._context.error_count += result.errors
                # 非异常错误，降低严重性
                self._consecutive_errors = min(self._consecutive_errors + 1, self._max_errors - 1)

            self._context.complete()
            return result

        except Exception as e:
            # 异常处理
            self.on_error(e)
            self._status = NodeStatus.ERROR
            self._context.complete()

            return NodeResult(
                success=False,
                message=f"节点 {self.name} 执行异常: {str(e)}",
                errors=1,
            )

        finally:
            # 恢复空闲状态（如果未被禁用）
            if self._status not in (NodeStatus.DISABLED, NodeStatus.ERROR, NodeStatus.PAUSED):
                self._status = NodeStatus.IDLE


class CollectorNode(WorkflowNode):
    """采集节点基类

    专门用于日志采集的节点。
    """

    def __init__(self, name: str, config: Optional[Dict[str, Any]] = None):
        super().__init__(name, config)
        self._sources: List[str] = config.get("sources", ["Application"]) if config else ["Application"]
        self._current_source_index = 0

    @property
    def current_source(self) -> str:
        """获取当前日志源"""
        if 0 <= self._current_source_index < len(self._sources):
            return self._sources[self._current_source_index]
        return self._sources[0] if self._sources else ""

    def switch_source(self) -> Optional[str]:
        """切换到下一个日志源

        Returns:
            切换后的日志源，如果没有更多源则返回 None
        """
        if not self._sources:
            return None

        self._current_source_index = (self._current_source_index + 1) % len(self._sources)
        return self.current_source

    def reset_source_index(self) -> None:
        """重置日志源索引"""
        self._current_source_index = 0

    @abstractmethod
    def collect(self, batch_size: int) -> List[LogEvent]:
        """采集一批日志事件

        Args:
            batch_size: 批次大小

        Returns:
            采集到的事件列表
        """
        raise NotImplementedError("子类必须实现collect方法")

    def execute(self, events: List[LogEvent]) -> NodeResult:
        """采集节点不使用此方法"""
        return NodeResult(success=False, message="采集节点应使用 collect() 方法")


class ProcessorNode(WorkflowNode):
    """处理节点基类

    用于处理事件的节点，如分析、规则评估等。
    """

    def __init__(self, name: str, config: Optional[Dict[str, Any]] = None):
        super().__init__(name, config)
        # 处理节点特有的配置
        self._batch_timeout = self._config.get("batch_timeout", 30)  # 批次处理超时（秒）

    @abstractmethod
    def process_batch(self, events: List[LogEvent]) -> NodeResult:
        """处理一批事件

        Args:
            events: 待处理的事件列表

        Returns:
            处理结果
        """
        raise NotImplementedError("子类必须实现process_batch方法")

    def execute(self, events: List[LogEvent]) -> NodeResult:
        """执行处理"""
        return self.process_batch(events)


# 导出所有公共类
__all__ = [
    "NodeStatus",
    "NodeContext",
    "NodeResult",
    "WorkflowNode",
    "CollectorNode",
    "ProcessorNode",
]
