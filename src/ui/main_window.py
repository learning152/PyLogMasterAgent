# -*- coding: utf-8 -*-
"""Agent主窗口

实现PyQt5主窗口，包含菜单栏、工具栏、状态栏。
使用管理器组合模式集成业务逻辑组件。
"""

import logging
from pathlib import Path
from typing import Optional

from PyQt5.QtWidgets import (
    QMainWindow, QMenuBar, QToolBar, QStatusBar, QAction,
    QWidget, QVBoxLayout, QLabel, QTabWidget, QMessageBox,
    QFileDialog, QSplitter
)
from PyQt5.QtCore import pyqtSignal, Qt, QTimer, QByteArray
from PyQt5.QtGui import QIcon

# 日志级别映射
LOG_LEVEL_MAP = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}

from ..models.config import AgentConfig
from ..models.alert import Alert
from ..models.log_event import LogEvent
from ..models.stats import SystemStats
from ..models.dashboard_status import DashboardStatusManager
from ..agent.config_manager import ConfigManager
from ..agent.config_registry import ConfigRegistry, get_registry
from ..agent.app_logger import get_logger
from ..agent.operation_logger import OperationLogger, OperationType
from .window_state_manager import WindowStateManager
from .unified_state_manager import UnifiedStateManager
from ..engine.rule_engine import RuleEngine
from ..detector.statistical import StatisticalAnomalyDetector
from ..ai.local_analyzer import LocalAIAnalyzer
from ..alert.alert_manager import AlertManager
from ..repository.event_repository import EventRepository
from ..repository.alert_repository import AlertRepository
from ..report.generator import ReportGenerator, ReportData
from ..backup.manager import BackupManager
from ..repository.analysis_repository import AnalysisRepository
from .dashboard import Dashboard
from .config_dialog import ConfigDialog
from .rule_dialog import RuleManagerDialog
from .events_list_widget import EventsListWidget
from .alerts_widget import AlertsListWidget
from .analysis_results_widget import AnalysisResultsWidget

# 管理器导入
from .managers import (
    BaseManager,
    MonitoringManager,
    EventHandler,
    MenuController
)

# 检查 win32evtlog 模块可用性
try:
    import win32evtlog
    import win32con
    import win32api
    WIN32_AVAILABLE = True
except ImportError:
    WIN32_AVAILABLE = False


class AgentMainWindow(QMainWindow):
    """Agent主窗口

    使用管理器组合模式管理UI组件和生命周期：
    - MonitoringManager: 监控生命周期管理
    - EventHandler: 事件处理和协调
    - MenuController: 菜单操作和对话框管理
    """

    # 版本信息
    VERSION = "1.0.0"

    # PyQt信号定义（用于跨线程通信）
    log_collected = pyqtSignal(list)           # 日志采集完成
    alert_triggered = pyqtSignal(object)       # 告警触发
    stats_updated = pyqtSignal(object)         # 统计更新

    def __init__(self, config_path: Optional[Path] = None):
        """初始化主窗口

        Args:
            config_path: 配置文件路径
        """
        super().__init__()

        # 窗口标题
        self.setWindowTitle(f"PyLogMaster Agent v{self.VERSION}")
        self.setMinimumSize(1000, 700)

        # 初始化AppLogger
        self._logger = get_logger()

        # 初始化配置管理器
        if config_path is None:
            config_path = Path("config/agent_config.yaml")
        self.config_dir = config_path.parent
        self.config_manager = ConfigManager(config_dir=self.config_dir)
        self.config: AgentConfig = self.config_manager.load_config()

        # 初始化配置注册表（统一配置入口，传入已加载的配置避免重复加载）
        config_registry = get_registry()
        config_registry.set_config_manager(self.config_manager, self.config_dir, self.config)

        # 初始化窗口状态管理器
        self._state_manager = WindowStateManager(config_dir=self.config_dir)

        # 初始化操作日志记录器
        self._operation_logger = OperationLogger(log_dir=self.config_dir / "logs" / "operation")

        # 获取统一状态管理器（单例）
        self._unified_state = UnifiedStateManager()

        # 应用配置的日志级别
        self._apply_logger_level_from_config()

        # 数据库路径
        self.db_path = Path(self.config.database.path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        # 状态变量
        self._is_monitoring = False
        self._is_stopping = False  # 是否正在停止中
        self._stop_start_time = None  # 停止开始时间
        self._graceful_timeout = 30.0  # 优雅停止超时时间（秒）
        self._stop_update_timer: Optional[QTimer] = None  # 停止状态更新定时器

        # 初始化业务组件
        self._init_components()

        # 初始化管理器（使用组合模式）
        self._init_managers()

        # 设置UI
        self.setup_ui()

        # 连接信号
        self._connect_signals()

        # 注册并恢复窗口状态
        self._init_window_state()

        # 记录启动日志
        self._logger.info(
            f"Agent已启动, 版本: {self.VERSION}",
            "MainWindow"
        )

        # 记录窗口打开到操作日志
        self._operation_logger.log_window_open(
            window_name="MainWindow",
            ui_state=self._operation_logger.get_ui_snapshot(self),
            details={"version": self.VERSION}
        )

    def _init_components(self) -> None:
        """初始化业务组件"""
        # 规则引擎
        self.rule_engine = RuleEngine(self.db_path)
        self._logger.debug("规则引擎已初始化", "MainWindow")

        # 异常检测器
        self.anomaly_detector = StatisticalAnomalyDetector(
            threshold=self.config.anomaly_detection.sensitivity / 100
        )
        self._logger.debug("异常检测器已初始化", "MainWindow")

        # AI分析器
        self.ai_analyzer = LocalAIAnalyzer(config=self.config.ai)
        self._logger.debug("AI分析器已初始化", "MainWindow")

        # 告警管理器
        self.alert_manager = AlertManager()
        self._logger.debug("告警管理器已初始化", "MainWindow")

        # 事件仓库
        self.event_repository = EventRepository(self.db_path)
        self._logger.debug("事件仓库已初始化", "MainWindow")

        # 告警仓库
        self.alert_repository = AlertRepository(self.db_path)
        self._logger.debug("告警仓库已初始化", "MainWindow")

        # 分析结果仓库
        self.analysis_repository = AnalysisRepository(self.db_path)
        self._logger.debug("分析结果仓库已初始化", "MainWindow")

        # 报告生成器
        self.report_generator = ReportGenerator()
        self._logger.debug("报告生成器已初始化", "MainWindow")

        # 备份管理器
        self.backup_manager = BackupManager(
            config=self.config.database,
            config_dir=self.config_dir,
            data_dir=self.db_path.parent
        )
        self._logger.debug("备份管理器已初始化", "MainWindow")

    def _init_managers(self) -> None:
        """初始化管理器（组合模式）"""
        # 监控管理器
        self.monitoring_manager = MonitoringManager(
            config=self.config,
            db_path=self.db_path
        )
        self.monitoring_manager.initialize()
        self._logger.debug("监控管理器已初始化", "MainWindow")

        # 事件处理器
        self.event_handler = EventHandler()
        self.event_handler.set_components(
            rule_engine=self.rule_engine,
            anomaly_detector=self.anomaly_detector,
            ai_analyzer=self.ai_analyzer,
            alert_manager=self.alert_manager,
            event_repository=self.event_repository,
            alert_repository=self.alert_repository,
        )
        self.event_handler.initialize()
        self._logger.debug("事件处理器已初始化", "MainWindow")

        # 菜单控制器
        self.menu_controller = MenuController(
            main_window=self,
            operation_logger=self._operation_logger
        )
        self.menu_controller.set_components(
            config_manager=self.config_manager,
            rule_engine=self.rule_engine,
            event_repository=self.event_repository,
            alert_repository=self.alert_repository,
            report_generator=self.report_generator,
            backup_manager=self.backup_manager,
            ai_analyzer=self.ai_analyzer,
        )
        self.menu_controller.initialize()
        self._logger.debug("菜单控制器已初始化", "MainWindow")

    def _apply_logger_level_from_config(self) -> None:
        """应用配置的日志级别"""
        try:
            logger = get_logger()
            level_str = self.config.logger.level.upper()
            new_level = LOG_LEVEL_MAP.get(level_str, logging.INFO)
            logger.set_level(new_level)
            self._logger.info(f"日志级别已设置为: {level_str}", "MainWindow")
        except Exception as e:
            self._logger.warning(f"应用日志级别失败: {e}", "MainWindow")

    def _init_window_state(self) -> None:
        """初始化窗口状态管理

        注册窗口并恢复上次的窗口状态。
        """
        # 注册主窗口
        self._state_manager.register_window(self, "main_window")

        # 尝试加载并应用上次保存的状态
        if self._state_manager.has_state("main_window"):
            restored = self._state_manager.load_and_apply("main_window", self)
            if restored:
                self._logger.debug("窗口状态已恢复", "MainWindow")
            else:
                self._logger.debug("窗口状态恢复失败，使用默认状态", "MainWindow")
        else:
            self._logger.debug("无已保存的窗口状态，使用默认状态", "MainWindow")

        # 加载历史告警到 Dashboard
        self._load_recent_alerts_on_startup()

    def _load_recent_alerts_on_startup(self) -> None:
        """启动时加载历史告警

        从数据库加载最近的告警并显示到 Dashboard。
        """
        try:
            recent_alerts = self.alert_repository.get_recent_alerts(limit=50)
            if recent_alerts:
                self._dashboard.load_recent_alerts(recent_alerts)
                self._logger.info(f"已加载 {len(recent_alerts)} 条历史告警", "MainWindow")
            else:
                self._logger.debug("无历史告警", "MainWindow")
        except Exception as e:
            self._logger.warning(f"加载历史告警失败: {e}", "MainWindow")

    def setup_ui(self) -> None:
        """初始化UI"""
        # 创建菜单栏
        self._create_menu_bar()

        # 创建工具栏
        self._create_toolbar()

        # 创建状态栏
        self._create_status_bar()

        # 创建中央widget
        self._create_central_widget()

    def _create_menu_bar(self) -> None:
        """创建菜单栏"""
        menubar = self.menuBar()

        # 文件菜单
        file_menu = menubar.addMenu("文件(&F)")

        self._start_action = QAction("启动(&S)", self)
        self._start_action.setShortcut("Ctrl+S")
        self._start_action.setStatusTip("启动日志监控")
        self._start_action.triggered.connect(self.start_monitoring)
        file_menu.addAction(self._start_action)

        self._stop_action = QAction("停止(&T)", self)
        self._stop_action.setShortcut("Ctrl+T")
        self._stop_action.setStatusTip("停止日志监控")
        self._stop_action.setEnabled(False)
        self._stop_action.triggered.connect(self.stop_monitoring)
        file_menu.addAction(self._stop_action)

        self._reset_action = QAction("重置状态(&R)", self)
        self._reset_action.setShortcut("Ctrl+R")
        self._reset_action.setStatusTip("重置工作流状态到初始状态")
        self._reset_action.triggered.connect(self._reset_workflow_state)
        file_menu.addAction(self._reset_action)

        file_menu.addSeparator()

        exit_action = QAction("退出(&X)", self)
        exit_action.setShortcut("Ctrl+Q")
        exit_action.setStatusTip("退出程序")
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        # 配置菜单
        config_menu = menubar.addMenu("配置(&C)")

        config_action = QAction("配置(&O)", self)
        config_action.setShortcut("Ctrl+O")
        config_action.setStatusTip("打开配置对话框")
        config_action.triggered.connect(self._open_config_dialog)
        config_menu.addAction(config_action)

        rule_action = QAction("规则管理(&R)", self)
        rule_action.setStatusTip("管理检测规则")
        rule_action.triggered.connect(self._open_rule_dialog)
        config_menu.addAction(rule_action)

        # 帮助菜单
        help_menu = menubar.addMenu("帮助(&H)")

        about_action = QAction("关于(&A)", self)
        about_action.setStatusTip("关于本程序")
        about_action.triggered.connect(self._show_about)
        help_menu.addAction(about_action)

    def _create_toolbar(self) -> None:
        """创建工具栏"""
        toolbar = self.addToolBar("主工具栏")
        toolbar.setMovable(False)

        # 启动按钮
        self._start_toolbar_action = QAction("启动", self)
        self._start_toolbar_action.triggered.connect(self.start_monitoring)
        toolbar.addAction(self._start_toolbar_action)

        # 停止按钮（优雅停止）
        self._stop_toolbar_action = QAction("停止", self)
        self._stop_toolbar_action.setEnabled(False)
        self._stop_toolbar_action.setStatusTip("优雅停止（等待当前批次完成）")
        self._stop_toolbar_action.triggered.connect(self.stop_monitoring)
        toolbar.addAction(self._stop_toolbar_action)

        # 强制停止按钮（初始隐藏）
        self._force_stop_toolbar_action = QAction("强制停止", self)
        self._force_stop_toolbar_action.setEnabled(False)
        self._force_stop_toolbar_action.setVisible(False)
        self._force_stop_toolbar_action.setStatusTip("立即停止工作流")
        self._force_stop_toolbar_action.triggered.connect(self.force_stop_monitoring)
        toolbar.addAction(self._force_stop_toolbar_action)

        self._reset_toolbar_action = QAction("重置", self)
        self._reset_toolbar_action.setStatusTip("重置工作流状态")
        self._reset_toolbar_action.triggered.connect(self._reset_workflow_state)
        toolbar.addAction(self._reset_toolbar_action)

        toolbar.addSeparator()

        # 配置按钮
        config_action = QAction("配置", self)
        config_action.triggered.connect(self._open_config_dialog)
        toolbar.addAction(config_action)

        # 刷新按钮
        refresh_action = QAction("刷新", self)
        refresh_action.triggered.connect(self._refresh)
        toolbar.addAction(refresh_action)

    def _create_status_bar(self) -> None:
        """创建状态栏"""
        status_bar = self.statusBar()

        # Agent状态
        self._agent_status_label = QLabel("Agent: 已停止")
        self._agent_status_label.setMinimumWidth(120)
        status_bar.addWidget(self._agent_status_label)

        # 采集状态
        self._collector_status_label = QLabel("采集: 未启动")
        self._collector_status_label.setMinimumWidth(150)
        status_bar.addWidget(self._collector_status_label)

        # AI连接状态
        self._ai_status_label = QLabel("AI: 未连接")
        self._ai_status_label.setMinimumWidth(150)
        status_bar.addWidget(self._ai_status_label)

        # 数据库状态
        self._db_status_label = QLabel("数据库: 正常")
        self._db_status_label.setMinimumWidth(150)
        status_bar.addWidget(self._db_status_label)

        # 统计信息
        self._stats_label = QLabel("事件: 0")
        status_bar.addPermanentWidget(self._stats_label)

    def _create_central_widget(self) -> None:
        """创建中央widget"""
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        layout = QVBoxLayout(central_widget)
        layout.setContentsMargins(10, 10, 10, 10)

        # 创建标签页
        self._tab_widget = QTabWidget()
        self._tab_widget.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self._tab_widget)

        # 仪表盘页面
        self._dashboard = Dashboard()
        self._tab_widget.addTab(self._dashboard, "仪表盘")

        # 事件列表页面
        self._events_list = EventsListWidget(self.event_repository)
        self._tab_widget.addTab(self._events_list, "事件")

        # 告警列表页面
        self._alerts_list = AlertsListWidget(self.alert_repository)
        self._tab_widget.addTab(self._alerts_list, "告警")

        # 分析结果页面
        self._analysis_results = AnalysisResultsWidget(
            self.analysis_repository,
            operation_logger=self._operation_logger
        )
        self._tab_widget.addTab(self._analysis_results, "分析结果")

    def _on_tab_changed(self, index: int) -> None:
        """标签页变化处理

        Args:
            index: 新标签页索引
        """
        tab_names = ["仪表盘", "事件", "告警", "分析结果"]
        tab_name = tab_names[index] if 0 <= index < len(tab_names) else f"Tab_{index}"

        # 记录标签页切换
        self._operation_logger.log_action(
            window_name="MainWindow",
            action=OperationType.TAB_CHANGE,
            details={
                "from_index": self._tab_widget.currentIndex(),
                "to_index": index,
                "tab_name": tab_name
            },
            ui_state=self._operation_logger.get_ui_snapshot(self)
        )

        # 切换到 Dashboard 时触发一次刷新
        if tab_name == "仪表盘":
            self._refresh()

        # 切换到事件或告警标签页时刷新数据
        if index == 1:  # 事件标签页
            self._events_list.refresh()
        elif index == 2:  # 告警标签页
            self._alerts_list.refresh()
        elif index == 3:  # 分析结果标签页
            self._analysis_results.refresh()

    def _connect_signals(self) -> None:
        """连接信号"""
        # 监听内部信号
        self.log_collected.connect(self._on_events_collected)
        self.alert_triggered.connect(self._on_alert_triggered)
        self.stats_updated.connect(self._on_stats_updated)

        # 连接管理器信号
        # MonitoringManager 信号
        self.monitoring_manager.events_collected.connect(self._on_events_collected)
        self.monitoring_manager.collection_error.connect(self._on_collection_error)
        self.monitoring_manager.collector_status_changed.connect(self._on_status_changed)
        self.monitoring_manager.monitoring_started.connect(self._on_monitoring_started)
        self.monitoring_manager.monitoring_stopped.connect(self._on_monitoring_stopped)
        self.monitoring_manager.data_refreshed.connect(self._refresh)  # 分析完成后刷新Dashboard

        # EventHandler 信号
        self.event_handler.alert_triggered.connect(self._on_alert_triggered)

        # MenuController 信号
        self.menu_controller.config_changed.connect(self._on_config_changed)
        self.menu_controller.rules_changed.connect(self._on_rules_changed)
        self.menu_controller.data_refreshed.connect(self._refresh)

        # 连接Dashboard信号
        self._dashboard.refresh_requested.connect(self._refresh)

        # 连接统一状态管理器信号
        self._connect_state_signals()

        # 设置管理器UI组件引用
        self._setup_manager_ui_refs()

        # 从统一状态管理器同步初始状态到StatusBar
        self._sync_initial_status()

    def _connect_state_signals(self) -> None:
        """连接统一状态管理器的信号

        订阅UnifiedStateManager的状态变更信号，自动更新StatusBar。
        """
        us = self._unified_state

        # 连接状态变更信号
        us.agent_status_changed.connect(self._on_agent_status_changed)
        us.collector_status_changed.connect(self._on_collector_status_changed)
        us.ai_status_changed.connect(self._on_ai_status_changed)
        us.db_status_changed.connect(self._on_db_status_changed)
        us.stats_changed.connect(self._on_stats_changed)

        self._logger.debug("状态信号已连接", "MainWindow")

    def _on_agent_status_changed(self, running: bool) -> None:
        """Agent状态变更处理

        Args:
            running: 是否运行中
        """
        self._agent_status_label.setText(
            f"Agent: {'运行中' if running else '已停止'}"
        )

    def _on_collector_status_changed(self, running: bool) -> None:
        """采集状态变更处理

        Args:
            running: 是否运行中
        """
        self._collector_status_label.setText(
            f"采集: {'运行中' if running else '已停止'}"
        )

    def _on_ai_status_changed(self, connected: bool) -> None:
        """AI状态变更处理

        Args:
            connected: 是否已连接
        """
        self._ai_status_label.setText(
            f"AI: {'已连接' if connected else '未连接'}"
        )

    def _on_db_status_changed(self, status: str, color: str) -> None:
        """数据库状态变更处理

        Args:
            status: 状态文本
            color: 状态颜色
        """
        self._db_status_label.setText(f"数据库: {status}")
        # 可选：设置标签颜色
        self._db_status_label.setStyleSheet(f"color: {color};")

    def _on_stats_changed(self, stats: dict) -> None:
        """统计信息变更处理

        Args:
            stats: 统计信息字典
        """
        total = stats.get("total_events", 0)
        self._stats_label.setText(f"事件: {total}")

    def _sync_initial_status(self) -> None:
        """从统一状态管理器同步初始状态到StatusBar

        在信号连接后调用，确保StatusBar显示正确的初始状态。
        UnifiedStateManager已从配置文件加载状态。
        """
        us = self._unified_state

        # 同步Agent状态
        self._on_agent_status_changed(us.is_agent_running())

        # 同步采集器状态
        self._on_collector_status_changed(us.is_collector_running())

        # 同步AI状态
        self._on_ai_status_changed(us.is_ai_connected())

        # 同步数据库状态
        status, color = us.get_db_status()
        self._on_db_status_changed(status, color)

        # 同步统计信息
        stats = us.get_stats()
        if stats:
            self._on_stats_changed(stats)

        self._logger.debug("初始状态已同步到StatusBar", "MainWindow")

    def _setup_manager_ui_refs(self) -> None:
        """设置管理器UI组件引用"""
        # MonitoringManager UI引用
        if hasattr(self, '_start_action') and hasattr(self, '_stop_action'):
            self.monitoring_manager.set_ui_components(
                start_action=self._start_action,
                stop_action=self._stop_action,
                start_toolbar_action=self._start_toolbar_action,
                stop_toolbar_action=self._stop_toolbar_action,
                reset_toolbar_action=self._reset_toolbar_action,
                agent_status_label=self._agent_status_label,
                collector_status_label=self._collector_status_label,
            )

        # MenuController UI引用
        self.menu_controller.set_stats_signal(self.stats_updated)

    def start_monitoring(self) -> None:
        """启动监控（委托给 MonitoringManager）"""
        self._logger.info("尝试启动监控", "MainWindow")

        # 检查是否已在运行
        if self._is_monitoring:
            self._logger.info("监控已在运行中，跳过启动 | status=running", "MainWindow")
            return

        # 检查 win32evtlog 模块可用性
        self._logger.debug(f"检查 win32evtlog 可用性 | WIN32_AVAILABLE={WIN32_AVAILABLE}", "MainWindow")
        if not WIN32_AVAILABLE:
            self._logger.error("win32evtlog模块不可用，无法启动监控 | error=pywin32_not_installed", "MainWindow")
            QMessageBox.warning(
                self,
                "启动失败",
                "win32evtlog模块不可用，请确保已安装pywin32。\n"
                "运行: pip install pywin32"
            )
            return

        try:
            self._logger.debug("调用 MonitoringManager.start()", "MainWindow")
            success = self.monitoring_manager.start()
            self._logger.debug(f"MonitoringManager.start() 返回: {success} | success={success}", "MainWindow")

            if success:
                self._is_monitoring = True
                self._logger.info("监控已启动 | status=running, manager=MonitoringManager", "MainWindow")
            else:
                self._logger.error("监控启动失败: MonitoringManager.start() 返回 False | success=False", "MainWindow")
                QMessageBox.critical(
                    self,
                    "启动失败",
                    "监控启动失败，请查看日志"
                )
        except Exception as e:
            self._logger.error(f"启动监控异常: {type(e).__name__}: {e} | exception_type={type(e).__name__}", "MainWindow", exc=e)
            QMessageBox.critical(
                self,
                "启动失败",
                f"启动监控失败: {e}"
            )

    def stop_monitoring(self) -> None:
        """优雅停止监控（等待当前批次完成）

        第一次点击启动优雅停止，显示强制停止按钮。
        """
        from datetime import datetime

        self._logger.info("尝试优雅停止监控", "MainWindow")

        # 检查是否在运行
        if not self._is_monitoring:
            self._logger.info("监控未在运行，跳过停止 | status=stopped", "MainWindow")
            return

        # 如果已经在停止中，忽略
        if self._is_stopping:
            self._logger.info("已在停止中，忽略重复请求 | status=stopping", "MainWindow")
            return

        try:
            # 记录停止开始时间
            self._stop_start_time = datetime.now()
            self._is_stopping = True

            # 更新UI显示停止中状态
            self._update_stop_ui_start()

            # 启动停止状态更新定时器
            self._start_stop_update_timer()

            # 调用优雅停止
            self._logger.debug("调用 MonitoringManager.stop(force=False)", "MainWindow")
            success = self.monitoring_manager.stop(force=False)
            self._logger.debug(f"MonitoringManager.stop() 返回: {success} | success={success}", "MainWindow")

            if success:
                self._logger.info("优雅停止请求已发送 | mode=graceful", "MainWindow")
                # 注意：不立即设置 _is_monitoring = False
                # 等待实际停止完成后再设置
            else:
                self._is_stopping = False
                self._update_stop_ui_cancel()
                self._logger.warning("优雅停止失败: MonitoringManager.stop() 返回 False | success=False", "MainWindow")

        except Exception as e:
            self._is_stopping = False
            self._update_stop_ui_cancel()
            self._logger.error(f"停止监控异常: {type(e).__name__}: {e} | exception_type={type(e).__name__}", "MainWindow", exc=e)

    def force_stop_monitoring(self) -> None:
        """强制停止监控（立即终止）

        跳过等待当前批次完成，立即终止所有线程。
        """
        self._logger.info("尝试强制停止监控", "MainWindow")

        # 检查是否在运行
        if not self._is_monitoring:
            self._logger.info("监控未在运行，跳过强制停止 | status=stopped", "MainWindow")
            return

        try:
            # 停止更新定时器
            self._stop_stop_update_timer()

            # 更新UI显示强制停止中
            self._stop_toolbar_action.setText("强制停止中...")
            self._stop_toolbar_action.setEnabled(False)
            if hasattr(self, '_force_stop_toolbar_action'):
                self._force_stop_toolbar_action.setEnabled(False)

            # 调用强制停止
            self._logger.debug("调用 MonitoringManager.stop(force=True)", "MainWindow")
            success = self.monitoring_manager.stop(force=True)
            self._logger.debug(f"MonitoringManager.stop(force=True) 返回: {success} | success={success}", "MainWindow")

            if success:
                self._is_monitoring = False
                self._is_stopping = False
                self._logger.info("强制停止成功 | mode=force, status=stopped", "MainWindow")
                # UI会在 monitoring_stopped 信号中重置
            else:
                self._logger.warning("强制停止失败: MonitoringManager.stop(force=True) 返回 False | success=False", "MainWindow")

        except Exception as e:
            self._is_stopping = False
            self._logger.error(f"强制停止异常: {type(e).__name__}: {e} | exception_type={type(e).__name__}", "MainWindow", exc=e)

    def _start_stop_update_timer(self) -> None:
        """启动停止状态更新定时器"""
        if self._stop_update_timer is None:
            self._stop_update_timer = QTimer(self)  # 设置父对象，确保自动清理
            self._stop_update_timer.timeout.connect(self._update_stop_ui_progress)

        # 每100ms更新一次UI
        self._stop_update_timer.start(100)
        self._logger.debug("停止状态更新定时器已启动", "MainWindow")

    def _stop_stop_update_timer(self) -> None:
        """停止停止状态更新定时器"""
        if self._stop_update_timer and self._stop_update_timer.isActive():
            self._stop_update_timer.stop()
            self._logger.debug("停止状态更新定时器已停止", "MainWindow")

    def _update_stop_ui_start(self) -> None:
        """更新UI为停止中状态

        隐藏停止按钮，显示强制停止按钮。
        """
        # 更新菜单停止按钮
        self._stop_action.setText("停止中...")
        self._stop_action.setEnabled(False)

        # 更新工具栏停止按钮
        self._stop_toolbar_action.setText("停止中...")
        self._stop_toolbar_action.setEnabled(False)

        # 显示强制停止按钮
        if hasattr(self, '_force_stop_toolbar_action'):
            self._force_stop_toolbar_action.setEnabled(True)
            self._force_stop_toolbar_action.setVisible(True)

        # 更新状态栏
        self._collector_status_label.setText("采集: 正在优雅停止... (30/30s)")

        self._logger.debug("停止UI已更新 | status=stopping", "MainWindow")

    def _update_stop_ui_progress(self) -> None:
        """更新停止进度UI

        由定时器定期调用，显示剩余时间。
        """
        if not self._is_stopping or self._stop_start_time is None:
            return

        from datetime import datetime
        elapsed = (datetime.now() - self._stop_start_time).total_seconds()
        remaining = max(0.0, self._graceful_timeout - elapsed)

        # 更新状态栏显示倒计时
        self._collector_status_label.setText(f"采集: 正在优雅停止... ({remaining:.0f}/{self._graceful_timeout:.0f}s)")

        # 如果超时，自动切换到强制停止
        if remaining <= 0:
            self._logger.warning("优雅停止超时，自动切换到强制停止 | timeout=30s", "MainWindow")
            self.force_stop_monitoring()

    def _update_stop_ui_cancel(self) -> None:
        """取消停止UI状态

        恢复UI到正常监控状态。
        """
        self._stop_stop_update_timer()

        # 恢复菜单停止按钮
        self._stop_action.setText("停止(&T)")
        self._stop_action.setEnabled(True)

        # 恢复工具栏停止按钮
        self._stop_toolbar_action.setText("停止")
        self._stop_toolbar_action.setEnabled(True)

        # 隐藏强制停止按钮
        if hasattr(self, '_force_stop_toolbar_action'):
            self._force_stop_toolbar_action.setEnabled(False)
            self._force_stop_toolbar_action.setVisible(False)

        self._logger.debug("停止UI已恢复 | status=monitoring", "MainWindow")

    def _reset_workflow_state(self) -> None:
        """重置工作流状态（带确认对话框）"""
        self._logger.info("尝试重置工作流状态", "MainWindow")

        # 检查是否在运行
        if self._is_monitoring:
            QMessageBox.warning(
                self,
                "无法重置",
                "监控正在运行中，请先停止监控后再重置状态。"
            )
            self._logger.info("重置失败: 监控正在运行 | status=running", "MainWindow")
            return

        # 显示确认对话框
        reply = QMessageBox.question(
            self,
            "确认重置",
            "确定要重置工作流状态吗？\n\n"
            "这将清空所有统计数据和工作流状态，"
            "但不会影响已保存的事件和分析结果。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply != QMessageBox.Yes:
            self._logger.info("用户取消重置操作", "MainWindow")
            return

        try:
            self._logger.debug("调用 MonitoringManager.reset_workflow_state()", "MainWindow")
            success = self.monitoring_manager.reset_workflow_state()
            self._logger.debug(f"reset_workflow_state() 返回: {success} | success={success}", "MainWindow")

            if success:
                # 记录操作日志
                self._operation_logger.log_action(
                    window_name="MainWindow",
                    action=OperationType.CONFIG_CHANGE,  # 重用 CONFIG_CHANGE 作为配置/状态变更
                    details={"action": "reset_workflow_state"},
                    ui_state=self._operation_logger.get_ui_snapshot(self),
                    result="success"
                )

                # 显示成功提示
                QMessageBox.information(
                    self,
                    "重置成功",
                    "工作流状态已重置到初始状态。"
                )
                self._logger.info("工作流状态重置成功 | status=idle", "MainWindow")
            else:
                # 显示失败提示
                QMessageBox.warning(
                    self,
                    "重置失败",
                    "重置工作流状态失败，请查看日志。"
                )
                self._logger.warning("工作流状态重置失败 | success=False", "MainWindow")
        except Exception as e:
            self._logger.error(f"重置工作流状态异常: {type(e).__name__}: {e} | exception_type={type(e).__name__}", "MainWindow", exc=e)
            QMessageBox.critical(
                self,
                "重置异常",
                f"重置工作流状态时发生异常:\n{e}"
            )

    def _update_monitoring_ui(self, is_monitoring: bool) -> None:
        """更新监控相关UI状态（已委托给 MonitoringManager，保留接口兼容）"""
        # MonitoringManager 内部处理UI更新
        pass

    def _on_events_collected(self, events: list) -> None:
        """处理采集到的事件

        Args:
            events: 事件列表
        """
        if not events:
            return

        # 更新统计
        stats = self.event_repository.get_stats()
        # 传递 events 参数给信号，用于图表渲染
        self.stats_updated.emit(stats, events)

        # 自动刷新事件列表
        if hasattr(self, '_events_list') and self._events_list:
            self._events_list.refresh()
            self._logger.debug(f"采集完成后自动刷新事件列表，共 {len(events)} 条新事件", "MainWindow")

        # TODO: 处理事件（规则评估、异常检测、AI分析）
        # 这部分将在后续集成任务中完成

    def _on_collection_error(self, error: str) -> None:
        """处理采集错误

        Args:
            error: 错误消息
        """
        self._logger.error(f"采集错误: {error}", "MainWindow")
        self._collector_status_label.setText(f"采集: 错误 - {error}")

    def _on_status_changed(self, status: str, description: str) -> None:
        """处理状态变化

        Args:
            status: 状态
            description: 描述
        """
        self._collector_status_label.setText(f"采集: {description}")

    def _on_monitoring_started(self) -> None:
        """监控启动处理

        当监控启动时，启动Dashboard自动刷新。
        """
        self._dashboard.start_refresh(5000)
        self._logger.debug("监控启动，Dashboard自动刷新已开启", "MainWindow")

    def _on_monitoring_stopped(self) -> None:
        """监控停止处理

        当监控停止时，停止Dashboard自动刷新并重置UI状态。
        """
        # 停止Dashboard自动刷新
        self._dashboard.stop_refresh()

        # 重置停止相关状态
        self._is_monitoring = False
        self._is_stopping = False

        # 停止更新定时器
        self._stop_stop_update_timer()

        # 重置UI按钮状态
        self._stop_action.setText("停止(&T)")
        self._stop_action.setEnabled(False)
        self._stop_toolbar_action.setText("停止")
        self._stop_toolbar_action.setEnabled(False)

        # 隐藏强制停止按钮
        if hasattr(self, '_force_stop_toolbar_action'):
            self._force_stop_toolbar_action.setEnabled(False)
            self._force_stop_toolbar_action.setVisible(False)

        self._logger.debug("监控停止，UI状态已重置", "MainWindow")

    def _on_alert_triggered(self, alert: Alert) -> None:
        """处理告警触发

        Args:
            alert: 告警对象
        """
        self._logger.warning(
            f"告警触发: [{alert.severity.value}] {alert.title}",
            "MainWindow"
        )

        # 添加告警到Dashboard
        self._dashboard.add_alert(alert)

    def _on_stats_updated(self, stats, events=None) -> None:
        """处理统计更新

        Args:
            stats: 统计信息 (dict 或 SystemStats)
            events: 事件列表，用于图表渲染
        """
        # 支持字典和SystemStats对象
        if hasattr(stats, 'total_events'):
            total = stats.total_events
        elif isinstance(stats, dict):
            total = stats.get("total_events", 0)
        else:
            total = 0
        self._stats_label.setText(f"事件: {total}")

        # 更新Dashboard统计（同时传入 events 用于图表渲染）
        if hasattr(stats, 'total_events'):
            # SystemStats对象
            self._dashboard.update_stats(stats, events)
        elif isinstance(stats, dict):
            # 字典转换为SystemStats
            stats_obj = SystemStats.from_dict(stats)
            self._dashboard.update_stats(stats_obj, events)

    def _refresh(self) -> None:
        """刷新数据"""
        # 【修复】只在监控运行时记录刷新日志，减少日志量
        if self._is_monitoring:
            self._logger.debug("刷新数据", "MainWindow")

        # 更新统计
        stats = self.event_repository.get_stats()

        # 获取最近事件用于图表渲染（最多1000条）
        events = self.event_repository.get_recent_events(limit=1000)

        # 【修复】移除重复的信号发射，避免 update_stats 被调用两次
        # self.stats_updated.emit(stats)

        # 直接更新 Dashboard 图表
        if hasattr(stats, 'total_events'):
            # SystemStats对象
            self._dashboard.update_stats(stats, events)
        elif isinstance(stats, dict):
            # 字典转换为SystemStats
            stats_obj = SystemStats.from_dict(stats)
            self._dashboard.update_stats(stats_obj, events)

    # 菜单操作（委托给 MenuController）
    def _open_config_dialog(self) -> None:
        """打开配置对话框（委托给 MenuController）"""
        self.menu_controller.open_config_dialog()

    def _on_config_changed(self) -> None:
        """配置更改处理（保留接口兼容，实际由 MenuController 处理）"""
        # MenuController 内部处理配置更改
        pass

    def _open_rule_dialog(self) -> None:
        """打开规则管理对话框（委托给 MenuController）"""
        self.menu_controller.open_rule_dialog()

    def _on_rules_changed(self) -> None:
        """规则更改处理（保留接口兼容，实际由 MenuController 处理）"""
        # MenuController 内部处理规则更改
        pass

    def _show_about(self) -> None:
        """显示关于对话框（委托给 MenuController）"""
        self.menu_controller.show_about()

    def _cleanup_resources(self) -> None:
        """清理窗口资源

        停止所有后台线程、定时器和组件。
        """
        self._logger.info("开始清理窗口资源...", "MainWindow")

        try:
            # 1. 停止监控（如果正在运行，使用强制停止）
            if self._is_monitoring:
                self._logger.debug("强制停止监控", "MainWindow")
                self.force_stop_monitoring()

            # 2. 关闭管理器
            if hasattr(self, 'monitoring_manager'):
                self._logger.debug("关闭监控管理器", "MainWindow")
                self.monitoring_manager.shutdown()

            if hasattr(self, 'event_handler'):
                self._logger.debug("关闭事件处理器", "MainWindow")
                self.event_handler.shutdown()

            if hasattr(self, 'menu_controller'):
                self._logger.debug("关闭菜单控制器", "MainWindow")
                self.menu_controller.shutdown()

            # 3. 停止Dashboard刷新并清理资源
            if hasattr(self, '_dashboard'):
                self._logger.debug("清理Dashboard资源", "MainWindow")
                self._dashboard.cleanup()

            # 5. 关闭数据库连接
            if hasattr(self, 'event_repository'):
                repo = self.event_repository
                if hasattr(repo, 'close'):
                    self._logger.debug("关闭事件仓库", "MainWindow")
                    try:
                        repo.close()
                    except Exception as e:
                        self._logger.warning(f"关闭事件仓库失败: {e}", "MainWindow")

            if hasattr(self, 'alert_repository'):
                repo = self.alert_repository
                if hasattr(repo, 'close'):
                    self._logger.debug("关闭告警仓库", "MainWindow")
                    try:
                        repo.close()
                    except Exception as e:
                        self._logger.warning(f"关闭告警仓库失败: {e}", "MainWindow")

            # 6. 释放操作日志记录器资源
            if hasattr(self, '_operation_logger'):
                self._logger.debug("刷新操作日志", "MainWindow")
                # 确保日志缓冲区刷新
                try:
                    if hasattr(self._operation_logger, '_flush'):
                        self._operation_logger._flush()
                except Exception:
                    pass  # 静默失败

            self._logger.info("窗口资源清理完成", "MainWindow")

        except Exception as e:
            self._logger.error(f"清理窗口资源时出错: {e}", "MainWindow", exc=e)

    def closeEvent(self, event) -> None:
        """关闭事件处理

        Args:
            event: 关闭事件
        """
        reply = QMessageBox.question(
            self,
            "确认退出",
            "确定要退出吗？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            # 1. 保存窗口状态
            try:
                self._state_manager.save_state_from_widget(self, "main_window")
                self._logger.debug("窗口状态已保存", "MainWindow")
            except Exception as e:
                self._logger.warning(f"保存窗口状态失败: {e}", "MainWindow")

            # 2. 记录窗口关闭到操作日志
            self._operation_logger.log_window_close(
                window_name="MainWindow",
                ui_state=self._operation_logger.get_ui_snapshot(self),
                details={
                    "monitoring": self._is_monitoring,
                    "version": self.VERSION
                }
            )

            # 3. 清理资源
            self._cleanup_resources()

            # 4. 重置状态（在关闭程序前）
            try:
                self._unified_state.reset()
                self._logger.debug("状态已重置（使用UnifiedStateManager）", "MainWindow")
            except Exception as e:
                self._logger.warning(f"重置状态失败: {e}", "MainWindow")

            # 5. 记录关闭日志
            self._logger.info("Agent已停止", "MainWindow")

            # 6. 关键：显式退出Qt事件循环
            # 因为 app.setQuitOnLastWindowClosed(False)，窗口关闭不会退出应用
            from PyQt5.QtWidgets import QApplication
            QApplication.quit()

            event.accept()
        else:
            event.ignore()
