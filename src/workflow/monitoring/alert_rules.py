"""
告警规则定义

本模块定义告警规则引擎的核心数据结构，包括：
- AlertSeverity: 告警严重级别
- AlertCondition: 告警条件类型
- AlertRule: 告警规则定义

作者: PyLogMaster Agent
创建时间: 2026-01-05
"""

from dataclasses import dataclass, field
from enum import Enum
from datetime import datetime
from typing import Any, Dict, List, Optional
import re


class AlertSeverity(Enum):
    """告警严重级别

    定义四个告警级别：
    - INFO: 信息级别，用于一般性通知
    - WARNING: 警告级别，需要关注但不紧急
    - ERROR: 错误级别，需要处理
    - CRITICAL: 严重级别，需要立即处理
    """

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"

    def get_weight(self) -> int:
        """获取严重级别权重（用于排序）"""
        weights = {
            AlertSeverity.INFO: 1,
            AlertSeverity.WARNING: 2,
            AlertSeverity.ERROR: 3,
            AlertSeverity.CRITICAL: 4,
        }
        return weights[self]

    def __lt__(self, other: "AlertSeverity") -> bool:
        """比较运算符（按权重）"""
        return self.get_weight() < other.get_weight()


class AlertCondition(Enum):
    """告警条件类型

    支持多种比较条件：
    - GREATER_THAN: 大于
    - LESS_THAN: 小于
    - EQUAL: 等于
    - NOT_EQUAL: 不等于
    - GREATER_EQUAL: 大于等于
    - LESS_EQUAL: 小于等于
    - CONTAINS: 包含（字符串）
    - REGEX: 正则表达式匹配
    """

    GREATER_THAN = "gt"
    LESS_THAN = "lt"
    EQUAL = "eq"
    NOT_EQUAL = "ne"
    GREATER_EQUAL = "ge"
    LESS_EQUAL = "le"
    CONTAINS = "contains"
    REGEX = "regex"

    def evaluate(self, current_value: Any, threshold: Any) -> bool:
        """评估条件是否满足

        Args:
            current_value: 当前指标值
            threshold: 阈值

        Returns:
            bool: 条件是否满足

        Raises:
            ValueError: 不支持的条件类型或值类型不匹配
        """
        if self == AlertCondition.GREATER_THAN:
            return current_value > threshold
        elif self == AlertCondition.LESS_THAN:
            return current_value < threshold
        elif self == AlertCondition.EQUAL:
            return current_value == threshold
        elif self == AlertCondition.NOT_EQUAL:
            return current_value != threshold
        elif self == AlertCondition.GREATER_EQUAL:
            return current_value >= threshold
        elif self == AlertCondition.LESS_EQUAL:
            return current_value <= threshold
        elif self == AlertCondition.CONTAINS:
            return str(threshold) in str(current_value)
        elif self == AlertCondition.REGEX:
            try:
                return bool(re.search(str(threshold), str(current_value)))
            except re.error as e:
                raise ValueError(f"Invalid regex pattern '{threshold}': {e}")
        else:
            raise ValueError(f"Unsupported condition: {self}")


@dataclass
class AlertRule:
    """告警规则

    定义一个完整的告警规则，包含：
    - 规则标识和描述
    - 监控指标和条件
    - 阈值和严重级别
    - 消息模板
    - 运行时状态

    Attributes:
        name: 规则名称（唯一标识）
        metric_name: 监控指标名称（对应 SystemMetrics 的属性）
        condition: 告警条件
        threshold: 阈值
        severity: 严重级别
        message_template: 消息模板（支持 {metric}, {value}, {threshold} 占位符）
        enabled: 是否启用
        cooldown_seconds: 冷却时间（秒），防止重复告警
        description: 规则描述
        last_triggered: 最后触发时间
        trigger_count: 触发次数统计
    """

    name: str  # 规则名称
    metric_name: str  # 监控指标名称
    condition: AlertCondition  # 条件
    threshold: Any  # 阈值
    severity: AlertSeverity  # 严重级别
    message_template: str  # 消息模板
    enabled: bool = True  # 是否启用
    cooldown_seconds: int = 300  # 冷却时间（秒）
    description: str = ""  # 规则描述

    # 运行时状态
    last_triggered: Optional[datetime] = None  # 最后触发时间
    trigger_count: int = 0  # 触发次数

    def is_in_cooldown(self) -> bool:
        """检查是否在冷却期

        Returns:
            bool: 如果在冷却期内返回 True
        """
        if not self.last_triggered:
            return False

        elapsed = (datetime.now() - self.last_triggered).total_seconds()
        return elapsed < self.cooldown_seconds

    def format_message(self, current_value: Any) -> str:
        """格式化告警消息

        Args:
            current_value: 当前指标值

        Returns:
            str: 格式化后的消息
        """
        try:
            return self.message_template.format(
                metric=self.metric_name,
                value=current_value,
                threshold=self.threshold,
            )
        except KeyError as e:
            return f"Invalid message template: missing key {e}"

    def to_dict(self) -> Dict:
        """转换为字典

        Returns:
            Dict: 规则的字典表示
        """
        return {
            "name": self.name,
            "metric_name": self.metric_name,
            "condition": self.condition.value,
            "threshold": self.threshold,
            "severity": self.severity.value,
            "message_template": self.message_template,
            "enabled": self.enabled,
            "cooldown_seconds": self.cooldown_seconds,
            "description": self.description,
            "last_triggered": self.last_triggered.isoformat()
            if self.last_triggered
            else None,
            "trigger_count": self.trigger_count,
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "AlertRule":
        """从字典创建规则

        Args:
            data: 规则字典

        Returns:
            AlertRule: 规则对象
        """
        # 将字符串转换为枚举
        condition = AlertCondition(data["condition"])
        severity = AlertSeverity(data["severity"])

        # 创建规则对象（不包含运行时状态）
        rule = cls(
            name=data["name"],
            metric_name=data["metric_name"],
            condition=condition,
            threshold=data["threshold"],
            severity=severity,
            message_template=data["message_template"],
            enabled=data.get("enabled", True),
            cooldown_seconds=data.get("cooldown_seconds", 300),
            description=data.get("description", ""),
        )

        # 恢复运行时状态
        if data.get("last_triggered"):
            rule.last_triggered = datetime.fromisoformat(data["last_triggered"])
        rule.trigger_count = data.get("trigger_count", 0)

        return rule

    def __str__(self) -> str:
        """字符串表示"""
        status = "enabled" if self.enabled else "disabled"
        return (
            f"AlertRule[{self.name}] ({status}): "
            f"{self.metric_name} {self.condition.value} {self.threshold} "
            f"-> {self.severity.value}"
        )


# 预定义的默认告警规则
DEFAULT_RULES: List[AlertRule] = [
    AlertRule(
        name="high_error_rate",
        metric_name="error_count",
        condition=AlertCondition.GREATER_THAN,
        threshold=10,
        severity=AlertSeverity.WARNING,
        message_template="错误计数过高: {value} > {threshold}",
        cooldown_seconds=300,
        description="错误计数超过阈值时触发警告",
    ),
    AlertRule(
        name="high_memory_usage",
        metric_name="memory_usage",
        condition=AlertCondition.GREATER_THAN,
        threshold=1000,  # 1GB
        severity=AlertSeverity.WARNING,
        message_template="内存使用过高: {value} MB > {threshold} MB",
        cooldown_seconds=600,
        description="内存使用超过1GB时触发警告",
    ),
    AlertRule(
        name="low_analysis_rate",
        metric_name="analysis_rate",
        condition=AlertCondition.LESS_THAN,
        threshold=1.0,
        severity=AlertSeverity.INFO,
        message_template="分析速率过低: {value} events/s < {threshold} events/s",
        cooldown_seconds=180,
        description="分析速率低于1 events/s时触发信息提示",
    ),
    AlertRule(
        name="critical_memory_usage",
        metric_name="memory_usage",
        condition=AlertCondition.GREATER_THAN,
        threshold=2000,  # 2GB
        severity=AlertSeverity.CRITICAL,
        message_template="内存使用严重过高: {value} MB > {threshold} MB",
        cooldown_seconds=300,
        description="内存使用超过2GB时触发严重告警",
    ),
    AlertRule(
        name="high_cpu_usage",
        metric_name="cpu_usage",
        condition=AlertCondition.GREATER_THAN,
        threshold=80.0,
        severity=AlertSeverity.WARNING,
        message_template="CPU使用率过高: {value}% > {threshold}%",
        cooldown_seconds=300,
        description="CPU使用率超过80%时触发警告",
    ),
    AlertRule(
        name="large_queue_size",
        metric_name="queue_size",
        condition=AlertCondition.GREATER_THAN,
        threshold=1000,
        severity=AlertSeverity.WARNING,
        message_template="队列积压严重: {value} > {threshold}",
        cooldown_seconds=180,
        description="队列大小超过1000时触发警告",
    ),
]
