# -*- coding: utf-8 -*-
"""AI分析数据模型

定义AI配置、分析报告、威胁信息和事件解释的数据结构。
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional
from enum import Enum, auto
import json


class AIProvider(Enum):
    """AI提供商枚举"""
    OPENAI = auto()        # OpenAI (GPT-4, GPT-3.5)
    CLAUDE = auto()        # Anthropic Claude
    GEMINI = auto()        # Google Gemini
    QWEN = auto()          # 通义千问
    ERNIE = auto()         # 文心一言
    LM_STUDIO = auto()     # LM Studio (本地模型)
    OLLAMA = auto()        # Ollama (本地模型)
    CUSTOM = auto()        # 自定义端点

    @classmethod
    def from_string(cls, value: str) -> "AIProvider":
        """从字符串创建AIProvider实例"""
        mapping = {
            "openai": cls.OPENAI,
            "claude": cls.CLAUDE,
            "anthropic": cls.CLAUDE,
            "gemini": cls.GEMINI,
            "google": cls.GEMINI,
            "qwen": cls.QWEN,
            "通义千问": cls.QWEN,
            "ernie": cls.ERNIE,
            "文心一言": cls.ERNIE,
            "lm_studio": cls.LM_STUDIO,
            "lmstudio": cls.LM_STUDIO,
            "ollama": cls.OLLAMA,
            "custom": cls.CUSTOM
        }
        result = mapping.get(value.lower())
        if result is None:
            raise ValueError(f"无法识别的AI提供商: {value}")
        return result


@dataclass
class AIConfig:
    """AI配置

    Attributes:
        provider: AI提供商
        api_key: API密钥
        base_url: API基础URL（用于自定义端点或本地模型）
        model: 模型名称
        max_tokens: 最大token数
        temperature: 温度参数（0-1）
        timeout: 请求超时时间（秒）
        concurrency: 并发请求数
        batch_size: 批处理大小
        enabled: 是否启用AI分析
    """
    provider: AIProvider = AIProvider.LM_STUDIO
    api_key: str = ""
    base_url: str = "http://localhost:1234/v1"
    model: str = "local-model"
    max_tokens: int = 2000
    temperature: float = 0.7
    timeout: int = 60
    concurrency: int = 3
    batch_size: int = 10
    enabled: bool = True

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "provider": self.provider.name,
            "api_key": self.api_key,
            "base_url": self.base_url,
            "model": self.model,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "timeout": self.timeout,
            "concurrency": self.concurrency,
            "batch_size": self.batch_size,
            "enabled": self.enabled
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AIConfig":
        """从字典创建实例"""
        provider_str = data.get("provider", "LM_STUDIO")
        provider = AIProvider[provider_str] if isinstance(provider_str, str) else provider_str

        return cls(
            provider=provider,
            api_key=data.get("api_key", ""),
            base_url=data.get("base_url", "http://localhost:1234/v1"),
            model=data.get("model", "local-model"),
            max_tokens=data.get("max_tokens", 2000),
            temperature=data.get("temperature", 0.7),
            timeout=data.get("timeout", 60),
            concurrency=data.get("concurrency", 3),
            batch_size=data.get("batch_size", 10),
            enabled=data.get("enabled", True)
        )

    def validate(self) -> List[str]:
        """验证配置有效性

        Returns:
            错误消息列表，空列表表示验证通过
        """
        errors = []

        if self.concurrency < 1 or self.concurrency > 10:
            errors.append("concurrency 必须在 1-10 之间")

        if self.batch_size < 1 or self.batch_size > 50:
            errors.append("batch_size 必须在 1-50 之间")

        if self.temperature < 0 or self.temperature > 2:
            errors.append("temperature 必须在 0-2 之间")

        if self.timeout < 1 or self.timeout > 300:
            errors.append("timeout 必须在 1-300 之间")

        if self.provider not in [AIProvider.LM_STUDIO, AIProvider.OLLAMA]:
            if not self.api_key:
                errors.append(f"{self.provider.name} 需要设置 api_key")

        if not self.base_url:
            errors.append("base_url 不能为空")

        return errors


@dataclass
class ThreatInfo:
    """威胁信息

    Attributes:
        is_threat: 是否为威胁
        threat_type: 威胁类型（恶意软件、钓鱼、暴力破解等）
        confidence: 置信度（0-100）
        indicators: 威胁指标列表
        suggested_actions: 建议的应对措施
    """
    is_threat: bool = False
    threat_type: str = ""
    confidence: int = 0
    indicators: List[str] = field(default_factory=list)
    suggested_actions: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "is_threat": self.is_threat,
            "threat_type": self.threat_type,
            "confidence": self.confidence,
            "indicators": self.indicators,
            "suggested_actions": self.suggested_actions
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ThreatInfo":
        """从字典创建实例"""
        return cls(
            is_threat=data.get("is_threat", False),
            threat_type=data.get("threat_type", ""),
            confidence=data.get("confidence", 0),
            indicators=data.get("indicators", []),
            suggested_actions=data.get("suggested_actions", [])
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

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "summary": self.summary,
            "technical_explanation": self.technical_explanation,
            "business_impact": self.business_impact,
            "root_cause": self.root_cause,
            "related_events": self.related_events
        }

    @classmethod
    def from_dict(cls, data: dict) -> "EventExplanation":
        """从字典创建实例"""
        return cls(
            summary=data.get("summary", ""),
            technical_explanation=data.get("technical_explanation", ""),
            business_impact=data.get("business_impact", ""),
            root_cause=data.get("root_cause", ""),
            related_events=data.get("related_events", [])
        )


@dataclass
class AnalysisReport:
    """AI分析报告

    Attributes:
        event_id: 关联的事件ID
        timestamp: 分析时间
        threat_info: 威胁信息
        explanation: 事件解释
        raw_response: AI原始响应
        analysis_duration_ms: 分析耗时（毫秒）
        success: 分析是否成功
        error_message: 错误消息（如果失败）
        model_used: 使用的模型名称
    """
    event_id: int
    timestamp: datetime
    threat_info: ThreatInfo
    explanation: EventExplanation
    raw_response: str = ""
    analysis_duration_ms: int = 0
    success: bool = True
    error_message: str = ""
    model_used: str = ""

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "event_id": self.event_id,
            "timestamp": self.timestamp.isoformat(),
            "threat_info": self.threat_info.to_dict(),
            "explanation": self.explanation.to_dict(),
            "raw_response": self.raw_response,
            "analysis_duration_ms": self.analysis_duration_ms,
            "success": self.success,
            "error_message": self.error_message,
            "model_used": self.model_used
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AnalysisReport":
        """从字典创建实例"""
        timestamp = data.get("timestamp")
        if isinstance(timestamp, str):
            timestamp = datetime.fromisoformat(timestamp)

        return cls(
            event_id=data.get("event_id", 0),
            timestamp=timestamp,
            threat_info=ThreatInfo.from_dict(data.get("threat_info", {})),
            explanation=EventExplanation.from_dict(data.get("explanation", {})),
            raw_response=data.get("raw_response", ""),
            analysis_duration_ms=data.get("analysis_duration_ms", 0),
            success=data.get("success", True),
            error_message=data.get("error_message", ""),
            model_used=data.get("model_used", "")
        )

    def get_summary(self) -> str:
        """获取分析摘要"""
        if not self.success:
            return f"分析失败: {self.error_message}"

        if self.threat_info.is_threat:
            return f"[威胁] {self.threat_info.threat_type} (置信度: {self.threat_info.confidence}%)"

        if self.explanation.summary:
            return self.explanation.summary

        return "未发现明显威胁"


@dataclass
class BatchAnalysisResult:
    """批量分析结果

    Attributes:
        total_events: 总事件数
        successful_analyses: 成功分析数
        failed_analyses: 失败分析数
        reports: 分析报告列表
        total_duration_ms: 总耗时（毫秒）
        threats_found: 发现的威胁数量
    """
    total_events: int = 0
    successful_analyses: int = 0
    failed_analyses: int = 0
    reports: List[AnalysisReport] = field(default_factory=list)
    total_duration_ms: int = 0
    threats_found: int = 0

    def add_report(self, report: AnalysisReport) -> None:
        """添加分析报告"""
        self.reports.append(report)
        if report.success:
            self.successful_analyses += 1
            if report.threat_info.is_threat:
                self.threats_found += 1
        else:
            self.failed_analyses += 1
        self.total_events += 1

    def get_success_rate(self) -> float:
        """获取成功率"""
        if self.total_events == 0:
            return 0.0
        return (self.successful_analyses / self.total_events) * 100

    def get_avg_duration_ms(self) -> float:
        """获取平均分析耗时"""
        if self.total_events == 0:
            return 0.0
        return self.total_duration_ms / self.total_events

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "total_events": self.total_events,
            "successful_analyses": self.successful_analyses,
            "failed_analyses": self.failed_analyses,
            "reports": [r.to_dict() for r in self.reports],
            "total_duration_ms": self.total_duration_ms,
            "threats_found": self.threats_found,
            "success_rate": self.get_success_rate(),
            "avg_duration_ms": self.get_avg_duration_ms()
        }

    @classmethod
    def from_dict(cls, data: dict) -> "BatchAnalysisResult":
        """从字典创建实例"""
        reports = [AnalysisReport.from_dict(r) for r in data.get("reports", [])]
        return cls(
            total_events=data.get("total_events", 0),
            successful_analyses=data.get("successful_analyses", 0),
            failed_analyses=data.get("failed_analyses", 0),
            reports=reports,
            total_duration_ms=data.get("total_duration_ms", 0),
            threats_found=data.get("threats_found", 0)
        )
