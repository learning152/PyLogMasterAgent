# -*- coding: utf-8 -*-
"""AI分析进度窗口模块

实现PyQt5 AI分析进度显示窗口。
"""

from typing import List, Optional
from datetime import datetime

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout,
    QWidget, QLabel, QPushButton, QProgressBar,
    QTextEdit, QGroupBox, QScrollArea
)
from PyQt5.QtCore import Qt, pyqtSignal, QThread, QTimer
from PyQt5.QtGui import QFont, QTextCursor

from ..agent.app_logger import get_logger
from .stateful_dialog import StatefulDialog


class AIProgressDialog(StatefulDialog):
    """AI分析进度对话框

    显示AI分析进度和日志信息。
    """

    # 信号定义
    cancelled = pyqtSignal()

    def __init__(self, parent=None):
        """初始化进度对话框

        Args:
            parent: 父组件
        """
        super().__init__("ai_progress_dialog", parent)

        self._logger = get_logger()
        self._total = 0
        self._current = 0
        self._start_time = None
        self._logs: List[str] = []

        self._setup_ui()

        self._logger.debug("AI进度窗口已初始化", "AIProgressDialog")

    def _setup_ui(self):
        """设置UI"""
        self.setWindowTitle("AI分析进度")
        self.setMinimumSize(600, 400)

        layout = QVBoxLayout(self)

        # 进度信息
        info_group = QGroupBox("分析进度")
        info_layout = QVBoxLayout()

        # 进度条
        progress_layout = QHBoxLayout()
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        progress_layout.addWidget(self._progress_bar)

        self._progress_label = QLabel("0 / 0")
        self._progress_label.setMinimumWidth(80)
        progress_layout.addWidget(self._progress_label)

        info_layout.addLayout(progress_layout)

        # 状态信息
        status_layout = QHBoxLayout()
        self._status_label = QLabel("准备中...")
        status_layout.addWidget(self._status_label)
        status_layout.addStretch()

        self._time_label = QLabel("预计时间: --")
        self._time_label.setMinimumWidth(100)
        status_layout.addWidget(self._time_label)

        info_layout.addLayout(status_layout)

        # 并发状态
        concurrent_layout = QHBoxLayout()
        concurrent_layout.addWidget(QLabel("并发状态:"))
        self._concurrent_label = QLabel("0 / 0")
        concurrent_layout.addWidget(self._concurrent_label)
        concurrent_layout.addStretch()
        info_layout.addLayout(concurrent_layout)

        info_group.setLayout(info_layout)
        layout.addWidget(info_group)

        # 日志区域
        log_group = QGroupBox("分析日志")
        log_layout = QVBoxLayout()

        self._log_text = QTextEdit()
        self._log_text.setReadOnly(True)
        self._log_text.setMaximumHeight(200)

        log_layout.addWidget(self._log_text)

        log_group.setLayout(log_layout)
        layout.addWidget(log_group)

        # 按钮
        button_layout = QHBoxLayout()
        button_layout.addStretch()

        self._cancel_button = QPushButton("取消")
        self._cancel_button.clicked.connect(self._on_cancel)
        button_layout.addWidget(self._cancel_button)

        self._close_button = QPushButton("关闭")
        self._close_button.clicked.connect(self.accept)
        self._close_button.setEnabled(False)
        button_layout.addWidget(self._close_button)

        layout.addLayout(button_layout)

    def set_total(self, total: int):
        """设置总数

        Args:
            total: 总数
        """
        self._total = total
        self._update_progress()

    def set_current(self, current: int):
        """设置当前进度

        Args:
            current: 当前进度
        """
        self._current = current
        self._update_progress()

    def _update_progress(self):
        """更新进度显示"""
        if self._total > 0:
            percentage = int((self._current / self._total) * 100)
            self._progress_bar.setValue(percentage)
            self._progress_label.setText(f"{self._current} / {self._total}")

            # 更新预计时间
            if self._start_time and self._current > 0:
                elapsed = (datetime.now() - self._start_time).total_seconds()
                avg_time = elapsed / self._current
                remaining = avg_time * (self._total - self._current)
                self._time_label.setText(f"预计剩余: {int(remaining)}秒")
            else:
                self._time_label.setText("预计时间: 计算中...")

    def set_status(self, status: str):
        """设置状态文本

        Args:
            status: 状态描述
        """
        self._status_label.setText(status)

    def set_concurrent(self, active: int, total: int):
        """设置并发状态

        Args:
            active: 活跃线程数
            total: 总线程数
        """
        self._concurrent_label.setText(f"{active} / {total}")

    def add_log(self, message: str, level: str = "info"):
        """添加日志消息

        Args:
            message: 日志消息
            level: 日志级别 (info/warning/error/success)
        """
        timestamp = datetime.now().strftime("%H:%M:%S")
        level_symbol = {
            "info": "[INFO]",
            "warning": "[WARN]",
            "error": "[ERROR]",
            "success": "[OK]"
        }.get(level, "[INFO]")

        log_line = f"{timestamp} {level_symbol} {message}"
        self._logs.append(log_line)

        # 更新显示
        cursor = self._log_text.textCursor()
        cursor.movePosition(cursor.End)
        cursor.insertText(log_line + "\n")
        self._log_text.setTextCursor(cursor)
        self._log_text.ensureCursorVisible()

        # 同时记录到文件日志系统
        log_method = {
            "info": self._logger.info,
            "warning": self._logger.warning,
            "error": self._logger.error,
            "success": self._logger.info
        }.get(level, self._logger.info)

        log_method(message, "AIProgressDialog")

    def start_analysis(self, total: int):
        """开始分析

        Args:
            total: 总数
        """
        self._total = total
        self._current = 0
        self._start_time = datetime.now()
        self._logs = []

        self._progress_bar.setValue(0)
        self._progress_label.setText(f"0 / {total}")
        self._status_label.setText("分析中...")
        self._cancel_button.setEnabled(True)
        self._close_button.setEnabled(False)

        self.add_log(f"开始分析，共 {total} 个事件", "info")

    def update_progress(self, current: int, status: Optional[str] = None):
        """更新进度

        Args:
            current: 当前进度
            status: 状态描述
        """
        self._current = current
        self._update_progress()

        if status:
            self.set_status(status)

    def finish_analysis(self, success: bool = True, message: str = ""):
        """完成分析

        Args:
            success: 是否成功
            message: 完成消息
        """
        self._progress_bar.setValue(100)
        self._status_label.setText("完成" if success else "失败")

        if success:
            self.add_log(f"分析完成: {message}", "success")
        else:
            self.add_log(f"分析失败: {message}", "error")

        self._cancel_button.setEnabled(False)
        self._close_button.setEnabled(True)

    def _on_cancel(self):
        """取消按钮点击"""
        reply = QMessageBox.question(
            self, "确认取消",
            "确定要取消AI分析吗？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            self._cancel_button.setEnabled(False)
            self.add_log("正在取消...", "warning")
            self.cancelled.emit()

    def closeEvent(self, event):
        """关闭事件处理

        Args:
            event: 关闭事件
        """
        # 如果分析还在进行中，不允许关闭
        if self._cancel_button.isEnabled():
            event.ignore()
        else:
            event.accept()

    def _save_custom_state(self) -> None:
        """保存自定义状态（对话框大小）"""
        # 对话框几何信息由WindowStateManager自动保存
        pass

    def _apply_custom_state(self, custom_state: dict) -> None:
        """应用自定义状态（对话框大小）"""
        # 对话框几何信息由WindowStateManager自动恢复
        pass
