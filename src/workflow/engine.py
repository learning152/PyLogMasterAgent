# -*- coding: utf-8 -*-
"""工作流引擎

实现日志分析工作流的主循环和生命周期管理。
继承 QThread 实现后台执行。

新架构：使用 BatchCache + CollectorThread + SenderThread 实现异步采集和分析。
"""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
import time
import weakref

from PyQt5.QtCore import QThread, pyqtSignal, QObject, QMutex, QMutexLocker

from .pipeline import Pipeline, PipelineStatus, PipelineResult
from .state import StateManager, StateChangeEvent, StateChangeType
from .config import WorkflowConfig
from .nodes.base import WorkflowNode, NodeResult, CollectorNode, ProcessorNode
from ..models.workflow_state import WorkflowStatus
from ..models.log_event import LogEvent
from ..agent.app_logger import get_logger

# 导入异步工作流组件
from .cache import BatchCache
from .threads import CollectorThread, SenderThread
from .control.stop_controller import StopController
from .config import StopControlConfig, CompletionConfig
from .storage.result_batch_storage import ResultBatchStorage, FlushTrigger


class WorkflowEngineSignals(QObject):
    """工作流引擎信号定义"""

    # 状态变更信号
    status_changed = pyqtSignal(str, str)  # (状态, 描述)

    # 执行进度信号
    batch_started = pyqtSignal(int)  # 批次开始，传递批次号
    batch_completed = pyqtSignal(int, dict)  # 批次完成，传递批次号和结果

    # 统计信号
    progress_updated = pyqtSignal(dict)  # 进度更新，传递统计信息

    # 错误信号
    error_occurred = pyqtSignal(str)  # 发生错误，传递错误消息

    # 完成信号
    workflow_started = pyqtSignal()  # 工作流启动
    workflow_stopped = pyqtSignal()  # 工作流停止
    workflow_finished = pyqtSignal(bool, str)  # 工作流完成，传递(成功, 消息)

    # 异步工作流新增信号
    batch_collected = pyqtSignal(int, dict)  # 批次采集完成 (批次号, 批次信息)
    batch_sent = pyqtSignal(int, dict)  # 批次发送完成 (批次号, 批次信息)
    batch_result = pyqtSignal(int, dict)  # 批次分析结果 (批次号, 结果)
    analysis_complete = pyqtSignal(int, int)  # 分析完成 (总批次数, 成功批次数)


@dataclass
class EngineStatistics:
    """引擎统计信息"""
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    total_batches: int = 0
    total_events_processed: int = 0
    total_errors: int = 0
    current_batch: int = 0

    # 异步工作流统计
    total_collected: int = 0  # 采集的总批次数
    total_sent: int = 0  # 发送的总批次数
    total_analyzed: int = 0  # 分析的总批次数
    total_analysis_success: int = 0  # 分析成功的批次数

    @property
    def duration_seconds(self) -> Optional[int]:
        """获取运行时长（秒）"""
        if self.start_time and self.end_time:
            return int((self.end_time - self.start_time).total_seconds())
        elif self.start_time:
            return int((datetime.now() - self.start_time).total_seconds())
        return None

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "start_time": self.start_time.isoformat() if self.start_time else None,
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "duration_seconds": self.duration_seconds,
            "total_batches": self.total_batches,
            "total_events_processed": self.total_events_processed,
            "total_errors": self.total_errors,
            "current_batch": self.current_batch,
            "total_collected": self.total_collected,
            "total_sent": self.total_sent,
            "total_analyzed": self.total_analyzed,
            "total_analysis_success": self.total_analysis_success,
        }


class WorkflowEngine(QThread):
    """工作流引擎

    负责工作流的执行、暂停、恢复和停止。

    新架构（异步）:
        使用 BatchCache 缓存批次
        CollectorThread 采集日志并分批放入缓存池
        SenderThread 从缓存池获取批次并发送给AI分析

    旧架构（同步，已废弃）:
        直接在 run() 中调用 _execute_batch()
    """

    def __init__(
        self,
        workflow_id: str = "default",
        config: Optional[WorkflowConfig] = None,
        db_path: Optional[Path] = None,
        use_async: bool = True,  # 默认使用异步模式
    ):
        """初始化工作流引擎

        Args:
            workflow_id: 工作流ID
            config: 工作流配置
            db_path: 数据库路径，默认为 data/workflow_states.db
            use_async: 是否使用异步模式（默认True）
        """
        super().__init__()

        self.workflow_id = workflow_id
        self._config = config or WorkflowConfig()
        self._use_async = use_async

        # 数据库路径
        if db_path is None:
            db_path = Path("data/workflow_states.db")
        self._db_path = Path(db_path)

        # 状态管理器
        self._state_manager = StateManager(
            workflow_id=workflow_id,
            workflow_name=self._config.name,
            db_path=self._db_path,
            auto_persist=self._config.persistence_enabled,
        )

        # 流水线（同步模式使用）
        self._pipeline = Pipeline(
            name=f"{self._config.name}_pipeline",
            config={"continue_on_node_error": True}
        )

        # 信号对象
        self.signals = WorkflowEngineSignals()
        self._mutex = QMutex()

        # 控制标志
        self._running = False
        self._paused = False
        self._stopping = False

        # 停止控制器（替代简单的 _stopping 标志）
        self._stop_controller = StopController(
            graceful_timeout=self._config.stop_control.graceful_timeout,
            force_timeout=self._config.stop_control.force_timeout,
        )

        # 统计信息
        self._stats = EngineStatistics()

        # 采集器节点引用（需要在运行时注入）
        self._collector_node: Optional[CollectorNode] = None

        # 分析器节点引用（用于异步模式）
        self._analyzer_node: Optional[ProcessorNode] = None

        # 存储节点引用（用于异步模式保存分析结果）
        self._storage_node: Optional[ProcessorNode] = None

        # 规则评估节点引用（用于异步模式规则评估）
        self._rules_node: Optional[ProcessorNode] = None

        # 异步工作流组件
        self._cache: Optional[BatchCache] = None
        self._collector_thread: Optional[CollectorThread] = None
        self._sender_thread: Optional[SenderThread] = None

        # 批量存储控制器 (TASK-3-2)
        # 延迟初始化：在设置 storage_node 时创建
        self._result_storage: Optional[ResultBatchStorage] = None

        # 信号连接跟踪 (TASK-5-13)
        self._signal_connections: List[Tuple[pyqtSignal, weakref.ref]] = []
        self._signals_connected = False

        # 日志
        self._logger = get_logger()

        # 监听状态变更
        self._state_manager.add_listener(self._on_state_changed)

        self._logger.info(
            f"WorkflowEngine初始化完成 | workflow_id={workflow_id}, use_async={use_async}",
            "Engine"
        )

    @property
    def config(self) -> WorkflowConfig:
        """获取工作流配置"""
        return self._config

    @property
    def pipeline(self) -> Pipeline:
        """获取流水线"""
        return self._pipeline

    @property
    def state_manager(self) -> StateManager:
        """获取状态管理器"""
        return self._state_manager

    @property
    def is_running(self) -> bool:
        """是否正在运行"""
        return self._running

    @property
    def is_paused(self) -> bool:
        """是否已暂停"""
        return self._paused

    @property
    def status(self) -> WorkflowStatus:
        """获取当前状态"""
        return self._state_manager.status

    @property
    def statistics(self) -> EngineStatistics:
        """获取统计信息"""
        return self._stats

    @property
    def cache(self) -> Optional[BatchCache]:
        """获取缓存池（异步模式）"""
        return self._cache

    @property
    def use_async(self) -> bool:
        """是否使用异步模式"""
        return self._use_async

    def set_collector_node(self, node: CollectorNode) -> None:
        """设置采集器节点

        Args:
            node: 采集器节点
        """
        self._collector_node = node
        self._logger.debug(f"设置采集器节点 | node={node.name}", "Engine")

    def set_analyzer_node(self, node: ProcessorNode) -> None:
        """设置分析器节点（异步模式）

        Args:
            node: 分析器节点
        """
        self._analyzer_node = node
        self._logger.debug(f"设置分析器节点 | node={node.name}", "Engine")

    def set_storage_node(self, node: ProcessorNode) -> None:
        """设置存储节点（异步模式）

        在异步工作流中，存储节点负责将分析结果保存到数据库。
        与同步模式不同，异步模式下需要显式调用存储节点。

        Args:
            node: 存储节点
        """
        self._storage_node = node
        self._logger.debug(f"设置存储节点 | node={node.name}", "Engine")

        # 创建批量存储控制器 (TASK-3-2)
        self._result_storage = ResultBatchStorage(
            batch_size=self._config.storage.batch_size,
            retry_count=self._config.storage.retry_count,
            retry_delay=self._config.storage.retry_delay,
            storage_node=node,
        )
        self._logger.info(
            f"创建批量存储控制器 | batch_size={self._config.storage.batch_size}",
            "Engine"
        )

    def set_rules_node(self, node: ProcessorNode) -> None:
        """设置规则评估节点（异步模式）

        在异步工作流中，规则评估节点负责评估事件是否触发规则。

        Args:
            node: 规则评估节点
        """
        self._rules_node = node
        self._logger.debug(f"设置规则评估节点 | node={node.name}", "Engine")

    def add_node(self, node: WorkflowNode) -> None:
        """添加节点到流水线（同步模式）

        Args:
            node: 工作流节点
        """
        self._pipeline.add_node(node)
        self._logger.debug(f"添加节点到流水线 | node={node.name}", "Engine")

    def remove_node(self, node_name: str) -> bool:
        """移除节点

        Args:
            node_name: 节点名称

        Returns:
            是否成功
        """
        return self._pipeline.remove_node(node_name)

    def enable_node(self, node_name: str) -> bool:
        """启用节点

        Args:
            node_name: 节点名称

        Returns:
            是否成功
        """
        return self._pipeline.enable_node(node_name)

    def disable_node(self, node_name: str) -> bool:
        """禁用节点

        Args:
            node_name: 节点名称

        Returns:
            是否成功
        """
        return self._pipeline.disable_node(node_name)

    def start(self) -> bool:
        """启动工作流引擎

        Returns:
            是否启动成功
        """
        if self._running:
            self._logger.warning("工作流引擎已在运行", "Engine")
            return False

        # 重置停止控制器，确保新启动时状态是干净的
        self._stop_controller.reset()

        self._running = True
        self._paused = False
        self._stopping = False

        # 更新状态
        self._state_manager.set_status(WorkflowStatus.RUNNING)

        # 启动线程
        super().start()

        self._logger.info(f"工作流引擎已启动 | workflow_id={self.workflow_id}, mode={'async' if self._use_async else 'sync'}", "Engine")
        self.signals.workflow_started.emit()
        self.signals.status_changed.emit("RUNNING", "工作流运行中")

        return True

    def stop(self, force: bool = False) -> bool:
        """停止工作流引擎

        Args:
            force: 是否强制停止（True = 立即停止，False = 优雅停止）
                   优雅停止会等待当前批次处理完成（最多30秒）
                   强制停止会立即终止所有线程

        Returns:
            是否停止成功
        """
        if not self._running:
            self._logger.warning("工作流引擎未运行，无法停止", "Engine")
            return False

        # 通过停止控制器请求停止
        self._stop_controller.request_stop(force=force)

        self._stopping = True
        self._paused = False

        # 更新状态
        stop_mode = self._stop_controller.get_stop_mode().value.upper()
        self._state_manager.set_status(WorkflowStatus.STOPPING)

        mode_desc = "强制停止" if force else "优雅停止"
        self._logger.info(f"工作流引擎正在停止 | mode={mode_desc}", "Engine")
        self.signals.status_changed.emit("STOPPING", f"工作流停止中（{mode_desc}）")

        # 停止异步线程
        if self._use_async:
            self._stop_async_threads()

        # 等待线程结束（强制停止等待时间更短）
        wait_time = 2000 if force else 10000  # 强制停止等待2秒，优雅停止等待10秒
        self.wait(wait_time)

        if self.isRunning():
            if force:
                self._logger.warning("工作流引擎强制停止超时，可能需要强制终止", "Engine")
            else:
                self._logger.warning("工作流引擎优雅停止超时，建议使用强制停止", "Engine")
            return False

        # 注意：StopController 不在这里重置
        # 重置应该在 start() 方法中，以便下次启动时状态是干净的
        # 这样可以保持停止状态，允许查询引擎是如何停止的

        self._state_manager.set_status(WorkflowStatus.STOPPED)
        self._logger.info(f"工作流引擎已停止 | mode={mode_desc}", "Engine")
        self.signals.workflow_stopped.emit()
        self.signals.status_changed.emit("STOPPED", "工作流已停止")

        return True

    def _stop_async_threads(self) -> None:
        """停止异步线程

        使用 StopController 来决定停止策略：
        - 优雅停止：等待线程完成当前工作
        - 强制停止：立即终止线程

        修复：增加等待时间，确保线程中的异步任务被正确清理。
        """
        is_forcing = self._stop_controller.get_stop_mode().value == "forcing"

        # 停止采集线程
        if self._collector_thread and self._collector_thread.isRunning():
            self._logger.debug("停止采集线程", "Engine")
            # 传递停止控制器给采集线程
            if hasattr(self._collector_thread, 'set_stop_controller'):
                self._collector_thread.set_stop_controller(self._stop_controller)
            self._collector_thread.stop()
            # 增加等待时间：强制停止等待3秒，优雅停止等待10秒
            wait_time = 3000 if is_forcing else 10000
            self._collector_thread.wait(wait_time)
            if self._collector_thread.isRunning():
                self._logger.warning(
                    f"采集线程在等待{wait_time}ms后仍在运行 | isRunning={self._collector_thread.isRunning()}",
                    "Engine"
                )

        # 停止发送线程
        if self._sender_thread and self._sender_thread.isRunning():
            if is_forcing:
                # 强制停止模式：立即终止发送线程
                self._logger.debug("强制停止发送线程", "Engine")
                # 传递停止控制器给发送线程
                if hasattr(self._sender_thread, 'set_stop_controller'):
                    self._sender_thread.set_stop_controller(self._stop_controller)
                self._sender_thread.stop(force=True)
                # 增加等待时间到5秒，让线程池有时间清理
                self._sender_thread.wait(5000)
                if self._sender_thread.isRunning():
                    self._logger.warning("发送线程强制停止超时，可能仍在运行", "Engine")
            else:
                # 优雅停止模式：等待发送线程完成当前工作
                self._logger.debug("等待发送线程完成当前工作...", "Engine")
                # 传递停止控制器给发送线程
                if hasattr(self._sender_thread, 'set_stop_controller'):
                    self._sender_thread.set_stop_controller(self._stop_controller)
                self._sender_thread.stop(force=False)

                # 等待发送线程完成，使用更长的超时时间
                # 考虑到异步任务可能需要较长时间清理，使用30秒超时
                graceful_timeout = 30000  # 30秒
                wait_count = 0
                check_interval = 100  # 每100ms检查一次

                while self._sender_thread.isRunning() and wait_count < graceful_timeout / check_interval:
                    self._sender_thread.wait(check_interval)
                    wait_count += 1
                    # 检查是否仍在发送数据（不是在等待状态）
                    if hasattr(self._sender_thread, 'is_sending') and self._sender_thread.is_sending:
                        wait_count = 0  # 重置计数器，等待发送完成
                    elif not self._sender_thread.isRunning():
                        break  # 线程已自然结束

                if self._sender_thread.isRunning():
                    # 如果还在运行，记录警告
                    elapsed = wait_count * check_interval
                    self._logger.warning(
                        f"发送线程在优雅停止超时后仍在运行 | elapsed_ms={elapsed}",
                        "Engine"
                    )
                else:
                    self._logger.debug("发送线程已自然结束", "Engine")

    def pause(self) -> bool:
        """暂停工作流引擎

        Returns:
            是否暂停成功
        """
        if not self._running or self._paused:
            return False

        self._paused = True

        # 更新状态
        self._state_manager.set_status(WorkflowStatus.PAUSED)
        self._pipeline.pause()

        # 暂停异步线程
        if self._use_async:
            if self._collector_thread:
                self._collector_thread.pause()
            if self._sender_thread:
                self._sender_thread.pause()

        self._logger.info("工作流引擎已暂停", "Engine")
        self.signals.status_changed.emit("PAUSED", "工作流已暂停")

        return True

    def resume(self) -> bool:
        """恢复工作流引擎

        Returns:
            是否恢复成功
        """
        if not self._running or not self._paused:
            return False

        self._paused = False

        # 更新状态
        self._state_manager.set_status(WorkflowStatus.RUNNING)
        self._pipeline.resume()

        # 恢复异步线程
        if self._use_async:
            if self._collector_thread:
                self._collector_thread.resume()
            if self._sender_thread:
                self._sender_thread.resume()

        self._logger.info("工作流引擎已恢复", "Engine")
        self.signals.status_changed.emit("RUNNING", "工作流运行中")

        return True

    def update_config(self, config: WorkflowConfig) -> None:
        """更新工作流配置

        Args:
            config: 新配置
        """
        self._config = config
        self._logger.info("工作流配置已更新", "Engine")

    def run(self) -> None:
        """主循环（QThread.run）"""
        self._logger.info("工作流主循环开始", "Engine")

        # 初始化统计
        self._stats.start_time = datetime.now()

        if self._use_async:
            self._run_async()
        else:
            self._run_sync()

        # 清理
        self._cleanup()

    def _run_async(self) -> None:
        """异步模式主循环"""
        self._logger.info("使用异步工作流模式", "Engine")

        # 1. 创建缓存池
        self._cache = BatchCache(
            capacity=self._config.buffer_size if self._config.buffer_size > 0 else 10
        )
        self._logger.info(f"创建批次缓存池 | capacity={self._cache.capacity}", "Engine")

        # 2. 创建采集线程
        if self._collector_node:
            self._collector_thread = CollectorThread(
                collector=self._collector_node,
                cache=self._cache,
                startup_delay=self._config.collector_startup_delay,
                max_events_per_source=self._config.max_events_per_source if self._config.max_events_per_source > 0 else 1000,
                ai_batch_size=self._config.ai_batch_size,
            )
            # 传递停止控制器
            if hasattr(self._collector_thread, 'set_stop_controller'):
                self._collector_thread.set_stop_controller(self._stop_controller)
            self._connect_collector_signals()
        else:
            self._logger.warning("未设置采集器节点，跳过采集线程", "Engine")

        # 3. 创建发送线程
        if self._analyzer_node:
            # 创建分析器函数
            def analyzer_function(events: List[LogEvent]) -> Dict:
                """分析器函数，将事件传递给分析节点"""
                try:
                    result = self._analyzer_node.process(events)
                    return {
                        "success": result.success,
                        "processed": result.processed,
                        "errors": result.errors,
                        "message": result.message,
                        "data": result.data,
                    }
                except Exception as e:
                    self._logger.error(f"分析器异常: {e}", "Engine")
                    return {
                        "success": False,
                        "processed": 0,
                        "errors": 1,
                        "message": str(e),
                    }

            # 构建并发配置（TASK-5-9）
            # 尝试从 AI 配置获取 base_url
            base_url = "http://localhost:1234/v1"  # 默认本地
            try:
                from ..agent.config_registry import get_registry
                registry = get_registry()
                ai_config = registry.get_ai_config()
                if ai_config and "base_url" in ai_config:
                    base_url = ai_config["base_url"]
            except Exception:
                pass  # 使用默认值

            concurrency_config = {
                "local_model_concurrency": self._config.concurrency.local_model_concurrency,
                "remote_api_concurrency": self._config.concurrency.remote_api_concurrency,
                "adaptive_concurrency": self._config.concurrency.adaptive_concurrency,
                "max_concurrency": self._config.concurrency.max_concurrency,
                "concurrency_timeout": self._config.concurrency.concurrency_timeout,
                "base_url": base_url,  # 用于判断本地/远程模型
            }

            # 根据模型类型决定是否启用并发
            # 本地模型默认单线程（concurrency=1），远程 API 启用并发
            is_local_model = any(indicator in base_url for indicator in ["localhost", "127.0.0.1", "::1", "0.0.0.0"])
            enable_concurrent = not is_local_model or self._config.concurrency.local_model_concurrency > 1

            self._sender_thread = SenderThread(
                cache=self._cache,
                analyzer=analyzer_function,
                startup_delay=self._config.sender_startup_delay,
                concurrency_config=concurrency_config,
                enable_concurrent=enable_concurrent,
                result_storage=self._result_storage,  # 传递批量存储控制器
            )
            # 传递停止控制器
            if hasattr(self._sender_thread, 'set_stop_controller'):
                self._sender_thread.set_stop_controller(self._stop_controller)
            self._connect_sender_signals()
        else:
            self._logger.warning("未设置分析器节点，跳过发送线程", "Engine")

        # 4. 启动线程
        if self._collector_thread:
            self._logger.debug("启动采集线程", "Engine")
            self._collector_thread.start()

        if self._sender_thread:
            self._logger.debug("启动发送线程", "Engine")
            self._sender_thread.start()

        # 5. 等待完成（使用 BatchCache 完成确认机制）
        # 标志：是否已通知发送线程采集完成
        collect_done_notified = False

        # 标志：是否已记录等待日志（避免重复日志）
        sender_waiting_logged = False

        # 记录工作流开始时间（用于超时保护）
        workflow_start_time = datetime.now()
        last_progress_log_time = workflow_start_time

        # 从配置获取完成检查参数
        check_interval = self._config.completion.check_interval
        workflow_timeout = self._config.completion.workflow_timeout
        log_progress_interval = self._config.completion.log_progress_interval

        self._logger.debug(
            f"工作流完成等待开始 | timeout={workflow_timeout}s, "
            f"check_interval={check_interval}s, log_interval={log_progress_interval}s",
            "Engine"
        )

        while self._running and not self._stopping:
            # 检查暂停
            if self._paused:
                time.sleep(check_interval)
                continue

            # 计算已运行时间
            elapsed_time = (datetime.now() - workflow_start_time).total_seconds()

            # 超时保护：检查工作流是否超时
            if elapsed_time > workflow_timeout:
                self._logger.warning(
                    f"工作流运行超时 | elapsed={elapsed_time:.1f}s, timeout={workflow_timeout}s",
                    "Engine"
                )
                # 设置停止标志，让循环退出
                self._stopping = True
                break

            # 定期记录进度日志
            if (datetime.now() - last_progress_log_time).total_seconds() >= log_progress_interval:
                cache_size = self._cache.size if self._cache else 0
                collector_running = self._collector_thread.isRunning() if self._collector_thread else False
                sender_running = self._sender_thread.isRunning() if self._sender_thread else False

                self._logger.info(
                    f"工作流运行中 | elapsed={elapsed_time:.1f}s, "
                    f"collected={self._stats.total_collected}, analyzed={self._stats.total_analyzed}, "
                    f"cache_size={cache_size}, collector_running={collector_running}, "
                    f"sender_running={sender_running}",
                    "Engine"
                )
                last_progress_log_time = datetime.now()

            # 检查线程状态
            collector_done = (
                not self._collector_thread or
                not self._collector_thread.isRunning() or
                not self._collector_thread.is_collecting
            )

            # 检查发送线程是否仍在处理（isRunning 表示线程还活着）
            sender_thread_done = (
                not self._sender_thread or
                not self._sender_thread.isRunning()
            )

            # 优化：使用 BatchCache 完成确认机制判断工作流是否完成
            # 条件：采集完成 + 缓存池空且已确认 + 发送线程不在处理批次
            workflow_complete = False
            if collector_done and self._cache is not None:
                # 确认采集完成到 BatchCache
                if not collect_done_notified:
                    self._cache.confirm_collect_done()
                    collect_done_notified = True
                    self._logger.info("已确认采集完成到 BatchCache", "Engine")

                # 通知发送线程（保持向后兼容）
                if self._sender_thread:
                    self._sender_thread.set_collect_done()

                # 使用原子检查判断是否完成
                if self._cache.is_empty_and_done():
                    # 缓存池为空且采集已完成确认
                    if sender_thread_done:
                        # 发送线程已结束，工作流完成
                        total_elapsed = (datetime.now() - workflow_start_time).total_seconds()
                        self._logger.info(
                            f"工作流完成 | collector_done=True, cache_empty_and_done=True, "
                            f"sender_done=True, total_time={total_elapsed:.1f}s",
                            "Engine"
                        )
                        workflow_complete = True
                    else:
                        # 发送线程还在运行，等待其完成
                        # 只在状态首次变化时打印日志，避免循环重复
                        if not sender_waiting_logged:
                            self._logger.debug(
                                "等待发送线程完成 | cache_empty_and_done=True, sender_running=True",
                                "Engine"
                            )
                            sender_waiting_logged = True
                else:
                    # 缓存池不为空，重置等待日志标志（缓存可能再次变空）
                    sender_waiting_logged = False
            elif sender_thread_done:
                # 发送线程已结束但采集未完成，这是异常情况
                self._logger.warning(
                    "发送线程已结束但采集未完成，可能存在问题",
                    "Engine"
                )
                workflow_complete = True

            if workflow_complete:
                break

            # 使用配置的检查间隔
            time.sleep(check_interval)

        # 记录工作流结束原因
        total_elapsed = (datetime.now() - workflow_start_time).total_seconds()
        if self._stopping:
            self._logger.info(
                f"工作流收到停止请求，正在结束... | elapsed={total_elapsed:.1f}s",
                "Engine"
            )
        elif total_elapsed > workflow_timeout:
            self._logger.warning(
                f"工作流因超时而结束 | elapsed={total_elapsed:.1f}s, timeout={workflow_timeout}s",
                "Engine"
            )

        # 停止线程
        self._stop_async_threads()

    def _run_sync(self) -> None:
        """同步模式主循环（已废弃）"""
        self._logger.info("使用同步工作流模式（已废弃）", "Engine")

        # 主循环
        while self._running and not self._stopping:
            # 检查暂停
            if self._paused:
                time.sleep(0.5)
                continue

            try:
                # 执行一个批次
                self._execute_batch()

                # 等待下一个批次
                if not self._stopping:
                    time.sleep(self._config.collect_interval)

            except Exception as e:
                self._logger.error(f"主循环异常: {e}", "Engine")
                self._state_manager.increment_error()
                self.signals.error_occurred.emit(f"主循环异常: {str(e)}")

                # 严重错误时停止
                if "fatal" in str(e).lower() or self._stats.total_errors > 100:
                    self._stopping = True
                    self._state_manager.set_status(WorkflowStatus.ERROR)

    def _connect_collector_signals(self) -> None:
        """连接采集线程信号"""
        if not self._collector_thread:
            return

        # 使用引擎的信号跟踪方法连接
        self._connect_signal(
            self._collector_thread.collection_started,
            self._on_collection_started
        )
        self._connect_signal(
            self._collector_thread.batch_collected,
            self._on_batch_collected
        )
        self._connect_signal(
            self._collector_thread.collection_finished,
            self._on_collection_finished
        )
        self._connect_signal(
            self._collector_thread.error_occurred,
            self._on_collector_error
        )

    def _connect_sender_signals(self) -> None:
        """连接发送线程信号"""
        if not self._sender_thread:
            return

        # 使用引擎的信号跟踪方法连接
        self._connect_signal(
            self._sender_thread.sending_started,
            self._on_sending_started
        )
        self._connect_signal(
            self._sender_thread.batch_sent,
            self._on_batch_sent
        )
        self._connect_signal(
            self._sender_thread.batch_result,
            self._on_batch_result
        )
        self._connect_signal(
            self._sender_thread.sending_finished,
            self._on_sending_finished
        )
        self._connect_signal(
            self._sender_thread.error_occurred,
            self._on_sender_error
        )

    def _on_collection_started(self) -> None:
        """采集开始回调"""
        self._logger.debug("采集线程已启动", "Engine")

    def _on_batch_collected(self, batch_number: int, info: Dict) -> None:
        """批次采集完成回调"""
        self._stats.total_collected += 1
        self._stats.total_events_processed += info.get("event_count", 0)

        # 发射信号
        self.signals.batch_collected.emit(batch_number, info)
        self.signals.batch_started.emit(batch_number)

        # 更新进度
        self._emit_progress()

    def _on_collection_finished(self, total_batches: int, total_events: int) -> None:
        """采集完成回调"""
        self._logger.info(f"采集完成 | batches={total_batches}, events={total_events}", "Engine")

        # 通知发送线程预期批次数
        if self._sender_thread:
            self._sender_thread.set_total_batches(total_batches)

    def _on_collector_error(self, error: str) -> None:
        """采集错误回调"""
        self._logger.error(f"采集错误: {error}", "Engine")
        self._state_manager.increment_error()
        self.signals.error_occurred.emit(f"采集错误: {error}")

    def _on_sending_started(self) -> None:
        """发送开始回调"""
        self._logger.debug("发送线程已启动", "Engine")

    def _on_batch_sent(self, batch_number: int, info: Dict) -> None:
        """批次发送完成回调"""
        self._stats.total_sent += 1

        # 发射信号
        self.signals.batch_sent.emit(batch_number, info)

    def _on_batch_result(self, batch_number: int, result: Dict) -> None:
        """批次分析结果回调"""
        self._stats.total_analyzed += 1
        if result.get("success", False):
            self._stats.total_analysis_success += 1
        else:
            self._stats.total_errors += 1

        # 异步模式：使用批量存储保存分析结果 (TASK-3-2)
        if self._use_async and self._result_storage and self._analyzer_node:
            self._add_results_to_batch_storage()

        # 发射信号
        self.signals.batch_result.emit(batch_number, result)
        self.signals.batch_completed.emit(batch_number, result)

        # 更新进度
        self._emit_progress()

    def _add_results_to_batch_storage(self) -> None:
        """添加分析结果到批量存储 (TASK-3-2)

        从 AIAnalyzerNode 获取缓存的分析结果，
        添加到 ResultBatchStorage，达到批次大小时自动保存。
        """
        try:
            # 直接访问分析器节点的内部缓存（不使用属性返回的副本）
            if hasattr(self._analyzer_node, '_results_cache'):
                from ..models.analysis import AnalysisResult

                # 获取内部缓存的引用（不是副本）
                results: List[AnalysisResult] = self._analyzer_node._results_cache

                if results and self._result_storage:
                    # 将每个结果添加到批量存储
                    for analysis_result in results:
                        self._result_storage.add_result(
                            analysis_result,
                            trigger=FlushTrigger.BATCH_COUNT
                        )

                    self._logger.debug(
                        f"添加分析结果到批量存储 | count={len(results)}, "
                        f"pending={self._result_storage.pending_count}",
                        "Engine"
                    )

                    # 清空分析器节点的结果缓存
                    if hasattr(self._analyzer_node, 'clear_results_cache'):
                        self._analyzer_node.clear_results_cache()

        except Exception as e:
            self._logger.error(
                f"添加分析结果到批量存储异常: {e}",
                "Engine"
            )

    def _on_sending_finished(self, total_batches: int, successful_batches: int) -> None:
        """发送完成回调"""
        self._logger.info(
            f"发送完成 | total={total_batches}, successful={successful_batches}",
            "Engine"
        )

        # 异步模式：强制刷新批量存储中的所有待保存结果 (TASK-3-2)
        if self._use_async and self._result_storage and self._analyzer_node:
            # 1. 先处理分析器中可能剩余的结果
            if hasattr(self._analyzer_node, '_results_cache'):
                from ..models.analysis import AnalysisResult

                results: List[AnalysisResult] = self._analyzer_node._results_cache
                if results:
                    self._logger.info(
                        f"发现未保存的分析结果 | count={len(results)}，添加到批量存储...",
                        "Engine"
                    )
                    # 添加到批量存储（不触发自动刷新，稍后统一强制刷新）
                    for analysis_result in results:
                        self._result_storage.add_result(
                            analysis_result,
                            trigger=FlushTrigger.FORCE  # 使用 FORCE 触发器但立即flush
                        )

                    # 清空分析器缓存
                    if hasattr(self._analyzer_node, 'clear_results_cache'):
                        self._analyzer_node.clear_results_cache()

            # 2. 强制刷新批量存储中的所有待保存结果
            if not self._result_storage.is_empty:
                self._logger.info(
                    f"强制刷新批量存储 | pending_count={self._result_storage.pending_count}",
                    "Engine"
                )
                flushed = self._result_storage.flush()

                if flushed:
                    stats = self._result_storage.statistics
                    self._logger.info(
                        f"批量存储刷新成功 | flushed={stats.last_flush_count}, "
                        f"total_added={stats.total_added}, total_flushed={stats.total_flushed}",
                        "Engine"
                    )
                else:
                    self._logger.warning(
                        f"批量存储刷新失败 | pending={self._result_storage.pending_count}",
                        "Engine"
                    )

        # 发射分析完成信号
        self.signals.analysis_complete.emit(total_batches, successful_batches)

    def _on_sender_error(self, error: str) -> None:
        """发送错误回调"""
        self._logger.error(f"发送错误: {error}", "Engine")
        self._state_manager.increment_error()
        self.signals.error_occurred.emit(f"发送错误: {error}")

    def _execute_batch(self) -> None:
        """执行一个批次（同步模式，已废弃）"""
        with QMutexLocker(self._mutex):
            # 更新批次号
            self._stats.current_batch += 1
            batch_number = self._stats.current_batch

        # 发送批次开始信号
        self.signals.batch_started.emit(batch_number)

        # 更新状态
        self._state_manager.update_batch_progress(
            current_batch=batch_number,
        )

        self._logger.debug(f"开始执行批次 {batch_number}", "Engine")

        # 1. 采集事件（如果有采集器节点）
        events: List[LogEvent] = []
        if self._collector_node and self._collector_node.enabled:
            try:
                events = self._collector_node.collect(self._config.batch_size)

                # 更新采集统计
                self._stats.total_events_processed += len(events)

                self._logger.debug(
                    f"批次 {batch_number} 采集 {len(events)} 条事件",
                    "Engine"
                )

            except Exception as e:
                self._logger.error(f"采集失败: {e}", "Engine")
                self._state_manager.increment_error()
                self._state_manager.update_node_state(
                    node_name=self._collector_node.name,
                    status="error",
                    last_error=str(e),
                )

        # 2. 如果没有采集到事件，跳过处理
        if not events:
            self._logger.debug(f"批次 {batch_number} 无事件，跳过处理", "Engine")
            return

        # 3. 执行流水线
        try:
            result = self._pipeline.execute(events)

            # 更新统计
            self._stats.total_batches += 1
            self._stats.total_errors += result.total_errors

            # 更新状态
            self._state_manager.update_batch_progress(
                current_batch=batch_number,
                events_collected=len(events),
                events_processed=result.total_processed,
            )

            # 更新节点状态
            for node_name, node_result in result.node_results.items():
                self._state_manager.update_node_state(
                    node_name=node_name,
                    status="completed" if node_result.success else "error",
                    processed_count=node_result.processed,
                    error_count=node_result.errors,
                    last_error=node_result.message if not node_result.success else None,
                )

            # 发送批次完成信号
            self.signals.batch_completed.emit(batch_number, result.to_dict())

            # 发送进度更新信号
            self._emit_progress()

            self._logger.debug(
                f"批次 {batch_number} 完成 | processed={result.total_processed}, errors={result.total_errors}",
                "Engine"
            )

        except Exception as e:
            self._logger.error(f"批次执行异常: {e}", "Engine")
            self._state_manager.increment_error()
            self.signals.error_occurred.emit(f"批次 {batch_number} 执行异常: {str(e)}")

    def _emit_progress(self) -> None:
        """发送进度更新信号"""
        progress_data = {
            "current_batch": self._stats.current_batch,
            "total_batches": self._stats.total_batches,
            "total_events_processed": self._stats.total_events_processed,
            "total_errors": self._stats.total_errors,
            "duration_seconds": self._stats.duration_seconds,
            "status": self.status.name,
        }
        self.signals.progress_updated.emit(progress_data)

    def _cleanup(self) -> None:
        """清理资源"""
        self._logger.info("工作流主循环结束，清理资源", "Engine")

        self._running = False
        self._stats.end_time = datetime.now()

        # 1. 断开所有信号连接 (TASK-5-13)
        self.disconnect_signals()

        # 2. 调用线程的退出清理 (TASK-5-13)
        if self._use_async:
            if self._collector_thread:
                self._collector_thread.cleanup_on_exit()
            if self._sender_thread:
                self._sender_thread.cleanup_on_exit()

        # 3. 清理所有节点的资源
        for node in self._pipeline.nodes:
            if hasattr(node, 'cleanup'):
                try:
                    node.cleanup()
                except Exception as e:
                    self._logger.warning(f"清理节点 {node.name} 失败: {e}", "Engine")

        # 3.5 显式清理异步模式的特殊节点（这些节点不在 pipeline.nodes 中）
        if self._use_async:
            if self._analyzer_node and hasattr(self._analyzer_node, 'cleanup'):
                try:
                    self._analyzer_node.cleanup()
                    self._logger.debug("清理分析器节点完成", "Engine")
                except Exception as e:
                    self._logger.warning(f"清理分析器节点失败: {e}", "Engine")
            if self._storage_node and hasattr(self._storage_node, 'cleanup'):
                try:
                    self._storage_node.cleanup()
                    self._logger.debug("清理存储节点完成", "Engine")
                except Exception as e:
                    self._logger.warning(f"清理存储节点失败: {e}", "Engine")

        # 4. 清理异步线程
        if self._use_async:
            if self._collector_thread:
                self._collector_thread.deleteLater()
                self._collector_thread = None
            if self._sender_thread:
                self._sender_thread.deleteLater()
                self._sender_thread = None
            # 使用 is not None 而不是直接布尔检查，因为 BatchCache.__bool__ 在空池时返回 False
            if self._cache is not None:
                self._cache.clear()
                self._cache = None
            # 清理批量存储 (TASK-3-2)
            if self._result_storage:
                # 在清理前确保所有待保存结果都已刷新
                if not self._result_storage.is_empty:
                    self._logger.info(
                        f"清理前刷新批量存储 | pending={self._result_storage.pending_count}",
                        "Engine"
                    )
                    self._result_storage.flush()
                self._result_storage.clear()
                self._result_storage = None

        # 5. 保存最终状态
        self._state_manager.save()

        # 6. 发送完成信号
        success = self._stats.total_errors == 0
        message = f"工作流完成 | 批次={self._stats.total_batches}, 事件={self._stats.total_events_processed}"
        self.signals.workflow_finished.emit(success, message)

        self._logger.info(
            f"工作流引擎完成 | batches={self._stats.total_batches}, events={self._stats.total_events_processed}, errors={self._stats.total_errors}",
            "Engine"
        )

        # TASK-4-2: 完成后自动重置工作流状态
        if self._config.completion.auto_reset:
            self._logger.info(
                "自动重置已启用，开始重置工作流状态",
                "Engine"
            )
            reset_success = self.reset_workflow_state()
            if reset_success:
                self._logger.info("工作流状态自动重置成功", "Engine")
            else:
                self._logger.warning("工作流状态自动重置失败", "Engine")
        else:
            self._logger.info(
                "自动重置已禁用，工作流状态保持不变",
                "Engine"
            )

    # ========== 信号生命周期管理 (TASK-5-13) ==========

    def disconnect_signals(self) -> None:
        """断开所有信号连接

        防止内存泄漏，确保引擎析构前信号已断开。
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
                            "Engine"
                        )

            # 清空连接列表
            self._signal_connections.clear()
            self._signals_connected = False

            self._logger.info(
                f"引擎信号已断开 | disconnected={disconnected_count}",
                "Engine"
            )
        except Exception as e:
            self._logger.error(
                f"断开引擎信号异常 | error={e}",
                "Engine",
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

    def _on_state_changed(self, event: StateChangeEvent) -> None:
        """状态变更监听器"""
        # 可以在这里处理状态变更事件
        pass

    def reset(self) -> None:
        """重置引擎状态"""
        self._stats = EngineStatistics()
        self._state_manager.reset()
        self._pipeline.reset()

        # 重置停止控制器
        self._stop_controller.reset()

        # 重置控制标志
        self._running = False
        self._paused = False
        self._stopping = False

        self._logger.info("工作流引擎状态已重置", "Engine")

    def reset_workflow_state(self) -> bool:
        """重置工作流状态到初始状态 (TASK-4-1)

        完整重置工作流的所有状态，包括：
        - 统计信息
        - 缓存池（BatchCache）
        - 状态管理器（StateManager）
        - 流水线（Pipeline）
        - 停止控制器（StopController）
        - 批量存储（ResultBatchStorage）

        仅在引擎未运行时可调用。

        Returns:
            是否重置成功
        """
        # 安全检查：运行中不能重置
        if self._running:
            self._logger.warning(
                "重置失败: 工作流引擎正在运行中，请先停止",
                "Engine"
            )
            return False

        self._logger.info("开始重置工作流状态", "Engine")

        try:
            # 1. 重置统计信息
            self._stats = EngineStatistics()
            self._logger.debug("统计信息已重置", "Engine")

            # 2. 清空缓存池（如果存在）
            if self._cache is not None:
                removed_count = self._cache.clear()
                # 重置完成确认标志
                self._cache._collect_done_confirmed = False
                self._logger.info(
                    f"缓存池已清空 | removed={removed_count}",
                    "Engine"
                )

            # 3. 重置状态管理器
            self._state_manager.reset()
            self._logger.debug("状态管理器已重置", "Engine")

            # 4. 重置流水线
            self._pipeline.reset()
            self._logger.debug("流水线已重置", "Engine")

            # 5. 重置停止控制器
            self._stop_controller.reset()
            self._logger.debug("停止控制器已重置", "Engine")

            # 6. 清空批量存储（如果存在）
            if self._result_storage is not None:
                self._result_storage.clear()
                self._logger.debug("批量存储已清空", "Engine")

            # 7. 重置控制标志
            self._paused = False
            self._stopping = False
            self._logger.debug("控制标志已重置", "Engine")

            # 8. 通知 UI
            self.signals.status_changed.emit("IDLE", "工作流已重置")
            self._logger.info("工作流状态重置完成", "Engine")

            return True

        except Exception as e:
            self._logger.error(
                f"重置工作流状态失败: {e}",
                "Engine",
                exc=e
            )
            return False

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "workflow_id": self.workflow_id,
            "config": self._config.to_dict(),
            "status": self.status.name,
            "running": self._running,
            "paused": self._paused,
            "use_async": self._use_async,
            "statistics": self._stats.to_dict(),
            "pipeline": self._pipeline.to_dict(),
            "state": self._state_manager.to_dict(),
        }


# 导出
__all__ = [
    "WorkflowEngineSignals",
    "EngineStatistics",
    "WorkflowEngine",
]
