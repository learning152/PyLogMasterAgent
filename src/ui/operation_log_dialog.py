# -*- coding: utf-8 -*-
"""操作日志查看对话框模块

实现PyQt5操作日志查看对话框，显示AppLogger记录的操作日志。
"""

from pathlib import Path
from datetime import datetime

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout,
    QWidget, QLabel, QPushButton, QTextEdit,
    QComboBox, QFileDialog, QMessageBox
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont

from ..agent.app_logger import get_logger, log_ui_action, log_ui_error
from .stateful_dialog import StatefulDialog


class OperationLogDialog(StatefulDialog):
    """操作日志查看对话框

    显示和查看AppLogger记录的操作日志。
    """

    def __init__(self, parent=None):
        """初始化操作日志对话框

        Args:
            parent: 父组件
        """
        super().__init__("operation_log_dialog", parent)

        self._logger = get_logger()
        self._log_dir = Path("logs")
        self._current_file = None

        self._setup_ui()
        self._load_log_files()

        self._logger.debug("操作日志对话框已初始化", "OperationLogDialog")

    def _setup_ui(self):
        """设置UI"""
        self.setWindowTitle("操作日志")
        self.setMinimumSize(800, 600)

        layout = QVBoxLayout(self)

        # 工具栏
        toolbar = QHBoxLayout()

        toolbar.addWidget(QLabel("日志文件:"))

        self._file_combo = QComboBox()
        self._file_combo.currentTextChanged.connect(self._load_selected_log)
        toolbar.addWidget(self._file_combo)

        toolbar.addStretch()

        refresh_button = QPushButton("刷新")
        refresh_button.clicked.connect(self._load_log_files)
        toolbar.addWidget(refresh_button)

        export_button = QPushButton("导出")
        export_button.clicked.connect(self._export_log)
        toolbar.addWidget(export_button)

        clear_button = QPushButton("清空日志")
        clear_button.clicked.connect(self._clear_logs)
        toolbar.addWidget(clear_button)

        layout.addLayout(toolbar)

        # 日志内容显示
        self._log_text = QTextEdit()
        self._log_text.setReadOnly(True)
        self._log_text.setFont(QFont("Consolas", 9))
        layout.addWidget(self._log_text)

        # 状态栏
        status_layout = QHBoxLayout()
        self._status_label = QLabel("请选择日志文件")
        status_layout.addStretch()
        status_layout.addWidget(self._status_label)
        layout.addLayout(status_layout)

        # 关闭按钮
        close_layout = QHBoxLayout()
        close_layout.addStretch()

        close_button = QPushButton("关闭")
        close_button.clicked.connect(self.accept)
        close_layout.addWidget(close_button)

        layout.addLayout(close_layout)

    def _load_log_files(self):
        """加载日志文件列表"""
        self._file_combo.clear()

        if not self._log_dir.exists():
            self._status_label.setText("日志目录不存在")
            return

        # 获取所有.log文件
        log_files = sorted(
            self._log_dir.glob("*.log"),
            key=lambda x: x.stat().st_mtime,
            reverse=True
        )

        for log_file in log_files:
            self._file_combo.addItem(log_file.name, log_file)

        if log_files:
            self._status_label.setText(f"找到 {len(log_files)} 个日志文件")
            log_ui_action("OperationLogDialog", "加载日志列表", {"count": len(log_files)}, "LogViewer")
        else:
            self._status_label.setText("没有找到日志文件")

    def _load_selected_log(self):
        """加载选中的日志文件"""
        current_data = self._file_combo.currentData()
        if not current_data:
            return

        self._current_file = current_data
        log_ui_action("OperationLogDialog", "选择日志", {"file": current_data.name}, "LogViewer")
        self._load_log_content(self._current_file)

    def _load_log_content(self, file_path: Path):
        """加载日志内容

        Args:
            file_path: 日志文件路径
        """
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()

            # 只显示最近1000行（避免过大的文件）
            lines = content.split('\n')
            if len(lines) > 1000:
                content = '\n'.join(lines[-1000:])
                self._log_text.setText(content)
                self._log_text.append("\n--- 仅显示最近1000行 ---")
            else:
                self._log_text.setText(content)

            self._status_label.setText(f"{file_path.name} ({len(lines)} 行)")

        except Exception as e:
            self._logger.error(f"加载日志失败: {e}", "OperationLogDialog", exc=e)
            self._log_text.setText(f"加载失败: {e}")

    def _export_log(self):
        """导出当前日志"""
        if not self._current_file:
            return

        file_path, _ = QFileDialog.getSaveFileName(
            self, "导出日志",
            f"operation_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt",
            "Text Files (*.txt);;All Files (*)"
        )

        if file_path:
            try:
                import shutil
                shutil.copy2(self._current_file, file_path)
                log_ui_action("OperationLogDialog", "导出日志", {"file": Path(file_path).name}, "LogViewer")
                self._status_label.setText(f"已导出到: {file_path}")
            except Exception as e:
                log_ui_error("OperationLogDialog", "导出日志", str(e), e)
                self._status_label.setText(f"导出失败: {e}")

    def _clear_logs(self):
        """清空日志"""
        reply = QMessageBox.question(
            self, "确认清空",
            "确定要清空所有操作日志吗？此操作不可撤销。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            try:
                # 清空所有日志文件
                cleared_count = 0
                for log_file in self._log_dir.glob("*.log"):
                    with open(log_file, 'w') as f:
                        f.write("")
                    cleared_count += 1

                self._log_text.clear()
                self._status_label.setText("日志已清空")
                log_ui_action("OperationLogDialog", "清空日志", {"count": cleared_count}, "LogViewer")
                self._logger.info("操作日志已清空", "OperationLogDialog")

            except Exception as e:
                log_ui_error("OperationLogDialog", "清空日志", str(e), e)
                self._status_label.setText(f"清空失败: {e}")

    def _save_custom_state(self) -> None:
        """保存自定义状态（选中的日志文件）"""
        if self._current_file:
            self.set_custom_state("selected_log_file", self._current_file.name)

    def _apply_custom_state(self, custom_state: dict) -> None:
        """应用自定义状态（选中的日志文件）"""
        selected_file = custom_state.get("selected_log_file")
        if selected_file:
            # 尝试恢复选中的日志文件
            for i in range(self._file_combo.count()):
                if self._file_combo.itemText(i) == selected_file:
                    self._file_combo.setCurrentIndex(i)
                    break
