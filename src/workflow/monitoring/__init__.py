"""
监控模块

提供实时监控功能，包括指标收集和告警检测。
"""

from .metrics import MetricValue, SystemMetrics

# 尝试导入可选依赖
try:
    from .metrics_collector import MetricsCollector
    _collector_available = True
except ImportError:
    MetricsCollector = None
    _collector_available = False

from .alert_rules import AlertRule, AlertSeverity, AlertCondition, DEFAULT_RULES
from .alert_engine import Alert, AlertEngine, create_default_alert_engine

__all__ = [
    "MetricValue",
    "SystemMetrics",
    "MetricsCollector",
    "AlertRule",
    "AlertSeverity",
    "AlertCondition",
    "Alert",
    "AlertEngine",
    "create_default_alert_engine",
    "DEFAULT_RULES",
]
