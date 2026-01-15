# -*- coding: utf-8 -*-
"""批次缓存池

实现线程安全的批次缓存池，用于采集线程和发送线程之间传递数据。
"""

import queue
from typing import Optional

from PyQt5.QtCore import QObject, QMutex, QMutexLocker, pyqtSignal

from ..models.log_batch import LogBatch
from ..models.pool_status import PoolStatus
from ...agent.app_logger import get_logger


class BatchCache(QObject):
    """批次缓存池

    线程安全的批次队列，用于在采集线程和发送线程之间传递 LogBatch。

    特性:
    - 使用 queue.Queue 保证线程安全
    - put_batch() 非阻塞，池满返回 False
    - get_batch() 阻塞，池空时等待
    - 提供状态查询和信号通知
    """

    # 信号定义
    status_changed = pyqtSignal(dict)  # 状态变更，传递状态字典
    batch_added = pyqtSignal(str)  # 批次添加，传递 batch_id
    batch_removed = pyqtSignal(str)  # 批次取出，传递 batch_id

    def __init__(self, capacity: int = 10, parent: Optional[QObject] = None):
        """初始化批次缓存池

        Args:
            capacity: 缓存池容量（最大批次数）
            parent: 父对象
        """
        super().__init__(parent)

        if capacity <= 0:
            raise ValueError(f"capacity 必须为正整数，收到: {capacity}")

        self._capacity = capacity
        self._queue: queue.Queue[LogBatch] = queue.Queue(maxsize=capacity)
        self._total_batches_put = 0
        self._total_batches_got = 0

        # 状态锁和完成确认标志（用于完成条件优化）
        self._state_lock = QMutex()
        self._collect_done_confirmed = False

        self._logger = get_logger()
        self._logger.info(
            f"BatchCache初始化 | capacity={capacity}",
            "BatchCache"
        )

    @property
    def capacity(self) -> int:
        """获取缓存池容量"""
        return self._capacity

    @property
    def current_size(self) -> int:
        """获取当前批次数"""
        return self._queue.qsize()

    @property
    def available_slots(self) -> int:
        """获取可用槽位数"""
        return self._capacity - self._queue.qsize()

    @property
    def is_empty(self) -> bool:
        """是否为空"""
        return self._queue.empty()

    @property
    def is_full(self) -> bool:
        """是否已满"""
        return self._queue.full()

    def put_batch(self, batch: LogBatch) -> bool:
        """非阻塞放入批次

        Args:
            batch: 待放入的批次

        Returns:
            True 表示成功放入，False 表示池满
        """
        if not isinstance(batch, LogBatch):
            raise TypeError(f"batch 必须是 LogBatch 类型，收到: {type(batch)}")

        try:
            self._queue.put_nowait(batch)
            self._total_batches_put += 1

            self._logger.debug(
                f"批次放入缓存池 | batch_id={batch.batch_id}, "
                f"source={batch.source}, "
                f"events={batch.event_count}, "
                f"size={self.current_size}/{self.capacity}",
                "BatchCache"
            )

            # 发射信号
            self.batch_added.emit(batch.batch_id)
            self._emit_status_changed()

            return True

        except queue.Full:
            # 改为 DEBUG 级别，因为这是预期行为（池满时等待），
            # WARNING 由调用方（CollectorThread）统一记录
            self._logger.debug(
                f"缓存池已满 | batch_id={batch.batch_id}, "
                f"capacity={self.capacity}",
                "BatchCache"
            )
            return False

    def get_batch(self, timeout: Optional[float] = None) -> Optional[LogBatch]:
        """阻塞获取批次

        Args:
            timeout: 超时时间（秒），None 表示无限等待

        Returns:
            获取到的批次，超时返回 None
        """
        try:
            batch = self._queue.get(block=True, timeout=timeout)
            self._total_batches_got += 1

            self._logger.debug(
                f"从缓存池取出批次 | batch_id={batch.batch_id}, "
                f"source={batch.source}, "
                f"events={batch.event_count}, "
                f"size={self.current_size}/{self.capacity}",
                "BatchCache"
            )

            # 发射信号
            self.batch_removed.emit(batch.batch_id)
            self._emit_status_changed()

            return batch

        except queue.Empty:
            self._logger.debug(
                f"缓存池取批次超时 | timeout={timeout}",
                "BatchCache"
            )
            return None

    def get_status(self) -> PoolStatus:
        """获取缓存池状态

        Returns:
            PoolStatus 对象
        """
        return PoolStatus(
            capacity=self._capacity,
            current_size=self.current_size,
            total_batches_put=self._total_batches_put,
            total_batches_got=self._total_batches_got,
        )

    def clear(self) -> int:
        """清空缓存池

        移除所有批次。

        Returns:
            被清除的批次数
        """
        removed_count = 0

        while not self._queue.empty():
            try:
                self._queue.get_nowait()
                removed_count += 1
            except queue.Empty:
                break

        if removed_count > 0:
            self._logger.info(
                f"缓存池已清空 | removed={removed_count}",
                "BatchCache"
            )
            self._emit_status_changed()

        return removed_count

    def confirm_collect_done(self) -> None:
        """确认采集完成

        由采集线程调用，表示不会再有新批次放入。
        发送线程可以安全地在缓存池为空时退出。

        线程安全：使用 QMutexLocker 保护状态。
        """
        with QMutexLocker(self._state_lock):
            self._collect_done_confirmed = True
        self._logger.info("采集完成已确认", "BatchCache")

    def is_collect_done_confirmed(self) -> bool:
        """是否已确认采集完成

        Returns:
            是否已确认采集完成

        线程安全：使用 QMutexLocker 保护状态。
        """
        with QMutexLocker(self._state_lock):
            return self._collect_done_confirmed

    def is_empty_and_done(self) -> bool:
        """缓存池为空且采集已完成（原子检查）

        这是一个原子操作，避免竞态条件：
        - 检查缓存池是否为空
        - 检查采集是否已完成确认

        Returns:
            缓存池为空且采集已完成

        线程安全：使用 QMutexLocker 保证原子性。
        """
        with QMutexLocker(self._state_lock):
            return self._queue.empty() and self._collect_done_confirmed

    def _emit_status_changed(self) -> None:
        """发射状态变更信号"""
        status = self.get_status()
        self.status_changed.emit(status.to_dict())

    def __len__(self) -> int:
        """获取当前批次数"""
        return self.current_size

    def __bool__(self) -> bool:
        """布尔值：非空返回 True"""
        return not self.is_empty

    def __repr__(self) -> str:
        """对象表示"""
        return (
            f"BatchCache(capacity={self._capacity}, "
            f"size={self.current_size}, "
            f"put={self._total_batches_put}, "
            f"got={self._total_batches_got})"
        )


# 导出
__all__ = [
    "BatchCache",
]
