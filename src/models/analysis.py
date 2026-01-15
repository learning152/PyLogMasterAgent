# -*- coding: utf-8 -*-
"""AI分析结果数据模型

定义AI分析结果的存储结构。
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional
from enum import Enum, auto


class AnalysisStatus(Enum):
    """分析状态枚举"""
    PENDING = auto()     # 待分析
    ANALYZING = auto()   # 分析中
    COMPLETED = auto()   # 已完成
    FAILED = auto()      # 失败
    SKIPPED = auto()     # 跳过（AI不可用）


class ThreatLevel(Enum):
    """威胁等级"""
    NONE = auto()        # 无威胁
    LOW = auto()         # 低威胁
    MEDIUM = auto()      # 中威胁
    HIGH = auto()        # 高威胁
    CRITICAL = auto()    # 严重威胁


@dataclass
class ThreatInfo:
    """威胁信息

    Attributes:
        is_threat: 是否为威胁
        threat_type: 威胁类型（恶意软件、钓鱼、暴力破解等）
        threat_level: 威胁等级
        confidence: 置信度（0-100）
        indicators: 威胁指标列表
        suggested_actions: 建议的应对措施
    """
    is_threat: bool = False
    threat_type: str = ""
    threat_level: ThreatLevel = ThreatLevel.NONE
    confidence: int = 0
    indicators: List[str] = field(default_factory=list)
    suggested_actions: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "is_threat": self.is_threat,
            "threat_type": self.threat_type,
            "threat_level": self.threat_level.name,
            "confidence": self.confidence,
            "indicators": self.indicators,
            "suggested_actions": self.suggested_actions,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ThreatInfo":
        """从字典创建实例"""
        level_str = data.get("threat_level", "NONE")
        try:
            threat_level = ThreatLevel[level_str]
        except KeyError:
            threat_level = ThreatLevel.NONE

        return cls(
            is_threat=data.get("is_threat", False),
            threat_type=data.get("threat_type", ""),
            threat_level=threat_level,
            confidence=data.get("confidence", 0),
            indicators=data.get("indicators", []),
            suggested_actions=data.get("suggested_actions", []),
        )


@dataclass
class EventExplanation:
    """事件解释

    Attributes:
        summary: 事件摘要
        technical_explanation: 技术解释
        business_impact: 业务影响
        root_cause: 根本原因分析
        related_events: 相关事件ID列表
    """
    summary: str = ""
    technical_explanation: str = ""
    business_impact: str = ""
    root_cause: str = ""
    related_events: List[int] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "summary": self.summary,
            "technical_explanation": self.technical_explanation,
            "business_impact": self.business_impact,
            "root_cause": self.root_cause,
            "related_events": self.related_events,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EventExplanation":
        """从字典创建实例"""
        return cls(
            summary=data.get("summary", ""),
            technical_explanation=data.get("technical_explanation", ""),
            business_impact=data.get("business_impact", ""),
            root_cause=data.get("root_cause", ""),
            related_events=data.get("related_events", []),
        )


@dataclass
class AnalysisResult:
    """AI分析结果

    存储单个事件的AI分析结果。

    Attributes:
        id: 结果ID（UUID或 event_id_时间戳）
        event_id: 关联的事件ID
        status: 分析状态
        explanation: 事件解释
        threat_info: 威胁信息
        model: 使用的AI模型
        tokens_used: 使用的token数
        duration_ms: 分析耗时（毫秒）
        error_message: 错误信息（如果失败）
        created_at: 创建时间
        metadata: 额外的元数据
    """
    id: str
    event_id: int
    status: AnalysisStatus
    explanation: Optional[EventExplanation] = None
    threat_info: Optional[ThreatInfo] = None
    model: str = ""
    tokens_used: int = 0
    duration_ms: int = 0
    error_message: str = ""
    created_at: Optional[datetime] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if self.created_at is None:
            self.created_at = datetime.now()

    @property
    def is_completed(self) -> bool:
        """是否分析完成"""
        return self.status == AnalysisStatus.COMPLETED

    @property
    def is_failed(self) -> bool:
        """是否分析失败"""
        return self.status == AnalysisStatus.FAILED

    @property
    def is_threat(self) -> bool:
        """是否为威胁事件"""
        return self.threat_info.is_threat if self.threat_info else False

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "id": self.id,
            "event_id": self.event_id,
            "status": self.status.name,
            "explanation": self.explanation.to_dict() if self.explanation else None,
            "threat_info": self.threat_info.to_dict() if self.threat_info else None,
            "model": self.model,
            "tokens_used": self.tokens_used,
            "duration_ms": self.duration_ms,
            "error_message": self.error_message,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AnalysisResult":
        """从字典创建实例"""
        status_str = data.get("status", "PENDING")
        try:
            status = AnalysisStatus[status_str]
        except KeyError:
            status = AnalysisStatus.PENDING

        explanation = None
        if data.get("explanation"):
            explanation = EventExplanation.from_dict(data["explanation"])

        threat_info = None
        if data.get("threat_info"):
            threat_info = ThreatInfo.from_dict(data["threat_info"])

        created_at = None
        if data.get("created_at"):
            created_at = datetime.fromisoformat(data["created_at"])

        return cls(
            id=data["id"],
            event_id=data["event_id"],
            status=status,
            explanation=explanation,
            threat_info=threat_info,
            model=data.get("model", ""),
            tokens_used=data.get("tokens_used", 0),
            duration_ms=data.get("duration_ms", 0),
            error_message=data.get("error_message", ""),
            created_at=created_at,
            metadata=data.get("metadata", {}),
        )


@dataclass
class BatchAnalysisSummary:
    """批次分析摘要

    Attributes:
        batch_id: 批次ID
        total_events: 总事件数
        analyzed_count: 已分析数量
        success_count: 成功数量
        failed_count: 失败数量
        skipped_count: 跳过数量
        threat_count: 威胁事件数量
        total_tokens: 总token使用量
        total_duration_ms: 总耗时（毫秒）
        created_at: 创建时间
    """
    batch_id: str
    total_events: int
    analyzed_count: int = 0
    success_count: int = 0
    failed_count: int = 0
    skipped_count: int = 0
    threat_count: int = 0
    total_tokens: int = 0
    total_duration_ms: int = 0
    created_at: Optional[datetime] = None

    def __post_init__(self):
        if self.created_at is None:
            self.created_at = datetime.now()

    @property
    def completion_rate(self) -> float:
        """完成率"""
        if self.total_events == 0:
            return 0.0
        return (self.analyzed_count / self.total_events) * 100

    @property
    def is_complete(self) -> bool:
        """是否全部完成"""
        return self.analyzed_count >= self.total_events

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "batch_id": self.batch_id,
            "total_events": self.total_events,
            "analyzed_count": self.analyzed_count,
            "success_count": self.success_count,
            "failed_count": self.failed_count,
            "skipped_count": self.skipped_count,
            "threat_count": self.threat_count,
            "total_tokens": self.total_tokens,
            "total_duration_ms": self.total_duration_ms,
            "completion_rate": self.completion_rate,
            "is_complete": self.is_complete,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


# 导出
__all__ = [
    "AnalysisStatus",
    "ThreatLevel",
    "ThreatInfo",
    "EventExplanation",
    "AnalysisResult",
    "BatchAnalysisSummary",
]
