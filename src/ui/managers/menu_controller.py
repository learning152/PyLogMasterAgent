# -*- coding: utf-8 -*-
"""菜单控制器

管理所有菜单操作和对话框打开。
"""

import logging
from typing import Optional, Callable
from pathlib import Path
from datetime import datetime, timedelta

from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import QMainWindow, QDialog, QMessageBox

from .base_manager import BaseManager
from ...agent.app_logger import get_logger
from ...agent.operation_logger import OperationType
from ...agent.config_registry import get_registry

# 日志级别映射
LOG_LEVEL_MAP = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}


class MenuController(BaseManager):
    """菜单控制器

    负责管理所有菜单项操作和对话框的打开。

    职责：
    1. 配置对话框管理
    2. 规则管理对话框管理
    3. 日志查询对话框管理
    4. 告警历史对话框管理
    5. 操作日志对话框管理
    6. 报告生成管理
    7. 备份恢复管理
    8. 关于对话框管理
    9. 刷新数据
    """

    # 操作信号
    config_changed = pyqtSignal()
    rules_changed = pyqtSignal()
    data_refreshed = pyqtSignal()

    def __init__(self, main_window: QMainWindow, operation_logger=None):
        """初始化菜单控制器

        Args:
            main_window: 主窗口引用
            operation_logger: 操作日志记录器
        """
        super().__init__("MenuController")
        self.main_window = main_window
        self.operation_logger = operation_logger

        # 业务组件引用
        self.config_manager = None
        self.rule_engine = None
        self.event_repository = None
        self.alert_repository = None
        self.report_generator = None
        self.backup_manager = None

        # UI组件引用
        self.ai_analyzer = None
        self.stats_updated_signal = None

    def set_components(
        self,
        config_manager=None,
        rule_engine=None,
        event_repository=None,
        alert_repository=None,
        report_generator=None,
        backup_manager=None,
        ai_analyzer=None,
    ) -> None:
        """设置业务组件引用

        Args:
            config_manager: 配置管理器
            rule_engine: 规则引擎
            event_repository: 事件仓库
            alert_repository: 告警仓库
            report_generator: 报告生成器
            backup_manager: 备份管理器
            ai_analyzer: AI分析器
        """
        self.config_manager = config_manager
        self.rule_engine = rule_engine
        self.event_repository = event_repository
        self.alert_repository = alert_repository
        self.report_generator = report_generator
        self.backup_manager = backup_manager
        self.ai_analyzer = ai_analyzer

    def set_stats_signal(self, signal) -> None:
        """设置统计更新信号

        Args:
            signal: 统计更新信号
        """
        self.stats_updated_signal = signal

    def _on_initialize(self) -> bool:
        """初始化菜单控制器"""
        return True

    def _on_shutdown(self) -> bool:
        """关闭菜单控制器"""
        return True

    def _log_menu_action(self, menu_name: str) -> None:
        """记录菜单操作

        Args:
            menu_name: 菜单名称
        """
        if self.operation_logger:
            try:
                self.operation_logger.log_action(
                    window_name="MainWindow",
                    action=OperationType.MENU_ACTION,
                    details={"menu": menu_name},
                    ui_state=self.operation_logger.get_ui_snapshot(self.main_window)
                )
            except Exception:
                pass  # 操作日志失败不影响菜单功能

    # 配置管理

    def open_config_dialog(self) -> None:
        """打开配置对话框"""
        self._log_menu_action("配置")

        try:
            from ..config_dialog import ConfigDialog

            dialog = ConfigDialog(
                self.config_manager,
                self.main_window,
                self.operation_logger
            )
            dialog.config_changed.connect(self._on_config_changed_internal)
            dialog.exec_()

            # 注释：UnifiedStateManager 通过信号自动更新所有订阅者状态
            # 无需手动刷新 AI 状态

        except Exception as e:
            self._logger.error(f"打开配置对话框失败: {e}", self._name, e)
            QMessageBox.critical(
                self.main_window,
                "错误",
                f"打开配置对话框失败: {e}"
            )

    def _on_config_changed_internal(self) -> None:
        """配置更改内部处理"""
        if self.operation_logger:
            self.operation_logger.log_action(
                window_name="MainWindow",
                action=OperationType.CONFIG_CHANGE,
                details={"source": "ConfigDialog"},
                ui_state=self.operation_logger.get_ui_snapshot(self.main_window)
            )

        # 重新加载配置到 ConfigRegistry
        registry = get_registry()
        if registry:
            registry.reload()
            # 更新 main_window 中的 config 引用（使用 get_config 避免重复加载）
            if self.config_manager:
                config = self.config_manager.get_config()
                self.main_window.config = config

                # 应用日志级别配置
                self._apply_logger_level(config)

        # 重新初始化AI分析器
        if self.ai_analyzer and hasattr(self.main_window, 'config'):
            from ...ai.local_analyzer import LocalAIAnalyzer
            self.ai_analyzer = LocalAIAnalyzer(config=self.main_window.config.ai)
            self.main_window.ai_analyzer = self.ai_analyzer

            # 注释：UnifiedStateManager 通过信号自动更新所有订阅者状态
            # 无需手动刷新 AI 状态

        self.config_changed.emit()
        self._logger.info("配置已重新加载", self._name)

    def _apply_logger_level(self, config) -> None:
        """应用配置的日志级别

        Args:
            config: 配置对象
        """
        try:
            logger = get_logger()
            level_str = config.logger.level.upper() if hasattr(config, 'logger') else "INFO"
            new_level = LOG_LEVEL_MAP.get(level_str, logging.INFO)
            logger.set_level(new_level)
            self._logger.info(f"日志级别已设置为: {level_str}", self._name)
        except Exception as e:
            self._logger.warning(f"应用日志级别失败: {e}", self._name)

    # 规则管理

    def open_rule_dialog(self) -> None:
        """打开规则管理对话框"""
        self._log_menu_action("规则管理")

        try:
            from ..rule_dialog import RuleManagerDialog

            dialog = RuleManagerDialog(
                self.rule_engine,
                self.main_window,
                self.operation_logger
            )
            dialog.rules_changed.connect(self._on_rules_changed_internal)
            dialog.exec_()
        except Exception as e:
            self._logger.error(f"打开规则对话框失败: {e}", self._name, e)
            QMessageBox.critical(
                self.main_window,
                "错误",
                f"打开规则对话框失败: {e}"
            )

    def _on_rules_changed_internal(self) -> None:
        """规则更改内部处理"""
        if self.operation_logger:
            self.operation_logger.log_action(
                window_name="MainWindow",
                action=OperationType.CONFIG_CHANGE,
                details={"source": "RuleManagerDialog"},
                ui_state=self.operation_logger.get_ui_snapshot(self.main_window)
            )

        self.rules_changed.emit()
        self._logger.info("规则已更新", self._name)

    # 日志查询

    def open_log_query(self) -> None:
        """打开日志查询对话框"""
        self._log_menu_action("日志查询")

        try:
            from ..query_dialog import LogQueryDialog

            dialog = LogQueryDialog(
                self.event_repository,
                self.main_window,
                self.operation_logger
            )
            dialog.exec_()
        except Exception as e:
            self._logger.error(f"打开日志查询失败: {e}", self._name, e)
            QMessageBox.critical(
                self.main_window,
                "错误",
                f"打开日志查询失败: {e}"
            )

    # 告警历史

    def open_alert_history(self) -> None:
        """打开告警历史对话框"""
        self._log_menu_action("告警历史")

        try:
            from ..alert_history_dialog import AlertHistoryDialog

            dialog = AlertHistoryDialog(
                self.alert_repository,
                self.main_window,
                self.operation_logger
            )
            dialog.exec_()
        except Exception as e:
            self._logger.error(f"打开告警历史失败: {e}", self._name, e)
            QMessageBox.critical(
                self.main_window,
                "错误",
                f"打开告警历史失败: {e}"
            )

    # 操作日志

    def open_operation_log(self) -> None:
        """打开操作日志"""
        try:
            from ..operation_log_dialog import OperationLogDialog

            dialog = OperationLogDialog(self.main_window)
            dialog.exec_()
        except Exception as e:
            self._logger.error(f"打开操作日志失败: {e}", self._name, e)
            QMessageBox.critical(
                self.main_window,
                "错误",
                f"打开操作日志失败: {e}"
            )

    # 报告生成

    def generate_report(self) -> None:
        """生成报告"""
        self._logger.info("开始生成报告", self._name)

        try:
            from datetime import datetime, timedelta
            from ...report.generator import ReportData, ReportGenerator
            from PyQt5.QtWidgets import QMessageBox

            if not self.event_repository:
                QMessageBox.warning(
                    self.main_window,
                    "无法生成报告",
                    "事件仓库未初始化"
                )
                return

            # 获取时间范围
            end_time = datetime.now()
            start_time = end_time - timedelta(days=1)

            # 收集统计数据
            stats = self.event_repository.get_stats()
            stats_dict = stats.to_dict() if hasattr(stats, 'to_dict') else stats

            # 构建报告数据
            report_data = ReportData(
                start_time=start_time,
                end_time=end_time,
                total_events=stats_dict.get('total_events', 0),
                event_stats=stats_dict,
                ai_summary="暂无AI分析"
            )

            # 使用临时的报告生成器
            generator = ReportGenerator()

            # 生成报告路径
            report_dir = Path("reports")
            report_dir.mkdir(exist_ok=True)
            report_path = report_dir / f"daily_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"

            # 生成并保存报告
            generator.generate_daily_report(report_data, report_path)

            QMessageBox.information(
                self.main_window,
                "报告生成完成",
                f"报告已保存到:\n{report_path}"
            )

            self._logger.info(f"报告已生成: {report_path}", self._name)

        except Exception as e:
            self._logger.error(f"生成报告失败: {e}", self._name, exc=e)
            QMessageBox.critical(
                self.main_window,
                "生成报告失败",
                f"生成报告时发生错误:\n{e}"
            )

    # 备份恢复

    def backup_restore(self) -> None:
        """备份恢复"""
        self._log_menu_action("备份恢复")

        try:
            if not self.backup_manager:
                QMessageBox.warning(
                    self.main_window,
                    "无法执行",
                    "备份管理器未初始化"
                )
                return

            # 这里可以打开备份恢复对话框
            # 暂时使用简单消息
            QMessageBox.information(
                self.main_window,
                "备份恢复",
                "备份恢复功能开发中..."
            )

        except Exception as e:
            self._logger.error(f"备份恢复失败: {e}", self._name, e)
            QMessageBox.critical(
                self.main_window,
                "备份恢复失败",
                f"备份恢复时发生错误:\n{e}"
            )

    # 关于对话框

    def show_about(self) -> None:
        """显示关于对话框"""
        try:
            from PyQt5.QtWidgets import QMessageBox
            # 暂时使用简单消息框
            QMessageBox.about(
                self.main_window,
                "关于 PyLogMaster Agent",
                f"<h3>PyLogMaster Agent</h3>"
                f"<p>版本: {getattr(self.main_window, 'VERSION', '1.0.0')}</p>"
                f"<p>本地Windows日志运维Agent</p>"
                f"<p>基于PyQt5开发</p>"
                f"<hr>"
                f"<p>Copyright © 2025</p>"
            )
        except Exception as e:
            self._logger.error(f"打开关于对话框失败: {e}", self._name, e)

    # 刷新数据

    def refresh(self) -> None:
        """刷新数据"""
        self._logger.debug("刷新数据", self._name)

        try:
            if self.event_repository:
                stats = self.event_repository.get_stats()
                if self.stats_updated_signal:
                    self.stats_updated_signal.emit(stats)

            self.data_refreshed.emit()

        except Exception as e:
            self._logger.error(f"刷新数据失败: {e}", self._name, e)

