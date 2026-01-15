# -*- coding: utf-8 -*-
"""日志事件数据模型

定义单个Windows事件日志条目的数据结构。
从PyLogMaster复用。
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class LogEvent:
    """表示单个Windows事件日志条目

    Attributes:
        db_id: 数据库主键ID（用于删除等操作）
        timestamp: 事件发生时间
        event_id: Windows事件ID
        level: 事件级别 (信息/警告/错误/严重)
        source: 事件来源
        task_category: 任务类别
        description: 事件描述
        raw_xml: 原始XML数据
        computer: 计算机名称
        user: 关联用户
        channel: 日志通道名称 (如System, Security, Application等)
        record_number: 事件记录号（用于位置跟踪）
    """
    db_id: int = 0
    timestamp: datetime = None
    event_id: int = 0
    level: str = ""
    source: str = ""
    task_category: str = ""
    description: str = ""
    raw_xml: str = ""
    computer: Optional[str] = None
    user: Optional[str] = None
    channel: str = ""
    record_number: int = 0

    def __post_init__(self):
        """验证数据有效性"""
        if self.timestamp is None:
            self.timestamp = datetime.now()
        if self.event_id < 0:
            raise ValueError("event_id 必须为非负整数")
        if not self.level:
            raise ValueError("level 不能为空")
        if not self.source:
            raise ValueError("source 不能为空")

    @property
    def level_priority(self) -> int:
        """获取级别优先级用于排序

        Returns:
            优先级数值，数值越大表示越严重
        """
        priority_map = {
            "信息": 1,
            "Information": 1,
            "INFO": 1,
            "警告": 2,
            "Warning": 2,
            "WARNING": 2,
            "错误": 3,
            "Error": 3,
            "ERROR": 3,
            "严重": 4,
            "Critical": 4,
            "CRITICAL": 4
        }
        return priority_map.get(self.level, 0)

    def to_dict(self) -> dict:
        """转换为字典格式

        Returns:
            包含所有字段的字典
        """
        return {
            "db_id": self.db_id,
            "timestamp": self.timestamp.isoformat(),
            "event_id": self.event_id,
            "level": self.level,
            "source": self.source,
            "task_category": self.task_category,
            "description": self.description,
            "raw_xml": self.raw_xml,
            "computer": self.computer,
            "user": self.user,
            "channel": self.channel,
            "record_number": self.record_number,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "LogEvent":
        """从字典创建LogEvent实例

        Args:
            data: 包含事件数据的字典

        Returns:
            LogEvent实例
        """
        timestamp = data.get("timestamp")
        if isinstance(timestamp, str):
            timestamp = datetime.fromisoformat(timestamp)

        return cls(
            db_id=data.get("db_id", 0),
            timestamp=timestamp,
            event_id=data.get("event_id", 0),
            level=data.get("level", ""),
            source=data.get("source", ""),
            task_category=data.get("task_category", ""),
            description=data.get("description", ""),
            raw_xml=data.get("raw_xml", ""),
            computer=data.get("computer"),
            user=data.get("user"),
            channel=data.get("channel", ""),
            record_number=data.get("record_number", 0),
        )

    def __str__(self) -> str:
        """返回事件的字符串表示"""
        return f"[{self.timestamp}] {self.level} - {self.event_id}: {self.description[:50]}..."
