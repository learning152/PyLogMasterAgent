# -*- coding: utf-8 -*-
"""过滤引擎模块

提供日志事件的过滤功能，支持时间范围、事件ID、关键字等多种过滤条件。
从PyLogMaster复用。
"""

from typing import List, Optional

from src.models.filter_criteria import FilterCriteria
from src.models.log_event import LogEvent


class FilterEngine:
    """日志过滤引擎

    负责根据过滤条件筛选日志事件，支持多种过滤条件的组合应用。
    """

    def __init__(self):
        """初始化过滤引擎"""
        self._current_criteria: Optional[FilterCriteria] = None
        self._filter_enabled: bool = False

    def set_criteria(self, criteria: FilterCriteria) -> None:
        """设置过滤条件

        Args:
            criteria: 过滤条件对象
        """
        self._current_criteria = criteria
        self._filter_enabled = not criteria.is_empty()

    def get_criteria(self) -> Optional[FilterCriteria]:
        """获取当前过滤条件

        Returns:
            当前的过滤条件对象，如果未设置则返回None
        """
        return self._current_criteria

    def clear_criteria(self) -> None:
        """清除所有过滤条件"""
        self._current_criteria = None
        self._filter_enabled = False

    def is_filter_enabled(self) -> bool:
        """检查过滤是否启用

        Returns:
            如果过滤已启用返回True
        """
        return self._filter_enabled

    def filter_events(self, events: List[LogEvent]) -> List[LogEvent]:
        """过滤事件列表

        根据当前设置的过滤条件筛选事件列表。

        Args:
            events: 待过滤的事件列表

        Returns:
            符合过滤条件的事件列表
        """
        if not self._filter_enabled or self._current_criteria is None:
            return events

        return [event for event in events if self._current_criteria.matches(event)]

    def filter_single_event(self, event: LogEvent) -> bool:
        """检查单个事件是否通过过滤

        Args:
            event: 待检查的事件

        Returns:
            如果事件通过过滤返回True
        """
        if not self._filter_enabled or self._current_criteria is None:
            return True

        return self._current_criteria.matches(event)

    def apply_time_filter(self, events: List[LogEvent],
                         start_time=None, end_time=None) -> List[LogEvent]:
        """应用时间范围过滤

        Args:
            events: 待过滤的事件列表
            start_time: 开始时间
            end_time: 结束时间

        Returns:
            符合时间范围的事件列表
        """
        result = events

        if start_time:
            result = [e for e in result if e.timestamp >= start_time]

        if end_time:
            result = [e for e in result if e.timestamp <= end_time]

        return result

    def apply_event_id_filter(self, events: List[LogEvent],
                             event_ids: List[int]) -> List[LogEvent]:
        """应用事件ID过滤

        Args:
            events: 待过滤的事件列表
            event_ids: 事件ID列表

        Returns:
            符合事件ID条件的事件列表
        """
        if not event_ids:
            return events

        return [e for e in events if e.event_id in event_ids]

    def apply_keyword_filter(self, events: List[LogEvent],
                            keywords: List[str]) -> List[LogEvent]:
        """应用关键字过滤

        Args:
            events: 待过滤的事件列表
            keywords: 关键字列表（任一匹配即可）

        Returns:
            包含任一关键字的事件列表
        """
        if not keywords:
            return events

        result = []
        for event in events:
            description_lower = event.description.lower()
            if any(kw.lower() in description_lower for kw in keywords):
                result.append(event)

        return result

    def apply_source_filter(self, events: List[LogEvent],
                           sources: List[str]) -> List[LogEvent]:
        """应用日志源过滤

        Args:
            events: 待过滤的事件列表
            sources: 日志源列表

        Returns:
            符合日志源条件的事件列表
        """
        if not sources:
            return events

        return [e for e in events if e.source in sources]

    def apply_level_filter(self, events: List[LogEvent],
                          levels: List[str]) -> List[LogEvent]:
        """应用级别过滤

        Args:
            events: 待过滤的事件列表
            levels: 级别列表

        Returns:
            符合级别条件的事件列表
        """
        if not levels:
            return events

        return [e for e in events if e.level in levels]

    def get_statistics(self, events: List[LogEvent]) -> dict:
        """获取过滤后事件的统计信息

        Args:
            events: 事件列表

        Returns:
            包含统计信息的字典
        """
        if not events:
            return {
                "total_count": 0,
                "by_level": {},
                "by_source": {},
                "by_event_id": {}
            }

        # 按级别统计
        by_level = {}
        for event in events:
            by_level[event.level] = by_level.get(event.level, 0) + 1

        # 按来源统计
        by_source = {}
        for event in events:
            by_source[event.source] = by_source.get(event.source, 0) + 1

        # 按事件ID统计
        by_event_id = {}
        for event in events:
            by_event_id[event.event_id] = by_event_id.get(event.event_id, 0) + 1

        return {
            "total_count": len(events),
            "by_level": by_level,
            "by_source": by_source,
            "by_event_id": by_event_id
        }
