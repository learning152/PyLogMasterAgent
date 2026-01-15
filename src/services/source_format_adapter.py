# -*- coding: utf-8 -*-
"""日志源格式适配器

处理不同Windows日志源的格式差异。
特别处理Security日志的特殊格式。
"""

from typing import Optional, Dict, Any
from dataclasses import dataclass, replace

from ..models.log_event import LogEvent
from ..models.event_level import EventLevel
from ..models.event_source import EventSource
from ..agent.app_logger import get_logger


@dataclass
class AdaptedEvent:
    """适配后的事件

    包装原始LogEvent，提供标准化的访问接口。

    Attributes:
        original: 原始LogEvent
        normalized_level: 标准化后的级别（EventLevel枚举）
        source_type: 日志源类型（EventSource枚举）
    """
    original: LogEvent
    normalized_level: Optional[EventLevel] = None
    source_type: Optional[EventSource] = None

    def __post_init__(self):
        """初始化后处理，自动推断级别和源类型"""
        if self.normalized_level is None:
            self.normalized_level = self._infer_level()
        if self.source_type is None:
            self.source_type = self._infer_source()

    def _infer_level(self) -> Optional[EventLevel]:
        """从原始事件推断级别"""
        return EventLevel.from_string(self.original.level)

    def _infer_source(self) -> Optional[EventSource]:
        """从原始事件推断日志源"""
        return EventSource.from_channel(self.original.channel)

    @property
    def level_color(self) -> str:
        """获取级别显示颜色"""
        if self.normalized_level:
            return self.normalized_level.color
        return "#9E9E9E"  # 默认灰色

    @property
    def level_display_name(self) -> str:
        """获取级别显示名称（中文）"""
        if self.normalized_level:
            return self.normalized_level.zh_name
        return self.original.level

    @property
    def source_display_name(self) -> str:
        """获取日志源显示名称（中文）"""
        if self.source_type:
            return self.source_type.zh_name
        return self.original.channel or self.original.source


class SourceFormatAdapter:
    """日志源格式适配器

    处理不同Windows日志源的格式差异：
    - Application/System/Setup: 标准格式，有Level字段
    - Security: 特殊格式，通过关键字推断级别

    职责（单一职责原则）：
    1. 格式识别：判断日志源类型
    2. 级别标准化：将不同格式的级别转换为标准EventLevel
    3. Security特殊处理：通过关键字映射级别
    """

    # Security日志关键字到级别的映射
    # 用于从Security日志的描述或关键字推断级别
    SECURITY_KEYWORD_MAPPING: Dict[str, EventLevel] = {
        # 审核失败 → WARNING（潜在安全问题）
        "审核失败": EventLevel.WARNING,
        "failure": EventLevel.WARNING,
        "failed": EventLevel.WARNING,
        "denied": EventLevel.WARNING,

        # 审核成功 → INFO（正常操作）
        "审核成功": EventLevel.INFO,
        "success": EventLevel.INFO,
        "succeeded": EventLevel.INFO,

        # 特殊安全事件 → CRITICAL
        "特权": EventLevel.CRITICAL,
        "privilege": EventLevel.CRITICAL,
        "管理员": EventLevel.CRITICAL,
        "administrator": EventLevel.CRITICAL,
        "帐户": EventLevel.CRITICAL,
        "account": EventLevel.CRITICAL,

        # 清除日志 → CRITICAL（可能恶意行为）
        "清除": EventLevel.CRITICAL,
        "clear": EventLevel.CRITICAL,
        "delete": EventLevel.CRITICAL,
    }

    def __init__(self):
        """初始化适配器"""
        self._logger = get_logger()
        self._adapt_stats = {
            "total_adapted": 0,
            "security_events": 0,
            "level_normalized": 0,
            "errors": 0
        }

    def adapt_event(self, event: LogEvent) -> AdaptedEvent:
        """适配单个事件

        根据日志源类型进行相应的格式适配。

        Args:
            event: 原始LogEvent

        Returns:
            AdaptedEvent对象

        Examples:
            >>> adapter = SourceFormatAdapter()
            >>> adapted = adapter.adapt_event(log_event)
            >>> print(adapted.level_display_name)
        """
        try:
            # 识别日志源类型
            source_type = EventSource.from_channel(event.channel)

            if source_type is None:
                # 无法识别日志源，返回基础适配
                return AdaptedEvent(original=event)

            # 标准格式处理（Application/System/Setup）
            if source_type.is_standard_format():
                normalized_level = self._normalize_standard_level(event.level)
                return AdaptedEvent(
                    original=event,
                    normalized_level=normalized_level,
                    source_type=source_type
                )

            # Security特殊格式处理
            if source_type == EventSource.SECURITY:
                normalized_level = self._adapt_security_level(event)
                self._adapt_stats["security_events"] += 1
                return AdaptedEvent(
                    original=event,
                    normalized_level=normalized_level,
                    source_type=source_type
                )

            # 默认返回基础适配
            return AdaptedEvent(original=event)

        except Exception as e:
            self._adapt_stats["errors"] += 1
            self._logger.debug(f"事件适配失败: {e}", "Adapter")
            return AdaptedEvent(original=event)

        finally:
            self._adapt_stats["total_adapted"] += 1

    def _normalize_standard_level(self, level: str) -> Optional[EventLevel]:
        """标准化标准格式日志的级别

        Application/System/Setup 使用标准级别名称。

        Args:
            level: 原始级别字符串

        Returns:
            标准化后的EventLevel，无法识别返回None
        """
        normalized = EventLevel.from_string(level)
        if normalized:
            self._adapt_stats["level_normalized"] += 1
        return normalized

    def _adapt_security_level(self, event: LogEvent) -> Optional[EventLevel]:
        """适配Security日志级别

        Security日志没有标准Level字段，需要通过关键字推断：
        1. 通过description中的关键字推断（优先级最高）
        2. 如果没有匹配的关键字，尝试从原始level字段推断
        3. 默认返回INFO

        Args:
            event: Security日志事件

        Returns:
            推断出的EventLevel
        """
        # 1. 优先通过关键字推断（Security日志的关键字更准确）
        description_lower = event.description.lower() if event.description else ""
        for keyword, level in self.SECURITY_KEYWORD_MAPPING.items():
            if keyword.lower() in description_lower:
                self._logger.debug(
                    f"Security事件通过关键字推断级别: {keyword} → {level.zh_name}",
                    "Adapter"
                )
                return level

        # 2. 尝试从原始level推断
        level_from_original = EventLevel.from_string(event.level)
        if level_from_original:
            return level_from_original

        # 3. 默认INFO
        return EventLevel.INFO

    def adapt_events(self, events: list) -> list:
        """批量适配事件

        Args:
            events: LogEvent列表

        Returns:
            AdaptedEvent列表
        """
        return [self.adapt_event(event) for event in events]

    def get_stats(self) -> Dict[str, Any]:
        """获取适配统计信息

        Returns:
            统计信息字典
        """
        return {
            "total_adapted": self._adapt_stats["total_adapted"],
            "security_events": self._adapt_stats["security_events"],
            "level_normalized": self._adapt_stats["level_normalized"],
            "errors": self._adapt_stats["errors"]
        }

    def reset_stats(self) -> None:
        """重置统计信息"""
        self._adapt_stats = {
            "total_adapted": 0,
            "security_events": 0,
            "level_normalized": 0,
            "errors": 0
        }


# 快捷函数
def adapt_event(event: LogEvent) -> AdaptedEvent:
    """快捷函数：适配单个事件

    Args:
        event: 原始LogEvent

    Returns:
        AdaptedEvent对象
    """
    adapter = SourceFormatAdapter()
    return adapter.adapt_event(event)


def adapt_events(events: list) -> list:
    """快捷函数：批量适配事件

    Args:
        events: LogEvent列表

    Returns:
        AdaptedEvent列表
    """
    adapter = SourceFormatAdapter()
    return adapter.adapt_events(events)
