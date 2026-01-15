# -*- coding: utf-8 -*-
"""事件详情对话框模块

显示单个日志事件的完整原始数据，支持：
- 基本信息显示（时间、级别、事件ID等）
- 完整描述文本
- 原始XML数据
- 数据复制功能
"""

import sys
from pathlib import Path
from typing import Optional

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTextEdit, QTabWidget, QWidget,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QCheckBox, QMessageBox, QApplication
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont, QTextCursor

from src.models.log_event import LogEvent
from src.agent.app_logger import get_logger, log_ui_action, log_ui_error
from src.ui.stateful_dialog import StatefulDialog


class EventDetailDialog(StatefulDialog):
    """事件详情对话框

    显示单个日志事件的完整原始数据，包括：
    - 基本信息表格
    - 完整描述
    - 原始XML数据
    """

    def __init__(self, event: LogEvent, parent=None):
        """初始化事件详情对话框

        Args:
            event: 要显示的日志事件
            parent: 父组件
        """
        super().__init__("event_detail_dialog", parent)

        self._event = event
        self._logger = get_logger()

        self._setup_ui()
        self._load_event_data()

        log_ui_action("EventDetailDialog", "打开", {
            "event_id": event.event_id,
            "db_id": event.db_id
        }, "EventDetailDialog")

    def _setup_ui(self):
        """设置UI"""
        self.setWindowTitle("事件详情")
        self.setMinimumSize(700, 500)
        self.resize(900, 650)

        layout = QVBoxLayout(self)

        # 标题栏
        title_layout = QHBoxLayout()
        title_label = QLabel("事件详情")
        title_font = QFont()
        title_font.setPointSize(14)
        title_font.setBold(True)
        title_label.setFont(title_font)
        title_layout.addWidget(title_label)
        title_layout.addStretch()

        # 事件ID标签
        self._event_id_label = QLabel()
        self._event_id_label.setFont(title_font)
        title_layout.addWidget(self._event_id_label)

        layout.addLayout(title_layout)

        # 分隔线
        line = QWidget()
        line.setFixedHeight(1)
        line.setStyleSheet("background-color: #ccc;")
        layout.addWidget(line)

        # Tab Widget
        self._tab_widget = QTabWidget()
        layout.addWidget(self._tab_widget)

        # 基本信息页
        self._create_info_tab()

        # 描述页
        self._create_description_tab()

        # 原始XML页
        self._create_xml_tab()

        # 底部按钮
        button_layout = QHBoxLayout()
        button_layout.addStretch()

        # 复制按钮
        self._copy_btn = QPushButton("复制全部")
        self._copy_btn.clicked.connect(self._on_copy_all)
        button_layout.addWidget(self._copy_btn)

        # 关闭按钮
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.accept)
        button_layout.addWidget(close_btn)

        layout.addLayout(button_layout)

    def _create_info_tab(self):
        """创建基本信息标签页"""
        info_widget = QWidget()
        info_layout = QVBoxLayout(info_widget)

        # 信息表格
        self._info_table = QTableWidget()
        self._info_table.setColumnCount(2)
        self._info_table.setHorizontalHeaderLabels(["字段", "值"])
        self._info_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self._info_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self._info_table.verticalHeader().setVisible(False)
        self._info_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._info_table.setAlternatingRowColors(True)

        info_layout.addWidget(self._info_table)

        self._tab_widget.addTab(info_widget, "基本信息")

    def _create_description_tab(self):
        """创建描述标签页"""
        desc_widget = QWidget()
        desc_layout = QVBoxLayout(desc_widget)

        # 工具栏
        toolbar = QHBoxLayout()

        copy_desc_btn = QPushButton("复制描述")
        copy_desc_btn.clicked.connect(self._on_copy_description)
        toolbar.addWidget(copy_desc_btn)

        toolbar.addStretch()

        # 自动换行选项
        self._wrap_checkbox = QCheckBox("自动换行")
        self._wrap_checkbox.setChecked(True)
        self._wrap_checkbox.stateChanged.connect(self._on_wrap_changed)
        toolbar.addWidget(self._wrap_checkbox)

        desc_layout.addLayout(toolbar)

        # 描述文本
        self._desc_text = QTextEdit()
        self._desc_text.setReadOnly(True)
        self._desc_text.setLineWrapMode(QTextEdit.WidgetWidth)
        desc_layout.addWidget(self._desc_text)

        self._tab_widget.addTab(desc_widget, "描述")

    def _create_xml_tab(self):
        """创建原始XML标签页"""
        xml_widget = QWidget()
        xml_layout = QVBoxLayout(xml_widget)

        # 工具栏
        toolbar = QHBoxLayout()

        copy_xml_btn = QPushButton("复制XML")
        copy_xml_btn.clicked.connect(self._on_copy_xml)
        toolbar.addWidget(copy_xml_btn)

        # 格式化XML按钮
        format_btn = QPushButton("格式化")
        format_btn.clicked.connect(self._on_format_xml)
        toolbar.addWidget(format_btn)

        toolbar.addStretch()

        # 自动换行选项
        self._xml_wrap_checkbox = QCheckBox("自动换行")
        self._xml_wrap_checkbox.setChecked(False)
        self._xml_wrap_checkbox.stateChanged.connect(self._on_xml_wrap_changed)
        toolbar.addWidget(self._xml_wrap_checkbox)

        xml_layout.addLayout(toolbar)

        # XML文本
        self._xml_text = QTextEdit()
        self._xml_text.setReadOnly(True)
        self._xml_text.setLineWrapMode(QTextEdit.NoWrap)
        # 使用等宽字体
        xml_font = QFont("Consolas", 10)
        if not xml_font.exactMatch():
            xml_font = QFont("Courier New", 10)
        self._xml_text.setFont(xml_font)
        xml_layout.addWidget(self._xml_text)

        self._tab_widget.addTab(xml_widget, "原始XML")

    def _load_event_data(self):
        """加载事件数据到UI"""
        event = self._event

        # 设置标题
        self._event_id_label.setText(f"事件 ID: {event.event_id}")

        # 加载基本信息
        self._load_info_table(event)

        # 加载描述
        self._desc_text.setPlainText(event.description or "")

        # 加载XML
        self._xml_text.setPlainText(event.raw_xml or "")

    def _load_info_table(self, event: LogEvent):
        """加载基本信息表格

        Args:
            event: 日志事件
        """
        # 定义要显示的字段
        fields = [
            ("数据库ID", str(event.db_id)),
            ("记录号", str(event.record_number)),
            ("时间", event.timestamp.strftime("%Y-%m-%d %H:%M:%S") if event.timestamp else "-"),
            ("级别", event.level),
            ("事件ID", str(event.event_id)),
            ("来源", event.source or "-"),
            ("任务类别", event.task_category or "-"),
            ("通道", event.channel or "-"),
            ("计算机", event.computer or "-"),
            ("用户", event.user or "-"),
        ]

        self._info_table.setRowCount(len(fields))

        for row, (field_name, value) in enumerate(fields):
            # 字段名
            name_item = QTableWidgetItem(field_name)
            name_item.setFont(QFont("", -1, QFont.Bold))
            self._info_table.setItem(row, 0, name_item)

            # 值
            value_item = QTableWidgetItem(value)

            # 根据级别设置颜色
            if field_name == "级别":
                if event.level in ("错误", "Error", "ERROR", "严重", "Critical", "CRITICAL"):
                    value_item.setForeground(Qt.red)
                elif event.level in ("警告", "Warning", "WARNING"):
                    value_item.setForeground(Qt.darkYellow)

            self._info_table.setItem(row, 1, value_item)

    def _on_wrap_changed(self, state: int) -> None:
        """处理描述换行选项变化

        Args:
            state: 复选框状态
        """
        if state == Qt.Checked:
            self._desc_text.setLineWrapMode(QTextEdit.WidgetWidth)
        else:
            self._desc_text.setLineWrapMode(QTextEdit.NoWrap)

    def _on_xml_wrap_changed(self, state: int) -> None:
        """处理XML换行选项变化

        Args:
            state: 复选框状态
        """
        if state == Qt.Checked:
            self._xml_text.setLineWrapMode(QTextEdit.WidgetWidth)
        else:
            self._xml_text.setLineWrapMode(QTextEdit.NoWrap)

    def _on_copy_description(self) -> None:
        """复制描述到剪贴板"""
        text = self._desc_text.toPlainText()
        if text:
            clipboard = QApplication.clipboard()
            clipboard.setText(text)
            log_ui_action("EventDetailDialog", "复制描述", {
                "length": len(text)
            }, "EventDetailDialog")

    def _on_copy_xml(self) -> None:
        """复制XML到剪贴板"""
        text = self._xml_text.toPlainText()
        if text:
            clipboard = QApplication.clipboard()
            clipboard.setText(text)
            log_ui_action("EventDetailDialog", "复制XML", {
                "length": len(text)
            }, "EventDetailDialog")

    def _on_copy_all(self) -> None:
        """复制全部信息到剪贴板"""
        event = self._event

        # 构建全部信息文本
        lines = [
            f"事件 ID: {event.event_id}",
            f"数据库ID: {event.db_id}",
            f"记录号: {event.record_number}",
            f"时间: {event.timestamp.strftime('%Y-%m-%d %H:%M:%S') if event.timestamp else '-'}",
            f"级别: {event.level}",
            f"来源: {event.source or '-'}",
            f"任务类别: {event.task_category or '-'}",
            f"通道: {event.channel or '-'}",
            f"计算机: {event.computer or '-'}",
            f"用户: {event.user or '-'}",
            "",
            "描述:",
            event.description or "",
            "",
            "原始XML:",
            event.raw_xml or ""
        ]

        text = "\n".join(lines)
        clipboard = QApplication.clipboard()
        clipboard.setText(text)

        log_ui_action("EventDetailDialog", "复制全部", {
            "event_id": event.event_id,
            "length": len(text)
        }, "EventDetailDialog")

    def _on_format_xml(self) -> None:
        """格式化XML显示"""
        xml_text = self._xml_text.toPlainText()
        if not xml_text:
            return

        try:
            # 简单的XML格式化
            import xml.dom.minidom as minidom

            # 解析XML
            dom = minidom.parseString(xml_text)
            formatted = dom.toprettyxml(indent="  ")

            # 去除多余的空行
            lines = [line for line in formatted.split('\n') if line.strip()]
            formatted = '\n'.join(lines)

            self._xml_text.setPlainText(formatted)

            log_ui_action("EventDetailDialog", "格式化XML", {
                "event_id": self._event.event_id
            }, "EventDetailDialog")

        except Exception as e:
            self._logger.warning(f"格式化XML失败: {e}", "EventDetailDialog")
            # 格式化失败时保持原样
            pass


def show_event_detail(event: LogEvent, parent=None) -> Optional[int]:
    """显示事件详情对话框的便捷函数

    Args:
        event: 要显示的日志事件
        parent: 父组件

    Returns:
        对话框返回值
    """
    dialog = EventDetailDialog(event, parent)
    return dialog.exec_()
