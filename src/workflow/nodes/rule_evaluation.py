# -*- coding: utf-8 -*-
"""规则评估节点

基于规则引擎评估日志事件，触发告警和自动响应。
"""

from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict, Any

from .base import ProcessorNode, NodeResult
from ...models.log_event import LogEvent
from ...models.rule import Rule
from ...engine.rule_engine import RuleEngine, RuleEvaluationResult
from ...agent.app_logger import get_logger


class RuleEvaluationNode(ProcessorNode):
    """规则评估节点

    使用规则引擎评估日志事件，当事件匹配规则条件时触发相应的动作。
    支持多种条件运算符和窗口计数功能。

    配置参数:
        - db_path: 数据库路径（用于加载规则）
        - enable_actions: 是否执行规则动作（默认True）
        - stop_on_first_match: 是否在首次匹配后停止评估（默认False）
    """

    def __init__(self, name: str = "rule_evaluation", config: Optional[Dict[str, Any]] = None):
        """初始化规则评估节点

        Args:
            name: 节点名称
            config: 节点配置
        """
        super().__init__(name, config)

        # 配置
        self._db_path = Path(config.get("db_path", "data/logs.db")) if config else Path("data/logs.db")
        self._enable_actions = config.get("enable_actions", True) if config else True
        self._stop_on_first_match = config.get("stop_on_first_match", False) if config else False

        # 规则引擎
        self._rule_engine: Optional[RuleEngine] = None

        # 统计信息
        self._evaluation_stats = {
            "total_evaluated": 0,
            "total_matched": 0,
            "total_triggered_rules": 0,
            "last_evaluation_time": None,
        }

        self._logger = get_logger()
        self._logger.info(
            f"RuleEvaluationNode初始化完成 | db_path={self._db_path}, enable_actions={self._enable_actions}",
            "RuleEvaluation"
        )

    @property
    def rule_engine(self) -> Optional[RuleEngine]:
        """获取规则引擎实例"""
        return self._rule_engine

    @property
    def evaluation_stats(self) -> Dict[str, Any]:
        """获取评估统计信息"""
        return self._evaluation_stats.copy()

    def initialize(self) -> bool:
        """初始化规则引擎

        Returns:
            是否初始化成功
        """
        try:
            self._rule_engine = RuleEngine(self._db_path)
            rule_count = len(self._rule_engine.rules)
            self._logger.info(
                f"规则引擎初始化成功 | 规则数量={rule_count}",
                "RuleEvaluation"
            )
            return True
        except Exception as e:
            self._logger.error(
                f"规则引擎初始化失败 | error={e}",
                "RuleEvaluation",
                exc=e
            )
            return False

    def process_batch(self, events: List[LogEvent]) -> NodeResult:
        """处理一批事件（ProcessorNode接口实现）

        Args:
            events: 待处理的事件列表

        Returns:
            处理结果
        """
        return self.execute(events)

    def execute(self, events: List[LogEvent]) -> NodeResult:
        """执行规则评估

        Args:
            events: 待评估的事件列表

        Returns:
            评估结果
        """
        # 确保规则引擎已初始化
        if self._rule_engine is None:
            if not self.initialize():
                return NodeResult(
                    success=False,
                    message="规则引擎未初始化且初始化失败"
                )

        matched_events = []
        triggered_rules: List[Rule] = []
        evaluation_time = 0.0

        for event in events:
            # 评估事件
            start_time = datetime.now()
            result = self._rule_engine.evaluate(event)
            end_time = datetime.now()

            eval_time_ms = (end_time - start_time).total_seconds() * 1000
            evaluation_time += eval_time_ms

            self._evaluation_stats["total_evaluated"] += 1

            if result.matched:
                self._evaluation_stats["total_matched"] += 1
                matched_events.append(event)

                for rule in result.triggered_rules:
                    if rule not in triggered_rules:
                        triggered_rules.append(rule)

                self._logger.debug(
                    f"规则匹配 | event_id={event.event_id}, "
                    f"matched_rules={[r.name for r in result.triggered_rules]}",
                    "RuleEvaluation"
                )

                # 执行动作
                if self._enable_actions and result.actions:
                    self._execute_actions(result.actions, event)

                # 如果配置为首次匹配后停止，则跳出
                if self._stop_on_first_match:
                    break

        self._evaluation_stats["total_triggered_rules"] += len(triggered_rules)
        self._evaluation_stats["last_evaluation_time"] = datetime.now()

        return NodeResult(
            success=True,
            processed=len(events),
            message=f"评估完成 | 匹配={len(matched_events)}, 触发规则={len(triggered_rules)}, 耗时={evaluation_time:.2f}ms",
            data={
                "matched_count": len(matched_events),
                "triggered_rules": [r.name for r in triggered_rules],
                "evaluation_time_ms": evaluation_time,
            }
        )

    def _execute_actions(self, actions: List, event: LogEvent) -> None:
        """执行规则动作

        Args:
            actions: 动作列表
            event: 触发的事件
        """
        for action in actions:
            try:
                action_type = action.type if hasattr(action, 'type') else action.get('type', 'unknown')

                if action_type == "alert":
                    self._handle_alert_action(action, event)
                elif action_type == "log":
                    self._handle_log_action(action, event)
                elif action_type == "block":
                    self._handle_block_action(action, event)
                else:
                    self._logger.warning(
                        f"未知的动作类型 | type={action_type}",
                        "RuleEvaluation"
                    )

            except Exception as e:
                self._logger.error(
                    f"执行动作失败 | action={action}, error={e}",
                    "RuleEvaluation",
                    exc=e
                )

    def _handle_alert_action(self, action, event: LogEvent) -> None:
        """处理告警动作"""
        # TODO: 实现告警发送逻辑
        self._logger.info(
            f"触发告警 | rule={action.rule if hasattr(action, 'rule') else 'unknown'}, event_id={event.event_id}",
            "RuleEvaluation"
        )

    def _handle_log_action(self, action, event: LogEvent) -> None:
        """处理日志动作"""
        message = action.message if hasattr(action, 'message') else action.get('message', '规则触发')
        self._logger.info(
            f"规则触发 | {message} | event_id={event.event_id}, source={event.source}",
            "RuleEvaluation"
        )

    def _handle_block_action(self, action, event: LogEvent) -> None:
        """处理阻止动作"""
        # TODO: 实现阻止逻辑（如阻止IP、用户等）
        self._logger.warning(
            f"触发阻止动作 | event_id={event.event_id}, source={event.source}",
            "RuleEvaluation"
        )

    def can_execute(self) -> bool:
        """检查是否可以执行

        规则评估节点需要规则引擎已初始化。

        Returns:
            是否可以执行
        """
        if not super().can_execute():
            return False

        if self._rule_engine is None:
            return False

        return True

    def reset(self) -> None:
        """重置节点状态"""
        super().reset()
        self._evaluation_stats = {
            "total_evaluated": 0,
            "total_matched": 0,
            "total_triggered_rules": 0,
            "last_evaluation_time": None,
        }

    def get_statistics(self) -> Dict[str, Any]:
        """获取详细统计信息

        Returns:
            统计信息字典
        """
        return {
            "evaluation_stats": self._evaluation_stats,
            "rule_count": len(self._rule_engine.rules) if self._rule_engine else 0,
            "status": self._status.value if hasattr(self._status, 'value') else str(self._status),
        }
