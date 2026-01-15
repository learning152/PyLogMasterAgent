# -*- coding: utf-8 -*-
"""支持状态持久化的对话框基类

提供统一的对话框状态持久化功能。
"""

from pathlib import Path
from typing import Any, Dict, Optional

from PyQt5.QtCore import pyqtSignal
from PyQt5.QtWidgets import QDialog

from .window_state_manager import WindowStateManager
from ..models.window_state import WindowState


class StatefulDialog(QDialog):
    """支持状态持久化的对话框基类

    提供以下功能：
    - 自动保存和恢复窗口几何信息（位置、大小）
    - 自动保存和恢复自定义状态
    - 支持表格列宽、分割器位置、Tab页索引等

    Examples:
        >>> class MyDialog(StatefulDialog):
        ...     def __init__(self, parent=None):
        ...         super().__init__("my_dialog", parent=parent)
        ...         self._setup_ui()
        ...
        >>> dialog = MyDialog()
        >>> dialog.exec_()  # 状态自动保存和恢复
    """

    # 状态管理器单例
    _state_manager: Optional[WindowStateManager] = None

    # 信号定义
    state_loaded = pyqtSignal()
    """状态加载完成后发射"""

    state_saved = pyqtSignal()
    """状态保存完成后发射"""

    def __init__(self, window_name: str, parent=None):
        """初始化状态持久化对话框

        Args:
            window_name: 窗口唯一标识名称，用于保存/加载状态
            parent: 父组件
        """
        super().__init__(parent)

        self._window_name = window_name
        self._state_manager = self._get_state_manager()
        self._custom_state: Dict[str, Any] = {}

        # 注册窗口
        self._state_manager.register_window(self, window_name)

    @classmethod
    def _get_state_manager(cls) -> WindowStateManager:
        """获取状态管理器单例"""
        if cls._state_manager is None:
            cls._state_manager = WindowStateManager()
        return cls._state_manager

    def showEvent(self, event):
        """显示事件：加载保存的状态"""
        super().showEvent(event)

        # 尝试加载并应用状态
        if self._state_manager.has_state(self._window_name):
            state = self._state_manager.load_state(self._window_name)
            if state:
                self._state_manager.apply_state(self, state)

                # 应用自定义状态
                if state.custom_state:
                    self._apply_custom_state(state.custom_state)

                self.state_loaded.emit()

    def closeEvent(self, event):
        """关闭事件：保存当前状态"""
        # 保存自定义状态
        self._save_custom_state()

        # 保存完整状态
        self._state_manager.save_state_from_widget(self, self._window_name)
        self.state_saved.emit()

        super().closeEvent(event)

    def _save_custom_state(self) -> None:
        """保存自定义状态

        子类可以重写此方法以保存特定状态。
        使用 set_custom_state() 方法设置状态值。
        """
        # 子类重写
        pass

    def _apply_custom_state(self, custom_state: Dict[str, Any]) -> None:
        """应用自定义状态

        子类可以重写此方法以恢复特定状态。
        使用 get_custom_state() 方法获取状态值。

        Args:
            custom_state: 保存的自定义状态字典
        """
        # 子类重写
        pass

    def set_custom_state(self, key: str, value: Any) -> None:
        """设置自定义状态值

        Args:
            key: 状态键
            value: 状态值
        """
        self._custom_state[key] = value

    def get_custom_state(self, key: str, default: Any = None) -> Any:
        """获取自定义状态值

        Args:
            key: 状态键
            default: 默认值

        Returns:
            状态值，如果不存在则返回默认值
        """
        return self._custom_state.get(key, default)

    def save_table_column_widths(self, table, key: str = None) -> None:
        """保存表格列宽

        Args:
            table: QTableWidget或QTableView实例
            key: 状态键，如果为None则使用表格对象名称
        """
        from PyQt5.QtWidgets import QTableView, QTableWidget

        if not isinstance(table, (QTableView, QTableWidget)):
            return

        header = table.horizontalHeader()
        widths = [header.sectionSize(i) for i in range(table.columnCount())]

        state_key = key or f"table_{table.objectName() or 'main'}_column_widths"
        self.set_custom_state(state_key, widths)

    def restore_table_column_widths(self, table, key: str = None) -> None:
        """恢复表格列宽

        Args:
            table: QTableWidget或QTableView实例
            key: 状态键，如果为None则使用表格对象名称
        """
        from PyQt5.QtWidgets import QTableView, QTableWidget

        if not isinstance(table, (QTableView, QTableWidget)):
            return

        state_key = key or f"table_{table.objectName() or 'main'}_column_widths"
        widths = self.get_custom_state(state_key)

        if widths and isinstance(widths, list):
            header = table.horizontalHeader()
            for i, width in enumerate(widths):
                if i < table.columnCount():
                    header.resizeSection(i, width)

    def save_combobox_index(self, combo, key: str = None) -> None:
        """保存下拉框索引

        Args:
            combo: QComboBox实例
            key: 状态键，如果为None则使用下拉框对象名称
        """
        from PyQt5.QtWidgets import QComboBox

        if not isinstance(combo, QComboBox):
            return

        state_key = key or f"combo_{combo.objectName() or 'main'}_index"
        self.set_custom_state(state_key, combo.currentIndex())

    def restore_combobox_index(self, combo, key: str = None, default: int = 0) -> None:
        """恢复下拉框索引

        Args:
            combo: QComboBox实例
            key: 状态键，如果为None则使用下拉框对象名称
            default: 默认索引
        """
        from PyQt5.QtWidgets import QComboBox

        if not isinstance(combo, QComboBox):
            return

        state_key = key or f"combo_{combo.objectName() or 'main'}_index"
        index = self.get_custom_state(state_key, default)

        if 0 <= index < combo.count():
            combo.setCurrentIndex(index)

    def save_splitter_sizes(self, splitter, key: str = None) -> None:
        """保存分割器大小

        Args:
            splitter: QSplitter实例
            key: 状态键，如果为None则使用分割器对象名称
        """
        from PyQt5.QtWidgets import QSplitter

        if not isinstance(splitter, QSplitter):
            return

        state_key = key or f"splitter_{splitter.objectName() or 'main'}_sizes"
        self.set_custom_state(state_key, splitter.sizes())

    def restore_splitter_sizes(self, splitter, key: str = None) -> None:
        """恢复分割器大小

        Args:
            splitter: QSplitter实例
            key: 状态键，如果为None则使用分割器对象名称
        """
        from PyQt5.QtWidgets import QSplitter

        if not isinstance(splitter, QSplitter):
            return

        state_key = key or f"splitter_{splitter.objectName() or 'main'}_sizes"
        sizes = self.get_custom_state(state_key)

        if sizes and isinstance(sizes, list):
            splitter.setSizes(sizes)

    def save_tab_index(self, tab_widget, key: str = None) -> None:
        """保存Tab页索引

        Args:
            tab_widget: QTabWidget实例
            key: 状态键，如果为None则使用Tab控件对象名称
        """
        from PyQt5.QtWidgets import QTabWidget

        if not isinstance(tab_widget, QTabWidget):
            return

        state_key = key or f"tab_{tab_widget.objectName() or 'main'}_index"
        self.set_custom_state(state_key, tab_widget.currentIndex())

    def restore_tab_index(self, tab_widget, key: str = None, default: int = 0) -> None:
        """恢复Tab页索引

        Args:
            tab_widget: QTabWidget实例
            key: 状态键，如果为None则使用Tab控件对象名称
            default: 默认索引
        """
        from PyQt5.QtWidgets import QTabWidget

        if not isinstance(tab_widget, QTabWidget):
            return

        state_key = key or f"tab_{tab_widget.objectName() or 'main'}_index"
        index = self.get_custom_state(state_key, default)

        if 0 <= index < tab_widget.count():
            tab_widget.setCurrentIndex(index)

    def save_checkbox_state(self, checkbox, key: str = None) -> None:
        """保存复选框状态

        Args:
            checkbox: QCheckBox实例
            key: 状态键，如果为None则使用复选框对象名称
        """
        from PyQt5.QtWidgets import QCheckBox

        if not isinstance(checkbox, QCheckBox):
            return

        state_key = key or f"checkbox_{checkbox.objectName() or 'main'}_checked"
        self.set_custom_state(state_key, checkbox.isChecked())

    def restore_checkbox_state(self, checkbox, key: str = None, default: bool = False) -> None:
        """恢复复选框状态

        Args:
            checkbox: QCheckBox实例
            key: 状态键，如果为None则使用复选框对象名称
            default: 默认状态
        """
        from PyQt5.QtWidgets import QCheckBox

        if not isinstance(checkbox, QCheckBox):
            return

        state_key = key or f"checkbox_{checkbox.objectName() or 'main'}_checked"
        state = self.get_custom_state(state_key, default)

        if state is not None:
            checkbox.setChecked(state)

    def save_spinbox_value(self, spinbox, key: str = None) -> None:
        """保存数值框值

        Args:
            spinbox: QSpinBox或QDoubleSpinBox实例
            key: 状态键，如果为None则使用数值框对象名称
        """
        from PyQt5.QtWidgets import QSpinBox, QDoubleSpinBox

        if not isinstance(spinbox, (QSpinBox, QDoubleSpinBox)):
            return

        state_key = key or f"spinbox_{spinbox.objectName() or 'main'}_value"
        self.set_custom_state(state_key, spinbox.value())

    def restore_spinbox_value(self, spinbox, key: str = None, default: int = 0) -> None:
        """恢复数值框值

        Args:
            spinbox: QSpinBox或QDoubleSpinBox实例
            key: 状态键，如果为None则使用数值框对象名称
            default: 默认值
        """
        from PyQt5.QtWidgets import QSpinBox, QDoubleSpinBox

        if not isinstance(spinbox, (QSpinBox, QDoubleSpinBox)):
            return

        state_key = key or f"spinbox_{spinbox.objectName() or 'main'}_value"
        value = self.get_custom_state(state_key, default)

        if value is not None:
            spinbox.setValue(value)

    def save_lineedit_text(self, lineedit, key: str = None) -> None:
        """保存文本框内容

        Args:
            lineedit: QLineEdit实例
            key: 状态键，如果为None则使用文本框对象名称
        """
        from PyQt5.QtWidgets import QLineEdit

        if not isinstance(lineedit, QLineEdit):
            return

        state_key = key or f"lineedit_{lineedit.objectName() or 'main'}_text"
        self.set_custom_state(state_key, lineedit.text())

    def restore_lineedit_text(self, lineedit, key: str = None, default: str = "") -> None:
        """恢复文本框内容

        Args:
            lineedit: QLineEdit实例
            key: 状态键，如果为None则使用文本框对象名称
            default: 默认文本
        """
        from PyQt5.QtWidgets import QLineEdit

        if not isinstance(lineedit, QLineEdit):
            return

        state_key = key or f"lineedit_{lineedit.objectName() or 'main'}_text"
        text = self.get_custom_state(state_key, default)

        if text is not None:
            lineedit.setText(text)

    def clear_saved_state(self) -> None:
        """清除已保存的状态"""
        self._state_manager.remove_state(self._window_name)
        self._custom_state.clear()
