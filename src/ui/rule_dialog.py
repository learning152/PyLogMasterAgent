# -*- coding: utf-8 -*-
"""规则管理对话框模块

实现PyQt5规则管理对话框，支持规则的增删改查。
"""

from pathlib import Path
from typing import List, Optional, Any

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
    QWidget, QLabel, QLineEdit, QComboBox, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QMessageBox, QCheckBox, QGroupBox, QTextEdit,
    QFileDialog, QSplitter
)
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QFont

from ..models.rule import Rule, Condition, Action, Operator
from ..models.agent_models import Severity
from ..agent.app_logger import get_logger, log_ui_action, log_ui_error
from ..agent.operation_logger import OperationLogger, OperationType
from .stateful_dialog import StatefulDialog


# 默认动作类型
_ACTION_TYPES = {
    "alert": "发送告警",
    "log": "记录日志",
    "analyze": "AI分析",
}


class RuleEditorDialog(StatefulDialog):
    """规则编辑对话框"""

    def __init__(self, rule: Optional[Rule] = None, parent=None):
        """初始化规则编辑对话框

        Args:
            rule: 要编辑的规则，None表示新建
            parent: 父组件
        """
        super().__init__("rule_editor_dialog", parent)
        self._rule = rule
        self._logger = get_logger()
        self._original_name = rule.name if rule else ""

        self._setup_ui()
        if rule:
            self._load_rule()

    def _setup_ui(self) -> None:
        """设置UI"""
        self.setWindowTitle("规则编辑")
        self.setMinimumSize(500, 400)

        layout = QVBoxLayout(self)

        # 基本信息
        layout.addWidget(self._create_basic_group())

        # 条件编辑
        layout.addWidget(self._create_condition_group())

        # 动作编辑
        layout.addWidget(self._create_action_group())

        # 按钮
        layout.addLayout(self._create_button_layout())

    def _create_basic_group(self) -> QGroupBox:
        """创建基本信息组"""
        group = QGroupBox("基本信息")
        form_layout = QFormLayout()

        self._name_edit = QLineEdit()
        self._description_edit = QLineEdit()
        self._severity_combo = QComboBox()
        self._severity_combo.addItems(["Info", "Warning", "High", "Critical"])
        self._enabled_check = QCheckBox("启用规则")

        form_layout.addRow("规则名称:", self._name_edit)
        form_layout.addRow("描述:", self._description_edit)
        form_layout.addRow("严重级别:", self._severity_combo)
        form_layout.addRow("", self._enabled_check)

        group.setLayout(form_layout)
        return group

    def _create_condition_group(self) -> QGroupBox:
        """创建条件编辑组"""
        group = QGroupBox("匹配条件")
        layout = QVBoxLayout()

        self._conditions_text = QTextEdit()
        self._conditions_text.setPlaceholderText(
            "输入条件，每行一个，格式:\n"
            "event_id == 4624\n"
            "message contains 'failed'\n"
            "level in ['Error', 'Warning']"
        )
        layout.addWidget(self._conditions_text)

        group.setLayout(layout)
        return group

    def _create_action_group(self) -> QGroupBox:
        """创建动作编辑组"""
        group = QGroupBox("触发动作")
        layout = QVBoxLayout()

        self._action_text = QTextEdit()
        self._action_text.setPlaceholderText(
            "输入动作，每行一个:\n"
            "alert: 发送告警\n"
            "log: 记录日志\n"
            "analyze: AI分析"
        )
        layout.addWidget(self._action_text)

        group.setLayout(layout)
        return group

    def _create_button_layout(self) -> QHBoxLayout:
        """创建按钮布局"""
        layout = QHBoxLayout()
        layout.addStretch()

        ok_button = QPushButton("确定")
        ok_button.clicked.connect(self.accept)
        layout.addWidget(ok_button)

        cancel_button = QPushButton("取消")
        cancel_button.clicked.connect(self.reject)
        layout.addWidget(cancel_button)

        return layout

    def _load_rule(self) -> None:
        """加载规则数据"""
        if not self._rule:
            return

        self._name_edit.setText(self._rule.name)
        self._description_edit.setText(self._rule.description)
        self._enabled_check.setChecked(self._rule.enabled)

        for cond in self._rule.conditions:
            self._conditions_text.append(cond.expression)

    def get_rule(self) -> Optional[Rule]:
        """获取规则数据

        Returns:
            规则对象，失败返回None
        """
        name = self._name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "错误", "请输入规则名称")
            return None

        conditions = self._parse_conditions()
        actions = self._parse_actions()
        severity = Severity[self._severity_combo.currentText().upper()]

        return Rule(
            name=name,
            description=self._description_edit.text(),
            enabled=self._enabled_check.isChecked(),
            conditions=conditions,
            severity=severity,
            actions=actions
        )

    def _parse_conditions(self) -> List[Condition]:
        """解析条件文本

        Returns:
            条件列表
        """
        conditions = []
        conditions_text = self._conditions_text.toPlainText().strip()

        if not conditions_text:
            return conditions

        for line in conditions_text.split('\n'):
            line = line.strip()
            if not line:
                continue
            try:
                cond = self._parse_condition_line(line)
                if cond:
                    conditions.append(cond)
            except Exception as e:
                self._logger.warning(f"无法解析条件 '{line}': {e}", "RuleEditorDialog")

        return conditions

    def _parse_actions(self) -> List[Action]:
        """解析动作文本

        Returns:
            动作列表
        """
        actions = []
        actions_text = self._action_text.toPlainText().strip()

        if not actions_text:
            return actions

        for line in actions_text.split('\n'):
            line = line.strip()
            if not line:
                continue
            if ':' in line:
                action_type, action_msg = line.split(':', 1)
                actions.append(Action(
                    type=action_type.strip(),
                    params={"message": action_msg.strip()}
                ))
            else:
                actions.append(Action(type=line, params={}))

        return actions

    def _parse_condition_line(self, line: str) -> Optional[Condition]:
        """解析条件文本行

        Args:
            line: 条件文本

        Returns:
            Condition对象或None
        """
        parts = line.split(None, 2)
        if len(parts) < 3:
            return None

        field = parts[0]
        op_str = parts[1]
        value_str = parts[2]

        try:
            operator = Operator.from_string(op_str)
        except ValueError:
            return None

        value = self._parse_value(value_str)
        window_seconds = self._extract_window_seconds(value_str, operator)

        return Condition(
            field=field,
            operator=operator,
            value=value,
            window_seconds=window_seconds
        )

    def _extract_window_seconds(self, value_str: str, operator: Operator) -> Optional[int]:
        """从值字符串中提取窗口秒数

        Args:
            value_str: 值字符串
            operator: 运算符

        Returns:
            窗口秒数或None
        """
        if operator != Operator.COUNT_IN_WINDOW:
            return None

        import re
        match = re.search(r'window=(\d+)\s*s', value_str)
        return int(match.group(1)) if match else None

    def _parse_value(self, value_str: str) -> Any:
        """解析值字符串

        Args:
            value_str: 值字符串

        Returns:
            解析后的值
        """
        value_str = value_str.strip()

        # 列表格式 [a, b, c]
        if value_str.startswith('[') and value_str.endswith(']'):
            inner = value_str[1:-1].strip()
            if not inner:
                return []
            return [item.strip().strip('"\'') for item in inner.split(',')]

        # 数字
        try:
            return int(value_str)
        except ValueError:
            pass

        try:
            return float(value_str)
        except ValueError:
            pass

        # 去掉引号
        if (value_str.startswith('"') and value_str.endswith('"')) or \
           (value_str.startswith("'") and value_str.endswith("'")):
            return value_str[1:-1]

        return value_str


class RuleManagerDialog(StatefulDialog):
    """规则管理对话框

    管理检测规则的增删改查。
    """

    # 信号：规则已更改
    rules_changed = pyqtSignal()

    # 表格列索引
    COL_NAME = 0
    COL_DESC = 1
    COL_SEVERITY = 2
    COL_STATUS = 3
    COL_CONDITIONS = 4

    def __init__(
        self,
        rule_engine,
        parent=None,
        operation_logger: Optional[OperationLogger] = None
    ):
        """初始化规则管理对话框

        Args:
            rule_engine: 规则引擎
            parent: 父组件
            operation_logger: 操作日志记录器
        """
        super().__init__("rule_manager_dialog", parent)

        self._rule_engine = rule_engine
        self._logger = get_logger()
        self._operation_logger = operation_logger
        self._rules: List[Rule] = []

        self._setup_ui()
        self._load_rules()
        self._log_window_open()

        self._logger.debug("规则管理对话框已初始化", "RuleManagerDialog")

    def _setup_ui(self) -> None:
        """设置UI"""
        self.setWindowTitle("规则管理")
        self.setMinimumSize(700, 500)

        layout = QVBoxLayout(self)

        # 工具栏
        layout.addLayout(self._create_toolbar())

        # 规则列表
        self._table = self._create_table()
        layout.addWidget(self._table)

        # 状态栏
        layout.addLayout(self._create_status_bar())

        # 关闭按钮
        layout.addLayout(self._create_close_buttons())

    def _create_toolbar(self) -> QHBoxLayout:
        """创建工具栏"""
        layout = QHBoxLayout()

        buttons = [
            ("添加规则", self._add_rule),
            ("编辑规则", self._edit_rule),
            ("删除规则", self._delete_rule),
        ]

        for text, handler in buttons:
            btn = QPushButton(text)
            btn.clicked.connect(handler)
            layout.addWidget(btn)

        layout.addStretch()

        io_buttons = [
            ("导入", self._import_rules),
            ("导出", self._export_rules),
            ("恢复出厂设置", self._restore_default_rules),
        ]

        for text, handler in io_buttons:
            btn = QPushButton(text)
            btn.clicked.connect(handler)
            layout.addWidget(btn)

        return layout

    def _create_table(self) -> QTableWidget:
        """创建规则表格"""
        table = QTableWidget()
        table.setColumnCount(5)
        table.setHorizontalHeaderLabels([
            "规则名称", "描述", "严重级别", "状态", "条件数"
        ])

        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)

        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionMode(QTableWidget.SingleSelection)
        table.cellDoubleClicked.connect(self._on_row_double_clicked)

        return table

    def _create_status_bar(self) -> QHBoxLayout:
        """创建状态栏"""
        layout = QHBoxLayout()
        layout.addStretch()

        self._status_label = QLabel("共 0 条规则")
        layout.addWidget(self._status_label)

        return layout

    def _create_close_buttons(self) -> QHBoxLayout:
        """创建关闭按钮布局"""
        layout = QHBoxLayout()
        layout.addStretch()

        close_button = QPushButton("关闭")
        close_button.clicked.connect(self.accept)
        layout.addWidget(close_button)

        return layout

    def _log_window_open(self) -> None:
        """记录窗口打开事件"""
        if self._operation_logger:
            self._operation_logger.log_window_open(
                window_name="RuleManagerDialog",
                ui_state=self._operation_logger.get_ui_snapshot(self),
                details={"rule_count": len(self._rules)}
            )

    def _load_rules(self) -> None:
        """加载规则列表"""
        try:
            self._rules = self._rule_engine.get_all_rules()
            self._update_table()
            log_ui_action("RuleManagerDialog", "加载规则", {"count": len(self._rules)}, "RuleManager")
        except Exception as e:
            log_ui_error("RuleManagerDialog", "加载规则", str(e), e)
            self._logger.error(f"加载规则失败: {e}", "RuleManagerDialog", exc=e)
            QMessageBox.critical(self, "错误", f"加载规则失败: {e}")

    def _update_table(self) -> None:
        """更新规则表格"""
        self._table.setRowCount(0)

        for rule in self._rules:
            row = self._table.rowCount()
            self._table.insertRow(row)

            self._table.setItem(row, self.COL_NAME, QTableWidgetItem(rule.name))
            self._table.setItem(row, self.COL_DESC, QTableWidgetItem(rule.description))
            self._table.setItem(row, self.COL_SEVERITY, QTableWidgetItem(rule.severity.value))
            self._table.setItem(
                row,
                self.COL_STATUS,
                QTableWidgetItem("启用" if rule.enabled else "禁用")
            )
            self._table.setItem(
                row,
                self.COL_CONDITIONS,
                QTableWidgetItem(str(len(rule.conditions)))
            )

        self._status_label.setText(f"共 {len(self._rules)} 条规则")

    def accept(self) -> None:
        """接受并关闭对话框"""
        if self._operation_logger:
            self._operation_logger.log_window_close(
                window_name="RuleManagerDialog",
                ui_state=self._operation_logger.get_ui_snapshot(self),
                details={"rule_count": len(self._rules)}
            )
        super().accept()

    def _on_row_double_clicked(self, row: int, column: int) -> None:
        """双击行时切换规则启用/禁用状态"""
        if row < 0 or row >= len(self._rules):
            return

        rule = self._rules[row]
        new_state = not rule.enabled

        try:
            rule.enabled = new_state
            self._rule_engine.update_rule(rule)
            self._update_table()
            self.rules_changed.emit()
            self._log_toggle_action(rule, new_state)
            log_ui_action("RuleManagerDialog", "切换规则状态", {
                "name": rule.name,
                "enabled": new_state
            }, "RuleManager")
        except Exception as e:
            log_ui_error("RuleManagerDialog", "切换规则状态", str(e), e)
            QMessageBox.critical(self, "错误", f"切换规则状态失败: {e}")

    def _log_toggle_action(self, rule: Rule, enabled: bool) -> None:
        """记录切换状态操作"""
        if self._operation_logger:
            self._operation_logger.log_action(
                window_name="RuleManagerDialog",
                action=OperationType.CONFIG_CHANGE,
                details={
                    "action": "toggle_enabled",
                    "rule_name": rule.name,
                    "enabled": enabled
                },
                ui_state=self._operation_logger.get_ui_snapshot(self)
            )

    def _add_rule(self) -> None:
        """添加新规则"""
        dialog = RuleEditorDialog(parent=self)
        if dialog.exec_() == QDialog.Accepted:
            rule = dialog.get_rule()
            if rule:
                self._save_and_log_rule(rule, "add_rule", "添加规则")

    def _edit_rule(self) -> None:
        """编辑选中的规则"""
        row = self._table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "提示", "请选择要编辑的规则")
            return

        rule = self._rules[row]
        dialog = RuleEditorDialog(rule, parent=self)
        if dialog.exec_() == QDialog.Accepted:
            new_rule = dialog.get_rule()
            if new_rule:
                self._update_and_log_rule(new_rule, "edit_rule", "编辑规则")

    def _delete_rule(self) -> None:
        """删除选中的规则"""
        row = self._table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "提示", "请选择要删除的规则")
            return

        rule = self._rules[row]

        reply = QMessageBox.question(
            self, "确认删除",
            f"确定要删除规则 '{rule.name}' 吗？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            self._delete_and_log_rule(rule)

    def _save_and_log_rule(self, rule: Rule, action_type: str, action_name: str) -> None:
        """保存规则并记录日志"""
        try:
            self._rule_engine.add_rule(rule)
            self._load_rules()
            self.rules_changed.emit()
            self._log_rule_action(action_type, rule)
            log_ui_action("RuleManagerDialog", action_name, {
                "name": rule.name,
                "severity": rule.severity.value,
                "enabled": rule.enabled
            }, "RuleManager")
        except Exception as e:
            self._show_rule_error(action_name, str(e), e)

    def _update_and_log_rule(self, rule: Rule, action_type: str, action_name: str) -> None:
        """更新规则并记录日志"""
        try:
            self._rule_engine.update_rule(rule)
            self._load_rules()
            self.rules_changed.emit()
            self._log_rule_action(action_type, rule)
            log_ui_action("RuleManagerDialog", action_name, {
                "name": rule.name,
                "severity": rule.severity.value,
                "enabled": rule.enabled
            }, "RuleManager")
        except Exception as e:
            self._show_rule_error("更新规则", str(e), e)

    def _delete_and_log_rule(self, rule: Rule) -> None:
        """删除规则并记录日志"""
        try:
            self._rule_engine.remove_rule(rule.name)
            self._load_rules()
            self.rules_changed.emit()
            self._log_rule_action("delete_rule", rule)
            log_ui_action("RuleManagerDialog", "删除规则", {"name": rule.name}, "RuleManager")
        except Exception as e:
            self._show_rule_error("删除规则", str(e), e)

    def _log_rule_action(self, action: str, rule: Rule) -> None:
        """记录规则操作"""
        if self._operation_logger:
            details = {
                "action": action,
                "rule_name": rule.name,
            }
            if action != "delete_rule":
                details.update({
                    "severity": rule.severity.value,
                    "enabled": rule.enabled
                })

            self._operation_logger.log_action(
                window_name="RuleManagerDialog",
                action=OperationType.CONFIG_CHANGE,
                details=details,
                ui_state=self._operation_logger.get_ui_snapshot(self)
            )

    def _show_rule_error(self, action: str, message: str, exception: Exception) -> None:
        """显示规则操作错误"""
        log_ui_error("RuleManagerDialog", action, message, exception)
        QMessageBox.critical(self, "错误", f"{action}失败: {message}")

    def _import_rules(self) -> None:
        """导入规则文件"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "导入规则", "", "YAML Files (*.yaml);;All Files (*)"
        )

        if file_path:
            try:
                self._rule_engine.load_rules_from_yaml(Path(file_path))
                self._load_rules()
                self.rules_changed.emit()
                self._log_import_export("import_rules", Path(file_path).name)
                log_ui_action("RuleManagerDialog", "导入规则", {"file": Path(file_path).name}, "RuleManager")
                QMessageBox.information(self, "成功", "规则导入成功")
            except Exception as e:
                self._show_io_error("导入规则", str(e), e)

    def _export_rules(self) -> None:
        """导出规则文件"""
        file_path, _ = QFileDialog.getSaveFileName(
            self, "导出规则", "rules.yaml", "YAML Files (*.yaml);;All Files (*)"
        )

        if file_path:
            try:
                self._rule_engine.save_rules_to_yaml(Path(file_path))
                self._log_import_export("export_rules", Path(file_path).name)
                log_ui_action("RuleManagerDialog", "导出规则", {
                    "file": Path(file_path).name,
                    "count": len(self._rules)
                }, "RuleManager")
                QMessageBox.information(self, "成功", "规则导出成功")
            except Exception as e:
                self._show_io_error("导出规则", str(e), e)

    def _log_import_export(self, action: str, filename: str) -> None:
        """记录导入导出操作"""
        if self._operation_logger:
            self._operation_logger.log_action(
                window_name="RuleManagerDialog",
                action=OperationType.CONFIG_CHANGE,
                details={
                    "action": action,
                    "file": filename,
                    "rule_count": len(self._rules)
                },
                ui_state=self._operation_logger.get_ui_snapshot(self)
            )

    def _show_io_error(self, action: str, message: str, exception: Exception) -> None:
        """显示IO操作错误"""
        log_ui_error("RuleManagerDialog", action, message, exception)
        QMessageBox.critical(self, "错误", f"{action}失败: {message}")

    def _restore_default_rules(self) -> None:
        """恢复出厂设置 - 恢复系统默认规则"""
        system_count = len(self._rule_engine.get_system_rule_names())
        custom_count = len(self._rule_engine.get_custom_rule_names())

        message = self._build_restore_message(system_count, custom_count)

        reply = QMessageBox.question(
            self, "恢复出厂设置",
            message,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            self._execute_restore(system_count, custom_count)

    def _build_restore_message(self, system_count: int, custom_count: int) -> str:
        """构建恢复确认消息"""
        message = "恢复出厂设置将:\n\n"
        if system_count > 0:
            message += f"• 重置 {system_count} 条系统规则\n"
        message += f"• 保留 {custom_count} 条自定义规则\n\n"
        message += "确定要继续吗?"
        return message

    def _execute_restore(self, system_count: int, custom_count: int) -> None:
        """执行恢复操作"""
        try:
            count = self._rule_engine.restore_default_rules()
            self._load_rules()
            self.rules_changed.emit()

            self._log_restore_action(count)
            log_ui_action("RuleManagerDialog", "恢复出厂设置", {
                "restored_count": count,
                "custom_preserved": custom_count
            }, "RuleManager")

            QMessageBox.information(
                self, "成功",
                f"恢复出厂设置完成！\n恢复 {count} 条系统规则，保留 {custom_count} 条自定义规则"
            )
        except Exception as e:
            self._show_io_error("恢复出厂设置", str(e), e)

    def _log_restore_action(self, count: int) -> None:
        """记录恢复操作"""
        if self._operation_logger:
            self._operation_logger.log_action(
                window_name="RuleManagerDialog",
                action=OperationType.CONFIG_CHANGE,
                details={
                    "action": "restore_default_rules",
                    "restored_count": count
                },
                ui_state=self._operation_logger.get_ui_snapshot(self)
            )

    def _save_custom_state(self) -> None:
        """保存自定义状态（表格列宽）"""
        self.save_table_column_widths(self._table, "table_column_widths")

    def _apply_custom_state(self, custom_state: dict) -> None:
        """应用自定义状态（表格列宽）"""
        self.restore_table_column_widths(self._table, "table_column_widths")
