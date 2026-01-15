"""
告警规则引擎

本模块实现告警规则引擎，负责：
- 管理告警规则（添加、移除、启用/禁用）
- 检查指标是否触发告警
- 管理告警历史和统计
- 通过 PyQt5 信号发送告警通知

作者: PyLogMaster Agent
创建时间: 2026-01-05
"""

from datetime import datetime
from typing import List, Dict, Optional
from collections import deque
from PyQt5.QtCore import QObject, pyqtSignal

from .alert_rules import AlertRule, AlertSeverity, DEFAULT_RULES
from .metrics import SystemMetrics
from src.agent.app_logger import log_ui_action, log_ui_error


class Alert:
    """告警对象

    表示一次触发的告警，包含：
    - 触发的规则
    - 当前值和消息
    - 时间戳和严重级别

    Attributes:
        rule: 触发的告警规则
        current_value: 当前指标值
        message: 告警消息
        timestamp: 告警时间
        severity: 告警级别
    """

    def __init__(
        self, rule: AlertRule, current_value: float, message: str, timestamp: datetime = None
    ):
        """初始化告警对象

        Args:
            rule: 触发的告警规则
            current_value: 当前指标值
            message: 告警消息
            timestamp: 告警时间（默认为当前时间）
        """
        self.rule = rule
        self.current_value = current_value
        self.message = message
        self.timestamp = timestamp or datetime.now()
        self.severity = rule.severity

    def to_dict(self) -> Dict:
        """转换为字典

        Returns:
            Dict: 告警的字典表示
        """
        return {
            "rule_name": self.rule.name,
            "metric_name": self.rule.metric_name,
            "current_value": self.current_value,
            "threshold": self.rule.threshold,
            "severity": self.severity.value,
            "message": self.message,
            "timestamp": self.timestamp.isoformat(),
        }

    def __str__(self) -> str:
        """字符串表示"""
        return (
            f"[{self.severity.value.upper()}] {self.message} "
            f"@ {self.timestamp.strftime('%H:%M:%S')}"
        )


class AlertEngine(QObject):
    """告警规则引擎

    负责管理和执行告警规则检查，通过信号机制通知告警事件。

    信号:
        alert_triggered: 告警触发时发射，参数为 Alert 对象
        alert_cleared: 告警清除时发射，参数为规则名称
        alert_summary_changed: 告警统计变化时发射，参数为统计字典

    Attributes:
        _rules: 注册的告警规则字典（名称 -> 规则）
        _active_alerts: 活跃告警字典（规则名称 -> 告警）
        _alert_history: 告警历史记录
        _max_history: 最大历史记录数
        _alert_counts: 各级别告警计数
    """

    # 信号定义
    alert_triggered = pyqtSignal(object)  # Alert
    alert_cleared = pyqtSignal(str)  # rule_name
    alert_summary_changed = pyqtSignal(dict)  # {severity: count}

    def __init__(self, parent=None):
        """初始化告警引擎

        Args:
            parent: 父对象
        """
        super().__init__(parent)

        # 规则管理
        self._rules: Dict[str, AlertRule] = {}

        # 告警状态
        self._active_alerts: Dict[str, Alert] = {}

        # 告警历史（使用 deque 优化性能）
        self._alert_history: deque = deque(maxlen=1000)
        self._max_history = 1000

        # 统计信息
        self._alert_counts: Dict[AlertSeverity, int] = {
            AlertSeverity.INFO: 0,
            AlertSeverity.WARNING: 0,
            AlertSeverity.ERROR: 0,
            AlertSeverity.CRITICAL: 0,
        }

    def add_rule(self, rule: AlertRule) -> None:
        """添加告警规则

        Args:
            rule: 告警规则

        Raises:
            ValueError: 如果规则名称已存在
        """
        if rule.name in self._rules:
            raise ValueError(f"Rule '{rule.name}' already exists")

        self._rules[rule.name] = rule
        log_ui_action(
            "AlertEngine",
            "add_rule",
            {
                "rule_name": rule.name,
                "metric": rule.metric_name,
                "condition": rule.condition.value,
                "threshold": rule.threshold,
            },
        )

    def remove_rule(self, name: str) -> None:
        """移除告警规则

        Args:
            name: 规则名称
        """
        if name in self._rules:
            del self._rules[name]

            # 如果该规则有活跃告警，清除它
            if name in self._active_alerts:
                del self._active_alerts[name]
                self.alert_cleared.emit(name)
                self._emit_summary()

            log_ui_action("AlertEngine", "remove_rule", {"rule_name": name})

    def enable_rule(self, name: str) -> None:
        """启用告警规则

        Args:
            name: 规则名称
        """
        if name in self._rules:
            self._rules[name].enabled = True
            log_ui_action("AlertEngine", "enable_rule", {"rule_name": name})

    def disable_rule(self, name: str) -> None:
        """禁用告警规则

        Args:
            name: 规则名称
        """
        if name in self._rules:
            self._rules[name].enabled = False
            log_ui_action("AlertEngine", "disable_rule", {"rule_name": name})

    def get_rule(self, name: str) -> Optional[AlertRule]:
        """获取告警规则

        Args:
            name: 规则名称

        Returns:
            Optional[AlertRule]: 规则对象，不存在返回 None
        """
        return self._rules.get(name)

    def get_all_rules(self) -> List[AlertRule]:
        """获取所有规则

        Returns:
            List[AlertRule]: 规则列表
        """
        return list(self._rules.values())

    def check_metrics(self, metrics: SystemMetrics) -> List[Alert]:
        """检查指标是否触发告警

        遍历所有启用的规则，检查是否满足触发条件：
        1. 规则已启用
        2. 不在冷却期
        3. 条件满足

        Args:
            metrics: 系统指标

        Returns:
            List[Alert]: 触发的告警列表
        """
        triggered_alerts = []

        for rule in self._rules.values():
            if not rule.enabled:
                continue

            # 检查冷却时间
            if rule.is_in_cooldown():
                continue

            # 检查条件
            if self._check_condition(rule, metrics):
                try:
                    alert = self._trigger_alert(rule, metrics)
                    triggered_alerts.append(alert)
                except Exception as e:
                    log_ui_error(
                        "AlertEngine",
                        f"trigger_alert [{rule.name}]",
                        str(e),
                    )

        return triggered_alerts

    def _check_condition(self, rule: AlertRule, metrics: SystemMetrics) -> bool:
        """检查单个规则条件

        Args:
            rule: 告警规则
            metrics: 系统指标

        Returns:
            bool: 条件是否满足
        """
        # 获取指标值
        if not hasattr(metrics, rule.metric_name):
            return False

        current_value = getattr(metrics, rule.metric_name)
        threshold = rule.threshold

        # 使用条件的 evaluate 方法
        try:
            return rule.condition.evaluate(current_value, threshold)
        except (ValueError, TypeError):
            return False

    def _trigger_alert(self, rule: AlertRule, metrics: SystemMetrics) -> Alert:
        """触发告警

        Args:
            rule: 告警规则
            metrics: 系统指标

        Returns:
            Alert: 告警对象
        """
        # 获取当前值
        current_value = getattr(metrics, rule.metric_name)

        # 格式化消息
        message = rule.format_message(current_value)

        # 创建告警对象
        alert = Alert(rule, current_value, message)

        # 更新规则状态
        rule.last_triggered = datetime.now()
        rule.trigger_count += 1

        # 记录告警
        self._active_alerts[rule.name] = alert
        self._alert_history.append(alert)

        # 更新统计
        self._alert_counts[rule.severity] += 1

        # 发射信号
        self.alert_triggered.emit(alert)
        self._emit_summary()

        return alert

    def clear_alert(self, rule_name: str) -> None:
        """清除活跃告警

        Args:
            rule_name: 规则名称
        """
        if rule_name in self._active_alerts:
            del self._active_alerts[rule_name]
            self.alert_cleared.emit(rule_name)

    def get_active_alerts(self) -> List[Alert]:
        """获取活跃告警

        Returns:
            List[Alert]: 活跃告警列表
        """
        return list(self._active_alerts.values())

    def get_history(self, limit: int = 100) -> List[Alert]:
        """获取告警历史

        Args:
            limit: 返回记录数限制

        Returns:
            List[Alert]: 告警历史列表
        """
        history = list(self._alert_history)
        return history[-limit:] if limit < len(history) else history

    def get_summary(self) -> Dict[str, int]:
        """获取告警统计

        Returns:
            Dict[str, int]: 各级别告警计数
        """
        return {severity.value: count for severity, count in self._alert_counts.items()}

    def _emit_summary(self) -> None:
        """发射告警统计变化信号"""
        summary = self.get_summary()
        self.alert_summary_changed.emit(summary)

    def reset_counts(self) -> None:
        """重置告警统计"""
        for severity in self._alert_counts:
            self._alert_counts[severity] = 0
        self._emit_summary()
        log_ui_action("AlertEngine", "reset_counts", {})

    def load_default_rules(self) -> None:
        """加载默认规则"""
        for rule in DEFAULT_RULES:
            if rule.name not in self._rules:
                # 创建规则副本，避免修改默认规则
                import copy

                rule_copy = copy.deepcopy(rule)
                self._rules[rule_copy.name] = rule_copy

        log_ui_action("AlertEngine", "load_default_rules", {"count": len(DEFAULT_RULES)})


# 导出便捷函数
def create_default_alert_engine(parent=None) -> AlertEngine:
    """创建并初始化默认告警引擎

    Args:
        parent: 父对象

    Returns:
        AlertEngine: 已加载默认规则的告警引擎
    """
    engine = AlertEngine(parent)
    engine.load_default_rules()
    return engine
