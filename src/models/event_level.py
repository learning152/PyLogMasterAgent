# -*- coding: utf-8 -*-
"""Windows事件日志级别枚举

定义Windows事件日志的5个标准级别。
支持中英文名称、颜色映射和类型转换。
"""

from enum import Enum
from typing import Optional


class EventLevel(Enum):
    """Windows事件日志级别枚举

    定义5个标准Windows事件日志级别：
    - CRITICAL (严重): 最高优先级，系统级严重错误
    - ERROR (错误): 应用程序错误，但系统仍可运行
    - WARNING (警告): 潜在问题，不一定导致错误
    - INFO (信息): 一般信息性消息
    - VERBOSE (详细): 详细调试信息

    Attributes:
        level_value: Windows级别数值 (1-5)
        zh_name: 中文名称
        en_name: 英文名称
        color: UI显示颜色 (十六进制)
    """

    CRITICAL = (1, "严重", "Critical", "#D32F2F")
    ERROR = (2, "错误", "Error", "#F44336")
    WARNING = (3, "警告", "Warning", "#FF9800")
    INFO = (4, "信息", "Information", "#2196F3")
    VERBOSE = (5, "详细", "Verbose", "#9E9E9E")

    def __init__(self, level_value: int, zh_name: str, en_name: str, color: str):
        """初始化级别枚举

        Args:
            level_value: Windows级别数值
            zh_name: 中文名称
            en_name: 英文名称
            color: UI显示颜色
        """
        self._level_value = level_value
        self._zh_name = zh_name
        self._en_name = en_name
        self._color = color

    @property
    def level_value(self) -> int:
        """获取级别数值"""
        return self._level_value

    @property
    def zh_name(self) -> str:
        """获取中文名称"""
        return self._zh_name

    @property
    def en_name(self) -> str:
        """获取英文名称"""
        return self._en_name

    @property
    def color(self) -> str:
        """获取显示颜色"""
        return self._color

    @classmethod
    def from_win_level(cls, win_level: int) -> "EventLevel":
        """从Windows事件级别转换为EventLevel

        Args:
            win_level: win32con 事件类型常量
                - EVENTLOG_ERROR_TYPE (1)
                - EVENTLOG_WARNING_TYPE (2)
                - EVENTLOG_INFORMATION_TYPE (4)
                - EVENTLOG_AUDIT_SUCCESS (0)
                - EVENTLOG_AUDIT_FAILURE (1)

        Returns:
            对应的EventLevel枚举值，未匹配则返回INFO

        Examples:
            >>> EventLevel.from_win_level(1)  # ERROR_TYPE
            <EventLevel.ERROR: (2, '错误', 'Error', '#F44336')>
            >>> EventLevel.from_win_level(999)
            <EventLevel.INFO: (4, '信息', 'Information', '#2196F3')>
        """
        try:
            import win32con
        except ImportError:
            return cls.INFO

        level_map = {
            win32con.EVENTLOG_ERROR_TYPE: cls.ERROR,
            win32con.EVENTLOG_WARNING_TYPE: cls.WARNING,
            win32con.EVENTLOG_INFORMATION_TYPE: cls.INFO,
            win32con.EVENTLOG_AUDIT_SUCCESS: cls.INFO,
            win32con.EVENTLOG_AUDIT_FAILURE: cls.WARNING,
        }
        return level_map.get(win_level, cls.INFO)

    @classmethod
    def from_string(cls, name: str) -> Optional["EventLevel"]:
        """从字符串名称转换为EventLevel

        支持中英文名称和大小写不敏感的匹配。

        Args:
            name: 级别名称 (中文/英文)

        Returns:
            对应的EventLevel枚举值，未匹配则返回None

        Examples:
            >>> EventLevel.from_string("Error")
            <EventLevel.ERROR: (2, '错误', 'Error', '#F44336')>
            >>> EventLevel.from_string("警告")
            <EventLevel.WARNING: (3, '警告', 'Warning', '#FF9800')>
            >>> EventLevel.from_string("unknown") is None
            True
        """
        if not name:
            return None

        # 标准化输入（去除空格、统一大小写）
        normalized = name.strip().lower()

        # 英文名称映射 (支持多种变体)
        en_variants = {
            "critical": cls.CRITICAL,
            "error": cls.ERROR,
            "warning": cls.WARNING,
            "warn": cls.WARNING,
            "information": cls.INFO,
            "info": cls.INFO,
            "verbose": cls.VERBOSE,
            # 兼容旧命名
            "success": cls.INFO,
            "failure": cls.WARNING,
        }

        # 中文名称映射
        zh_variants = {
            "严重": cls.CRITICAL,
            "错误": cls.ERROR,
            "警告": cls.WARNING,
            "信息": cls.INFO,
            "详细": cls.VERBOSE,
        }

        # 先尝试英文名称
        if normalized in en_variants:
            return en_variants[normalized]

        # 尝试中文名称
        if name.strip() in zh_variants:  # 中文保留原样（不lower）
            return zh_variants[name.strip()]

        return None

    @classmethod
    def get_all_levels(cls) -> tuple["EventLevel", ...]:
        """获取所有级别枚举值

        Returns:
            按严重程度排序的所有级别
        """
        return (cls.CRITICAL, cls.ERROR, cls.WARNING, cls.INFO, cls.VERBOSE)

    @classmethod
    def get_default_levels(cls) -> tuple["EventLevel", ...]:
        """获取默认选中的级别

        默认选中除了VERBOSE之外的所有级别。

        Returns:
            默认选中的级别元组
        """
        return (cls.CRITICAL, cls.ERROR, cls.WARNING, cls.INFO)

    def __str__(self) -> str:
        """返回级别的字符串表示（中文名称）"""
        return self._zh_name

    def __repr__(self) -> str:
        """返回级别的详细字符串表示"""
        return f"<EventLevel.{self.name}: ({self._level_value}, '{self._zh_name}', '{self._en_name}', '{self._color}')>"

    def __lt__(self, other) -> bool:
        """支持按严重程度排序（严重程度高的在前）"""
        if not isinstance(other, EventLevel):
            return NotImplemented
        return self._level_value < other._level_value

    def __le__(self, other) -> bool:
        """支持<=比较"""
        if not isinstance(other, EventLevel):
            return NotImplemented
        return self._level_value <= other._level_value

    def __gt__(self, other) -> bool:
        """支持>比较"""
        if not isinstance(other, EventLevel):
            return NotImplemented
        return self._level_value > other._level_value

    def __ge__(self, other) -> bool:
        """支持>=比较"""
        if not isinstance(other, EventLevel):
            return NotImplemented
        return self._level_value >= other._level_value


# 常用级别快捷引用
CRITICAL = EventLevel.CRITICAL
ERROR = EventLevel.ERROR
WARNING = EventLevel.WARNING
INFO = EventLevel.INFO
VERBOSE = EventLevel.VERBOSE
