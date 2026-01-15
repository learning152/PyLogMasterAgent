# -*- coding: utf-8 -*-
"""过滤条件数据模型

定义日志过滤条件的数据结构。
从PyLogMaster复用。
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Tuple


@dataclass(frozen=True)
class FilterCriteria:
    """日志过滤条件（不可变对象）

    Attributes:
        start_time: 开始时间
        end_time: 结束时间
        event_ids: 事件ID列表
        keywords: 关键字列表
        log_sources: 日志源列表 (UI名称)
        log_channels: 日志通道列表 (实际Windows通道名称)
        levels: 事件级别列表
        max_page_size: 单页最大日志数量（默认500，硬限制500）
    """
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    event_ids: Tuple[int, ...] = field(default_factory=tuple)
    keywords: Tuple[str, ...] = field(default_factory=tuple)
    log_sources: Tuple[str, ...] = field(default_factory=tuple)
    log_channels: Tuple[str, ...] = field(default_factory=tuple)
    levels: Tuple[str, ...] = field(default_factory=tuple)
    max_page_size: int = 500

    # 级别名称映射（中文到英文）
    # 注意：Security日志使用特殊级别 "Success" 和 "Failure"
    LEVEL_MAPPING = {
        "信息": ["Information"],
        "警告": ["Warning"],
        "错误": ["Error"],
        "严重": ["Critical"],
        # Security日志特殊级别映射
        "Information": ["Information", "Success"],  # Info包含Success
        "Warning": ["Warning", "Failure"],           # Warning包含Failure
    }

    # 反向映射（英文到中文）
    REVERSE_LEVEL_MAPPING = {
        "Information": "信息",
        "Warning": "警告",
        "Error": "错误",
        "Critical": "严重",
        "Success": "信息",    # Security的Success对应信息
        "Failure": "警告",    # Security的Failure对应警告
    }

    # Security日志的特殊级别
    SECURITY_LEVELS = ("Success", "Failure")

    def __post_init__(self):
        """验证过滤条件有效性"""
        # 验证时间范围
        if self.start_time and self.end_time:
            if self.start_time > self.end_time:
                raise ValueError("start_time 不能晚于 end_time")

        # 验证 max_page_size
        if self.max_page_size <= 0:
            raise ValueError("max_page_size 必须大于 0")
        if self.max_page_size > 500:
            raise ValueError("max_page_size 不能超过 500")

        # 确保元组类型（frozen=True 要求使用不可变类型）
        if not isinstance(self.event_ids, tuple):
            object.__setattr__(self, 'event_ids', tuple(self.event_ids) if self.event_ids else ())
        if not isinstance(self.keywords, tuple):
            object.__setattr__(self, 'keywords', tuple(self.keywords) if self.keywords else ())
        if not isinstance(self.log_sources, tuple):
            object.__setattr__(self, 'log_sources', tuple(self.log_sources) if self.log_sources else ())
        if not isinstance(self.log_channels, tuple):
            object.__setattr__(self, 'log_channels', tuple(self.log_channels) if self.log_channels else ())
        if not isinstance(self.levels, tuple):
            object.__setattr__(self, 'levels', tuple(self.levels) if self.levels else ())

    def is_empty(self) -> bool:
        """检查过滤条件是否为空

        Returns:
            如果没有设置任何过滤条件返回True
        """
        return (
            self.start_time is None and
            self.end_time is None and
            len(self.event_ids) == 0 and
            len(self.keywords) == 0 and
            len(self.log_sources) == 0 and
            len(self.log_channels) == 0 and
            len(self.levels) == 0
        )

    def matches(self, event) -> bool:
        """检查事件是否匹配过滤条件

        Args:
            event: LogEvent实例

        Returns:
            如果事件匹配所有过滤条件返回True
        """
        # 时间范围检查
        if self.start_time and event.timestamp < self.start_time:
            return False
        if self.end_time and event.timestamp > self.end_time:
            return False

        # 事件ID检查
        if self.event_ids and event.event_id not in self.event_ids:
            return False

        # 日志通道检查 - 使用log_channels字段进行过滤
        if self.log_channels:
            # 检查事件是否来自选定的日志通道
            event_channel = getattr(event, 'channel', None) or event.source
            if event_channel not in self.log_channels:
                return False

        # 级别检查 - 支持中英文映射
        if self.levels:
            matched_levels = []
            for level in self.levels:
                if level in self.LEVEL_MAPPING:
                    matched_levels.extend(self.LEVEL_MAPPING[level])
                else:
                    matched_levels.append(level)
            # 同时检查原始级别和映射后的级别
            if event.level not in matched_levels and event.level not in self.levels:
                return False

        # 关键字检查 (任一关键字匹配即可)
        if self.keywords:
            description_lower = event.description.lower()
            if not any(kw.lower() in description_lower for kw in self.keywords):
                return False

        return True

    def to_dict(self) -> dict:
        """转换为字典格式

        Returns:
            包含所有过滤条件的字典
        """
        return {
            "start_time": self.start_time.isoformat() if self.start_time else None,
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "event_ids": list(self.event_ids),
            "keywords": list(self.keywords),
            "log_sources": list(self.log_sources),
            "log_channels": list(self.log_channels),
            "levels": list(self.levels),
            "max_page_size": self.max_page_size
        }

    @classmethod
    def from_dict(cls, data: dict) -> "FilterCriteria":
        """从字典创建FilterCriteria实例

        Args:
            data: 包含过滤条件的字典

        Returns:
            FilterCriteria实例
        """
        start_time = data.get("start_time")
        end_time = data.get("end_time")

        if isinstance(start_time, str):
            start_time = datetime.fromisoformat(start_time)
        if isinstance(end_time, str):
            end_time = datetime.fromisoformat(end_time)

        return cls(
            start_time=start_time,
            end_time=end_time,
            event_ids=tuple(data.get("event_ids", [])),
            keywords=tuple(data.get("keywords", [])),
            log_sources=tuple(data.get("log_sources", [])),
            log_channels=tuple(data.get("log_channels", [])),
            levels=tuple(data.get("levels", [])),
            max_page_size=data.get("max_page_size", 500)
        )

    def with_updates(self, **kwargs) -> "FilterCriteria":
        """创建一个新的 FilterCriteria 实例，应用指定的更新

        由于 FilterCriteria 是不可变的，此方法返回一个新实例

        Args:
            **kwargs: 要更新的字段

        Returns:
            新的 FilterCriteria 实例
        """
        current_dict = self.to_dict()
        current_dict.update(kwargs)
        return self.from_dict(current_dict)
