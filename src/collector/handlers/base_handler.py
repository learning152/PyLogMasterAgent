# -*- coding: utf-8 -*-
"""日志源处理器插件接口

定义所有日志源处理器必须实现的抽象接口。
"""

from abc import ABC, abstractmethod
from typing import Optional, Dict, Any, List
from dataclasses import dataclass
from datetime import datetime

from ...models.log_event import LogEvent
from ...models.event_level import EventLevel
from ...models.event_source import EventSource


@dataclass
class HandlerResult:
    """处理器结果

    Attributes:
        success: 是否处理成功
        event: 处理后的LogEvent对象，失败时为None
        error: 错误信息
        handler_name: 处理器名称
        processed_at: 处理时间
    """
    success: bool
    event: Optional[LogEvent]
    handler_name: str
    error: str = ""
    processed_at: Optional[datetime] = None

    def __post_init__(self):
        if self.processed_at is None:
            self.processed_at = datetime.now()


class SourceHandler(ABC):
    """日志源处理器抽象基类

    所有日志源处理器必须继承此类并实现抽象方法。

    职责：
    1. 识别是否能处理特定日志源
    2. 从原始事件数据提取事件级别
    3. 标准化事件数据为LogEvent
    """

    def __init__(self):
        """初始化处理器"""
        self._enabled = True
        self._stats = {
            "processed": 0,
            "success": 0,
            "errors": 0,
            "skipped": 0
        }

    @property
    @abstractmethod
    def source_type(self) -> EventSource:
        """返回处理器对应的日志源类型"""
        pass

    @property
    @abstractmethod
    def channel_name(self) -> str:
        """返回Windows事件日志通道名称"""
        pass

    @abstractmethod
    def can_handle(self, channel: str) -> bool:
        """判断是否能处理指定通道

        Args:
            channel: Windows事件日志通道名称

        Returns:
            是否能处理该通道
        """
        pass

    @abstractmethod
    def extract_level(self, event_data: Dict[str, Any]) -> Optional[EventLevel]:
        """从原始事件数据提取事件级别

        Args:
            event_data: 原始Windows事件数据

        Returns:
            提取的EventLevel，无法提取返回None
        """
        pass

    @abstractmethod
    def normalize_event(self, event_data: Dict[str, Any]) -> HandlerResult:
        """将原始事件数据标准化为LogEvent

        Args:
            event_data: 原始Windows事件数据

        Returns:
            HandlerResult包含处理结果和LogEvent
        """
        pass

    def is_enabled(self) -> bool:
        """检查处理器是否启用"""
        return self._enabled

    def enable(self) -> None:
        """启用处理器"""
        self._enabled = True

    def disable(self) -> None:
        """禁用处理器"""
        self._enabled = False

    def get_name(self) -> str:
        """获取处理器名称"""
        return self.__class__.__name__

    def get_stats(self) -> Dict[str, int]:
        """获取处理统计信息"""
        return self._stats.copy()

    def reset_stats(self) -> None:
        """重置统计信息"""
        self._stats = {
            "processed": 0,
            "success": 0,
            "errors": 0,
            "skipped": 0
        }

    def _record_success(self) -> None:
        """记录成功处理"""
        self._stats["processed"] += 1
        self._stats["success"] += 1

    def _record_error(self) -> None:
        """记录处理错误"""
        self._stats["processed"] += 1
        self._stats["errors"] += 1

    def _record_skip(self) -> None:
        """记录跳过处理"""
        self._stats["skipped"] += 1
