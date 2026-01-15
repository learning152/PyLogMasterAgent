# -*- coding: utf-8 -*-
"""事件处理器

处理来自采集器和系统的各种事件。
"""

from typing import Optional, Dict, Any, List, Callable

from PyQt5.QtCore import QObject, pyqtSignal

from .base_manager import BaseManager
from ...models.alert import Alert
from ...models.log_event import LogEvent
from ...models.rule import Rule, Action
from ...agent.app_logger import get_logger


# 支持的 Action 类型常量
class ActionType:
    """规则动作类型常量"""
    DESKTOP_ALERT = "desktop_alert"  # 桌面通知（默认）
    LOG_ONLY = "log_only"            # 仅记录日志
    IGNORE = "ignore"                # 忽略不处理


class EventHandler(BaseManager):
    """事件处理器

    负责处理采集器事件、系统事件并协调各业务组件。

    职责：
    1. 处理采集到的事件
    2. 处理采集错误
    3. 处理告警触发
    4. 协调规则引擎、异常检测器、AI分析器
    """

    # 处理结果信号
    events_processed = pyqtSignal(int)  # 处理的事件数
    analysis_completed = pyqtSignal(dict)  # 分析结果
    alert_triggered = pyqtSignal(object)  # 触发的告警

    def __init__(self):
        """初始化事件处理器"""
        super().__init__("EventHandler")

        # 业务组件引用（外部设置）
        self.rule_engine = None
        self.anomaly_detector = None
        self.ai_analyzer = None
        self.alert_manager = None
        self.event_repository = None
        self.alert_repository = None

        # 统计信息
        self._stats = {
            "total_events": 0,
            "processed_events": 0,
            "rule_matches": 0,
            "anomalies_detected": 0,
            "alerts_sent": 0,
            "errors": 0,
            "actions_executed": 0,  # 执行的动作数
        }

        # Action 执行器注册表
        self._action_executors: Dict[str, Callable] = {
            ActionType.DESKTOP_ALERT: self._execute_desktop_alert,
            ActionType.LOG_ONLY: self._execute_log_only,
            ActionType.IGNORE: self._execute_ignore,
        }

    def set_components(
        self,
        rule_engine=None,
        anomaly_detector=None,
        ai_analyzer=None,
        alert_manager=None,
        event_repository=None,
        alert_repository=None,
    ) -> None:
        """设置业务组件引用

        Args:
            rule_engine: 规则引擎
            anomaly_detector: 异常检测器
            ai_analyzer: AI分析器
            alert_manager: 告警管理器
            event_repository: 事件仓库
            alert_repository: 告警仓库
        """
        self.rule_engine = rule_engine
        self.anomaly_detector = anomaly_detector
        self.ai_analyzer = ai_analyzer
        self.alert_manager = alert_manager
        self.event_repository = event_repository
        self.alert_repository = alert_repository

        # 设置规则引擎回调：规则匹配时触发告警
        if self.rule_engine:
            self.rule_engine.add_event_callback(self._on_rule_matched)

        self._logger.info("业务组件已设置", self._name)

    def _on_rule_matched(self, rule: Rule, event: LogEvent) -> None:
        """规则匹配回调

        当规则引擎匹配到规则时调用，执行规则中定义的 actions。

        Args:
            rule: 匹配的规则
            event: 触发的事件
        """
        self._stats["rule_matches"] += 1
        self._execute_rule_actions(rule, event)

    def _on_initialize(self) -> bool:
        """初始化事件处理器"""
        return True

    def _on_shutdown(self) -> bool:
        """关闭事件处理器"""
        return True

    def handle_events_collected(self, events: List[LogEvent]) -> int:
        """处理采集到的事件

        Args:
            events: 事件列表

        Returns:
            处理的事件数
        """
        if not events:
            return 0

        self._stats["total_events"] += len(events)

        try:
            # 1. 规则评估（规则匹配会通过 _on_rule_matched 回调触发告警）
            if self.rule_engine:
                self.rule_engine.evaluate_batch(events)

            # 2. 异常检测
            if self.anomaly_detector:
                for event in events:
                    try:
                        anomaly = self.anomaly_detector.detect(event)
                        if anomaly:
                            self._stats["anomalies_detected"] += 1
                            # 触发告警
                            self._trigger_anomaly_alert(event, anomaly)
                    except Exception as e:
                        self._logger.debug(f"异常检测跳过: {e}", self._name)

            # 3. AI分析（异步）
            if self.ai_analyzer and self.ai_analyzer.is_available():
                try:
                    # 只分析重要事件
                    important_events = [
                        e for e in events
                        if e.level in ("Error", "Critical", "Warning", "error", "warning")
                    ]
                    if important_events:
                        self.ai_analyzer.analyze_batch_async(important_events)
                except Exception as e:
                    self._logger.debug(f"AI分析跳过: {e}", self._name)

            self._stats["processed_events"] += len(events)
            self.events_processed.emit(len(events))
            return len(events)

        except Exception as e:
            self._stats["errors"] += 1
            self._logger.error(f"处理事件失败: {e}", self._name, exc=e)
            self.error_occurred.emit(f"处理事件失败: {e}")
            return 0

    def handle_collection_error(self, error: str) -> None:
        """处理采集错误

        Args:
            error: 错误信息
        """
        self._stats["errors"] += 1
        self._logger.warning(f"采集错误: {error}", self._name)

    def handle_status_changed(self, status: str, description: str) -> None:
        """处理状态变化

        Args:
            status: 状态
            description: 描述
        """
        self.status_changed.emit(status, description)
        self._logger.debug(f"状态变化: {status} - {description}", self._name)

    def handle_alert_triggered(self, alert: Alert) -> None:
        """处理告警触发

        Args:
            alert: 告警对象
        """
        try:
            if self.alert_manager:
                self.alert_manager.send_alert(
                    rule_name=alert.rule_name,
                    severity=alert.severity,
                    title=alert.title,
                    description=alert.description,
                    event_id=alert.event_id,
                    event_timestamp=alert.event_timestamp,
                    channel=alert.channel,
                    metadata=alert.metadata
                )
                self._stats["alerts_sent"] += 1

            # 保存到仓库
            if self.alert_repository:
                self.alert_repository.save_alert(alert)

            self.alert_triggered.emit(alert)

        except Exception as e:
            self._logger.error(f"处理告警失败: {e}", self._name, exc=e)

    def _execute_rule_actions(self, rule: Rule, event: LogEvent) -> None:
        """执行规则中定义的 actions

        Args:
            rule: 匹配的规则
            event: 触发的事件
        """
        # 如果规则没有定义 actions，使用默认行为（桌面告警）
        if not rule.actions:
            self._trigger_default_alert(rule, event)
            return

        # 执行每个 action
        for action in rule.actions:
            try:
                executor = self._action_executors.get(action.type)
                if executor:
                    executor(rule, event, action.params)
                    self._stats["actions_executed"] += 1
                else:
                    # 未知的 action 类型，记录警告并使用默认行为
                    self._logger.warning(
                        f"未知的 action 类型: {action.type}，使用默认行为",
                        self._name
                    )
                    self._trigger_default_alert(rule, event)
            except Exception as e:
                self._logger.error(
                    f"执行 action [{action.type}] 失败: {e}",
                    self._name,
                    exc=e
                )

    def _trigger_default_alert(self, rule: Rule, event: LogEvent) -> None:
        """触发默认告警

        当规则没有定义 actions 或 action 执行失败时使用。

        Args:
            rule: 匹配的规则
            event: 触发的事件
        """
        try:
            from ...models.alert import Alert, AlertChannel, AlertStatus

            # 构建告警描述
            description = f"规则: {rule.description}\n"
            description += f"事件ID: {event.event_id}\n"
            description += f"来源: {event.source}\n"
            description += f"级别: {event.level}"
            if event.description:
                description += f"\n描述: {event.description[:200]}"

            alert = Alert(
                id="",
                rule_name=rule.name,
                severity=rule.severity,
                status=AlertStatus.ACTIVE,
                title=f"[{rule.category}] {rule.description}",
                description=description,
                event_id=event.event_id,
                event_timestamp=event.timestamp,
                channel=AlertChannel.DESKTOP,
            )

            self.handle_alert_triggered(alert)

        except Exception as e:
            self._logger.error(f"触发默认告警失败: {e}", self._name, exc=e)

    def _execute_desktop_alert(self, rule: Rule, event: LogEvent, params: Dict) -> None:
        """执行桌面通知 action

        Args:
            rule: 匹配的规则
            event: 触发的事件
            params: action 参数
        """
        self._trigger_default_alert(rule, event)

    def _execute_log_only(self, rule: Rule, event: LogEvent, params: Dict) -> None:
        """执行仅记录日志 action

        Args:
            rule: 匹配的规则
            event: 触发的事件
            params: action 参数
        """
        self._logger.info(
            f"规则匹配（仅记录）: [{rule.category}] {rule.description} | "
            f"事件ID: {event.event_id}, 来源: {event.source}",
            self._name
        )

    def _execute_ignore(self, rule: Rule, event: LogEvent, params: Dict) -> None:
        """执行忽略 action

        Args:
            rule: 匹配的规则
            event: 触发的事件
            params: action 参数
        """
        self._logger.debug(
            f"规则匹配（已忽略）: [{rule.category}] {rule.description}",
            self._name
        )

    def register_action_executor(self, action_type: str, executor: Callable) -> None:
        """注册自定义 action 执行器

        Args:
            action_type: action 类型
            executor: 执行函数，签名为 (rule, event, params) -> None
        """
        self._action_executors[action_type] = executor
        self._logger.debug(f"已注册 action 执行器: {action_type}", self._name)

    def _trigger_rule_alert(self, rule: Rule, event: LogEvent) -> None:
        """触发规则匹配告警（保留兼容性）

        已废弃，请使用 _execute_rule_actions 代替。

        Args:
            rule: 匹配的规则
            event: 触发的事件
        """
        self._execute_rule_actions(rule, event)

    def _trigger_anomaly_alert(self, event: LogEvent, anomaly: Dict[str, Any]) -> None:
        """触发异常告警

        Args:
            event: 原始事件
            anomaly: 异常信息
        """
        try:
            from ...models.alert import Alert, AlertChannel, AlertStatus

            alert = Alert(
                id="",
                rule_name=f"异常检测_{anomaly.get('type', 'unknown')}",
                severity=anomaly.get('severity'),
                status=AlertStatus.ACTIVE,
                title=f"检测到异常: {event.source}",
                description=anomaly.get('description', f"事件 {event.event_id} 表现异常"),
                event_id=event.event_id,
                event_timestamp=event.timestamp,
                channel=AlertChannel.DESKTOP,
            )

            self.handle_alert_triggered(alert)

        except Exception as e:
            self._logger.error(f"触发异常告警失败: {e}", self._name, exc=e)

    def get_stats(self) -> Dict[str, Any]:
        """获取处理统计信息

        Returns:
            统计信息字典
        """
        base_stats = super().get_status()
        base_stats.update(self._stats)
        return base_stats

    def reset_stats(self) -> None:
        """重置统计信息"""
        self._stats = {
            "total_events": 0,
            "processed_events": 0,
            "rule_matches": 0,
            "anomalies_detected": 0,
            "alerts_sent": 0,
            "errors": 0,
            "actions_executed": 0,
        }
