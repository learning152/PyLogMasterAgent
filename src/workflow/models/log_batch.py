# -*- coding: utf-8 -*-
"""日志批次数据模型

定义日志批次的数据结构，用于采集和发送线程之间传递数据。
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

from ...models.log_event import LogEvent


@dataclass
class LogBatch:
    """日志批次

    表示一批待处理的日志事件，用于在采集线程和发送线程之间传递。

    Attributes:
        batch_id: 批次唯一标识符
        events: 批次中的事件列表
        source: 日志来源（如 "System", "Application"）
        batch_number: 批次编号（从1开始）
        created_at: 批次创建时间
    """
    batch_id: str
    events: List[LogEvent]
    source: str = ""
    batch_number: int = 1
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def __post_init__(self):
        """验证数据有效性"""
        if not self.batch_id:
            raise ValueError("batch_id 不能为空")
        if self.batch_number < 1:
            raise ValueError("batch_number 必须为正整数")

    @property
    def event_count(self) -> int:
        """获取批次中的事件数量"""
        return len(self.events)

    @property
    def is_empty(self) -> bool:
        """批次是否为空"""
        return len(self.events) == 0

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式

        Returns:
            包含所有字段的字典
        """
        return {
            "batch_id": self.batch_id,
            "events": [event.to_dict() for event in self.events],
            "source": self.source,
            "batch_number": self.batch_number,
            "created_at": self.created_at,
            "event_count": self.event_count,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "LogBatch":
        """从字典创建 LogBatch 实例

        Args:
            data: 包含批次数据的字典

        Returns:
            LogBatch 实例
        """
        events = [
            LogEvent.from_dict(event_data)
            for event_data in data.get("events", [])
        ]

        return cls(
            batch_id=data["batch_id"],
            events=events,
            source=data.get("source", ""),
            batch_number=data.get("batch_number", 1),
            created_at=data.get("created_at", datetime.now().isoformat()),
        )

    @classmethod
    def create(
        cls,
        events: List[LogEvent],
        source: str = "",
        batch_number: int = 1,
    ) -> "LogBatch":
        """创建新的日志批次

        自动生成唯一的 batch_id。

        Args:
            events: 事件列表
            source: 日志来源
            batch_number: 批次编号

        Returns:
            LogBatch 实例
        """
        batch_id = f"batch-{uuid.uuid4().hex[:12]}"
        return cls(
            batch_id=batch_id,
            events=events,
            source=source,
            batch_number=batch_number,
        )

    def __str__(self) -> str:
        """返回批次的字符串表示"""
        return (
            f"LogBatch(id={self.batch_id[:8]}..., "
            f"source={self.source}, "
            f"number={self.batch_number}, "
            f"events={self.event_count})"
        )


# 导出所有公共类
__all__ = [
    "LogBatch",
]
