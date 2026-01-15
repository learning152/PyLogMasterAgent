# -*- coding: utf-8 -*-
"""配置对话框模块

实现PyQt5配置对话框，支持多Tab页面的配置编辑。
"""

from pathlib import Path
from typing import Optional

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
    QTabWidget, QWidget, QLabel, QLineEdit, QSpinBox,
    QDoubleSpinBox, QCheckBox, QComboBox, QPushButton,
    QGroupBox, QFileDialog, QMessageBox, QScrollArea,
    QTextEdit, QSlider, QGridLayout, QToolButton, QWidgetAction
)
from PyQt5.QtCore import Qt, pyqtSignal, QCoreApplication
from PyQt5.QtGui import QFont, QIcon

from ..models.config import AgentConfig
from ..models.dashboard_status import DashboardStatusManager
from ..agent.config_manager import ConfigManager
from .unified_state_manager import UnifiedStateManager
from ..agent.app_logger import get_logger, log_ui_action, log_ui_state, log_ui_error
from ..agent.operation_logger import OperationLogger, OperationType
from ..ai.model_manager import get_model_manager
from .stateful_dialog import StatefulDialog
from .ai_model_manager import AIModelManagerWidget


class HelpButton(QToolButton):
    """帮助信息按钮（显示 Tooltip）

    点击或悬停显示配置项说明
    """

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self.setText("?")
        self.setToolTip(text)
        self.setMaximumWidth(30)
        self.setStyleSheet("""
            QToolButton {
                border: 1px solid #ccc;
                border-radius: 10px;
                background: #f0f0f0;
                font-weight: bold;
                padding: 2px;
            }
            QToolButton:hover {
                background: #e0e0e0;
                border-color: #999;
            }
        """)


class ConfigDialog(StatefulDialog):
    """配置对话框

    提供多个Tab页面用于配置Agent的各项参数。
    """

    # 信号：配置已更改
    config_changed = pyqtSignal()
    # 信号：AI连接测试结果（内部使用，携带配置信息用于日志记录）
    _test_result_ready = pyqtSignal(bool, str, str, int, int, int, str)  # success, base_url, model, timeout, concurrency, batch_size, message
    _test_error_occurred = pyqtSignal(str, str, str, int, int, int)  # error, base_url, model, timeout, concurrency, batch_size

    def __init__(self, config_manager: ConfigManager, parent=None, operation_logger: Optional[OperationLogger] = None):
        """初始化配置对话框

        Args:
            config_manager: 配置管理器
            parent: 父组件
            operation_logger: 操作日志记录器
        """
        super().__init__("config_dialog", parent)

        self._config_manager = config_manager
        self._config = config_manager.load_config()
        self._logger = get_logger()
        self._operation_logger = operation_logger

        # 标记配置是否已修改
        self._modified = False

        # 加载工作流配置
        self._workflow_config = self._load_workflow_config()

        self._setup_ui()
        self._load_config()

        # 记录窗口打开
        if self._operation_logger:
            self._operation_logger.log_window_open(
                window_name="ConfigDialog",
                ui_state=self._operation_logger.get_ui_snapshot(self),
                details={}
            )

        # 连接内部信号
        self._test_result_ready.connect(self._show_test_result)
        self._test_error_occurred.connect(self._show_test_error)

        self._logger.debug("配置对话框已初始化", "ConfigDialog")

    def _setup_ui(self):
        """设置UI"""
        self.setWindowTitle("配置")
        self.setMinimumSize(700, 500)

        layout = QVBoxLayout(self)

        # 创建Tab控件
        self._tab_widget = QTabWidget()
        self._tab_widget.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self._tab_widget)

        # 创建各个配置页面
        self._create_ai_page()
        self._create_logger_page()  # Phase 0: 合并后的 "界面与日志" 页
        self._create_workflow_page()
        # 注意: 已删除 "告警" 和 "异常检测" 标签页 (Phase 0 重构)

        # 按钮区域
        button_layout = QHBoxLayout()
        button_layout.addStretch()

        self._test_ai_button = QPushButton("测试 AI 连接")
        self._test_ai_button.clicked.connect(self._test_ai_connection)
        button_layout.addWidget(self._test_ai_button)

        self._apply_button = QPushButton("应用")
        self._apply_button.clicked.connect(self._apply_config)
        self._apply_button.setEnabled(False)
        button_layout.addWidget(self._apply_button)

        self._save_button = QPushButton("保存")
        self._save_button.clicked.connect(self._ok_clicked)
        button_layout.addWidget(self._save_button)

        cancel_button = QPushButton("取消")
        cancel_button.clicked.connect(self.reject)
        button_layout.addWidget(cancel_button)

        layout.addLayout(button_layout)

        # 将窗口居中显示在屏幕上
        self._center_on_screen()

    def _center_on_screen(self):
        """将窗口居中显示在屏幕上"""
        from PyQt5.QtGui import QScreen
        from PyQt5.QtWidgets import QApplication

        # 获取屏幕几何信息
        screen = QApplication.primaryScreen()
        if screen:
            screen_geometry = screen.availableGeometry()
            window_geometry = self.frameGeometry()

            # 计算居中位置
            center_point = screen_geometry.center()
            window_geometry.moveCenter(center_point)

            # 移动窗口到居中位置
            self.move(window_geometry.topLeft())

    def _create_ai_page(self):
        """创建AI模型配置页（Phase 3 重构：集成 AIModelManagerWidget）

        包含：
        - 多模型管理（AIModelManagerWidget）
        - 快速配置区域（用于设置当前激活模型的参数）
        """
        page = QWidget()
        layout = QVBoxLayout(page)

        # 快速配置区域（用于兼容现有配置系统）
        quick_config_group = QGroupBox("当前激活模型配置")
        quick_config_layout = QFormLayout()

        self._api_endpoint_edit = QLineEdit()
        self._api_endpoint_edit.setPlaceholderText("http://localhost:1234/v1")

        self._model_edit = QLineEdit()
        self._model_edit.setPlaceholderText("模型名称")

        self._timeout_spin = QSpinBox()
        self._timeout_spin.setRange(5, 300)
        self._timeout_spin.setSuffix(" 秒")

        self._concurrency_spin = QSpinBox()
        self._concurrency_spin.setRange(1, 10)
        self._concurrency_spin.setToolTip("模型并发处理能力（本地模型建议 1-3，云端模型可更高）")

        quick_config_layout.addRow("API端点:", self._api_endpoint_edit)
        quick_config_layout.addRow("模型名称:", self._model_edit)
        quick_config_layout.addRow("超时时间:", self._timeout_spin)
        quick_config_layout.addRow("并发数:", self._concurrency_spin)

        quick_config_group.setLayout(quick_config_layout)
        layout.addWidget(quick_config_group)

        # AI 模型管理组件（使用滚动区域）
        model_manager_group = QGroupBox("多模型管理")
        model_manager_layout = QVBoxLayout()

        # 创建滚动区域
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        # 创建 AI 模型管理器组件
        self._ai_model_manager_widget = AIModelManagerWidget(
            manager=get_model_manager()
        )
        # 设置最小宽度以确保内容正常显示
        self._ai_model_manager_widget.setMinimumWidth(600)
        scroll_area.setWidget(self._ai_model_manager_widget)

        # 监听模型变更，同步到快速配置区域
        self._ai_model_manager_widget.model_activated.connect(self._on_active_model_changed)
        self._ai_model_manager_widget.config_changed.connect(self._on_model_config_changed)

        model_manager_layout.addWidget(scroll_area)
        model_manager_group.setLayout(model_manager_layout)
        layout.addWidget(model_manager_group)
        layout.addStretch()

        self._tab_widget.addTab(page, "AI 模型")

    # 以下方法已删除 (Phase 0 重构):
    # - _create_alert_page(): 告警配置页（功能未实现）
    # - _create_anomaly_page(): 异常检测配置页（功能不完整）

    def _create_logger_page(self):
        """创建界面与日志配置页（Phase 0 重构：合并界面+日志）

        遵循单一职责原则，将用户界面相关的配置集中管理。
        """
        page = QWidget()
        layout = QVBoxLayout(page)

        # === 外观设置分组 ===
        appearance_group = QGroupBox("外观设置")
        appearance_layout = QFormLayout()

        self._theme_combo = QComboBox()
        self._theme_combo.addItems(["auto", "light", "dark"])

        self._language_combo = QComboBox()
        self._language_combo.addItem("简体中文", "zh_CN")
        self._language_combo.addItem("English", "en_US")

        self._refresh_interval_spin = QSpinBox()
        self._refresh_interval_spin.setRange(1, 60)
        self._refresh_interval_spin.setSuffix(" 秒")

        appearance_layout.addRow("主题:", self._theme_combo)
        appearance_layout.addRow("语言:", self._language_combo)
        appearance_layout.addRow("刷新间隔:", self._refresh_interval_spin)

        appearance_group.setLayout(appearance_layout)
        layout.addWidget(appearance_group)

        # === 日志设置分组 ===
        log_group = QGroupBox("日志设置")
        log_layout = QFormLayout()

        self._log_level_combo = QComboBox()
        self._log_level_combo.addItems(["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"])

        self._log_dir_edit = QLineEdit()
        log_dir_button = QPushButton("浏览...")
        log_dir_button.clicked.connect(self._browse_log_dir)
        log_dir_layout = QHBoxLayout()
        log_dir_layout.addWidget(self._log_dir_edit)
        log_dir_layout.addWidget(log_dir_button)

        self._console_check = QCheckBox("启用控制台日志")

        self._log_retention_spin = QSpinBox()
        self._log_retention_spin.setRange(1, 90)
        self._log_retention_spin.setSuffix(" 天")

        self._max_file_size_spin = QSpinBox()
        self._max_file_size_spin.setRange(1, 100)
        self._max_file_size_spin.setSuffix(" MB")

        log_layout.addRow("日志级别:", self._log_level_combo)
        log_layout.addRow("日志目录:", log_dir_layout)
        log_layout.addRow("", self._console_check)
        log_layout.addRow("保留天数:", self._log_retention_spin)
        log_layout.addRow("单文件最大:", self._max_file_size_spin)

        log_group.setLayout(log_layout)
        layout.addWidget(log_group)

        # === 数据库保留分组 ===
        db_group = QGroupBox("数据库保留")
        db_layout = QFormLayout()

        self._retention_days_spin = QSpinBox()
        self._retention_days_spin.setRange(1, 365)
        self._retention_days_spin.setSuffix(" 天")

        self._max_size_spin = QSpinBox()
        self._max_size_spin.setRange(100, 10000)
        self._max_size_spin.setSuffix(" MB")

        db_layout.addRow("数据保留天数:", self._retention_days_spin)
        db_layout.addRow("最大数据库大小:", self._max_size_spin)

        db_group.setLayout(db_layout)
        layout.addWidget(db_group)

        # === 系统托盘分组 ===
        tray_group = QGroupBox("系统托盘")
        tray_layout = QVBoxLayout()

        self._show_tray_check = QCheckBox("显示托盘图标")
        self._minimize_tray_check = QCheckBox("最小化到托盘")
        self._start_minimized_check = QCheckBox("启动时最小化")
        self._auto_start_check = QCheckBox("开机自启动")

        tray_layout.addWidget(self._show_tray_check)
        tray_layout.addWidget(self._minimize_tray_check)
        tray_layout.addWidget(self._start_minimized_check)
        tray_layout.addWidget(self._auto_start_check)

        tray_group.setLayout(tray_layout)
        layout.addWidget(tray_group)

        layout.addStretch()

        self._tab_widget.addTab(page, "界面与日志")

    def _create_workflow_page(self):
        """创建工作流配置页"""
        # 创建滚动区域
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        # 创建内容容器
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)

        # 工作流基本配置
        basic_group = QGroupBox("基本配置")
        basic_layout = QFormLayout()

        # 启用工作流（带帮助按钮）
        enabled_row = QHBoxLayout()
        self._workflow_enabled_check = QCheckBox("启用工作流")
        enabled_row.addWidget(self._workflow_enabled_check)
        enabled_row.addWidget(HelpButton("启用批次驱动的日志分析工作流\n关闭后将停止自动采集和分析"))
        enabled_row.addStretch()
        basic_layout.addRow("", enabled_row)

        self._workflow_batch_spin = QSpinBox()
        self._workflow_batch_spin.setRange(1, 10000)
        self._workflow_batch_spin.setSuffix(" 条")
        self._workflow_batch_spin.setValue(100)

        # collect_interval 已废弃，移除UI控件

        self._workflow_mode_combo = QComboBox()
        self._workflow_mode_combo.addItem("增量采集", "incremental")
        self._workflow_mode_combo.addItem("全量采集", "full")

        self._workflow_max_events_spin = QSpinBox()
        self._workflow_max_events_spin.setRange(0, 100000)
        self._workflow_max_events_spin.setSuffix(" 条")
        self._workflow_max_events_spin.setValue(0)
        self._workflow_max_events_spin.setSpecialValueText("不限制")

        # 新增参数：AI批次大小
        self._workflow_ai_batch_spin = QSpinBox()
        self._workflow_ai_batch_spin.setRange(1, 1000)
        self._workflow_ai_batch_spin.setSuffix(" 条")
        self._workflow_ai_batch_spin.setValue(10)
        # 保存旧值用于变化检测
        self._workflow_ai_batch_spin.setProperty("old_value", 10)

        # 新增参数：缓冲池大小
        self._workflow_buffer_size_spin = QSpinBox()
        self._workflow_buffer_size_spin.setRange(0, 10)
        self._workflow_buffer_size_spin.setSuffix(" 批")
        self._workflow_buffer_size_spin.setValue(2)
        self._workflow_buffer_size_spin.setSpecialValueText("不限制")
        # 保存旧值用于变化检测
        self._workflow_buffer_size_spin.setProperty("old_value", 2)

        # 添加配置项（带帮助按钮）
        batch_row = QHBoxLayout()
        batch_row.addWidget(self._workflow_batch_spin)
        batch_row.addWidget(HelpButton("单批采集的日志数量\n建议值：100条"))
        basic_layout.addRow("单批采集数量:", batch_row)

        # collect_interval 已废弃，移除UI控件

        mode_row = QHBoxLayout()
        mode_row.addWidget(self._workflow_mode_combo)
        mode_row.addWidget(HelpButton("增量采集：仅采集新增日志\n全量采集：重新采集所有日志"))
        basic_layout.addRow("启动模式:", mode_row)

        max_events_row = QHBoxLayout()
        max_events_row.addWidget(self._workflow_max_events_spin)
        max_events_row.addWidget(HelpButton("单个日志源最大采集事件数，0表示不限制"))
        basic_layout.addRow("单源最大事件数:", max_events_row)

        ai_batch_row = QHBoxLayout()
        ai_batch_row.addWidget(self._workflow_ai_batch_spin)
        ai_batch_row.addWidget(HelpButton("每批发送给AI分析的日志数量\n建议值：10（确保LM请求队列不会堆积）"))
        basic_layout.addRow("AI批次大小:", ai_batch_row)

        buffer_row = QHBoxLayout()
        buffer_row.addWidget(self._workflow_buffer_size_spin)
        buffer_row.addWidget(HelpButton("缓冲池最大批次数\n建议值：2（最多缓存2批待处理数据）\n0表示不限制，可能导致内存占用过高"))
        basic_layout.addRow("缓冲池大小:", buffer_row)

        basic_group.setLayout(basic_layout)
        layout.addWidget(basic_group)

        # 日志源配置
        source_group = QGroupBox("日志源")
        source_layout = QVBoxLayout()

        self._workflow_source_app_check = QCheckBox("应用程序日志 (Application)")
        self._workflow_source_system_check = QCheckBox("系统日志 (System)")
        self._workflow_source_security_check = QCheckBox("安全日志 (Security)")
        self._workflow_source_setup_check = QCheckBox("安装日志 (Setup)")

        # 为日志源添加帮助按钮
        for checkbox, tooltip in [
            (self._workflow_source_app_check, "Windows应用程序日志\n记录软件运行、崩溃、错误等信息"),
            (self._workflow_source_system_check, "Windows系统日志\n记录系统内核、驱动、服务相关事件"),
            (self._workflow_source_security_check, "Windows安全日志\n记录登录、权限、审计等安全事件"),
            (self._workflow_source_setup_check, "Windows安装日志\n记录软件安装、更新相关事件"),
        ]:
            row = QHBoxLayout()
            row.addWidget(checkbox)
            row.addWidget(HelpButton(tooltip))
            row.addStretch()
            source_layout.addLayout(row)

        source_group.setLayout(source_layout)
        layout.addWidget(source_group)

        # 节点配置
        node_group = QGroupBox("节点配置")
        node_layout = QFormLayout()

        self._workflow_node_collector_check = QCheckBox("启用采集节点")
        self._workflow_node_collector_check.setChecked(True)
        self._workflow_node_analyzer_check = QCheckBox("启用AI分析节点")
        self._workflow_node_analyzer_check.setChecked(True)
        self._workflow_node_rules_check = QCheckBox("启用规则评估节点")
        self._workflow_node_rules_check.setChecked(True)

        # 为节点配置添加帮助按钮
        for checkbox, tooltip in [
            (self._workflow_node_collector_check, "负责从日志源采集事件\n分批存入缓冲池供后续分析"),
            (self._workflow_node_analyzer_check, "使用AI模型分析日志内容\n提取关键信息和潜在威胁"),
            (self._workflow_node_rules_check, "基于预定义规则评估事件\n触发告警和自动响应"),
        ]:
            row = QHBoxLayout()
            row.addWidget(checkbox)
            row.addWidget(HelpButton(tooltip))
            node_layout.addRow("", row)

        node_group.setLayout(node_layout)
        layout.addWidget(node_group)

        # 状态持久化配置
        persistence_group = QGroupBox("状态持久化")
        persistence_layout = QFormLayout()

        self._workflow_persistence_check = QCheckBox("启用状态持久化")
        self._workflow_persistence_check.setChecked(True)

        self._workflow_persistence_interval_spin = QSpinBox()
        self._workflow_persistence_interval_spin.setRange(1, 300)
        self._workflow_persistence_interval_spin.setSuffix(" 秒")
        self._workflow_persistence_interval_spin.setValue(10)

        # 启用状态持久化（带帮助按钮）
        enabled_row = QHBoxLayout()
        enabled_row.addWidget(self._workflow_persistence_check)
        enabled_row.addWidget(HelpButton("定期保存工作流运行状态\n异常中断后可从断点恢复"))
        enabled_row.addStretch()
        persistence_layout.addRow("", enabled_row)

        # 保存间隔（带帮助按钮）
        interval_row = QHBoxLayout()
        interval_row.addWidget(self._workflow_persistence_interval_spin)
        interval_row.addWidget(HelpButton("状态保存间隔时间\n建议值：10秒"))
        persistence_layout.addRow("保存间隔:", interval_row)

        persistence_group.setLayout(persistence_layout)
        layout.addWidget(persistence_group)

        layout.addStretch()

        # 设置滚动区域
        scroll.setWidget(page)

        self._tab_widget.addTab(scroll, "工作流")

    def _load_config(self):
        """从配置加载到UI"""
        config = self._config

        # 记录配置加载
        log_ui_action("ConfigDialog", "加载配置", {
            "collect_interval": config.collector.collect_interval,
            "sources": config.collector.sources,
            "ai_enabled": config.ai.enabled,
            "alert_enabled": config.alert.enabled,
            "anomaly_enabled": config.anomaly_detection.enabled
        }, "ConfigDialog")
        self._logger.debug("配置已加载到UI", "ConfigDialog")

        # 数据库配置
        self._retention_days_spin.setValue(config.database.retention_days)
        self._max_size_spin.setValue(config.database.max_size_mb)

        # AI配置
        ai = config.ai
        self._api_endpoint_edit.setText(ai.base_url)
        self._model_edit.setText(ai.model)
        self._timeout_spin.setValue(ai.timeout)
        self._concurrency_spin.setValue(ai.concurrency)
        # 注意: batch_size 已移至工作流配置，不再在此处加载

        # 同步激活模型到快速配置区域
        try:
            manager = get_model_manager()
            # 尝试加载模型配置
            manager.load()
            active_model = manager.get_active_model()
            if active_model:
                # 使用 AI 模型管理器中的激活模型覆盖配置
                self._api_endpoint_edit.setText(active_model.base_url)
                self._model_edit.setText(active_model.model or "")
                self._timeout_spin.setValue(active_model.timeout)
                self._concurrency_spin.setValue(active_model.concurrency)
        except Exception as e:
            # AI 模型管理器初始化失败，使用默认配置
            self._logger.debug(f"AI 模型管理器加载失败，使用默认配置: {e}", "ConfigDialog")

        # 以下配置项已删除 (Phase 0 重构): 告警配置

        # 日志配置
        logger = config.logger
        self._log_level_combo.setCurrentText(logger.level)
        self._log_dir_edit.setText(logger.log_dir)
        self._log_retention_spin.setValue(logger.retention_days)
        self._max_file_size_spin.setValue(logger.max_file_size_mb)

        # 以下配置项已删除 (Phase 0 重构): 异常检测配置

        # UI配置
        ui = config.ui
        self._theme_combo.setCurrentText(ui.theme)
        for i in range(self._language_combo.count()):
            if self._language_combo.itemData(i) == ui.language:
                self._language_combo.setCurrentIndex(i)
                break
        self._refresh_interval_spin.setValue(ui.refresh_interval)
        self._show_tray_check.setChecked(ui.show_tray_icon)
        self._minimize_tray_check.setChecked(ui.minimize_to_tray)
        self._start_minimized_check.setChecked(ui.start_minimized)
        self._auto_start_check.setChecked(ui.auto_start)

        # 工作流配置
        wf = self._workflow_config
        self._workflow_enabled_check.setChecked(wf.enabled)
        self._workflow_batch_spin.setValue(wf.batch_size)
        # collect_interval 已废弃，移除UI控件加载

        # 加载新增参数
        self._workflow_ai_batch_spin.setValue(wf.ai_batch_size)
        self._workflow_ai_batch_spin.setProperty("old_value", wf.ai_batch_size)
        self._workflow_buffer_size_spin.setValue(wf.buffer_size)
        self._workflow_buffer_size_spin.setProperty("old_value", wf.buffer_size)

        # 设置启动模式
        for i in range(self._workflow_mode_combo.count()):
            if self._workflow_mode_combo.itemData(i) == wf.startup_mode:
                self._workflow_mode_combo.setCurrentIndex(i)
                break

        self._workflow_max_events_spin.setValue(wf.max_events_per_source)

        # 日志源
        self._workflow_source_app_check.setChecked("Application" in wf.sources)
        self._workflow_source_system_check.setChecked("System" in wf.sources)
        self._workflow_source_security_check.setChecked("Security" in wf.sources)
        self._workflow_source_setup_check.setChecked("Setup" in wf.sources)

        # 节点配置
        self._workflow_node_collector_check.setChecked(wf.is_node_enabled("collector"))
        self._workflow_node_analyzer_check.setChecked(wf.is_node_enabled("analyzer"))
        self._workflow_node_rules_check.setChecked(wf.is_node_enabled("rules"))

        # 持久化配置
        self._workflow_persistence_check.setChecked(wf.persistence_enabled)
        self._workflow_persistence_interval_spin.setValue(wf.persistence_interval)

        # 连接信号追踪修改
        self._connect_signals()

    def _connect_signals(self):
        """连接信号以追踪修改"""
        # 为所有输入控件连接修改信号
        for widget in self.findChildren(QLineEdit):
            widget.textChanged.connect(self._on_modified)

        for widget in self.findChildren(QSpinBox):
            widget.valueChanged.connect(self._on_modified)

        for widget in self.findChildren(QCheckBox):
            widget.stateChanged.connect(self._on_modified)

        for widget in self.findChildren(QComboBox):
            widget.currentTextChanged.connect(self._on_modified)

        for widget in self.findChildren(QSlider):
            widget.valueChanged.connect(self._on_modified)

    def _on_modified(self):
        """配置被修改"""
        if not self._modified:
            self._modified = True
            self._apply_button.setEnabled(True)

    def _on_tab_changed(self, index: int) -> None:
        """Tab页切换时的处理"""
        tab_names = [
            "AI 模型", "界面与日志", "工作流"
        ]  # Phase 0 重构: "AI分析"→"AI 模型"，合并 "界面" + "日志"
        tab_name = tab_names[index] if 0 <= index < len(tab_names) else f"Tab{index}"

        if self._operation_logger:
            self._operation_logger.log_action(
                window_name="ConfigDialog",
                action=OperationType.TAB_CHANGE,
                details={
                    "tab_index": index,
                    "tab_name": tab_name
                },
                ui_state=self._operation_logger.get_ui_snapshot(self)
            )

    def _on_active_model_changed(self, model_id: str):
        """激活模型变更处理

        Args:
            model_id: 新激活的模型 ID
        """
        manager = get_model_manager()
        model = manager.get_active_model()
        if model:
            # 同步到快速配置区域
            self._api_endpoint_edit.setText(model.base_url)
            self._model_edit.setText(model.model or "")
            self._timeout_spin.setValue(model.timeout)
            self._concurrency_spin.setValue(model.concurrency)

            self._logger.info(
                f"激活模型已同步到快速配置 | model_id={model_id}, name={model.name}",
                "ConfigDialog"
            )

    def _on_model_config_changed(self):
        """模型配置变更处理

        当模型管理器中的配置变更时，标记配置为已修改。
        """
        self._set_modified(True)
        self._logger.debug("模型配置已变更，标记为已修改", "ConfigDialog")

    def _apply_config(self):
        """应用配置"""
        try:
            # 检查关键参数是否发生变化，如果变化则弹出确认对话框
            ai_batch_changed = (
                self._workflow_ai_batch_spin.value() !=
                self._workflow_ai_batch_spin.property("old_value")
            )
            buffer_changed = (
                self._workflow_buffer_size_spin.value() !=
                self._workflow_buffer_size_spin.property("old_value")
            )
            batch_size_changed = (
                self._workflow_batch_spin.value() != self._workflow_config.batch_size
            )

            if ai_batch_changed or buffer_changed or batch_size_changed:
                # 构建警告消息
                warnings = []
                if ai_batch_changed:
                    old_val = self._workflow_ai_batch_spin.property("old_value")
                    new_val = self._workflow_ai_batch_spin.value()
                    warnings.append(f"• AI批次大小: {old_val} → {new_val}")
                if buffer_changed:
                    old_val = self._workflow_buffer_size_spin.property("old_value")
                    new_val = self._workflow_buffer_size_spin.value()
                    warnings.append(f"• 缓冲池大小: {old_val} → {new_val}")
                if batch_size_changed:
                    old_val = self._workflow_config.batch_size
                    new_val = self._workflow_batch_spin.value()
                    warnings.append(f"• 单批采集数量: {old_val} → {new_val}")

                warning_msg = (
                    "您正在修改重要的工作流参数：\n\n"
                    + "\n".join(warnings)
                    + "\n\n这些参数会影响：\n"
                    "• LM的请求队列大小\n"
                    "• 内存占用情况\n"
                    "• 工作流的执行效率\n\n"
                    "建议值：\n"
                    "• AI批次大小：10条\n"
                    "• 缓冲池大小：2批\n"
                    "• 单批采集数量：100条\n\n"
                    "确认要修改这些参数吗？"
                )

                reply = QMessageBox.question(
                    self, "确认参数修改",
                    warning_msg,
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No
                )

                if reply == QMessageBox.No:
                    # 恢复原值
                    self._workflow_ai_batch_spin.setValue(
                        self._workflow_ai_batch_spin.property("old_value")
                    )
                    self._workflow_buffer_size_spin.setValue(
                        self._workflow_buffer_size_spin.property("old_value")
                    )
                    return False

                # 更新旧值
                self._workflow_ai_batch_spin.setProperty(
                    "old_value", self._workflow_ai_batch_spin.value()
                )
                self._workflow_buffer_size_spin.setProperty(
                    "old_value", self._workflow_buffer_size_spin.value()
                )
            # 构建新配置
            config = self._build_config()

            # 记录即将应用的配置
            log_ui_action("ConfigDialog", "应用配置", {
                "collect_interval": config.collector.collect_interval,
                "sources": config.collector.sources,
                "enable_realtime": config.collector.enable_realtime
            }, "ConfigDialog")

            # 验证配置（返回错误列表，空列表表示验证通过）
            errors = self._config_manager.validate_config(config)
            if errors:
                error_msg = "\n".join(errors)
                log_ui_error("ConfigDialog", "应用配置", f"验证失败: {error_msg}")
                QMessageBox.warning(self, "配置错误", f"配置验证失败：\n{error_msg}")
                return False

            # 保存配置
            self._config_manager.save_config(config)

            # 保存工作流配置
            workflow_saved = self._save_workflow_config()
            if not workflow_saved:
                # 工作流配置保存失败，不阻止主配置保存
                self._logger.warning("工作流配置保存失败", "ConfigDialog")

            # 保存 AI 模型配置
            ai_models_saved = self._save_ai_models_config()
            if ai_models_saved:
                self._logger.info("AI 模型配置已保存", "ConfigDialog")
            else:
                self._logger.warning("AI 模型配置保存失败", "ConfigDialog")

            self._config = config
            self._modified = False
            self._apply_button.setEnabled(False)

            # 记录配置更改到操作日志
            if self._operation_logger:
                self._operation_logger.log_action(
                    window_name="ConfigDialog",
                    action=OperationType.CONFIG_CHANGE,
                    details={
                        "sources": config.collector.sources,
                        "collect_interval": config.collector.collect_interval,
                        "ai_enabled": config.ai.enabled,
                        "alert_channels": config.alert.channels
                    },
                    ui_state=self._operation_logger.get_ui_snapshot(self)
                )

            self._logger.info("配置已保存", "ConfigDialog")
            self.config_changed.emit()

            log_ui_action("ConfigDialog", "配置保存成功", {
                "collect_interval": config.collector.collect_interval,
                "sources": config.collector.sources
            }, "ConfigDialog")

            QMessageBox.information(self, "成功", "配置已保存，部分更改需要重启后生效")

            return True

        except Exception as e:
            log_ui_error("ConfigDialog", "保存配置", str(e), e)
            self._logger.error(f"保存配置失败: {e}", "ConfigDialog", exc=e)
            QMessageBox.critical(self, "错误", f"保存配置失败: {e}")
            return False

    def _build_config(self) -> AgentConfig:
        """从UI构建配置对象

        Returns:
            配置对象
        """
        # 获取语言
        language = self._language_combo.currentData()

        # 创建配置字典（简化版本，实际使用from_dict）
        config_dict = {
            "version": "1.0",
            "collector": {
                "sources": self._config.collector.sources,
                "collect_interval": self._config.collector.collect_interval,
                "batch_size": self._config.collector.batch_size,
                "enable_realtime": self._config.collector.enable_realtime,
                "startup_mode": self._config.collector.startup_mode,
                "max_events_per_batch": self._config.collector.max_events_per_batch
            },
            "database": {
                "path": str(self._config.database.path),
                "retention_days": self._retention_days_spin.value(),
                "max_size_mb": self._max_size_spin.value(),
                "backup_enabled": self._config.database.backup_enabled,
                "backup_interval_hours": self._config.database.backup_interval_hours,
                "backup_dir": str(self._config.database.backup_dir)
            },
            "ai": {
                "base_url": self._api_endpoint_edit.text(),
                "model": self._model_edit.text(),
                "enabled": self._config.ai.enabled,
                "concurrency": self._concurrency_spin.value(),
                "batch_size": self._workflow_config.ai_batch_size,  # 使用工作流配置
                "timeout": self._timeout_spin.value()
            },
            # 以下配置项已删除 (Phase 0 重构): anomaly_detection, alert
            "anomaly_detection": {
                "enabled": False,
                "learning_period_days": 7,
                "sensitivity": 70,
                "auto_baseline": True,
                "min_samples": 100
            },
            "alert": {
                "enabled": False,
                "channels": [],
                "suppression_enabled": False,
                "suppression_window": 300
            },
            "logger": {
                "level": self._log_level_combo.currentText(),
                "log_dir": self._log_dir_edit.text(),
                "retention_days": self._log_retention_spin.value(),
                "max_file_size_mb": self._max_file_size_spin.value(),
                "console_enabled": True
            },
            "ui": {
                "theme": self._theme_combo.currentText(),
                "language": language,
                "refresh_interval": self._refresh_interval_spin.value(),
                "show_tray_icon": self._show_tray_check.isChecked(),
                "minimize_to_tray": self._minimize_tray_check.isChecked(),
                "start_minimized": self._start_minimized_check.isChecked(),
                "auto_start": self._auto_start_check.isChecked()
            }
        }

        return AgentConfig.from_dict(config_dict)

    def _ok_clicked(self):
        """确定按钮点击"""
        if self._modified:
            if self._apply_config():
                self.accept()
        else:
            self.accept()

    def reject(self):
        """取消/关闭按钮点击"""
        if self._modified:
            # 有未保存的修改，提示用户
            reply = QMessageBox.question(
                self,
                "未保存的更改",
                "您有未保存的配置更改，是否要保存？",
                QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
                QMessageBox.Save
            )

            if reply == QMessageBox.Save:
                # 保存更改
                if self._apply_config():
                    self._log_close("saved")
                    super().reject()
                # 如果保存失败，不关闭对话框
            elif reply == QMessageBox.Discard:
                # 放弃更改
                self._log_close("discarded")
                super().reject()
            # Cancel: 不做任何操作，保持对话框打开
        else:
            self._log_close("normal")
            super().reject()

    def _log_close(self, reason: str) -> None:
        """记录对话框关闭

        Args:
            reason: 关闭原因 (saved/discarded/normal)
        """
        if self._operation_logger:
            self._operation_logger.log_window_close(
                window_name="ConfigDialog",
                ui_state=self._operation_logger.get_ui_snapshot(self),
                details={
                    "reason": reason,
                    "modified": self._modified
                }
            )

    def closeEvent(self, event):
        """关闭事件处理

        确保在对话框关闭时清理所有资源。

        Args:
            event: 关闭事件
        """
        # 清理 AI 模型管理器组件的资源
        if hasattr(self, '_ai_model_manager_widget'):
            self._ai_model_manager_widget.cleanup()

        super().closeEvent(event)

    def _browse_log_dir(self):
        """浏览日志目录"""
        directory = QFileDialog.getExistingDirectory(
            self, "选择日志目录", self._log_dir_edit.text()
        )
        if directory:
            self._log_dir_edit.setText(directory)

    def _test_ai_connection(self):
        """测试AI连接（统一使用AIModelManager.test_connection）"""
        # 禁用按钮防止重复点击
        self._test_ai_button.setEnabled(False)
        self._test_ai_button.setText("连接中...")

        # 使用后台线程测试连接
        import threading

        def test_connection():
            """在后台线程中测试连接"""
            try:
                from ..ai.model_manager import get_model_manager
                manager = get_model_manager()

                # 测试当前激活模型的连接
                result = manager.test_connection()

                # 获取当前激活模型信息用于日志
                active_model = manager.get_active_model()
                if active_model:
                    base_url = active_model.base_url
                    model = active_model.model
                    timeout = active_model.timeout
                    concurrency = getattr(self._workflow_config, 'ai_concurrency', 3)
                    batch_size = getattr(self._workflow_config, 'ai_batch_size', 10)
                else:
                    base_url = ""
                    model = ""
                    timeout = 30
                    concurrency = 3
                    batch_size = 10

                # 通过信号在主线程中显示结果
                self._test_result_ready.emit(
                    result.success,
                    base_url,
                    model,
                    timeout,
                    concurrency,
                    batch_size,
                    result.message if not result.success else "连接成功"
                )

            except Exception as e:
                # 记录错误日志
                self._logger.error(f"AI连接测试异常 | error={e}", "ConfigDialog", exc=e)
                # 通过信号显示错误
                self._test_error_occurred.emit(str(e), "", "", 30, 3, 10)

        # 在后台线程运行
        thread = threading.Thread(target=test_connection, daemon=True)
        thread.start()

    def _show_test_result(self, success: bool, base_url: str, model: str, timeout: int, concurrency: int, batch_size: int, message: str = ""):
        """显示测试结果（从后台线程回调）

        Args:
            success: 连接是否成功
            base_url: API端点URL
            model: 模型名称
            timeout: 超时时间（秒）
            concurrency: 并发数
            batch_size: 批大小
            message: 结果消息（来自AIModelManager）
        """
        self._test_ai_button.setEnabled(True)
        self._test_ai_button.setText("测试AI连接")

        # 构建日志上下文（包含完整配置信息，用于复现）
        log_context = (
            f"endpoint={base_url} | model={model} | timeout={timeout}s | "
            f"concurrency={concurrency} | batch_size={batch_size}"
        )

        if success:
            QMessageBox.information(
                self, "连接测试",
                f"✓ AI服务连接成功！\n\n"
                f"端点: {base_url}\n"
                f"模型: {model}\n"
                f"耗时: {message}"
            )
            self._logger.info(f"AI连接测试成功 | {log_context}", "ConfigDialog")

            # 使用统一状态管理器（自动通知所有订阅者：Dashboard、StatusBar等）
            try:
                us = UnifiedStateManager()
                us.set_ai_connected(True)
                self._logger.info("AI连接状态已通过UnifiedStateManager更新", "ConfigDialog")
            except Exception as e:
                self._logger.warning(f"更新AI连接状态失败: {e}", "ConfigDialog")
        else:
            # 使用从AIModelManager返回的错误消息
            error_msg = message or "请检查配置"
            QMessageBox.critical(
                self, "连接测试",
                f"✗ AI服务连接失败！\n\n"
                f"端点: {base_url}\n"
                f"模型: {model}\n\n"
                f"错误: {error_msg}"
            )
            self._logger.warning(f"AI连接测试失败 | {log_context} | error={error_msg}", "ConfigDialog")

            # 使用统一状态管理器更新AI未连接状态
            try:
                us = UnifiedStateManager()
                us.set_ai_connected(False)
                self._logger.debug("AI未连接状态已通过UnifiedStateManager更新", "ConfigDialog")
            except Exception as e:
                self._logger.warning(f"更新AI连接状态失败: {e}", "ConfigDialog")

    def _show_test_error(self, error: str, base_url: str, model: str, timeout: int, concurrency: int, batch_size: int):
        """显示测试错误（从后台线程回调）

        Args:
            error: 错误信息
            base_url: API端点URL
            model: 模型名称
            timeout: 超时时间（秒）
            concurrency: 并发数
            batch_size: 批大小
        """
        self._test_ai_button.setEnabled(True)
        self._test_ai_button.setText("测试AI连接")

        # 构建日志上下文（包含完整配置信息，用于复现）
        log_context = (
            f"endpoint={base_url} | model={model} | timeout={timeout}s | "
            f"concurrency={concurrency} | batch_size={batch_size}"
        )

        QMessageBox.critical(
            self, "连接测试",
            f"✗ 连接测试发生错误：\n\n{error}"
        )
        self._logger.error(f"AI连接测试异常 | {log_context} | error={error}", "ConfigDialog")

        # 使用统一状态管理器更新AI未连接状态
        try:
            us = UnifiedStateManager()
            us.set_ai_connected(False)
            self._logger.debug("AI未连接状态已通过UnifiedStateManager更新（测试错误）", "ConfigDialog")
        except Exception as e:
            self._logger.warning(f"更新AI连接状态失败: {e}", "ConfigDialog")

    def get_config(self) -> AgentConfig:
        """获取当前配置

        Returns:
            配置对象
        """
        if self._modified:
            return self._build_config()
        return self._config

    def _save_custom_state(self) -> None:
        """保存自定义状态（Tab页索引、每个Tab页的控件状态）"""
        # 保存Tab页索引（由WindowStateManager自动处理，这里不需要手动保存）
        # Tab页索引已经由 WindowStateManager._extract_custom_state() 自动保存

    def _apply_custom_state(self, custom_state: dict) -> None:
        """应用自定义状态（Tab页索引、每个Tab页的控件状态）"""
        # Tab页索引已经由 WindowStateManager._apply_custom_state() 自动恢复
        # 如果有额外的自定义状态需要恢复，可以在这里处理
        pass

    def _load_workflow_config(self):
        """加载工作流配置

        Returns:
            WorkflowConfig 对象
        """
        try:
            from ..workflow.config import WorkflowConfigLoader
            # 使用配置管理器的配置目录
            config_path = self._config_manager.config_dir / "workflow_config.json"
            loader = WorkflowConfigLoader(config_path)
            return loader.load()
        except Exception as e:
            self._logger.warning(f"加载工作流配置失败，使用默认配置: {e}", "ConfigDialog")
            from ..workflow.config import WorkflowConfig
            return WorkflowConfig()

    def _save_workflow_config(self) -> bool:
        """保存工作流配置

        Returns:
            是否保存成功
        """
        try:
            from ..workflow.config import WorkflowConfigLoader, WorkflowConfig

            # 从 UI 构建配置
            config = WorkflowConfig()

            # 基本配置
            config.enabled = self._workflow_enabled_check.isChecked()
            config.batch_size = self._workflow_batch_spin.value()
            # collect_interval 已废弃，使用默认值
            config.collect_interval = 5
            config.ai_batch_size = self._workflow_ai_batch_spin.value()
            config.buffer_size = self._workflow_buffer_size_spin.value()
            config.startup_mode = self._workflow_mode_combo.currentData()
            config.max_events_per_source = self._workflow_max_events_spin.value()

            # 日志源
            sources = []
            if self._workflow_source_app_check.isChecked():
                sources.append("Application")
            if self._workflow_source_system_check.isChecked():
                sources.append("System")
            if self._workflow_source_security_check.isChecked():
                sources.append("Security")
            if self._workflow_source_setup_check.isChecked():
                sources.append("Setup")
            config.sources = sources

            # 节点配置
            from ..workflow.config import NodeConfig
            config.nodes["collector"] = NodeConfig(
                enabled=self._workflow_node_collector_check.isChecked(),
                class_name="BatchCollectorNode",
            )
            config.nodes["analyzer"] = NodeConfig(
                enabled=self._workflow_node_analyzer_check.isChecked(),
                class_name="AIAnalyzerNode",
            )
            config.nodes["rules"] = NodeConfig(
                enabled=self._workflow_node_rules_check.isChecked(),
                class_name="RuleEvaluationNode",
            )

            # 持久化配置
            config.persistence_enabled = self._workflow_persistence_check.isChecked()
            config.persistence_interval = self._workflow_persistence_interval_spin.value()

            # 验证配置
            errors = config.validate()
            if errors:
                error_msg = "\n".join(errors)
                QMessageBox.warning(self, "工作流配置错误", f"工作流配置验证失败：\n{error_msg}")
                return False

            # 保存配置到配置管理器的目录
            config_path = self._config_manager.config_dir / "workflow_config.json"
            loader = WorkflowConfigLoader(config_path)
            result = loader.save(config)

            if result:
                self._workflow_config = config
                self._logger.info("工作流配置已保存", "ConfigDialog")

            return result

        except Exception as e:
            self._logger.error(f"保存工作流配置失败: {e}", "ConfigDialog", exc=e)
            QMessageBox.critical(self, "错误", f"保存工作流配置失败: {e}")
            return False

    def _save_ai_models_config(self) -> bool:
        """保存 AI 模型配置

        Returns:
            是否保存成功
        """
        try:
            # 使用 AI 模型管理器保存配置
            if hasattr(self, '_ai_model_manager_widget'):
                return self._ai_model_manager_widget.save_config()
            return True

        except Exception as e:
            self._logger.error(f"保存 AI 模型配置失败: {e}", "ConfigDialog", exc=e)
            return False

