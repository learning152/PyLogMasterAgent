# -*- coding: utf-8 -*-
"""窗口状态管理器

提供统一的窗口配置持久化管理框架。
支持所有Qt窗口类型（QMainWindow, QDialog, QWidget）的状态保存和恢复。
"""

import json
from pathlib import Path
from typing import Any, Dict, Optional

from PyQt5.QtCore import QObject, QByteArray, pyqtSignal
from PyQt5.QtWidgets import (
    QDialog,
    QMainWindow,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QWidget,
)

from src.models.window_state import WindowState


class WindowStateManager(QObject):
    """窗口状态管理器

    统一管理所有窗口和对话框的配置状态持久化。

    Features:
        - 自动注册窗口并管理状态
        - 支持几何信息（位置、大小、最大化状态）
        - 支持控件状态（分割器、表格列宽、Tab页索引）
        - JSON格式存储，便于AI解析

    Examples:
        >>> manager = WindowStateManager()
        >>> manager.register_window(main_window, "main_window")
        >>> manager.save_state_from_widget(main_window, "main_window")
        >>> state = manager.load_state("main_window")
        >>> manager.apply_state(main_window, state)
    """

    # 信号定义
    state_loaded = pyqtSignal(str)
    """窗口状态加载成功时发射，参数为窗口名称"""

    state_saved = pyqtSignal(str)
    """窗口状态保存成功时发射，参数为窗口名称"""

    # 配置文件名
    CONFIG_FILE = "window_state.json"

    def __init__(self, config_dir: Optional[Path] = None) -> None:
        """初始化窗口状态管理器

        Args:
            config_dir: 配置文件目录，默认为项目根目录下的 config/
        """
        super().__init__()

        if config_dir is None:
            # 默认配置目录为项目根目录下的 config/
            project_root = Path(__file__).parent.parent.parent
            config_dir = project_root / "config"

        self._config_dir = Path(config_dir)
        self._config_file = self._config_dir / self.CONFIG_FILE

        # 确保配置目录存在
        self._config_dir.mkdir(parents=True, exist_ok=True)

        # 已注册的窗口: {window_name: widget}
        self._registered_windows: Dict[str, QWidget] = {}

        # 内存中的状态缓存: {window_name: WindowState}
        self._states: Dict[str, WindowState] = {}

        # 加载已有状态
        self._load_all_states()

    def register_window(self, window: QWidget, window_name: str) -> None:
        """注册窗口，自动管理状态

        注册后可以自动跟踪窗口的状态变化。

        Args:
            window: 要注册的窗口或对话框
            window_name: 窗口唯一标识名称

        Examples:
            >>> manager = WindowStateManager()
            >>> manager.register_window(main_window, "main_window")
        """
        self._registered_windows[window_name] = window

    def save_state(self, window_name: str, state: WindowState) -> bool:
        """保存窗口状态到内存和文件

        Args:
            window_name: 窗口名称
            state: 要保存的窗口状态

        Returns:
            保存成功返回 True，失败返回 False
        """
        try:
            # 更新内存缓存
            self._states[window_name] = state

            # 保存到文件
            self._save_to_file()

            self.state_saved.emit(window_name)
            return True
        except Exception as e:
            # 静默处理保存失败
            return False

    def load_state(self, window_name: str) -> Optional[WindowState]:
        """加载窗口状态

        Args:
            window_name: 窗口名称

        Returns:
            窗口状态对象，如果不存在则返回 None
        """
        state = self._states.get(window_name)
        if state:
            self.state_loaded.emit(window_name)
        return state

    def save_state_from_widget(self, widget: QWidget, window_name: str) -> bool:
        """从Widget提取并保存状态

        自动提取窗口的几何信息、状态和自定义配置。

        Args:
            widget: Qt窗口或对话框
            window_name: 窗口名称

        Returns:
            保存成功返回 True，失败返回 False
        """
        try:
            # 提取几何信息
            geometry = widget.saveGeometry()

            # 提取窗口状态（仅 QMainWindow 支持）
            window_state = None
            if isinstance(widget, QMainWindow):
                window_state = widget.saveState()

            # 转换为十六进制字符串
            state = WindowState(
                window_name=window_name,
                geometry=geometry.toHex().data().decode("ascii") if geometry else None,
                window_state=window_state.toHex().data().decode("ascii") if window_state else None,
            )

            # 提取自定义状态
            custom_state = self._extract_custom_state(widget, window_name)
            state.custom_state = custom_state

            # 保存状态
            return self.save_state(window_name, state)
        except Exception:
            return False

    def apply_state(self, widget: QWidget, state: Optional[WindowState]) -> bool:
        """应用状态到Widget

        恢复窗口的几何信息、状态和自定义配置。

        Args:
            widget: Qt窗口或对话框
            state: 要应用的窗口状态

        Returns:
            应用成功返回 True，失败返回 False
        """
        if state is None or state.is_empty():
            return False

        try:
            # 应用几何信息
            if state.has_geometry():
                geom_bytes = QByteArray.fromHex(bytes(state.geometry, "ascii"))
                widget.restoreGeometry(geom_bytes)

            # 应用窗口状态（仅 QMainWindow 支持）
            if state.has_window_state() and isinstance(widget, QMainWindow):
                state_bytes = QByteArray.fromHex(bytes(state.window_state, "ascii"))
                widget.restoreState(state_bytes)

            # 应用自定义状态
            if state.custom_state:
                self._apply_custom_state(widget, state.window_name, state.custom_state)

            return True
        except Exception:
            return False

    def load_and_apply(self, window_name: str, widget: Optional[QWidget] = None) -> bool:
        """加载并应用状态到窗口

        便捷方法，一次性完成状态加载和应用。

        Args:
            window_name: 窗口名称
            widget: Qt窗口或对话框，如果为 None 则从已注册窗口中查找

        Returns:
            应用成功返回 True，失败返回 False
        """
        # 获取widget
        if widget is None:
            widget = self._registered_windows.get(window_name)
            if widget is None:
                return False

        # 加载状态
        state = self.load_state(window_name)
        if state is None:
            return False

        # 应用状态
        return self.apply_state(widget, state)

    def has_state(self, window_name: str) -> bool:
        """检查窗口是否有已保存的状态

        Args:
            window_name: 窗口名称

        Returns:
            如果存在已保存的状态则返回 True
        """
        state = self._states.get(window_name)
        return state is not None and not state.is_empty()

    def remove_state(self, window_name: str) -> bool:
        """移除窗口状态

        Args:
            window_name: 窗口名称

        Returns:
            移除成功返回 True，失败返回 False
        """
        if window_name in self._states:
            del self._states[window_name]
            self._save_to_file()
            return True
        return False

    def get_all_window_names(self) -> list:
        """获取所有已保存状态的窗口名称

        Returns:
            窗口名称列表
        """
        return list(self._states.keys())

    def _extract_custom_state(self, widget: QWidget, window_name: str) -> Dict[str, Any]:
        """提取窗口特有状态

        针对不同类型的窗口提取其特有的配置。

        Args:
            widget: Qt窗口或对话框
            window_name: 窗口名称

        Returns:
            自定义状态字典
        """
        custom_state: Dict[str, Any] = {}

        try:
            # QMainWindow 的特殊处理
            if isinstance(widget, QMainWindow):
                # 当前标签页索引（如果有 QTabWidget）
                central = widget.centralWidget()
                if isinstance(central, QTabWidget):
                    custom_state["current_tab"] = central.currentIndex()

                # 侧边栏和状态栏可见性
                # 获取所有菜单和工具栏的可见性
                toolbars = widget.findChildren(QTabWidget)
                for i, tb in enumerate(toolbars):
                    custom_state[f"tab_widget_{i}_current"] = tb.currentIndex()

            # QTabWidget 的特殊处理
            if isinstance(widget, QTabWidget):
                custom_state["current_tab"] = widget.currentIndex()

            # QDialog 的特殊处理
            if isinstance(widget, QDialog):
                # 可以存储对话框的大小信息（几何信息已处理）
                pass

            # 递归查找并保存所有 QSplitter 的状态
            splitters = widget.findChildren(QSplitter)
            for i, splitter in enumerate(splitters):
                sizes = splitter.sizes()
                if sizes:
                    # 使用对象名称作为键（如果有）
                    key = f"splitter_{splitter.objectName() or i}_sizes"
                    custom_state[key] = sizes

            # 递归查找并保存所有 QTabWidget 的状态
            tab_widgets = widget.findChildren(QTabWidget)
            for i, tab_widget in enumerate(tab_widgets):
                # 跳过已处理的中心控件
                if isinstance(widget, QMainWindow) and tab_widget == widget.centralWidget():
                    continue
                key = f"tab_widget_{tab_widget.objectName() or i}_index"
                custom_state[key] = tab_widget.currentIndex()

            # 递归查找并保存所有 QTableWidget 的列宽
            tables = widget.findChildren(QTableWidget)
            for i, table in enumerate(tables):
                table_name = table.objectName() or f"table_{i}"
                col_widths = []
                header = table.horizontalHeader()
                if header:
                    for col in range(table.columnCount()):
                        col_widths.append(header.sectionSize(col))
                if col_widths:
                    custom_state[f"table_{table_name}_col_widths"] = col_widths

        except Exception:
            # 静默处理提取失败
            pass

        return custom_state

    def _apply_custom_state(
        self, widget: QWidget, window_name: str, custom_state: Dict[str, Any]
    ) -> None:
        """应用窗口特有状态

        Args:
            widget: Qt窗口或对话框
            window_name: 窗口名称
            custom_state: 自定义状态字典
        """
        try:
            # QMainWindow 的特殊处理
            if isinstance(widget, QMainWindow):
                central = widget.centralWidget()
                if isinstance(central, QTabWidget):
                    if "current_tab" in custom_state:
                        tab_index = custom_state["current_tab"]
                        if 0 <= tab_index < central.count():
                            central.setCurrentIndex(tab_index)

            # QTabWidget 的特殊处理
            if isinstance(widget, QTabWidget):
                if "current_tab" in custom_state:
                    tab_index = custom_state["current_tab"]
                    if 0 <= tab_index < widget.count():
                        widget.setCurrentIndex(tab_index)

            # 恢复所有 QSplitter 的状态
            for key, value in custom_state.items():
                if key.startswith("splitter_") and key.endswith("_sizes"):
                    # 提取 splitter 的标识
                    identifier = key[len("splitter_") : -len("_sizes")]

                    # 查找对应的 splitter
                    splitters = widget.findChildren(QSplitter)
                    for splitter in splitters:
                        splitter_name = splitter.objectName() or str(id(splitter))
                        if identifier == splitter_name:
                            if isinstance(value, list):
                                splitter.setSizes(value)
                            break

                # 恢复 QTabWidget 的索引
                if key.startswith("tab_widget_") and key.endswith("_index"):
                    identifier = key[len("tab_widget_") : -len("_index")]

                    tab_widgets = widget.findChildren(QTabWidget)
                    for tab_widget in tab_widgets:
                        tab_name = tab_widget.objectName() or str(id(tab_widget))
                        if identifier == tab_name:
                            tab_index = value
                            if 0 <= tab_index < tab_widget.count():
                                tab_widget.setCurrentIndex(tab_index)
                            break

                # 恢复 QTableWidget 的列宽
                if key.startswith("table_") and key.endswith("_col_widths"):
                    identifier = key[len("table_") : -len("_col_widths")]

                    tables = widget.findChildren(QTableWidget)
                    for table in tables:
                        table_name = table.objectName()
                        if table_name == identifier or table_name == "":
                            # 通过索引匹配
                            table_index = identifier
                            if table_name == "":
                                all_tables = widget.findChildren(QTableWidget)
                                if identifier.startswith("table_"):
                                    try:
                                        idx = int(identifier.split("_")[1])
                                        if all_tables.index(table) == idx:
                                            table_name = identifier
                                    except (ValueError, IndexError):
                                        pass

                        if table.objectName() == identifier or (
                            table.objectName() == "" and identifier == f"table_{widget.findChildren(QTableWidget).index(table)}"
                        ):
                            if isinstance(value, list):
                                header = table.horizontalHeader()
                                if header:
                                    for col, width in enumerate(value):
                                        if col < table.columnCount():
                                            header.resizeSection(col, width)
                            break

        except Exception:
            # 静默处理应用失败
            pass

    def _load_all_states(self) -> None:
        """从文件加载所有状态"""
        if not self._config_file.exists():
            return

        try:
            with open(self._config_file, "r", encoding="utf-8") as f:
                data = json.load(f)

            for window_name, state_data in data.items():
                self._states[window_name] = WindowState.from_dict(window_name, state_data)
        except Exception:
            # 文件损坏时，使用空状态
            self._states = {}

    def _save_to_file(self) -> None:
        """保存所有状态到文件"""
        data: Dict[str, Dict[str, Any]] = {}

        for window_name, state in self._states.items():
            data[window_name] = state.to_dict()

        try:
            with open(self._config_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except Exception:
            # 静默处理保存失败
            pass
