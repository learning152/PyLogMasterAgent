# -*- coding: utf-8 -*-
"""Windows事件日志源枚举

定义Windows事件日志的4个标准日志源(通道)。
支持中英文名称、格式识别和类型转换。
"""

from enum import Enum
from typing import Optional


class EventSource(Enum):
    """Windows事件日志源枚举

    定义4个标准Windows事件日志通道：
    - APPLICATION (应用程序): 应用程序级事件
    - SYSTEM (系统): 系统级事件
    - SECURITY (安全): 安全审计事件（特殊格式）
    - SETUP (安装): 系统安装/组件相关事件

    Attributes:
        channel_name: Windows日志通道名称（用于API调用）
        zh_name: 中文名称
        en_name: 英文名称
    """

    APPLICATION = ("Application", "应用程序", "Application")
    SYSTEM = ("System", "系统", "System")
    SECURITY = ("Security", "安全", "Security")
    SETUP = ("Setup", "安装", "Setup")

    def __init__(self, channel_name: str, zh_name: str, en_name: str):
        """初始化日志源枚举

        Args:
            channel_name: Windows日志通道名称
            zh_name: 中文名称
            en_name: 英文名称
        """
        self._channel_name = channel_name
        self._zh_name = zh_name
        self._en_name = en_name

    @property
    def channel_name(self) -> str:
        """获取Windows通道名称（用于API调用）"""
        return self._channel_name

    @property
    def zh_name(self) -> str:
        """获取中文名称"""
        return self._zh_name

    @property
    def en_name(self) -> str:
        """获取英文名称"""
        return self._en_name

    @property
    def display_name(self) -> str:
        """获取显示名称（中文）"""
        return self._zh_name

    def is_standard_format(self) -> bool:
        """判断是否为标准格式日志源

        Application、System、Setup 使用标准格式（有Level字段）。
        Security 使用特殊格式（无Level字段，通过关键字判断）。

        Returns:
            True表示标准格式，False表示特殊格式
        """
        return self != EventSource.SECURITY

    @classmethod
    def from_channel(cls, channel: str) -> Optional["EventSource"]:
        """从Windows通道名称转换为EventSource

        支持大小写不敏感的匹配。

        Args:
            channel: Windows日志通道名称

        Returns:
            对应的EventSource枚举值，未匹配则返回None

        Examples:
            >>> EventSource.from_channel("Application")
            <EventSource.APPLICATION: ...>
            >>> EventSource.from_channel("application")
            <EventSource.APPLICATION: ...>
            >>> EventSource.from_channel("unknown") is None
            True
        """
        if not channel:
            return None

        normalized = channel.strip().lower()

        channel_map = {
            "application": cls.APPLICATION,
            "system": cls.SYSTEM,
            "security": cls.SECURITY,
            "setup": cls.SETUP,
            # 常见别名
            "app": cls.APPLICATION,
            "sec": cls.SECURITY,
        }

        return channel_map.get(normalized)

    @classmethod
    def from_string(cls, name: str) -> Optional["EventSource"]:
        """从字符串名称转换为EventSource

        支持中英文名称和大小写不敏感的匹配。

        Args:
            name: 日志源名称（中文/英文/通道名）

        Returns:
            对应的EventSource枚举值，未匹配则返回None

        Examples:
            >>> EventSource.from_string("Application")
            <EventSource.APPLICATION: ...>
            >>> EventSource.from_string("应用程序")
            <EventSource.APPLICATION: ...>
            >>> EventSource.from_string("App")
            <EventSource.APPLICATION: ...>
        """
        if not name:
            return None

        # 先尝试from_channel（支持英文通道名）
        result = cls.from_channel(name)
        if result:
            return result

        # 中文名称映射
        normalized = name.strip()
        zh_map = {
            "应用程序": cls.APPLICATION,
            "系统": cls.SYSTEM,
            "安全": cls.SECURITY,
            "安装": cls.SETUP,
        }

        return zh_map.get(normalized)

    @classmethod
    def get_all_sources(cls) -> tuple["EventSource", ...]:
        """获取所有日志源枚举值

        Returns:
            所有日志源元组
        """
        return (cls.APPLICATION, cls.SYSTEM, cls.SECURITY, cls.SETUP)

    @classmethod
    def get_standard_sources(cls) -> tuple["EventSource", ...]:
        """获取标准格式的日志源

        Returns:
            使用标准格式的日志源（不含Security）
        """
        return (cls.APPLICATION, cls.SYSTEM, cls.SETUP)

    @classmethod
    def get_default_source(cls) -> "EventSource":
        """获取默认日志源

        Returns:
            默认日志源（Application）
        """
        return cls.APPLICATION

    def __str__(self) -> str:
        """返回日志源的字符串表示（中文名称）"""
        return self._zh_name

    def __repr__(self) -> str:
        """返回日志源的详细字符串表示"""
        return f"<EventSource.{self.name}: ('{self._channel_name}', '{self._zh_name}', '{self._en_name}')>"


# 常用日志源快捷引用
APPLICATION = EventSource.APPLICATION
SYSTEM = EventSource.SYSTEM
SECURITY = EventSource.SECURITY
SETUP = EventSource.SETUP
