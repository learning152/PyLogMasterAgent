# -*- coding: utf-8 -*-
"""批量存储控制器

批量收集和保存分析结果，支持重试机制和指数退避。
"""

import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from typing import Any, Dict, List, Optional

from PyQt5.QtCore import QMutex, QMutexLocker

from ...models.analysis import AnalysisResult
from ...models.log_event import LogEvent
from ...agent.app_logger import get_logger


class FlushTrigger(Enum):
    """刷新触发器

    定义何时刷新待保存的结果到存储。
    """
    BATCH_COUNT = auto()  # 达到批次数量时触发
    FORCE = auto()        # 强制刷新
    SHUTDOWN = auto()     # 关闭时刷新


@dataclass
class StorageStats:
    """存储统计信息

    Attributes:
        total_added: 总添加数量
        total_flushed: 总刷新数量
        flush_count: 刷新次数
        retry_count: 重试次数
        last_flush_time: 最后刷新时间
        last_flush_count: 最后刷新的数量
        last_flush_success: 最后刷新是否成功
    """
    total_added: int = 0
    total_flushed: int = 0
    flush_count: int = 0
    retry_count: int = 0
    last_flush_time: Optional[datetime] = None
    last_flush_count: int = 0
    last_flush_success: bool = True
    last_error: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "total_added": self.total_added,
            "total_flushed": self.total_flushed,
            "flush_count": self.flush_count,
            "retry_count": self.retry_count,
            "last_flush_time": self.last_flush_time.isoformat() if self.last_flush_time else None,
            "last_flush_count": self.last_flush_count,
            "last_flush_success": self.last_flush_success,
            "last_error": self.last_error,
        }


class ResultBatchStorage:
    """批量存储控制器

    批量收集分析结果并在达到条件时统一保存，减少存储调用次数。

    Attributes:
        _batch_size: 批次大小（达到此数量时自动刷新）
        _retry_count: 最大重试次数
        _retry_delay: 基础重试延迟（秒）
        _pending_results: 待保存的结果列表
        _pending_events: 待保存的原始事件列表（用于 store_events=True 场景）
        _storage_node: 存储节点
        _stats: 存储统计信息
        _logger: 日志记录器
    """

    DEFAULT_BATCH_SIZE = 10
    DEFAULT_RETRY_COUNT = 3
    DEFAULT_RETRY_DELAY = 1.0

    def __init__(
        self,
        batch_size: int = DEFAULT_BATCH_SIZE,
        retry_count: int = DEFAULT_RETRY_COUNT,
        retry_delay: float = DEFAULT_RETRY_DELAY,
        storage_node: Optional[Any] = None,
    ):
        """初始化批量存储控制器

        Args:
            batch_size: 批次大小（默认10）
            retry_count: 最大重试次数（默认3）
            retry_delay: 基础重试延迟秒数（默认1.0）
            storage_node: 存储节点（ProcessorNode实例）
        """
        self._batch_size = batch_size
        self._retry_count = retry_count
        self._retry_delay = retry_delay
        self._pending_results: List[AnalysisResult] = []
        self._pending_events: List[LogEvent] = []
        self._storage_node = storage_node
        self._stats = StorageStats()
        self._mutex = QMutex()  # 线程锁，保护 _pending_events 和 _pending_results
        self._logger = get_logger()

        self._logger.info(
            f"ResultBatchStorage初始化 | batch_size={batch_size}, "
            f"retry_count={retry_count}, retry_delay={retry_delay}s",
            "ResultBatchStorage"
        )

    @property
    def batch_size(self) -> int:
        """获取批次大小"""
        return self._batch_size

    @property
    def pending_count(self) -> int:
        """获取待保存数量（线程安全）"""
        with QMutexLocker(self._mutex):
            return len(self._pending_results)

    @property
    def statistics(self) -> StorageStats:
        """获取统计信息"""
        return self._stats

    @property
    def is_empty(self) -> bool:
        """是否为空（线程安全）"""
        with QMutexLocker(self._mutex):
            return len(self._pending_results) == 0

    def add_result(
        self,
        result: AnalysisResult,
        trigger: FlushTrigger = FlushTrigger.BATCH_COUNT
    ) -> bool:
        """添加分析结果

        Args:
            result: 分析结果
            trigger: 触发条件（默认BATCH_COUNT）

        Returns:
            是否已刷新到存储（True表示已执行flush）
        """
        # 在锁内添加结果并检查是否需要刷新
        with QMutexLocker(self._mutex):
            self._pending_results.append(result)
            self._stats.total_added += 1

            # 检查是否需要刷新
            should_flush = False
            if trigger == FlushTrigger.BATCH_COUNT:
                should_flush = len(self._pending_results) >= self._batch_size
            elif trigger == FlushTrigger.FORCE:
                should_flush = True
            elif trigger == FlushTrigger.SHUTDOWN:
                should_flush = True

            if not should_flush:
                self._logger.debug(
                    f"添加分析结果 | result_id={result.id}, pending_count={len(self._pending_results)}",
                    "ResultBatchStorage"
                )
                return False

        # 在锁外调用 flush（避免死锁）
        return self.flush()

    def set_batch_events(self, events: List[LogEvent]) -> None:
        """设置当前批次关联的原始事件

        用于 store_events=True 场景，将原始事件与分析结果一起保存。
        使用 QMutex 保护，确保原子操作。

        Args:
            events: 原始事件列表
        """
        with QMutexLocker(self._mutex):
            self._pending_events.clear()
            self._pending_events.extend(events)

        # 日志在锁外记录，避免在持有锁时执行 I/O
        self._logger.info(
            f"设置批次事件 | events={len(events)}, pending_results={len(self._pending_results)}",
            "ResultBatchStorage"
        )

    def flush(self, events: Optional[List[LogEvent]] = None) -> bool:
        """刷新待保存的结果到存储（线程安全）

        Args:
            events: 可选的原始事件列表，用于 store_events=True 场景

        Returns:
            是否成功
        """
        with QMutexLocker(self._mutex):
            if not self._pending_results:
                self._logger.debug("无待保存结果，跳过刷新", "ResultBatchStorage")
                return True

            # 复制待处理的数据（在锁内）
            results_to_save = self._pending_results.copy()
            events_to_save = events if events is not None else self._pending_events.copy()

        # 在锁外执行 I/O 操作
        count = len(results_to_save)
        event_count = len(events_to_save)
        self._logger.info(
            f"开始刷新分析结果 | results={count}, events={event_count}",
            "ResultBatchStorage"
        )

        success = self._save_with_retry(events_to_save, results_to_save)

        if success:
            # 只有成功时才清空原列表
            with QMutexLocker(self._mutex):
                self._pending_results.clear()
                self._pending_events.clear()

            self._stats.total_flushed += count
            self._stats.flush_count += 1
            self._stats.last_flush_count = count
            self._stats.last_flush_time = datetime.now()
            self._stats.last_flush_success = True
            self._stats.last_error = ""

            self._logger.info(
                f"批量保存成功 | results={count}, events={event_count}",
                "ResultBatchStorage"
            )
        else:
            self._stats.last_flush_success = False
            self._logger.error(
                f"批量保存失败 | results={count}",
                "ResultBatchStorage"
            )

        return success

    def _save_with_retry(
        self,
        events: List[LogEvent],
        results: Optional[List[AnalysisResult]] = None
    ) -> bool:
        """带重试的保存

        Args:
            events: 原始事件列表
            results: 分析结果列表（可选，默认使用内部待处理结果）

        Returns:
            是否成功
        """
        if not self._storage_node:
            self._logger.warning(
                "未配置存储节点，无法保存",
                "ResultBatchStorage"
            )
            # 没有存储节点时，视为成功（避免阻塞流程）
            return True

        # 使用传入的结果或待处理结果
        results_to_save = results if results is not None else self._pending_results

        # retry_count=0 时，不尝试任何操作，直接返回 False
        if self._retry_count <= 0:
            return False

        for attempt in range(self._retry_count):
            try:
                # 设置结果到存储节点
                self._storage_node.set_analysis_results(results_to_save)

                # 调用存储，传入原始事件列表
                store_result = self._storage_node.process_batch(events)

                if store_result.success:
                    return True

                # 失败，计算退避时间
                if attempt < self._retry_count - 1:
                    delay = self._exponential_backoff(attempt)
                    self._stats.retry_count += 1
                    self._logger.warning(
                        f"保存失败，{delay}秒后重试 | attempt={attempt + 1}/{self._retry_count}",
                        "ResultBatchStorage"
                    )
                    time.sleep(delay)
                else:
                    # 最后一次尝试失败
                    self._stats.last_error = store_result.message
                    self._logger.error(
                        f"保存失败（重试{self._retry_count}次后） | "
                        f"message={store_result.message}",
                        "ResultBatchStorage"
                    )
                    return False

            except Exception as e:
                self._logger.error(
                    f"保存异常 | attempt={attempt + 1}/{self._retry_count}",
                    "ResultBatchStorage",
                    exc=e
                )
                if attempt == self._retry_count - 1:
                    self._stats.last_error = str(e)
                    return False

                # 异常后也要等待
                if attempt < self._retry_count - 1:
                    delay = self._exponential_backoff(attempt)
                    self._stats.retry_count += 1
                    time.sleep(delay)

        # 循环结束后返回 False（不应该到达这里，但作为防御性编程）
        return False

    def _exponential_backoff(self, attempt: int) -> float:
        """指数退避计算

        Args:
            attempt: 当前尝试次数（从 0 开始）

        Returns:
            等待时间（秒）
        """
        return self._retry_delay * (2 ** attempt)

    def clear(self) -> None:
        """清空待保存的结果和事件（线程安全）"""
        with QMutexLocker(self._mutex):
            count = len(self._pending_results)
            event_count = len(self._pending_events)
            self._pending_results.clear()
            self._pending_events.clear()

        self._logger.debug(
            f"清空待保存结果 | results={count}, events={event_count}",
            "ResultBatchStorage"
        )

    def reset_stats(self) -> None:
        """重置统计信息"""
        self._stats = StorageStats()
        self._logger.debug("重置统计信息", "ResultBatchStorage")


# 导出
__all__ = [
    "FlushTrigger",
    "StorageStats",
    "ResultBatchStorage",
]
