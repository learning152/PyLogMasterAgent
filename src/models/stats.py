# -*- coding: utf-8 -*-
"""统计数据模型

定义系统统计、告警统计和时间序列数据的数据结构。
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from collections import Counter


@dataclass
class SystemStats:
    """系统统计信息

    Attributes:
        total_events: 总事件数量
        today_events: 今日事件数量
        event_by_level: 按级别分组的事件数量
        event_by_source: 按来源分组的事件数量
        event_by_channel: 按通道分组的事件数量
        top_event_ids: 最常见的事件ID及计数
        avg_events_per_hour: 每小时平均事件数
        peak_hour: 高峰时段
    """
    total_events: int = 0
    today_events: int = 0
    event_by_level: Dict[str, int] = field(default_factory=dict)
    event_by_source: Dict[str, int] = field(default_factory=dict)
    event_by_channel: Dict[str, int] = field(default_factory=dict)
    top_event_ids: List[Tuple[int, int]] = field(default_factory=list)
    avg_events_per_hour: float = 0.0
    peak_hour: Optional[int] = None

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "total_events": self.total_events,
            "today_events": self.today_events,
            "event_by_level": self.event_by_level,
            "event_by_source": self.event_by_source,
            "event_by_channel": self.event_by_channel,
            "top_event_ids": self.top_event_ids,
            "avg_events_per_hour": self.avg_events_per_hour,
            "peak_hour": self.peak_hour
        }

    @classmethod
    def from_dict(cls, data: dict) -> "SystemStats":
        """从字典创建实例"""
        return cls(
            total_events=data.get("total_events", 0),
            today_events=data.get("today_events", 0),
            event_by_level=data.get("event_by_level", {}),
            event_by_source=data.get("event_by_source", {}),
            event_by_channel=data.get("event_by_channel", {}),
            top_event_ids=data.get("top_event_ids", []),
            avg_events_per_hour=data.get("avg_events_per_hour", 0.0),
            peak_hour=data.get("peak_hour")
        )


@dataclass
class AlertStats:
    """告警统计信息

    Attributes:
        total_alerts: 总告警数量
        active_alerts: 活跃告警数量
        acknowledged_alerts: 已确认告警数量
        resolved_alerts: 已解决告警数量
        alert_by_severity: 按严重级别分组的告警数量
        alert_by_rule: 按规则分组的告警数量
        avg_resolution_time: 平均解决时间（分钟）
        today_alerts: 今日告警数量
    """
    total_alerts: int = 0
    active_alerts: int = 0
    acknowledged_alerts: int = 0
    resolved_alerts: int = 0
    alert_by_severity: Dict[str, int] = field(default_factory=dict)
    alert_by_rule: Dict[str, int] = field(default_factory=dict)
    avg_resolution_time: float = 0.0
    today_alerts: int = 0

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "total_alerts": self.total_alerts,
            "active_alerts": self.active_alerts,
            "acknowledged_alerts": self.acknowledged_alerts,
            "resolved_alerts": self.resolved_alerts,
            "alert_by_severity": self.alert_by_severity,
            "alert_by_rule": self.alert_by_rule,
            "avg_resolution_time": self.avg_resolution_time,
            "today_alerts": self.today_alerts
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AlertStats":
        """从字典创建实例"""
        return cls(
            total_alerts=data.get("total_alerts", 0),
            active_alerts=data.get("active_alerts", 0),
            acknowledged_alerts=data.get("acknowledged_alerts", 0),
            resolved_alerts=data.get("resolved_alerts", 0),
            alert_by_severity=data.get("alert_by_severity", {}),
            alert_by_rule=data.get("alert_by_rule", {}),
            avg_resolution_time=data.get("avg_resolution_time", 0.0),
            today_alerts=data.get("today_alerts", 0)
        )


@dataclass
class TimeSeriesPoint:
    """时间序列数据点

    Attributes:
        timestamp: 时间戳
        value: 数值
        label: 可选的标签
    """
    timestamp: datetime
    value: int
    label: str = ""

    def to_tuple(self) -> Tuple[datetime, int]:
        """转换为元组"""
        return (self.timestamp, self.value)

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "timestamp": self.timestamp.isoformat(),
            "value": self.value,
            "label": self.label
        }

    @classmethod
    def from_dict(cls, data: dict) -> "TimeSeriesPoint":
        """从字典创建实例"""
        timestamp = data.get("timestamp")
        if isinstance(timestamp, str):
            timestamp = datetime.fromisoformat(timestamp)

        return cls(
            timestamp=timestamp,
            value=data.get("value", 0),
            label=data.get("label", "")
        )


@dataclass
class TimeSeriesData:
    """时间序列数据集合

    用于存储和展示随时间变化的数据趋势。

    Attributes:
        name: 数据系列名称
        unit: 数据单位（如"条"、"次"等）
        points: 数据点列表
        max_points: 最大保留点数（超出后自动删除旧数据）
    """
    name: str
    unit: str = ""
    points: List[TimeSeriesPoint] = field(default_factory=list)
    max_points: int = 1000

    def add_point(self, timestamp: datetime, value: int, label: str = "") -> None:
        """添加数据点

        Args:
            timestamp: 时间戳
            value: 数值
            label: 可选标签
        """
        point = TimeSeriesPoint(timestamp=timestamp, value=value, label=label)
        self.points.append(point)

        # 超出最大点数时删除旧数据
        if len(self.points) > self.max_points:
            self.points = self.points[-self.max_points:]

    def get_latest_value(self) -> Optional[int]:
        """获取最新值"""
        return self.points[-1].value if self.points else None

    def get_average(self, limit: Optional[int] = None) -> float:
        """获取平均值

        Args:
            limit: 限制计算最近的N个点，None表示全部

        Returns:
            平均值
        """
        if not self.points:
            return 0.0

        data_points = self.points[-limit:] if limit else self.points
        values = [p.value for p in data_points]
        return sum(values) / len(values) if values else 0.0

    def get_trend(self, window: int = 10) -> str:
        """获取趋势

        Args:
            window: 比较窗口大小

        Returns:
            "up", "down", "stable"
        """
        if len(self.points) < window * 2:
            return "stable"

        recent = self.points[-window:]
        previous = self.points[-window*2:-window]

        recent_avg = sum(p.value for p in recent) / len(recent)
        previous_avg = sum(p.value for p in previous) / len(previous)

        if recent_avg > previous_avg * 1.1:
            return "up"
        elif recent_avg < previous_avg * 0.9:
            return "down"
        else:
            return "stable"

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "name": self.name,
            "unit": self.unit,
            "points": [p.to_dict() for p in self.points],
            "max_points": self.max_points
        }

    @classmethod
    def from_dict(cls, data: dict) -> "TimeSeriesData":
        """从字典创建实例"""
        points = [TimeSeriesPoint.from_dict(p) for p in data.get("points", [])]
        return cls(
            name=data.get("name", ""),
            unit=data.get("unit", ""),
            points=points,
            max_points=data.get("max_points", 1000)
        )
