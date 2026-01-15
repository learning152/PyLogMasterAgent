# -*- coding: utf-8 -*-
"""窗口状态持久化模型

定义窗口配置状态的持久化数据结构。
支持窗口几何信息、状态信息和自定义配置的序列化/反序列化。
"""

from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass
class WindowState:
    """窗口状态数据模型

    用于保存和恢复窗口的配置状态，包括几何信息、窗口状态和自定义配置。

    Attributes:
        window_name: 窗口名称，如 "main_window", "config_dialog" 等
        geometry: 窗口几何信息 (QByteArray 转换的十六进制字符串)
        window_state: 窗口状态 (QByteArray 转换的十六进制字符串)
            包含工具栏、DockWidget 等状态，仅 QMainWindow 支持
        custom_state: 各窗口特有的自定义状态配置

    Examples:
        >>> state = WindowState("main_window")
        >>> state.set_custom("current_tab", 0)
        >>> state.set_custom("sidebar_visible", True)
        >>> data = state.to_dict()
        >>> restored = WindowState.from_dict("main_window", data)
    """

    window_name: str

    geometry: Optional[str] = None

    window_state: Optional[str] = None

    custom_state: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        """转换为字典

        用于序列化到 JSON 文件。

        Returns:
            包含所有可序列化字段的字典

        Examples:
            >>> state = WindowState("main_window")
            >>> state.set_custom("current_tab", 0)
            >>> data = state.to_dict()
            >>> "geometry" in data
            True
            >>> "custom_state" in data
            True
        """
        return {
            "geometry": self.geometry,
            "window_state": self.window_state,
            "custom_state": self.custom_state,
        }

    @classmethod
    def from_dict(cls, window_name: str, data: dict) -> "WindowState":
        """从字典创建实例

        从 JSON 文件加载的数据创建 WindowState 实例。

        Args:
            window_name: 窗口名称
            data: 包含窗口状态的字典

        Returns:
            WindowState 实例

        Raises:
            TypeError: 如果 data 不是字典类型

        Examples:
            >>> data = {
            ...     "geometry": "010a...",
            ...     "window_state": "020b...",
            ...     "custom_state": {"current_tab": 0}
            ... }
            >>> state = WindowState.from_dict("main_window", data)
            >>> state.window_name
            'main_window'
            >>> state.get_custom("current_tab")
            0
        """
        if not isinstance(data, dict):
            raise TypeError(f"data must be dict, got {type(data).__name__}")

        return cls(
            window_name=window_name,
            geometry=data.get("geometry"),
            window_state=data.get("window_state"),
            custom_state=data.get("custom_state", {}),
        )

    def get_custom(self, key: str, default: Any = None) -> Any:
        """获取自定义状态值

        Args:
            key: 自定义状态的键名
            default: 默认值，当键不存在时返回

        Returns:
            对应的值，如果不存在则返回默认值

        Examples:
            >>> state = WindowState("main_window")
            >>> state.set_custom("current_tab", 2)
            >>> state.get_custom("current_tab")
            2
            >>> state.get_custom("nonexistent", "default")
            'default'
        """
        return self.custom_state.get(key, default)

    def set_custom(self, key: str, value: Any) -> None:
        """设置自定义状态值

        Args:
            key: 自定义状态的键名
            value: 要设置的值

        Examples:
            >>> state = WindowState("main_window")
            >>> state.set_custom("current_tab", 1)
            >>> state.get_custom("current_tab")
            1
            >>> state.set_custom("splitter_sizes", [200, 400])
            >>> state.get_custom("splitter_sizes")
            [200, 400]
        """
        self.custom_state[key] = value

    def has_geometry(self) -> bool:
        """检查是否有几何信息

        Returns:
            如果 geometry 不为空则返回 True
        """
        return self.geometry is not None and len(self.geometry) > 0

    def has_window_state(self) -> bool:
        """检查是否有窗口状态信息

        Returns:
            如果 window_state 不为空则返回 True
        """
        return self.window_state is not None and len(self.window_state) > 0

    def is_empty(self) -> bool:
        """检查是否为空状态

        空状态指没有任何几何信息、窗口状态或自定义状态。

        Returns:
            如果为空状态则返回 True
        """
        return not self.has_geometry() and not self.has_window_state() and not self.custom_state

    def clear_custom(self, key: str) -> bool:
        """清除指定的自定义状态

        Args:
            key: 要清除的键名

        Returns:
            如果键存在并被清除则返回 True，否则返回 False

        Examples:
            >>> state = WindowState("main_window")
            >>> state.set_custom("temp", "value")
            >>> state.clear_custom("temp")
            True
            >>> state.clear_custom("temp")
            False
        """
        if key in self.custom_state:
            del self.custom_state[key]
            return True
        return False

    def merge_custom_state(self, other: Dict[str, Any]) -> None:
        """合并自定义状态

        将另一个字典合并到 custom_state 中，已存在的键会被覆盖。

        Args:
            other: 要合并的字典

        Examples:
            >>> state = WindowState("main_window")
            >>> state.set_custom("a", 1)
            >>> state.merge_custom_state({"b": 2, "a": 3})
            >>> state.get_custom("a")
            3
            >>> state.get_custom("b")
            2
        """
        if isinstance(other, dict):
            self.custom_state.update(other)

    def __repr__(self) -> str:
        """返回详细的字符串表示"""
        custom_count = len(self.custom_state)
        has_geom = self.has_geometry()
        has_state = self.has_window_state()
        return (
            f"<WindowState(window_name='{self.window_name}', "
            f"geometry={has_geom}, window_state={has_state}, "
            f"custom_count={custom_count})>"
        )
