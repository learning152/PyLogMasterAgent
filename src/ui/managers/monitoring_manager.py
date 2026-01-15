# -*- coding: utf-8 -*-
"""监控管理器

管理工作流引擎的生命周期和监控状态。
使用工作流引擎替代旧的 WindowsEventCollector。
"""

from typing import Optional, Dict, Any, List
from pathlib import Path

from PyQt5.QtCore import QTimer, pyqtSignal
from PyQt5.QtWidgets import QAction, QLabel, QWidget

from .base_manager import BaseManager
from ...workflow.engine import WorkflowEngine, WorkflowEngineSignals
from ...ui.unified_state_manager import UnifiedStateManager
from ...workflow.config import WorkflowConfig, WorkflowConfigLoader
from ...workflow.nodes.collector import LogCollectorNode, MockCollectorNode
from ...workflow.nodes.analyzer import AIAnalyzerNode
from ...workflow.nodes.storage import ResultStoreNode
from ...workflow.notifier import CompletionNotifier
from ...models.config import AgentConfig
from ...models.log_event import LogEvent
from ...agent.app_logger import get_logger
from ...agent.config_registry import get_registry


class MonitoringManager(BaseManager):
    """监控管理器

    负责管理工作流引擎的启动、停止和状态更新。

    职责：
    1. 工作流引擎生命周期管理（启动/停止/暂停/恢复）
    2. 事件信号转发（保持与旧接口兼容）
    3. 监控UI状态更新
    4. 定时器管理
    5. 完成通知管理

    架构变更：
    - Phase 04: 使用 WorkflowEngine 替代 WindowsEventCollector
    - Phase 06: 使用异步工作流（CollectorThread + SenderThread）
    - 采集通过 LogCollectorNode
    - 分析通过 AIAnalyzerNode
    - 存储通过 ResultStoreNode
    - 完成通知通过 CompletionNotifier
    """

    # 监控状态信号
    monitoring_started = pyqtSignal()
    monitoring_stopped = pyqtSignal()
    monitoring_failed = pyqtSignal(str)  # 失败原因

    # 采集事件信号（兼容旧接口）
    events_collected = pyqtSignal(list)  # 采集到的事件
    collection_error = pyqtSignal(str)  # 采集错误
    collector_status_changed = pyqtSignal(str, str)  # 状态变化

    # 工作流特定信号
    batch_completed = pyqtSignal(int, dict)  # 批次完成
    progress_updated = pyqtSignal(dict)  # 进度更新
    analysis_complete = pyqtSignal(int, int)  # 分析完成（总批次，成功批次）
    data_refreshed = pyqtSignal()  # 数据已刷新（用于触发Dashboard更新）

    def __init__(self, config: AgentConfig, db_path: Path, parent_widget: Optional[QWidget] = None):
        """初始化监控管理器

        Args:
            config: Agent配置
            db_path: 数据库路径
            parent_widget: 父窗口，用于显示完成通知对话框
        """
        super().__init__("MonitoringManager")
        self.config = config
        self.db_path = db_path
        self._parent_widget = parent_widget

        # 工作流引擎（替代旧的 WindowsEventCollector）
        self._engine: Optional[WorkflowEngine] = None
        self._workflow_config: Optional[WorkflowConfig] = None

        # 定时器
        self._status_timer: Optional[QTimer] = None

        # 完成通知器
        self._completion_notifier: Optional[CompletionNotifier] = None

        # UI组件引用（外部设置）
        self._start_action: Optional[QAction] = None
        self._stop_action: Optional[QAction] = None
        self._start_toolbar_action: Optional[QAction] = None
        self._stop_toolbar_action: Optional[QAction] = None
        self._agent_status_label: Optional[QLabel] = None
        self._collector_status_label: Optional[QLabel] = None

        # 采集统计（用于兼容旧接口）
        self._collection_stats = {
            "total_collected": 0,
            "total_errors": 0,
        }

    def set_ui_components(
        self,
        start_action: QAction,
        stop_action: QAction,
        start_toolbar_action: QAction,
        stop_toolbar_action: QAction,
        agent_status_label: QLabel,
        collector_status_label: QLabel,
        reset_toolbar_action: Optional[QAction] = None,
    ) -> None:
        """设置UI组件引用

        Args:
            start_action: 开始菜单动作
            stop_action: 停止菜单动作
            start_toolbar_action: 开始工具栏动作
            stop_toolbar_action: 停止工具栏动作
            agent_status_label: Agent状态标签
            collector_status_label: 采集器状态标签
            reset_toolbar_action: 重置工具栏动作（可选）
        """
        self._start_action = start_action
        self._stop_action = stop_action
        self._start_toolbar_action = start_toolbar_action
        self._stop_toolbar_action = stop_toolbar_action
        self._reset_toolbar_action = reset_toolbar_action
        self._agent_status_label = agent_status_label
        self._collector_status_label = collector_status_label

    def _on_initialize(self) -> bool:
        """初始化管理器"""
        try:
            # 加载工作流配置
            loader = WorkflowConfigLoader()
            self._workflow_config = loader.load()

            # 创建状态定时器（设置父对象为 self，确保自动清理）
            self._status_timer = QTimer(self)
            self._status_timer.timeout.connect(self._update_status_bar)
            self._status_timer.setInterval(1000)
            return True
        except Exception as e:
            self._logger.error(f"初始化失败: {e}", self._name)
            return False

    def _on_shutdown(self) -> bool:
        """关闭管理器"""
        try:
            # 如果正在监控，先停止
            if self.is_running():
                self.stop()

            # 清理定时器
            if self._status_timer:
                self._status_timer.stop()
                self._status_timer = None

            return True
        except Exception as e:
            self._logger.error(f"关闭失败: {e}", self._name)
            return False

    def _create_workflow_engine(self) -> WorkflowEngine:
        """创建配置好的工作流引擎

        优先使用 WorkflowConfig（工作流配置标签页）的配置，
        只有在 WorkflowConfig 没有配置的情况下才使用 ConfigRegistry。

        Returns:
            配置好的 WorkflowEngine 实例
        """
        registry = get_registry()

        # 直接使用 WorkflowConfig 的配置（来自工作流配置标签页）
        # 这是用户配置的主要来源
        sources = self._workflow_config.sources
        batch_size = self._workflow_config.batch_size
        collect_interval = self._workflow_config.collect_interval
        max_events_per_source = self._workflow_config.max_events_per_source
        ai_batch_size = self._workflow_config.ai_batch_size
        buffer_size = self._workflow_config.buffer_size
        startup_mode = self._workflow_config.startup_mode

        self._logger.info(
            f"使用工作流配置 | sources={sources}, batch_size={batch_size}, "
            f"max_events_per_source={max_events_per_source}, ai_batch_size={ai_batch_size}, "
            f"buffer_size={buffer_size}, startup_mode={startup_mode}",
            self._name
        )

        # 创建引擎（使用异步模式）
        engine = WorkflowEngine(
            workflow_id="main_monitoring",
            config=self._workflow_config,
            db_path=self.db_path,
            use_async=True,  # 使用异步工作流模式
        )

        # 创建采集器节点
        collector_node = LogCollectorNode(
            name="collector",
            config={
                "sources": sources,
                "batch_size": batch_size,
                "db_path": str(self.db_path),
                "enable_position_tracking": True,
                "startup_mode": startup_mode,
            }
        )
        engine.set_collector_node(collector_node)

        # 创建AI分析节点（异步模式使用 set_analyzer_node）
        analyzer_config = self._workflow_config.get_node_config("analyzer")
        if analyzer_config.get("enabled", True):
            ai_config = registry.get("ai")
            analyzer_node = AIAnalyzerNode(
                name="analyzer",
                config={
                    "ai_config": ai_config,
                    "timeout": analyzer_config.get("timeout", 30),
                    "enabled": True,
                    "skip_on_unavailable": analyzer_config.get("fallback_enabled", True),
                    "ai_batch_size": self._workflow_config.ai_batch_size,
                }
            )
            engine.set_analyzer_node(analyzer_node)

        # 创建存储节点（异步模式下用于保存分析结果）
        storage_config = self._workflow_config.get_node_config("storage")
        storage_node = ResultStoreNode(
            name="storage",
            config={
                "db_path": str(self.db_path),
                "max_retries": storage_config.get("max_retries", 3),
                "retry_delay_ms": 1000,
                "store_events": True,
                "store_analysis": True,
            }
        )
        # 异步模式：使用 set_storage_node
        # 同步模式：使用 add_node（已废弃）
        if engine.use_async:
            engine.set_storage_node(storage_node)
        else:
            engine.add_node(storage_node)

        # 创建规则评估节点（如果启用）
        rules_config = self._workflow_config.get_node_config("rules")
        if rules_config.get("enabled", True):
            from ...workflow.nodes.rule_evaluation import RuleEvaluationNode
            rules_node = RuleEvaluationNode(
                name="rules",
                config={
                    "db_path": str(self.db_path),
                    "enable_actions": True,
                    "stop_on_first_match": False,
                }
            )
            engine.set_rules_node(rules_node)
            self._logger.info("规则评估节点已创建并连接", self._name)

        # 连接信号
        engine.signals.batch_started.connect(self._on_batch_started)
        engine.signals.batch_completed.connect(self._on_batch_completed)
        engine.signals.progress_updated.connect(self._on_progress_updated)
        engine.signals.error_occurred.connect(self._on_engine_error)
        engine.signals.workflow_started.connect(self._on_workflow_started)
        engine.signals.workflow_stopped.connect(self._on_workflow_stopped)
        engine.signals.workflow_finished.connect(self._on_workflow_finished)
        engine.signals.status_changed.connect(self._on_status_changed)

        # 连接异步工作流信号
        engine.signals.batch_collected.connect(self._on_batch_collected)
        engine.signals.batch_sent.connect(self._on_batch_sent)
        engine.signals.batch_result.connect(self._on_batch_result)
        engine.signals.analysis_complete.connect(self._on_analysis_complete)

        # 创建完成通知器
        if self._parent_widget:
            self._completion_notifier = CompletionNotifier(parent=self._parent_widget)

        return engine

    def start(self) -> bool:
        """启动监控

        Returns:
            是否启动成功
        """
        self._logger.info("尝试启动监控（工作流引擎）", self._name)

        if self.is_running():
            self._logger.info("监控已在运行中，跳过启动 | status=running", self._name)
            return True

        try:
            # 【修复】在启动前重新加载工作流配置，确保使用最新配置
            # 修复问题：用户修改配置保存后，_workflow_config 仍是旧值
            from ...workflow.config import WorkflowConfigLoader
            loader = WorkflowConfigLoader()
            self._workflow_config = loader.load()
            self._logger.info(
                f"工作流配置已重新加载 | sources={self._workflow_config.sources}, "
                f"enabled={self._workflow_config.enabled}",
                self._name
            )

            self._logger.debug(f"创建工作流引擎实例 | workflow_id=main_monitoring, db_path={self.db_path}", self._name)
            # 创建工作流引擎（使用最新配置）
            self._engine = self._create_workflow_engine()
            self._logger.debug("工作流引擎创建成功", self._name)

            # 启动引擎
            self._logger.debug("启动工作流引擎线程", self._name)
            self._engine.start()

            # 启动定时器
            if self._status_timer:
                self._status_timer.start()
                self._logger.debug("状态定时器已启动", self._name)

            # 更新UI控件（启用/禁用状态）
            self._update_monitoring_ui(True)
            self._logger.debug("监控UI控件已更新", self._name)

            # 使用统一状态管理器设置监控状态（自动通知Dashboard和StatusBar）
            unified_state = UnifiedStateManager()
            unified_state.set_monitoring_status(True)
            self._logger.debug("监控状态已通过UnifiedStateManager设置", self._name)

            # 重置统计
            self._collection_stats = {"total_collected": 0, "total_errors": 0}

            self.monitoring_started.emit()
            self.status_changed.emit("running", "监控运行中")
            self._logger.info("监控已启动（使用工作流引擎） | status=running, workflow_id=main_monitoring", self._name)
            return True

        except Exception as e:
            error_msg = f"启动监控失败: {type(e).__name__}: {e}"
            self._logger.error(f"{error_msg} | exception_type={type(e).__name__}", self._name, exc=e)
            self.monitoring_failed.emit(error_msg)
            self.error_occurred.emit(error_msg)
            return False

    def stop(self, force: bool = False) -> bool:
        """停止监控

        Args:
            force: 是否强制停止（True = 立即停止，False = 优雅停止）
                   优雅停止会等待当前批次处理完成（最多30秒）
                   强制停止会立即终止所有线程

        Returns:
            是否停止成功
        """
        mode_desc = "强制停止" if force else "优雅停止"
        self._logger.info(f"尝试停止监控 | mode={mode_desc}", self._name)

        if not self.is_running():
            self._logger.info("监控未在运行，跳过停止 | status=stopped", self._name)
            return True

        try:
            # 停止定时器
            if self._status_timer:
                self._status_timer.stop()
                self._logger.debug("状态定时器已停止", self._name)

            # 停止引擎（传递 force 参数）
            if self._engine:
                self._logger.debug(f"停止工作流引擎 | mode={mode_desc}", self._name)
                self._engine.stop(force=force)

                # 关键修复：等待引擎完全停止后再置为 None
                # 强制模式等待5秒，优雅模式等待15秒
                wait_time = 5000 if force else 15000
                wait_result = self._engine.wait(wait_time)

                if wait_result:
                    self._logger.debug(
                        f"工作流引擎已停止 | mode={mode_desc}, wait_ms={wait_time}",
                        self._name
                    )
                else:
                    self._logger.warning(
                        f"工作流引擎等待超时 | mode={mode_desc}, wait_ms={wait_time}, 可能仍在运行",
                        self._name
                    )

                # 无论是否超时，都置为 None，防止后续引用已停止的引擎
                self._engine = None

            # 更新UI控件（启用/禁用状态）
            self._update_monitoring_ui(False)
            self._logger.debug("监控UI控件已更新", self._name)

            # 使用统一状态管理器设置监控状态（自动通知Dashboard和StatusBar）
            unified_state = UnifiedStateManager()
            unified_state.set_monitoring_status(False)
            self._logger.debug("监控状态已通过UnifiedStateManager设置", self._name)

            self.monitoring_stopped.emit()
            self.status_changed.emit("stopped", f"监控已停止（{mode_desc}）")
            self._logger.info(f"监控已停止 | status=stopped, mode={mode_desc}, workflow_id=main_monitoring", self._name)
            return True

        except Exception as e:
            error_msg = f"停止监控失败: {type(e).__name__}: {e}"
            self._logger.error(f"{error_msg} | exception_type={type(e).__name__}", self._name, exc=e)
            self.error_occurred.emit(error_msg)
            return False

    def pause(self) -> bool:
        """暂停监控

        Returns:
            是否暂停成功
        """
        self._logger.info("尝试暂停监控", self._name)

        if not self.is_running():
            self._logger.warning("暂停失败: 监控未在运行 | status=stopped", self._name)
            return False

        try:
            if self._engine:
                self._logger.debug("暂停工作流引擎", self._name)
                self._engine.pause()
            self.status_changed.emit("paused", "监控已暂停")
            self._logger.info("监控已暂停 | status=paused", self._name)
            return True
        except Exception as e:
            error_msg = f"暂停监控失败: {type(e).__name__}: {e}"
            self._logger.error(f"{error_msg} | exception_type={type(e).__name__}", self._name, exc=e)
            self.error_occurred.emit(error_msg)
            return False

    def resume(self) -> bool:
        """恢复监控

        Returns:
            是否恢复成功
        """
        self._logger.info("尝试恢复监控", self._name)

        if not self.is_running():
            self._logger.warning("恢复失败: 监控未在运行 | status=stopped", self._name)
            return False

        try:
            if self._engine:
                self._logger.debug("恢复工作流引擎", self._name)
                self._engine.resume()
            self.status_changed.emit("running", "监控运行中")
            self._logger.info("监控已恢复 | status=running", self._name)
            return True
        except Exception as e:
            error_msg = f"恢复监控失败: {type(e).__name__}: {e}"
            self._logger.error(f"{error_msg} | exception_type={type(e).__name__}", self._name, exc=e)
            self.error_occurred.emit(error_msg)
            return False

    def is_running(self) -> bool:
        """检查是否正在监控

        Returns:
            是否正在运行
        """
        return self._engine is not None and self._engine.is_running

    def is_paused(self) -> bool:
        """检查是否已暂停

        Returns:
            是否已暂停
        """
        return self._engine is not None and self._engine.is_paused

    def reset_workflow_state(self) -> bool:
        """重置工作流状态到初始状态

        重置统计信息、状态管理器、流水线等组件。
        仅在监控未运行时可调用。

        Returns:
            是否重置成功
        """
        self._logger.info("尝试重置工作流状态", self._name)

        # 检查是否在运行
        if self.is_running():
            self._logger.warning("重置失败: 监控正在运行中 | status=running", self._name)
            return False

        try:
            # 重置统一状态管理器的监控状态
            unified_state = UnifiedStateManager()
            unified_state.set_monitoring_status(False)
            self._logger.debug("统一状态管理器已重置", self._name)

            # 重置统计信息
            self._collection_stats = {"total_collected": 0, "total_errors": 0}
            self._logger.debug("统计信息已重置", self._name)

            # 清空引擎引用（如果存在）
            if self._engine:
                # 调用引擎的 reset 方法重置内部状态
                self._engine.reset()
                self._logger.debug("工作流引擎状态已重置", self._name)

            # 更新状态栏
            self._update_status_bar()

            # 发射状态变更信号
            self.status_changed.emit("stopped", "工作流状态已重置")

            self._logger.info("工作流状态重置成功 | status=idle", self._name)
            return True

        except Exception as e:
            error_msg = f"重置工作流状态失败: {type(e).__name__}: {e}"
            self._logger.error(f"{error_msg} | exception_type={type(e).__name__}", self._name, exc=e)
            self.error_occurred.emit(error_msg)
            return False

    def get_engine(self) -> Optional[WorkflowEngine]:
        """获取工作流引擎实例

        Returns:
            工作流引擎实例，未运行时返回None
        """
        return self._engine

    def get_stats(self) -> Dict[str, Any]:
        """获取监控统计信息

        Returns:
            统计信息字典
        """
        base_stats = super().get_status()
        base_stats.update({
            "is_running": self.is_running(),
            "is_paused": self.is_paused(),
            "collection_stats": self._collection_stats,
        })

        if self._engine:
            base_stats["workflow_statistics"] = self._engine.statistics.to_dict()

        return base_stats

    def _update_monitoring_ui(self, is_monitoring: bool) -> None:
        """更新监控相关UI控件状态（仅启用/禁用）

        状态标签的文本更新由 UnifiedStateManager 通过信号驱动，
        不在此方法中直接设置。

        Args:
            is_monitoring: 是否正在监控
        """
        # 更新菜单和工具栏动作的启用/禁用状态
        if self._start_action:
            self._start_action.setEnabled(not is_monitoring)
        if self._stop_action:
            self._stop_action.setEnabled(is_monitoring)
        if self._start_toolbar_action:
            self._start_toolbar_action.setEnabled(not is_monitoring)
        if self._stop_toolbar_action:
            self._stop_toolbar_action.setEnabled(is_monitoring)
        # 重置按钮仅在未监控时可用
        if self._reset_toolbar_action:
            self._reset_toolbar_action.setEnabled(not is_monitoring)

        # 注意：状态标签由 UnifiedStateManager 通过信号自动更新
        # 不再在此处直接设置状态标签文本

    def _update_status_bar(self) -> None:
        """定时更新状态栏"""
        if self._engine and self._engine.is_running:
            stats = self._engine.statistics
            if self._collector_status_label:
                if self._engine.use_async:
                    # 异步模式显示采集和发送统计
                    self._collector_status_label.setText(
                        f"采集: 运行中 (采集 {stats.total_collected}, "
                        f"发送 {stats.total_sent}, "
                        f"分析 {stats.total_analyzed} 批次, "
                        f"{stats.total_events_processed} 条)"
                    )
                else:
                    # 同步模式显示批次进度
                    self._collector_status_label.setText(
                        f"采集: 运行中 (批次 {stats.current_batch}, "
                        f"{stats.total_events_processed} 条)"
                    )
        else:
            # 引擎未运行，确保状态栏显示已停止
            if self._collector_status_label:
                text = self._collector_status_label.text()
                if "运行中" in text:
                    self._collector_status_label.setText("采集: 已停止")

    # 工作流引擎信号处理

    def _on_batch_started(self, batch_number: int) -> None:
        """处理批次开始"""
        self._logger.debug(f"批次 {batch_number} 开始", self._name)

    def _on_batch_completed(self, batch_number: int, result: dict) -> None:
        """处理批次完成

        发送兼容的 events_collected 信号
        """
        processed = result.get("total_processed", 0)
        errors = result.get("total_errors", 0)

        self._collection_stats["total_collected"] += processed
        self._collection_stats["total_errors"] += errors

        # 发送兼容信号（使用空列表，因为工作流不返回原始事件）
        # 如果需要事件列表，可以从存储节点查询
        self.events_collected.emit([])

        # 发送工作流特定信号
        self.batch_completed.emit(batch_number, result)

    def _on_progress_updated(self, progress: dict) -> None:
        """处理进度更新"""
        self.progress_updated.emit(progress)

    def _on_engine_error(self, error: str) -> None:
        """处理引擎错误"""
        self.collection_error.emit(error)

    def _on_status_changed(self, status: str, description: str) -> None:
        """处理状态变化"""
        self.collector_status_changed.emit(status, description)

    def _on_workflow_started(self) -> None:
        """工作流启动完成"""
        self._logger.info("工作流引擎已启动", self._name)

    def _on_workflow_stopped(self) -> None:
        """工作流停止完成"""
        self._logger.info("工作流引擎已停止", self._name)

    def _on_workflow_finished(self, success: bool, message: str) -> None:
        """工作流自然完成（采集完成）

        Args:
            success: 是否成功
            message: 完成消息
        """
        self._logger.info(f"工作流自然完成 | success={success}, message={message}", self._name)

        # 【修复】停止状态定时器，避免定时器继续运行消耗资源
        if self._status_timer:
            self._status_timer.stop()
            self._logger.debug("状态定时器已停止（工作流完成）", self._name)

        # 更新UI控件（启用/禁用状态）
        self._update_monitoring_ui(False)

        # 使用统一状态管理器设置监控状态（自动通知Dashboard和StatusBar）
        unified_state = UnifiedStateManager()
        unified_state.set_monitoring_status(False)
        self._logger.debug("监控状态已通过UnifiedStateManager设置", self._name)

        # 清理引擎引用
        self._engine = None

        # 发射信号（确保停止刷新定时器）
        self.monitoring_stopped.emit()
        self.status_changed.emit("stopped", "监控已完成" if success else "监控已结束")

    # 异步工作流信号处理（Phase 06）

    def _on_batch_collected(self, batch_number: int, info: dict) -> None:
        """处理批次采集完成（异步模式）"""
        self._logger.debug(f"批次 {batch_number} 采集完成 | info={info}", self._name)
        # 更新统计
        self._collection_stats["total_collected"] += info.get("event_count", 0)

    def _on_batch_sent(self, batch_number: int, info: dict) -> None:
        """处理批次发送完成（异步模式）"""
        self._logger.debug(f"批次 {batch_number} 发送完成 | info={info}", self._name)

    def _on_batch_result(self, batch_number: int, result: dict) -> None:
        """处理批次分析结果（异步模式）"""
        success = result.get("success", False)
        processed = result.get("processed", 0)
        errors = result.get("errors", 0)

        self._logger.debug(
            f"批次 {batch_number} 分析完成 | success={success}, processed={processed}, errors={errors}",
            self._name
        )

        # 更新统计
        self._collection_stats["total_collected"] += processed
        self._collection_stats["total_errors"] += errors

        # 发送兼容信号
        self.events_collected.emit([])
        self.batch_completed.emit(batch_number, result)

    def _on_analysis_complete(self, total_batches: int, successful_batches: int) -> None:
        """处理分析完成（异步模式）

        在分析完成后触发数据刷新，确保Dashboard显示最新数据。
        """
        failed_batches = total_batches - successful_batches
        self._logger.info(
            f"分析完成 | total={total_batches}, successful={successful_batches}, failed={failed_batches}",
            self._name
        )

        # 触发数据刷新信号，通知MainWindow更新Dashboard
        self.data_refreshed.emit()

        # 显示完成通知对话框
        if self._completion_notifier:
            self._completion_notifier.show_completion_dialog(
                total_batches=total_batches,
                successful_batches=successful_batches,
                failed_batches=failed_batches,
                on_ok=self.stop,  # 点击确定后停止监控
            )

    # 兼容旧接口的方法

    def get_collector(self) -> Optional[Any]:
        """获取采集器实例（兼容接口）

        Returns:
            返回工作流引擎，用于向后兼容
        """
        return self._engine
