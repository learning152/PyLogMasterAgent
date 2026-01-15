# -*- coding: utf-8 -*-
"""发送线程

从缓存池获取批次并发送给AI分析的后台线程。
支持并发分析（TASK-5-9）。
"""

import threading
import time
import weakref
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Callable, Dict, List, Optional, Union, Tuple

from PyQt5.QtCore import QThread, pyqtSignal

from ..cache import BatchCache
from ..models.log_batch import LogBatch
from ...models.log_event import LogEvent
from ...agent.app_logger import get_logger
from ..control.stop_controller import StopController
from ..models.stop_mode import StopMode


class SenderThread(QThread):
    """发送线程

    后台线程，从缓存池获取批次并发送给AI分析器。
    支持延迟启动、阻塞获取、完成通知。
    """

    # 信号定义
    sending_started = pyqtSignal()  # 发送开始
    batch_sent = pyqtSignal(int, dict)  # 批次发送完成 (批次号, 批次信息)
    batch_result = pyqtSignal(int, dict)  # 批次分析结果 (批次号, 结果)
    sending_finished = pyqtSignal(int, int)  # 发送完成 (总批次数, 成功批次数)
    error_occurred = pyqtSignal(str)  # 发生错误

    def __init__(
        self,
        cache: BatchCache,
        analyzer: Callable[[List[LogEvent]], Dict],
        parent=None,
        startup_delay: float = 0.3,
        batch_timeout: float = 30.0,
        concurrency_config: Optional[Dict] = None,
        enable_concurrent: bool = False,
        result_storage=None,
    ):
        """初始化发送线程

        Args:
            cache: 批次缓存池
            analyzer: 分析函数，接收事件列表，返回分析结果字典
            parent: 父对象
            startup_delay: 启动延迟（秒）
            batch_timeout: 单批次分析超时（秒）
            concurrency_config: 并发配置（TASK-5-9）
            enable_concurrent: 是否启用并发分析（TASK-5-9）
            result_storage: 批量存储控制器（用于保存原始事件）
        """
        super().__init__(parent)

        self._cache = cache
        self._analyzer = analyzer
        self._result_storage = result_storage

        # 配置参数
        self._startup_delay = startup_delay
        self._batch_timeout = batch_timeout

        # 并发配置（TASK-5-9）
        self._enable_concurrent = enable_concurrent
        self._concurrency_config = concurrency_config or {}
        self._executor: Optional[ThreadPoolExecutor] = None
        self._concurrency_lock = threading.Lock()
        self._active_tasks = 0
        self._completed_tasks = 0

        # 停止控制器
        self._stop_controller = StopController(graceful_timeout=30.0)

        # 控制标志
        self._stopped = False
        self._paused = False

        # 统计信息
        self._total_batches = 0
        self._successful_batches = 0
        self._failed_batches = 0

        # 完成条件
        self._expected_total_batches = 0  # 预期的总批次数
        self._collect_done = False  # 采集是否完成
        self._last_batch_time: Optional[datetime] = None  # 上次处理批次时间
        self._is_processing_batch = False  # 是否正在处理批次

        # 信号连接跟踪 (TASK-5-13)
        self._signal_connections: List[Tuple[pyqtSignal, weakref.ref]] = []
        self._signals_connected = False

        self._logger = get_logger()
        self._logger.info(
            f"SenderThread初始化 | startup_delay={startup_delay}, "
            f"batch_timeout={batch_timeout}, enable_concurrent={enable_concurrent}",
            "SenderThread"
        )

    @property
    def total_batches(self) -> int:
        """获取处理的总批次数"""
        return self._total_batches

    @property
    def successful_batches(self) -> int:
        """获取成功的批次数"""
        return self._successful_batches

    @property
    def failed_batches(self) -> int:
        """获取失败的批次数"""
        return self._failed_batches

    @property
    def is_sending(self) -> bool:
        """是否正在发送"""
        return self.isRunning() and not self._stopped

    def stop(self, force: bool = False) -> None:
        """停止发送线程

        Args:
            force: 是否强制停止（True = 立即停止，False = 优雅停止）
        """
        self._logger.info(
            f"SenderThread停止请求 | force={force}",
            "SenderThread"
        )
        self._stop_controller.request_stop(force=force)
        self._stopped = True

        # 立即清理线程池，防止残留任务
        self._shutdown_executor(force=force)

    def _shutdown_executor(self, force: bool = False) -> None:
        """关闭线程池

        Args:
            force: 是否强制关闭（True = 不等待任务完成，False = 等待任务完成）
        """
        if self._executor is not None:
            try:
                wait_time = 0 if force else 5  # 优雅停止等待5秒，强制停止不等待
                self._executor.shutdown(wait=wait_time > 0)
                if wait_time > 0:
                    self._logger.debug("线程池已优雅关闭", "SenderThread")
                else:
                    self._logger.debug("线程池已强制关闭", "SenderThread")
            except Exception as e:
                self._logger.warning(
                    f"关闭线程池失败 | error={e}",
                    "SenderThread"
                )
            finally:
                self._executor = None

    def pause(self) -> None:
        """暂停发送"""
        self._logger.info("SenderThread暂停", "SenderThread")
        self._paused = True

    def resume(self) -> None:
        """恢复发送"""
        self._logger.info("SenderThread恢复", "SenderThread")
        self._paused = False

    def set_total_batches(self, total: int) -> None:
        """设置预期的总批次数

        Args:
            total: 预期的总批次数
        """
        self._expected_total_batches = total
        self._logger.debug(
            f"设置预期总批次数 | total={total}",
            "SenderThread"
        )

    def set_collect_done(self) -> None:
        """标记采集已完成（仅打印一次日志）"""
        # 只在状态真正改变时打印日志，避免重复
        if not self._collect_done:
            self._logger.debug("采集完成标志已设置", "SenderThread")
        self._collect_done = True

    def _sleep_startup(self) -> None:
        """延迟启动"""
        if self._startup_delay > 0:
            self._logger.debug(
                f"SenderThread延迟启动 | delay={self._startup_delay}s",
                "SenderThread"
            )
            time.sleep(self._startup_delay)

    def run(self) -> None:
        """主循环：从缓存池获取批次、发送AI分析"""
        self._logger.info("SenderThread启动", "SenderThread")
        self.sending_started.emit()

        # 延迟启动
        self._sleep_startup()

        try:
            while not self._stop_controller.is_stop_requested():
                # 检查暂停（支持停止中断）
                while self._paused and not self._stop_controller.is_stop_requested():
                    time.sleep(0.1)

                if self._stop_controller.should_exit_now():
                    self._logger.info(
                        f"收到停止信号 | mode={self._stop_controller.get_stop_mode().value}",
                        "SenderThread"
                    )
                    break

                # 从缓存池获取批次（阻塞）
                batch = self._cache.get_batch(timeout=1.0)

                if batch is None:
                    # 超时无批次
                    # 检查是否应该结束
                    if self._should_finish():
                        self._logger.info(
                            f"满足完成条件 | processed={self._total_batches}, "
                            f"expected={self._expected_total_batches}, "
                            f"collect_done={self._collect_done}",
                            "SenderThread"
                        )
                        break

                    # 继续等待
                    continue

                # 发送批次给AI分析
                self._send_batch(batch)

            # 发送完成
            self._logger.info(
                f"SenderThread发送完成 | total={self._total_batches}, "
                f"success={self._successful_batches}, failed={self._failed_batches}",
                "SenderThread"
            )
            self.sending_finished.emit(self._total_batches, self._successful_batches)

        except Exception as e:
            self._logger.error(
                f"SenderThread异常 | error={e}",
                "SenderThread",
                exc=e
            )
            self.error_occurred.emit(str(e))

    def _should_finish(self) -> bool:
        """判断是否应该完成（优化版）

        优化点：
        - 使用 BatchCache 原子检查 `is_empty_and_done()`
        - 添加超时保护（60秒空闲）
        - 避免竞态条件

        Returns:
            是否应该完成
        """
        # 1. 超时保护：如果超过 60 秒没有处理任何批次，强制退出
        # 这是独立条件，优先检查以确保超时能及时生效
        if self._last_batch_time:
            idle_time = (datetime.now() - self._last_batch_time).total_seconds()
            if idle_time > 60.0:
                self._logger.warning(
                    f"发送线程空闲超时 | idle_time={idle_time:.1f}s, "
                    f"last_batch={self._last_batch_time.strftime('%H:%M:%S')}",
                    "SenderThread"
                )
                return True

        # 2. 如果知道预期总数且已处理完所有批次
        if self._expected_total_batches > 0:
            if self._total_batches >= self._expected_total_batches:
                self._logger.debug(
                    f"达到预期批次数 | total={self._total_batches}, "
                    f"expected={self._expected_total_batches}",
                    "SenderThread"
                )
                return True

        # 3. 双向确认：采集完成 + 缓存池空（原子检查）+ 无正在处理
        # 使用 is_empty_and_done() 原子检查避免竞态条件
        if self._cache.is_empty_and_done():
            if not self._is_processing_batch:
                self._logger.debug(
                    "满足完成条件 | cache_empty_and_done=True, not_processing=True",
                    "SenderThread"
                )
                return True

        return False

    def _send_batch(self, batch: LogBatch) -> None:
        """发送批次给AI分析

        Args:
            batch: 待发送的批次
        """
        self._is_processing_batch = True
        self._total_batches += 1
        batch_number = batch.batch_number

        self._logger.debug(
            f"发送批次分析 | batch_number={batch_number}, "
            f"batch_id={batch.batch_id}, source={batch.source}, "
            f"events={batch.event_count}, concurrent={self._enable_concurrent}",
            "SenderThread"
        )

        try:
            # 设置当前批次的事件到批量存储（用于 store_events=True 场景）
            if self._result_storage and hasattr(self._result_storage, 'set_batch_events'):
                self._result_storage.set_batch_events(batch.events)
                self._logger.debug(
                    f"设置批次事件到批量存储 | batch_number={batch_number}, events={len(batch.events)}",
                    "SenderThread"
                )

            # 调用分析器（支持并发或串行）
            if self._enable_concurrent and len(batch.events) > 1:
                # 并发分析（TASK-5-9）
                results = self._analyze_batch_concurrent(batch.events)

                # 聚合结果
                success_count = sum(1 for r in results if r.get("success", False))
                success = success_count == len(results)

                # 构建聚合结果
                result = {
                    "success": success,
                    "processed": len(results),
                    "errors": len(results) - success_count,
                    "results": results,
                }
            else:
                # 串行分析（原始方法）
                result = self._analyzer(batch.events)
                success = result.get("success", False)

            # 记录结果
            if success:
                self._successful_batches += 1
            else:
                self._failed_batches += 1

            # 更新最后处理时间
            self._last_batch_time = datetime.now()

            # 发射信号
            self.batch_sent.emit(batch_number, {
                "batch_id": batch.batch_id,
                "source": batch.source,
                "event_count": batch.event_count,
                "success": success,
            })

            self.batch_result.emit(batch_number, {
                "batch_id": batch.batch_id,
                "success": success,
                "result": result,
            })

            self._logger.debug(
                f"批次分析完成 | batch_number={batch_number}, "
                f"success={success}, "
                f"processed={result.get('processed', 0)}, "
                f"errors={result.get('errors', 0)}",
                "SenderThread"
            )

        except Exception as e:
            self._failed_batches += 1
            self._logger.error(
                f"批次分析异常 | batch_number={batch_number}, error={e}",
                "SenderThread"
            )
            self.error_occurred.emit(f"批次 {batch_number} 分析失败: {e}")

        finally:
            self._is_processing_batch = False

    def get_statistics(self) -> Dict[str, int]:
        """获取发送统计信息

        Returns:
            统计信息字典
        """
        stats = {
            "total_batches": self._total_batches,
            "successful_batches": self._successful_batches,
            "failed_batches": self._failed_batches,
        }

        # 添加并发统计（TASK-5-9）
        if self._enable_concurrent:
            stats.update({
                "active_tasks": self._active_tasks,
                "completed_tasks": self._completed_tasks,
            })

        return stats

    # ========== 并发分析方法（TASK-5-9）==========

    def _get_concurrency_for_model(self) -> int:
        """根据模型类型获取并发数

        Returns:
            并发数（本地模型=1，第三方API=3）
        """
        # 判断是本地模型还是第三方API
        if self._is_local_model():
            return self._concurrency_config.get("local_model_concurrency", 1)
        else:
            return self._concurrency_config.get("remote_api_concurrency", 3)

    def _is_local_model(self) -> bool:
        """判断是否为本地模型

        Returns:
            是否为本地模型
        """
        # 检查 AI 配置中的 base_url 是否为本地地址
        base_url = self._concurrency_config.get("base_url", "")

        # 判断是否包含本地地址
        local_indicators = ["localhost", "127.0.0.1", "::1", "0.0.0.0"]
        return any(indicator in base_url for indicator in local_indicators)

    def _create_executor(self, max_workers: int) -> ThreadPoolExecutor:
        """创建线程池

        Args:
            max_workers: 最大工作线程数

        Returns:
            线程池实例
        """
        return ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="analysis_worker"
        )

    def _analyze_single_event(self, event: LogEvent) -> Dict:
        """分析单个事件（用于并发分析）

        Args:
            event: 日志事件

        Returns:
            分析结果字典
        """
        try:
            # 调用原始分析器（包装为单事件列表）
            result = self._analyzer([event])

            # 更新统计
            with self._concurrency_lock:
                self._completed_tasks += 1

            return result

        except Exception as e:
            self._logger.error(
                f"单事件分析失败 | event_id={event.event_id}, error={e}",
                "SenderThread",
                exc=e
            )

            with self._concurrency_lock:
                self._completed_tasks += 1

            return {
                "success": False,
                "error": str(e),
                "event_id": event.event_id
            }

    def _analyze_batch_concurrent(self, events: List[LogEvent]) -> List[Dict]:
        """并发分析批次中的事件

        Args:
            events: 事件列表

        Returns:
            分析结果列表
        """
        # 根据模型类型选择并发数
        concurrency = self._get_concurrency_for_model()
        timeout = self._concurrency_config.get("concurrency_timeout", 30.0)

        self._logger.info(
            f"并发分析开始 | events={len(events)}, concurrency={concurrency}",
            "SenderThread"
        )

        results = []

        with self._create_executor(concurrency) as executor:
            # 提交所有任务
            futures = {
                executor.submit(self._analyze_single_event, event): event
                for event in events
            }

            with self._concurrency_lock:
                self._active_tasks = len(futures)

            # 收集结果
            for future in as_completed(futures, timeout=timeout):
                try:
                    result = future.result()
                    results.append(result)
                except Exception as e:
                    self._logger.error(
                        f"并发分析任务失败 | error={e}",
                        "SenderThread",
                        exc=e
                    )
                    results.append({
                        "success": False,
                        "error": str(e)
                    })

        with self._concurrency_lock:
            self._active_tasks = 0

        self._logger.info(
            f"并发分析完成 | total={len(results)}, "
            f"success={sum(1 for r in results if r.get('success', False))}",
            "SenderThread"
        )

        return results

    def _analyze_batch_serial(self, events: List[LogEvent]) -> List[Dict]:
        """串行分析批次中的事件（原始方法）

        Args:
            events: 事件列表

        Returns:
            分析结果列表
        """
        self._logger.info(
            f"串行分析开始 | events={len(events)}",
            "SenderThread"
        )

        results = []
        for event in events:
            try:
                result = self._analyze_single_event(event)
                results.append(result)
            except Exception as e:
                self._logger.error(
                    f"串行分析失败 | event_id={event.event_id}, error={e}",
                    "SenderThread",
                    exc=e
                )
                results.append({
                    "success": False,
                    "error": str(e),
                    "event_id": event.event_id
                })

        return results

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
                            "SenderThread"
                        )

            # 清空连接列表
            self._signal_connections.clear()
            self._signals_connected = False

            self._logger.info(
                f"信号已断开 | disconnected={disconnected_count}",
                "SenderThread"
            )
        except Exception as e:
            self._logger.error(
                f"断开信号异常 | error={e}",
                "SenderThread",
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

        确保信号断开、资源释放、线程池关闭。
        """
        self._logger.debug("线程退出清理 | 开始", "SenderThread")

        # 1. 断开所有信号
        self.disconnect_signals()

        # 2. 关闭线程池（如果存在）
        # 使用阻塞关闭，确保所有任务完成或取消
        self._shutdown_executor(force=False)

        # 3. 清理统计信息
        self._total_batches = 0
        self._successful_batches = 0
        self._failed_batches = 0
        self._active_tasks = 0
        self._completed_tasks = 0

        self._logger.debug("线程退出清理 | 完成", "SenderThread")


# 导出
__all__ = [
    "SenderThread",
]
