# -*- coding: utf-8 -*-
"""工作流流水线

定义顺序执行节点的工作流流水线。
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from typing import Any, Dict, List, Optional

from .nodes.base import (
    WorkflowNode,
    NodeResult,
    NodeStatus,
    NodeContext,
)
from ..models.log_event import LogEvent
from ..agent.app_logger import get_logger


class PipelineStatus(Enum):
    """流水线状态枚举"""
    IDLE = auto()       # 空闲
    RUNNING = auto()    # 运行中
    PAUSED = auto()     # 已暂停
    COMPLETED = auto()  # 已完成
    ERROR = auto()      # 错误
    STOPPED = auto()    # 已停止


@dataclass
class PipelineResult:
    """流水线执行结果"""

    success: bool                    # 是否成功
    total_processed: int = 0         # 总处理数量
    total_errors: int = 0            # 总错误数量
    total_skipped: int = 0           # 总跳过数量
    nodes_executed: int = 0          # 执行的节点数
    nodes_skipped: int = 0           # 跳过的节点数
    duration_ms: Optional[int] = None  # 执行时长（毫秒）
    message: str = ""                # 结果消息
    node_results: Dict[str, NodeResult] = field(default_factory=dict)  # 各节点结果

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "success": self.success,
            "total_processed": self.total_processed,
            "total_errors": self.total_errors,
            "total_skipped": self.total_skipped,
            "nodes_executed": self.nodes_executed,
            "nodes_skipped": self.nodes_skipped,
            "duration_ms": self.duration_ms,
            "message": self.message,
            "node_results": {
                name: result.to_dict()
                for name, result in self.node_results.items()
            },
        }


@dataclass
class PipelineStatistics:
    """流水线统计信息"""

    total_batches: int = 0           # 总批次数
    total_events_processed: int = 0  # 总处理事件数
    total_errors: int = 0            # 总错误数
    total_duration_ms: int = 0       # 总执行时长（毫秒）
    node_statistics: Dict[str, Dict[str, int]] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "total_batches": self.total_batches,
            "total_events_processed": self.total_events_processed,
            "total_errors": self.total_errors,
            "total_duration_ms": self.total_duration_ms,
            "node_statistics": self.node_statistics,
        }


class Pipeline:
    """工作流流水线

    按顺序执行一组工作流节点。
    节点按添加顺序依次执行，前一个节点的输出传递给下一个节点。
    """

    def __init__(self, name: str, config: Optional[Dict[str, Any]] = None):
        """初始化流水线

        Args:
            name: 流水线名称
            config: 流水线配置
        """
        self.name = name
        self._config = config or {}
        self._nodes: List[WorkflowNode] = []
        self._status = PipelineStatus.IDLE
        self._paused = False

        # 统计信息
        self._stats = PipelineStatistics()

        # 执行选项
        self._stop_on_error = self._config.get("stop_on_error", False)
        self._skip_disabled = self._config.get("skip_disabled", True)
        self._continue_on_node_error = self._config.get("continue_on_node_error", True)

        self._logger = get_logger()

    @property
    def status(self) -> PipelineStatus:
        """获取流水线状态"""
        return self._status

    @property
    def nodes(self) -> List[WorkflowNode]:
        """获取节点列表（只读）"""
        return self._nodes.copy()

    @property
    def node_count(self) -> int:
        """获取节点数量"""
        return len(self._nodes)

    @property
    def statistics(self) -> PipelineStatistics:
        """获取统计信息"""
        return self._stats

    @property
    def paused(self) -> bool:
        """是否暂停"""
        return self._paused

    def add_node(self, node: WorkflowNode) -> "Pipeline":
        """添加节点到流水线

        Args:
            node: 工作流节点

        Returns:
            self，支持链式调用
        """
        if not isinstance(node, WorkflowNode):
            raise TypeError(f"节点必须是 WorkflowNode 类型，收到: {type(node)}")

        # 检查节点名称是否重复
        existing_names = [n.name for n in self._nodes]
        if node.name in existing_names:
            raise ValueError(f"节点名称 '{node.name}' 已存在")

        self._nodes.append(node)
        self._logger.debug(
            f"添加节点到流水线 | pipeline={self.name}, node={node.name}",
            "Pipeline"
        )
        return self

    def remove_node(self, node_name: str) -> bool:
        """移除节点

        Args:
            node_name: 节点名称

        Returns:
            是否成功移除
        """
        for i, node in enumerate(self._nodes):
            if node.name == node_name:
                self._nodes.pop(i)
                self._logger.debug(
                    f"移除节点 | pipeline={self.name}, node={node_name}",
                    "Pipeline"
                )
                return True
        return False

    def get_node(self, node_name: str) -> Optional[WorkflowNode]:
        """获取节点

        Args:
            node_name: 节点名称

        Returns:
            节点对象，不存在返回 None
        """
        for node in self._nodes:
            if node.name == node_name:
                return node
        return None

    def clear_nodes(self) -> None:
        """清空所有节点"""
        self._nodes.clear()
        self._logger.debug(f"清空流水线节点 | pipeline={self.name}", "Pipeline")

    def pause(self) -> None:
        """暂停流水线"""
        self._paused = True
        for node in self._nodes:
            node.pause()
        if self._status == PipelineStatus.RUNNING:
            self._status = PipelineStatus.PAUSED

    def resume(self) -> None:
        """恢复流水线"""
        self._paused = False
        for node in self._nodes:
            node.resume()
        if self._status == PipelineStatus.PAUSED:
            self._status = PipelineStatus.RUNNING

    def stop(self) -> None:
        """停止流水线"""
        self._paused = True
        for node in self._nodes:
            node.pause()
        self._status = PipelineStatus.STOPPED

    def reset(self) -> None:
        """重置流水线状态"""
        self._status = PipelineStatus.IDLE
        self._paused = False
        for node in self._nodes:
            node.reset()

    def execute(self, events: List[LogEvent]) -> PipelineResult:
        """执行流水线

        按顺序执行所有节点，传递事件数据。

        Args:
            events: 待处理的事件列表

        Returns:
            流水线执行结果
        """
        start_time = datetime.now()
        node_results: Dict[str, NodeResult] = {}

        # 初始化结果
        result = PipelineResult(success=True)
        current_events = events
        total_processed = 0
        total_errors = 0
        total_skipped = 0
        nodes_executed = 0
        nodes_skipped = 0

        # 检查是否可执行
        if self._paused:
            return PipelineResult(
                success=False,
                message="流水线已暂停"
            )

        self._status = PipelineStatus.RUNNING

        try:
            # 遍历执行每个节点
            for node in self._nodes:
                # 检查是否启用
                if not node.enabled:
                    if self._skip_disabled:
                        nodes_skipped += 1
                        self._logger.debug(
                            f"跳过禁用节点 | node={node.name}",
                            "Pipeline"
                        )
                        continue
                    else:
                        # 不跳过禁用节点，视为错误
                        result.success = False
                        result.message = f"节点 '{node.name}' 未启用"
                        break

                # 检查是否可以执行
                if not node.can_execute():
                    nodes_skipped += 1
                    self._logger.debug(
                        f"跳过不可执行节点 | node={node.name}, status={node.status}",
                        "Pipeline"
                    )
                    continue

                # 执行节点
                self._logger.debug(
                    f"执行节点 | node={node.name}, events={len(current_events)}",
                    "Pipeline"
                )

                node_result = node.process(current_events)
                node_results[node.name] = node_result

                # 更新统计
                nodes_executed += 1
                total_processed += node_result.processed
                total_errors += node_result.errors
                total_skipped += node_result.skipped

                # 检查节点执行结果
                if not node_result.success:
                    if self._stop_on_error or not self._continue_on_node_error:
                        result.success = False
                        result.message = f"节点 '{node.name}' 执行失败: {node_result.message}"
                        self._logger.warning(
                            f"节点执行失败，停止流水线 | node={node.name}, error={node_result.message}",
                            "Pipeline"
                        )
                        break
                    else:
                        self._logger.warning(
                            f"节点执行失败，继续执行 | node={node.name}, error={node_result.message}",
                            "Pipeline"
                        )

                # 更新当前事件（这里保持原样，因为节点通过上下文共享数据）
                # 如果有节点修改了事件，可以从 node_result.data 中获取

            # 完成执行
            end_time = datetime.now()
            duration_ms = int((end_time - start_time).total_seconds() * 1000)

            result.total_processed = total_processed
            result.total_errors = total_errors
            result.total_skipped = total_skipped
            result.nodes_executed = nodes_executed
            result.nodes_skipped = nodes_skipped
            result.duration_ms = duration_ms
            result.node_results = node_results

            if result.success:
                self._status = PipelineStatus.COMPLETED
                result.message = f"流水线执行成功，处理了 {total_processed} 个事件"
            else:
                self._status = PipelineStatus.ERROR

            # 更新统计
            self._stats.total_batches += 1
            self._stats.total_events_processed += total_processed
            self._stats.total_errors += total_errors
            self._stats.total_duration_ms += duration_ms

            # 更新节点统计
            for node in self._nodes:
                self._stats.node_statistics[node.name] = node.statistics

            self._logger.info(
                f"流水线执行完成 | pipeline={self.name}, "
                f"processed={total_processed}, errors={total_errors}, "
                f"nodes_executed={nodes_executed}, duration_ms={duration_ms}",
                "Pipeline"
            )

            return result

        except Exception as e:
            # 异常处理
            self._status = PipelineStatus.ERROR
            self._logger.error(
                f"流水线执行异常 | pipeline={self.name}, error={e}",
                "Pipeline",
                exc=e
            )
            return PipelineResult(
                success=False,
                message=f"流水线执行异常: {str(e)}",
                duration_ms=int((datetime.now() - start_time).total_seconds() * 1000),
                node_results=node_results,
            )

    def get_enabled_nodes(self) -> List[WorkflowNode]:
        """获取所有启用的节点

        Returns:
            启用的节点列表
        """
        return [node for node in self._nodes if node.enabled]

    def get_disabled_nodes(self) -> List[WorkflowNode]:
        """获取所有禁用的节点

        Returns:
            禁用的节点列表
        """
        return [node for node in self._nodes if not node.enabled]

    def enable_node(self, node_name: str) -> bool:
        """启用节点

        Args:
            node_name: 节点名称

        Returns:
            是否成功
        """
        node = self.get_node(node_name)
        if node:
            node.enable()
            return True
        return False

    def disable_node(self, node_name: str) -> bool:
        """禁用节点

        Args:
            node_name: 节点名称

        Returns:
            是否成功
        """
        node = self.get_node(node_name)
        if node:
            node.disable()
            return True
        return False

    def reset_statistics(self) -> None:
        """重置统计信息"""
        self._stats = PipelineStatistics()

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "name": self.name,
            "status": self._status.name,
            "paused": self._paused,
            "node_count": self.node_count,
            "nodes": [node.name for node in self._nodes],
            "enabled_nodes": [node.name for node in self.get_enabled_nodes()],
            "statistics": self._stats.to_dict(),
            "config": {
                "stop_on_error": self._stop_on_error,
                "skip_disabled": self._skip_disabled,
                "continue_on_node_error": self._continue_on_node_error,
            },
        }


# 导出
__all__ = [
    "PipelineStatus",
    "PipelineResult",
    "PipelineStatistics",
    "Pipeline",
]
