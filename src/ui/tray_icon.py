# -*- coding: utf-8 -*-
"""系统托盘模块

实现PyQt5系统托盘图标和菜单。
"""

import logging
from typing import Optional, List

from PyQt5.QtWidgets import (
    QSystemTrayIcon, QMenu, QAction,
    QApplication, QMessageBox
)
from PyQt5.QtCore import pyqtSignal, QObject, Qt
from PyQt5.QtGui import QIcon, QPixmap, QPainter, QBrush, QColor

from ..agent.app_logger import get_logger
from ..agent.autostart import AutoStartManager


class SystemTrayIcon(QSystemTrayIcon):
    """系统托盘图标

    提供系统托盘功能，包括图标显示、右键菜单和通知。
    """

    # 信号定义
    show_window_requested = pyqtSignal()
    hide_window_requested = pyqtSignal()
    start_monitoring_requested = pyqtSignal()
    stop_monitoring_requested = pyqtSignal()
    quit_requested = pyqtSignal()
    alert_view_requested = pyqtSignal()
    debug_mode_toggled = pyqtSignal(bool)  # 调试模式切换信号

    def __init__(self, parent=None):
        """初始化系统托盘图标

        Args:
            parent: 父组件
        """
        super().__init__(parent)

        self._logger = get_logger()
        self._alert_state = False  # 告警状态
        self._monitoring_state = False  # 监控状态
        self._debug_mode = False  # 调试模式状态
        self._autostart_manager = AutoStartManager()  # 开机自启动管理器

        self._setup_tray()
        self._setup_menu()

        self._logger.debug("系统托盘已初始化", "SystemTrayIcon")

    def _setup_tray(self):
        """设置托盘图标"""
        # 创建简单图标
        icon = self._create_icon()
        self.setIcon(icon)

        # 设置工具提示
        self.setToolTip("PyLogMaster Agent - 已停止")

    def _create_icon(self, alert: bool = False) -> QIcon:
        """创建托盘图标

        Args:
            alert: 是否为告警状态

        Returns:
            QIcon实例
        """
        # 创建简单的彩色图标
        pixmap = QPixmap(16, 16)
        pixmap.fill(Qt.transparent)

        from PyQt5.QtGui import QPainter, QBrush, QColor

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)

        if alert:
            # 告警状态：红色圆点
            painter.setBrush(QBrush(QColor("#F44336")))
        elif self._monitoring_state:
            # 监控中：绿色圆点
            painter.setBrush(QBrush(QColor("#4CAF50")))
        else:
            # 已停止：灰色圆点
            painter.setBrush(QBrush(QColor("#9E9E9E")))

        painter.drawEllipse(2, 2, 12, 12)
        painter.end()

        return QIcon(pixmap)

    def _setup_menu(self):
        """设置右键菜单"""
        menu = QMenu()

        # 显示/隐藏主窗口
        self._show_action = QAction("显示主窗口", self)
        self._show_action.triggered.connect(self._on_show_window)
        menu.addAction(self._show_action)

        self._hide_action = QAction("隐藏主窗口", self)
        self._hide_action.triggered.connect(self._on_hide_window)
        menu.addAction(self._hide_action)

        menu.addSeparator()

        # 启动/停止监控
        self._start_action = QAction("启动监控", self)
        self._start_action.triggered.connect(self._on_start_monitoring)
        menu.addAction(self._start_action)

        self._stop_action = QAction("停止监控", self)
        self._stop_action.triggered.connect(self._on_stop_monitoring)
        self._stop_action.setEnabled(False)
        menu.addAction(self._stop_action)

        menu.addSeparator()

        # 查看告警
        alert_action = QAction("查看告警", self)
        alert_action.triggered.connect(self._on_view_alerts)
        menu.addAction(alert_action)

        menu.addSeparator()

        # 调试模式
        self._debug_mode_action = QAction("调试模式", self)
        self._debug_mode_action.setCheckable(True)
        self._debug_mode_action.setChecked(self._debug_mode)
        self._debug_mode_action.triggered.connect(self._on_toggle_debug_mode)
        menu.addAction(self._debug_mode_action)

        # 开机自启动
        self._autostart_action = QAction("开机自启动", self)
        self._autostart_action.setCheckable(True)
        self._autostart_action.setChecked(self._autostart_manager.is_enabled())
        self._autostart_action.triggered.connect(self._on_toggle_autostart)
        menu.addAction(self._autostart_action)

        menu.addSeparator()

        # 退出
        quit_action = QAction("退出", self)
        quit_action.triggered.connect(self._on_quit)
        menu.addAction(quit_action)

        self.setContextMenu(menu)

    def set_monitoring_state(self, monitoring: bool):
        """设置监控状态

        Args:
            monitoring: 是否正在监控
        """
        self._monitoring_state = monitoring
        self._start_action.setEnabled(not monitoring)
        self._stop_action.setEnabled(monitoring)

        # 更新图标
        icon = self._create_icon(self._alert_state)
        self.setIcon(icon)

        # 更新工具提示
        status = "运行中" if monitoring else "已停止"
        alert_text = " [告警]" if self._alert_state else ""
        self.setToolTip(f"PyLogMaster Agent - {status}{alert_text}")

    def set_alert_state(self, has_alert: bool):
        """设置告警状态

        Args:
            has_alert: 是否有告警
        """
        if self._alert_state != has_alert:
            self._alert_state = has_alert

            # 更新图标
            icon = self._create_icon(has_alert)
            self.setIcon(icon)

            # 更新工具提示
            status = "运行中" if self._monitoring_state else "已停止"
            alert_text = " [告警]" if has_alert else ""
            self.setToolTip(f"PyLogMaster Agent - {status}{alert_text}")

            if has_alert:
                if self.supportsMessages():
                    self.showMessage("告警通知", "检测到新的安全告警，请查看主窗口")

    def show_alert(self, title: str, message: str):
        """显示告警通知

        Args:
            title: 通知标题
            message: 通知内容
        """
        if self.supportsMessages():
            self.showMessage(
                title,
                message,
                icon=QIcon(),
                msecs=5000
            )
        self.set_alert_state(True)

    def _on_show_window(self):
        """显示主窗口"""
        self.show_window_requested.emit()

    def _on_hide_window(self):
        """隐藏主窗口"""
        self.hide_window_requested.emit()

    def _on_start_monitoring(self):
        """启动监控"""
        self.start_monitoring_requested.emit()

    def _on_stop_monitoring(self):
        """停止监控"""
        self.stop_monitoring_requested.emit()

    def _on_view_alerts(self):
        """查看告警"""
        self.alert_view_requested.emit()

    def _on_toggle_autostart(self):
        """切换开机自启动"""
        enabled = self._autostart_manager.toggle()

        # 更新菜单状态
        self._autostart_action.setChecked(enabled)

        status = "已启用" if enabled else "已禁用"
        self.showMessage(
            "开机自启动",
            f"开机自启动{status}",
            msecs=2000
        )

    def _on_toggle_debug_mode(self):
        """切换调试模式"""
        self._debug_mode = not self._debug_mode
        self._debug_mode_action.setChecked(self._debug_mode)

        # 应用日志级别切换
        logger = get_logger()
        if self._debug_mode:
            new_level = logging.DEBUG
            status = "已启用"
        else:
            new_level = logging.INFO
            status = "已禁用"

        logger.set_level(new_level)

        # 发射信号通知其他组件
        self.debug_mode_toggled.emit(self._debug_mode)

        # 显示通知
        self.showMessage(
            "调试模式",
            f"调试模式{status}",
            msecs=2000
        )

        self._logger.info(f"调试模式{status}", "SystemTrayIcon")

    def set_debug_mode(self, enabled: bool):
        """设置调试模式状态

        Args:
            enabled: 是否启用调试模式
        """
        self._debug_mode = enabled
        self._debug_mode_action.setChecked(enabled)

        logger = get_logger()
        logger.set_level(logging.DEBUG if enabled else logging.INFO)

    def is_debug_mode(self) -> bool:
        """获取调试模式状态

        Returns:
            是否启用调试模式
        """
        return self._debug_mode

    def set_autostart_enabled(self, enabled: bool):
        """设置开机自启动状态

        Args:
            enabled: 是否启用自启动
        """
        if enabled:
            self._autostart_manager.enable()
        else:
            self._autostart_manager.disable()

        self._autostart_action.setChecked(enabled)

    def is_autostart_enabled(self) -> bool:
        """获取开机自启动状态

        Returns:
            是否已启用自启动
        """
        return self._autostart_manager.is_enabled()

    def _on_quit(self):
        """退出程序"""
        reply = QMessageBox.question(
            None, "确认退出",
            "确定要退出 PyLogMaster Agent 吗？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            # 发射信号（让主窗口保存状态和清理资源）
            self.quit_requested.emit()
            # 关键：显式退出Qt事件循环
            # 因为 app.setQuitOnLastWindowClosed(False)，窗口关闭不会退出应用
            QApplication.quit()
