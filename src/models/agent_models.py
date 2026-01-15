# -*- coding: utf-8 -*-
"""Agent专用数据模型

定义Agent运行时的核心枚举类型和基础数据结构。
"""

from enum import Enum, auto
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, List


class Severity(Enum):
    """严重级别枚举

    用于标识事件或告警的严重程度。
    级别从低到高：Info < Warning < High < Critical
    """
    INFO = auto()      # 信息性，无需关注
    WARNING = auto()    # 警告，建议关注
    HIGH = auto()       # 高危，需要关注
    CRITICAL = auto()   # 严重，立即处理

    @property
    def level(self) -> int:
        """获取级别数值"""
        return {
            Severity.INFO: 1,
            Severity.WARNING: 2,
            Severity.HIGH: 3,
            Severity.CRITICAL: 4
        }[self]

    @property
    def display_name(self) -> str:
        """获取显示名称"""
        return {
            Severity.INFO: "信息",
            Severity.WARNING: "警告",
            Severity.HIGH: "高危",
            Severity.CRITICAL: "严重"
        }[self]

    @classmethod
    def from_string(cls, value: str) -> "Severity":
        """从字符串创建Severity实例

        Args:
            value: 字符串值（支持中文和英文）

        Returns:
            Severity实例

        Raises:
            ValueError: 如果字符串无法识别
        """
        mapping = {
            "info": cls.INFO,
            "信息": cls.INFO,
            "warning": cls.WARNING,
            "警告": cls.WARNING,
            "high": cls.HIGH,
            "高危": cls.HIGH,
            "critical": cls.CRITICAL,
            "严重": cls.CRITICAL
        }
        result = mapping.get(value.lower())
        if result is None:
            raise ValueError(f"无法识别的Severity值: {value}")
        return result

    def __lt__(self, other: "Severity") -> bool:
        """比较运算符支持"""
        if not isinstance(other, Severity):
            return NotImplemented
        return self.level < other.level

    def __le__(self, other: "Severity") -> bool:
        if not isinstance(other, Severity):
            return NotImplemented
        return self.level <= other.level

    def __gt__(self, other: "Severity") -> bool:
        if not isinstance(other, Severity):
            return NotImplemented
        return self.level > other.level

    def __ge__(self, other: "Severity") -> bool:
        if not isinstance(other, Severity):
            return NotImplemented
        return self.level >= other.level


class AlertStatus(Enum):
    """告警状态枚举

    用于跟踪告警的生命周期状态。
    """
    ACTIVE = auto()           # 活跃，未处理
    ACKNOWLEDGED = auto()     # 已确认，已知晓但未解决
    RESOLVED = auto()         # 已解决，问题已修复

    @property
    def display_name(self) -> str:
        """获取显示名称"""
        return {
            AlertStatus.ACTIVE: "活跃",
            AlertStatus.ACKNOWLEDGED: "已确认",
            AlertStatus.RESOLVED: "已解决"
        }[self]

    @classmethod
    def from_string(cls, value: str) -> "AlertStatus":
        """从字符串创建AlertStatus实例

        Args:
            value: 字符串值（支持中文和英文）

        Returns:
            AlertStatus实例

        Raises:
            ValueError: 如果字符串无法识别
        """
        mapping = {
            "active": cls.ACTIVE,
            "活跃": cls.ACTIVE,
            "acknowledged": cls.ACKNOWLEDGED,
            "已确认": cls.ACKNOWLEDGED,
            "resolved": cls.RESOLVED,
            "已解决": cls.RESOLVED
        }
        result = mapping.get(value.lower())
        if result is None:
            raise ValueError(f"无法识别的AlertStatus值: {value}")
        return result


@dataclass
class AgentState:
    """Agent运行状态

    Attributes:
        is_running: Agent是否正在运行
        start_time: 启动时间
        last_heartbeat: 最后心跳时间
        current_task: 当前执行的任务
    """
    is_running: bool = False
    start_time: Optional[datetime] = None
    last_heartbeat: Optional[datetime] = None
    current_task: str = ""

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "is_running": self.is_running,
            "start_time": self.start_time.isoformat() if self.start_time else None,
            "last_heartbeat": self.last_heartbeat.isoformat() if self.last_heartbeat else None,
            "current_task": self.current_task
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AgentState":
        """从字典创建实例"""
        start_time = data.get("start_time")
        last_heartbeat = data.get("last_heartbeat")

        if isinstance(start_time, str):
            start_time = datetime.fromisoformat(start_time)
        if isinstance(last_heartbeat, str):
            last_heartbeat = datetime.fromisoformat(last_heartbeat)

        return cls(
            is_running=data.get("is_running", False),
            start_time=start_time,
            last_heartbeat=last_heartbeat,
            current_task=data.get("current_task", "")
        )


@dataclass
class AnomalyResult:
    """异常检测结果

    Attributes:
        score: 异常分数 (0-1之间，越接近1越异常)
        reasons: 异常原因列表
        is_anomaly: 是否判定为异常
        threshold: 判定阈值
        detected_at: 检测时间
        metadata: 额外的元数据信息
    """
    score: float
    reasons: List[str]
    is_anomaly: bool
    threshold: float = 0.7
    detected_at: Optional[datetime] = None
    metadata: dict = None

    def __post_init__(self):
        """初始化后处理"""
        if self.detected_at is None:
            self.detected_at = datetime.now()
        if self.metadata is None:
            self.metadata = {}

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "score": self.score,
            "reasons": self.reasons,
            "is_anomaly": self.is_anomaly,
            "threshold": self.threshold,
            "detected_at": self.detected_at.isoformat() if self.detected_at else None,
            "metadata": self.metadata
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AnomalyResult":
        """从字典创建实例"""
        detected_at = data.get("detected_at")
        if isinstance(detected_at, str):
            detected_at = datetime.fromisoformat(detected_at)

        return cls(
            score=data.get("score", 0.0),
            reasons=data.get("reasons", []),
            is_anomaly=data.get("is_anomaly", False),
            threshold=data.get("threshold", 0.7),
            detected_at=detected_at,
            metadata=data.get("metadata", {})
        )

    @property
    def severity(self) -> Severity:
        """根据异常分数获取严重级别"""
        if self.score >= 0.9:
            return Severity.CRITICAL
        elif self.score >= 0.8:
            return Severity.HIGH
        elif self.score >= 0.7:
            return Severity.WARNING
        return Severity.INFO
