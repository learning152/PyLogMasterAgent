# -*- coding: utf-8 -*-
"""告警数据模型

定义告警和告警通道的数据结构。
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional
from enum import Enum, auto
import uuid

from .agent_models import Severity, AlertStatus


class AlertChannel(Enum):
    """告警通道枚举

    定义支持的各种告警通知方式。
    """
    DESKTOP = auto()       # 桌面通知（Windows通知）
    TRAY_ICON = auto()      # 系统托盘图标
    EMAIL = auto()          # 邮件通知
    SMS = auto()            # 短信通知（可选）
    WEBHOOK = auto()        # Webhook回调
    LOG = auto()            # 仅记录到日志

    @classmethod
    def from_string(cls, value: str) -> "AlertChannel":
        """从字符串创建AlertChannel实例"""
        mapping = {
            "desktop": cls.DESKTOP,
            "tray": cls.TRAY_ICON,
            "tray_icon": cls.TRAY_ICON,
            "email": cls.EMAIL,
            "sms": cls.SMS,
            "webhook": cls.WEBHOOK,
            "log": cls.LOG
        }
        result = mapping.get(value.lower())
        if result is None:
            raise ValueError(f"无法识别的告警通道: {value}")
        return result


@dataclass
class Alert:
    """告警

    表示一个检测到的告警事件。

    Attributes:
        id: 告警唯一标识（UUID）
        rule_name: 触发规则的名称
        severity: 严重级别
        status: 告警状态
        title: 告警标题
        description: 告警描述
        event_id: 触发告警的事件ID
        event_timestamp: 事件时间戳
        channel: 告警发送通道
        channels_used: 实际使用的通道列表
        created_at: 告警创建时间
        acknowledged_at: 确认时间
        resolved_at: 解决时间
        acknowledged_by: 确认人
        resolved_by: 解决人
        metadata: 附加元数据
    """
    id: str
    rule_name: str
    severity: Severity
    status: AlertStatus
    title: str
    description: str
    event_id: int
    event_timestamp: datetime
    channel: AlertChannel = AlertChannel.DESKTOP
    channels_used: List[AlertChannel] = field(default_factory=list)
    created_at: Optional[datetime] = None
    acknowledged_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    acknowledged_by: Optional[str] = None
    resolved_by: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        """初始化后处理"""
        if self.id == "":
            self.id = str(uuid.uuid4())
        if self.created_at is None:
            self.created_at = datetime.now()

    @property
    def is_active(self) -> bool:
        """告警是否活跃"""
        return self.status == AlertStatus.ACTIVE

    @property
    def is_acknowledged(self) -> bool:
        """告警是否已确认"""
        return self.status == AlertStatus.ACKNOWLEDGED

    @property
    def is_resolved(self) -> bool:
        """告警是否已解决"""
        return self.status == AlertStatus.RESOLVED

    @property
    def duration_minutes(self) -> Optional[int]:
        """获取告警持续时间（分钟）"""
        if self.resolved_at and self.created_at:
            return int((self.resolved_at - self.created_at).total_seconds() / 60)
        return None

    def acknowledge(self, by: str = "System") -> None:
        """确认告警"""
        if self.status == AlertStatus.ACTIVE:
            self.status = AlertStatus.ACKNOWLEDGED
            self.acknowledged_at = datetime.now()
            self.acknowledged_by = by

    def resolve(self, by: str = "System") -> None:
        """解决告警"""
        self.status = AlertStatus.RESOLVED
        self.resolved_at = datetime.now()
        self.resolved_by = by

    def reopen(self) -> None:
        """重新打开告警"""
        self.status = AlertStatus.ACTIVE
        self.acknowledged_at = None
        self.resolved_at = None
        self.acknowledged_by = None
        self.resolved_by = None

    def add_channel(self, channel: AlertChannel) -> None:
        """添加已使用的告警通道"""
        if channel not in self.channels_used:
            self.channels_used.append(channel)

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "id": self.id,
            "rule_name": self.rule_name,
            "severity": self.severity.name,
            "status": self.status.name,
            "title": self.title,
            "description": self.description,
            "event_id": self.event_id,
            "event_timestamp": self.event_timestamp.isoformat(),
            "channel": self.channel.name,
            "channels_used": [c.name for c in self.channels_used],
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "acknowledged_at": self.acknowledged_at.isoformat() if self.acknowledged_at else None,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            "acknowledged_by": self.acknowledged_by,
            "resolved_by": self.resolved_by,
            "metadata": self.metadata
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Alert":
        """从字典创建实例"""
        event_timestamp = data.get("event_timestamp")
        if isinstance(event_timestamp, str):
            event_timestamp = datetime.fromisoformat(event_timestamp)

        created_at = data.get("created_at")
        if isinstance(created_at, str):
            created_at = datetime.fromisoformat(created_at)

        acknowledged_at = data.get("acknowledged_at")
        if isinstance(acknowledged_at, str):
            acknowledged_at = datetime.fromisoformat(acknowledged_at)

        resolved_at = data.get("resolved_at")
        if isinstance(resolved_at, str):
            resolved_at = datetime.fromisoformat(resolved_at)

        severity = Severity[data.get("severity", Severity.WARNING.name)]
        status = AlertStatus[data.get("status", AlertStatus.ACTIVE.name)]
        channel = AlertChannel[data.get("channel", AlertChannel.DESKTOP.name)]
        channels_used = [AlertChannel[c] for c in data.get("channels_used", [])]

        return cls(
            id=data.get("id", str(uuid.uuid4())),
            rule_name=data["rule_name"],
            severity=severity,
            status=status,
            title=data.get("title", ""),
            description=data.get("description", ""),
            event_id=data.get("event_id", 0),
            event_timestamp=event_timestamp,
            channel=channel,
            channels_used=channels_used,
            created_at=created_at,
            acknowledged_at=acknowledged_at,
            resolved_at=resolved_at,
            acknowledged_by=data.get("acknowledged_by"),
            resolved_by=data.get("resolved_by"),
            metadata=data.get("metadata", {})
        )

    def __str__(self) -> str:
        """返回告警的字符串表示"""
        status_text = self.status.display_name
        severity_text = self.severity.display_name
        return f"[{status_text}] {severity_text} - {self.title}"


@dataclass
class AlertSummary:
    """告警摘要

    用于UI展示的简化告警信息。

    Attributes:
        id: 告警ID
        title: 标题
        severity: 严重级别
        status: 状态
        created_at: 创建时间
        rule_name: 规则名称
    """
    id: str
    title: str
    severity: Severity
    status: AlertStatus
    created_at: datetime
    rule_name: str

    @classmethod
    def from_alert(cls, alert: Alert) -> "AlertSummary":
        """从Alert创建摘要"""
        return cls(
            id=alert.id,
            title=alert.title,
            severity=alert.severity,
            status=alert.status,
            created_at=alert.created_at or datetime.now(),
            rule_name=alert.rule_name
        )

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "id": self.id,
            "title": self.title,
            "severity": self.severity.name,
            "status": self.status.name,
            "created_at": self.created_at.isoformat(),
            "rule_name": self.rule_name
        }


@dataclass
class AlertStatistics:
    """告警统计

    Attributes:
        total: 总告警数
        active: 活跃告警数
        acknowledged: 已确认告警数
        resolved: 已解决告警数
        by_severity: 按严重级别分组统计
        by_rule: 按规则分组统计
        avg_resolution_time: 平均解决时间（分钟）
    """
    total: int = 0
    active: int = 0
    acknowledged: int = 0
    resolved: int = 0
    by_severity: Dict[str, int] = field(default_factory=dict)
    by_rule: Dict[str, int] = field(default_factory=dict)
    avg_resolution_time: float = 0.0

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "total": self.total,
            "active": self.active,
            "acknowledged": self.acknowledged,
            "resolved": self.resolved,
            "by_severity": self.by_severity,
            "by_rule": self.by_rule,
            "avg_resolution_time": self.avg_resolution_time
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AlertStatistics":
        """从字典创建实例"""
        return cls(
            total=data.get("total", 0),
            active=data.get("active", 0),
            acknowledged=data.get("acknowledged", 0),
            resolved=data.get("resolved", 0),
            by_severity=data.get("by_severity", {}),
            by_rule=data.get("by_rule", {}),
            avg_resolution_time=data.get("avg_resolution_time", 0.0)
        )
