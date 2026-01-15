# -*- coding: utf-8 -*-
"""采集线程

异步采集日志并分批放入缓存池的后台线程。
"""

import time
import weakref
from typing import Dict, List, Optional, Set, Tuple, Callable

from PyQt5.QtCore import QThread, pyqtSignal, QObject

from ..cache import BatchCache
from ..control.stop_controller import StopController
from ..models.log_batch import LogBatch
from ...models.log_event import LogEvent
from ...workflow.nodes.base import CollectorNode
from ...agent.app_logger import get_logger


class CollectorThread(QThread):
    """采集线程

    后台线程，从采集节点获取日志事件，分批后放入缓存池。
    支持延迟启动、池满等待、多日志源切换。
    """

    # 信号定义
    collection_started = pyqtSignal()  # 采集开始
    batch_collected = pyqtSignal(int, dict)  # 批次采集完成 (批次号, 批次信息)
    collection_paused = pyqtSignal()  # 采集暂停
    collection_finished = pyqtSignal(int, int)  # 采集完成 (总批次数, 总事件数)
    error_occurred = pyqtSignal(str)  # 发生错误

    def __init__(
        self,
        collector: CollectorNode,
        cache: BatchCache,
        stop_controller: Optional[StopController] = None,
        parent=None,
        startup_delay: float = 0.5,
        max_events_per_source: int = 100,
        ai_batch_size: int = 20,
        pool_wait_interval: float = 0.1,
        pool_wait_timeout: float = 30.0,
    ):
        """初始化采集线程

        Args:
            collector: 采集节点
            cache: 批次缓存池
            stop_controller: 停止控制器（可选，用于优雅/强制停止）
            parent: 父对象
            startup_delay: 启动延迟（秒）
            max_events_per_source: 每个日志源最多采集的事件数
            ai_batch_size: AI 分析批次大小
            pool_wait_interval: 池满等待间隔（秒）
            pool_wait_timeout: 池满等待超时（秒）
        """
        super().__init__(parent)

        self._collector = collector
        self._cache = cache
        self._stop_controller = stop_controller or StopController()

        # 配置参数
        self._startup_delay = startup_delay
        self._max_events_per_source = max_events_per_source
        self._ai_batch_size = ai_batch_size
        self._pool_wait_interval = pool_wait_interval
        self._pool_wait_timeout = pool_wait_timeout

        # 控制标志
        self._stopped = False
        self._paused = False

        # 统计信息
        self._total_batches = 0
        self._total_events = 0
        self._current_batch_number = 0

        # 缓存池状态跟踪（用于减少重复日志）
        self._pool_was_full = False  # 上次检测时缓存池是否已满
        self._last_warning_batch = None  # 上次警告的批次ID

        # 每个源已采集的事件数跟踪
        self._source_event_counts: Dict[str, int] = {}

        # 信号连接跟踪 (TASK-5-13)
        self._signal_connections: List[Tuple[pyqtSignal, weakref.ref]] = []
        self._signals_connected = False

        self._logger = get_logger()
        self._logger.info(
            f"CollectorThread初始化 | startup_delay={startup_delay}, "
            f"max_events_per_source={max_events_per_source}, "
            f"ai_batch_size={ai_batch_size}",
            "CollectorThread"
        )

    @property
    def total_batches(self) -> int:
        """获取总批次数"""
        return self._total_batches

    @property
    def total_events(self) -> int:
        """获取总事件数"""
        return self._total_events

    @property
    def is_collecting(self) -> bool:
        """是否正在采集"""
        return self.isRunning() and not self._stopped

    def stop(self, force: bool = False) -> None:
        """停止采集线程

        Args:
            force: 是否强制停止（True = 立即停止，False = 优雅停止）
        """
        mode = "强制" if force else "优雅"
        self._logger.info(
            f"CollectorThread停止请求 | mode={mode}",
            "CollectorThread"
        )
        # 通知 StopController
        self._stop_controller.request_stop(force=force)
        # 设置旧标志保持兼容
        self._stopped = True

    def pause(self) -> None:
        """暂停采集"""
        self._logger.info("CollectorThread暂停", "CollectorThread")
        self._paused = True

    def resume(self) -> None:
        """恢复采集"""
        self._logger.info("CollectorThread恢复", "CollectorThread")
        self._paused = False

    def _sleep_startup(self) -> None:
        """延迟启动"""
        if self._startup_delay > 0:
            self._logger.debug(
                f"CollectorThread延迟启动 | delay={self._startup_delay}s",
                "CollectorThread"
            )
            time.sleep(self._startup_delay)

    def run(self) -> None:
        """主循环：采集、分批、放入缓存池"""
        self._logger.info("CollectorThread启动", "CollectorThread")
        self.collection_started.emit()

        # 延迟启动
        self._sleep_startup()

        try:
            # 重置采集节点源索引
            self._collector.reset_source_index()

            # 重置每个源的事件计数
            self._source_event_counts.clear()

            # 遍历所有日志源
            sources_visited = set()
            sources_completed = set()  # 已达到限制的源
            current_source = self._collector.current_source

            while not self._stop_controller.is_stop_requested():
                # 检查暂停
                while self._paused and not self._stop_controller.is_stop_requested():
                    time.sleep(0.1)

                if self._stop_controller.is_stop_requested():
                    break

                # 检测所有日志源是否都已完成（达到 max_events_per_source 限制）
                all_sources = self._collector._sources
                if len(sources_completed) >= len(all_sources) and len(all_sources) > 0:
                    self._logger.info(
                        f"所有日志源已达到限制 | sources={all_sources}, "
                        f"max_events_per_source={self._max_events_per_source}, "
                        f"batches={self._total_batches}, events={self._total_events}",
                        "CollectorThread"
                    )
                    break

                # 检查当前源是否已完成
                if current_source in sources_completed:
                    # 当前源已达到限制，切换到下一个源
                    next_source = self._collector.switch_source()
                    if next_source == current_source:
                        # 已遍历所有源
                        break

                    sources_visited.add(current_source)
                    current_source = next_source
                    self._logger.debug(
                        f"切换日志源（已完成） | {list(sources_visited)[-1] if sources_visited else '?'} -> {current_source}",
                        "CollectorThread"
                    )
                    time.sleep(0.05)
                    continue

                # 计算当前源还能采集多少事件
                remaining = self._max_events_per_source - self._source_event_counts.get(current_source, 0)

                if remaining <= 0:
                    # 当前源已达到限制
                    self._logger.info(
                        f"日志源达到限制 | source={current_source}, "
                        f"collected={self._source_event_counts.get(current_source, 0)}, "
                        f"limit={self._max_events_per_source}",
                        "CollectorThread"
                    )
                    sources_completed.add(current_source)
                    continue

                # 采集事件（最多采集剩余数量）
                collect_size = min(remaining, self._ai_batch_size * 2)  # 每次采集最多2个AI批次
                events = self._collector.collect(batch_size=collect_size)

                if not events:
                    # 当前源无事件，切换到下一个源
                    next_source = self._collector.switch_source()

                    if next_source == current_source:
                        # 已遍历所有源
                        self._logger.info(
                            f"所有日志源已遍历 | sources={self._collector._sources}, "
                            f"batches={self._total_batches}, events={self._total_events}",
                            "CollectorThread"
                        )
                        break

                    sources_visited.add(current_source)
                    current_source = next_source
                    self._logger.debug(
                        f"切换日志源 | {list(sources_visited)[-1] if sources_visited else '?'} -> {current_source}",
                        "CollectorThread"
                    )
                    # 添加短暂延迟避免紧循环
                    time.sleep(0.05)
                    continue

                # 更新当前源的采集计数
                self._source_event_counts[current_source] = (
                    self._source_event_counts.get(current_source, 0) + len(events)
                )

                # 分批放入缓存池
                self._process_events_in_batches(events, current_source)

                # 检查是否达到限制
                if self._source_event_counts[current_source] >= self._max_events_per_source:
                    self._logger.info(
                        f"日志源达到限制 | source={current_source}, "
                        f"collected={self._source_event_counts[current_source]}, "
                        f"limit={self._max_events_per_source}",
                        "CollectorThread"
                    )
                    sources_completed.add(current_source)

            # 采集完成
            self._logger.info(
                f"CollectorThread采集完成 | batches={self._total_batches}, events={self._total_events}",
                "CollectorThread"
            )
            self.collection_finished.emit(self._total_batches, self._total_events)

        except Exception as e:
            self._logger.error(
                f"CollectorThread异常 | error={e}",
                "CollectorThread",
                exc=e
            )
            self.error_occurred.emit(str(e))

    def _process_events_in_batches(self, events: List[LogEvent], source: str) -> None:
        """将事件分批放入缓存池

        Args:
            events: 事件列表
            source: 日志源名称
        """
        for i in range(0, len(events), self._ai_batch_size):
            if self._stop_controller.is_stop_requested():
                break

            # 获取当前批次
            batch_events = events[i:i + self._ai_batch_size]
            if not batch_events:
                continue

            # 创建批次
            self._current_batch_number += 1
            batch = LogBatch.create(
                events=batch_events,
                source=source,
                batch_number=self._current_batch_number,
            )

            # 放入缓存池（带等待逻辑）
            if self._put_batch_with_wait(batch):
                self._total_batches += 1
                self._total_events += len(batch_events)

                # 发射信号
                self.batch_collected.emit(
                    self._current_batch_number,
                    {
                        "source": source,
                        "event_count": len(batch_events),
                        "batch_id": batch.batch_id,
                    }
                )

                self._logger.debug(
                    f"批次放入缓存池 | batch_number={self._current_batch_number}, "
                    f"source={source}, events={len(batch_events)}, "
                    f"batch_id={batch.batch_id}",
                    "CollectorThread"
                )

    def _put_batch_with_wait(self, batch: LogBatch) -> bool:
        """将批次放入缓存池，池满时等待（可中断）

        优化点：
        - 使用短轮询间隔（100ms）及时检查停止标志
        - 集成 StopController 实现优雅/强制停止
        - 提供停止进度日志

        Args:
            batch: 待放入的批次

        Returns:
            是否成功放入
        """
        wait_time = 0.0
        first_full = True
        check_interval = 0.1  # 缩短检查间隔到 100ms

        while not self._stop_controller.is_stop_requested():
            # 尝试放入
            if self._cache.put_batch(batch):
                self._pool_was_full = False
                return True

            # 检查停止模式
            if self._stop_controller.should_exit_forcefully():
                self._logger.warning(
                    f"强制停止，放弃放入批次 | batch_id={batch.batch_id}",
                    "CollectorThread"
                )
                return False

            if self._stop_controller.should_exit_gracefully():
                self._logger.info(
                    f"优雅停止超时，放弃放入批次 | batch_id={batch.batch_id}",
                    "CollectorThread"
                )
                return False

            # 首次检测到满时记录 WARNING
            if first_full and batch.batch_id != self._last_warning_batch:
                self._logger.warning(
                    f"缓存池已满，等待空闲 | batch_id={batch.batch_id}, "
                    f"capacity={self._cache.capacity}, "
                    f"cache_size={self._cache.current_size}/{self._cache.capacity}",
                    "CollectorThread"
                )
                self._last_warning_batch = batch.batch_id
                self._pool_was_full = True
                first_full = False

            # 检查等待超时
            if wait_time >= self._pool_wait_timeout:
                self._logger.warning(
                    f"缓存池等待超时 | batch_id={batch.batch_id}, "
                    f"wait_time={wait_time:.1f}s",
                    "CollectorThread"
                )
                return False

            # 短暂等待（可中断）
            time.sleep(check_interval)
            wait_time += check_interval

            # 定期记录等待状态（每秒记录一次）
            if int(wait_time) != int(wait_time - check_interval):
                remaining = self._stop_controller.get_remaining_time()
                self._logger.debug(
                    f"缓存池等待中 | batch_id={batch.batch_id}, "
                    f"wait_time={wait_time:.1f}s, remaining={remaining:.1f}s, "
                    f"cache_size={self._cache.current_size}/{self._cache.capacity}",
                    "CollectorThread"
                )

        return False

    def get_statistics(self) -> Dict[str, int]:
        """获取采集统计信息

        Returns:
            统计信息字典
        """
        return {
            "total_batches": self._total_batches,
            "total_events": self._total_events,
            "current_batch_number": self._current_batch_number,
        }

    # ========== 信号生命周期管理 (TASK-5-13) ==========

    def disconnect_signals(self) -> None:
        """断开所有信号连接

        防止内存泄漏，确保线程析构前信号已断开。
        """
        if not self._signals_connected:
            return

        try:
            # 断开所有跟踪的信号连接
            disconnected_count = 0
            for signal, slot_ref in self._signal_connections:
                slot = slot_ref() if slot_ref else None
                if slot:
                    try:
                        signal.disconnect(slot)
                        disconnected_count += 1
                    except Exception as e:
                        self._logger.debug(
                            f"断开信号失败 | error={e}",
                            "CollectorThread"
                        )

            # 清空连接列表
            self._signal_connections.clear()
            self._signals_connected = False

            self._logger.info(
                f"信号已断开 | disconnected={disconnected_count}",
                "CollectorThread"
            )
        except Exception as e:
            self._logger.error(
                f"断开信号异常 | error={e}",
                "CollectorThread",
                exc=e
            )

    def _connect_signal(self, signal: pyqtSignal, slot: Callable) -> None:
        """连接并跟踪信号

        Args:
            signal: PyQt 信号
            slot: 槽函数
        """
        signal.connect(slot)
        # 使用弱引用跟踪槽函数，避免循环引用
        self._signal_connections.append((signal, weakref.ref(slot)))
        self._signals_connected = True

    def are_signals_connected(self) -> bool:
        """检查是否有信号连接

        Returns:
            是否有信号连接
        """
        return self._signals_connected and len(self._signal_connections) > 0

    def cleanup_on_exit(self) -> None:
        """线程退出时清理资源

        确保信号断开、资源释放。
        """
        self._logger.debug("线程退出清理 | 开始", "CollectorThread")

        # 1. 断开所有信号
        self.disconnect_signals()

        # 2. 清理统计信息
        self._total_batches = 0
        self._total_events = 0
        self._current_batch_number = 0
        self._source_event_counts.clear()

        self._logger.debug("线程退出清理 | 完成", "CollectorThread")


# 导出
__all__ = [
    "CollectorThread",
]
