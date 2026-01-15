# -*- coding: utf-8 -*-
"""日志过滤节点

提供灵活的日志事件过滤功能，支持多种过滤条件和操作符。
"""

import re
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from .base import ProcessorNode, NodeResult
from ...models.log_event import LogEvent
from ...agent.app_logger import get_logger


class FilterRule:
    """单条过滤规则

    定义事件字段与目标值的比较条件。

    Attributes:
        field: 要过滤的字段名 (支持嵌套字段如 "user.name")
        operator: 操作符 (eq, ne, gt, lt, ge, le, contains, regex, in, not_in)
        value: 比较值
    """

    # 支持的操作符
    OPERATORS = {
        "eq": lambda a, b: a == b,           # 等于
        "ne": lambda a, b: a != b,           # 不等于
        "gt": lambda a, b: a > b,            # 大于
        "lt": lambda a, b: a < b,            # 小于
        "ge": lambda a, b: a >= b,           # 大于等于
        "le": lambda a, b: a <= b,           # 小于等于
        "contains": lambda a, b: b in str(a),  # 包含 (字符串)
        "regex": lambda a, b: bool(re.search(b, str(a))),  # 正则匹配
        "in": lambda a, b: a in b,           # 在列表中
        "not_in": lambda a, b: a not in b,   # 不在列表中
    }

    # LogEvent 字段访问器映射
    FIELD_ACCESSORS: Dict[str, Callable[[LogEvent], Any]] = {
        "timestamp": lambda e: e.timestamp,
        "event_id": lambda e: e.event_id,
        "level": lambda e: e.level,
        "source": lambda e: e.source,
        "task_category": lambda e: e.task_category,
        "description": lambda e: e.description,
        "message": lambda e: e.description,  # 别名
        "computer": lambda e: e.computer,
        "user": lambda e: e.user,
        "channel": lambda e: e.channel,
        "record_number": lambda e: e.record_number,
        "level_priority": lambda e: e.level_priority,  # 虚拟字段
    }

    def __init__(self, field: str, operator: str, value: Any):
        """初始化过滤规则

        Args:
            field: 字段名
            operator: 操作符
            value: 比较值

        Raises:
            ValueError: 操作符不支持时
        """
        self.field = field
        self.operator = operator
        self.value = value

        if operator not in self.OPERATORS:
            raise ValueError(
                f"不支持的操作符: {operator}. "
                f"支持的操作符: {list(self.OPERATORS.keys())}"
            )

    def matches(self, event: LogEvent) -> bool:
        """检查事件是否匹配规则

        Args:
            event: 日志事件

        Returns:
            是否匹配规则
        """
        try:
            # 获取字段值
            field_value = self._get_field_value(event)

            # 如果字段不存在或为 None，不匹配
            if field_value is None:
                return False

            # 执行比较
            compare_func = self.OPERATORS[self.operator]

            # 正则匹配特殊处理
            if self.operator == "regex":
                return self._regex_compare(field_value)

            # 包含操作符特殊处理（确保字符串比较）
            if self.operator == "contains":
                return self._contains_compare(field_value)

            # 其他操作符直接比较
            return compare_func(field_value, self.value)

        except Exception:
            # 比较失败时视为不匹配
            return False

    def _get_field_value(self, event: LogEvent) -> Any:
        """获取事件字段值

        Args:
            event: 日志事件

        Returns:
            字段值，如果字段不存在返回 None
        """
        # 优先使用预定义的访问器
        if self.field in self.FIELD_ACCESSORS:
            return self.FIELD_ACCESSORS[self.field](event)

        # 动态访问对象属性
        if hasattr(event, self.field):
            return getattr(event, self.field)

        # 尝试从 to_dict() 中获取
        event_dict = event.to_dict()
        return event_dict.get(self.field)

    def _regex_compare(self, field_value: Any) -> bool:
        """正则表达式比较

        Args:
            field_value: 字段值

        Returns:
            是否匹配
        """
        try:
            pattern = re.compile(self.value)
            return bool(pattern.search(str(field_value)))
        except re.error:
            return False

    def _contains_compare(self, field_value: Any) -> bool:
        """包含比较

        Args:
            field_value: 字段值

        Returns:
            是否包含
        """
        field_str = str(field_value)
        value_str = str(self.value)
        return value_str in field_str

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典

        Returns:
            规则字典
        """
        return {
            "field": self.field,
            "operator": self.operator,
            "value": self.value,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FilterRule":
        """从字典创建规则

        Args:
            data: 规则字典

        Returns:
            FilterRule 实例
        """
        return cls(
            field=data["field"],
            operator=data["operator"],
            value=data["value"],
        )

    def __str__(self) -> str:
        """返回规则的字符串表示"""
        return f"{self.field} {self.operator} {self.value}"


class FilterNode(ProcessorNode):
    """过滤节点

    根据一组过滤规则筛选日志事件。
    支持两种匹配模式：
    - all: 所有规则都匹配才接受（AND 逻辑）
    - any: 任一规则匹配即接受（OR 逻辑）

    Attributes:
        rules: 过滤规则列表
        match_mode: 匹配模式 ("all" 或 "any")
        action: 动作 ("accept" 或 "reject")
    """

    def __init__(self, name: str = "filter", config: Optional[Dict[str, Any]] = None):
        """初始化过滤节点

        Args:
            name: 节点名称
            config: 配置字典，包含:
                - rules: 规则字典列表
                - match_mode: 匹配模式 ("all" 或 "any")
                - action: 动作 ("accept" 或 "reject")
        """
        super().__init__(name, config)

        # 初始化 logger（必须在 add_rule 之前）
        self._logger = get_logger()

        # 配置参数
        self._match_mode = config.get("match_mode", "any") if config else "any"
        self._action = config.get("action", "accept") if config else "accept"

        # 验证配置
        if self._match_mode not in ("all", "any"):
            raise ValueError(f"match_mode 必须是 'all' 或 'any', 当前: {self._match_mode}")

        if self._action not in ("accept", "reject"):
            raise ValueError(f"action 必须是 'accept' 或 'reject', 当前: {self._action}")

        # 初始化规则列表
        self._rules: List[FilterRule] = []

        # 从配置加载规则
        if config and "rules" in config:
            for rule_data in config["rules"]:
                self.add_rule(FilterRule.from_dict(rule_data))

        # 统计信息
        self._accepted_count = 0
        self._rejected_count = 0

        self._logger.info(
            f"FilterNode初始化完成 | name={name}, "
            f"rules={len(self._rules)}, match_mode={self._match_mode}, "
            f"action={self._action}",
            "FilterNode"
        )

    @property
    def rules(self) -> List[FilterRule]:
        """获取规则列表"""
        return self._rules.copy()

    @property
    def match_mode(self) -> str:
        """获取匹配模式"""
        return self._match_mode

    @property
    def action(self) -> str:
        """获取动作"""
        return self._action

    @property
    def accepted_count(self) -> int:
        """获取已接受事件数"""
        return self._accepted_count

    @property
    def rejected_count(self) -> int:
        """获取已拒绝事件数"""
        return self._rejected_count

    def add_rule(self, rule: FilterRule) -> None:
        """添加过滤规则

        Args:
            rule: 过滤规则
        """
        self._rules.append(rule)
        self._logger.debug(
            f"添加过滤规则 | field={rule.field}, operator={rule.operator}, "
            f"value={rule.value}",
            "FilterNode"
        )

    def clear_rules(self) -> None:
        """清空所有规则"""
        self._rules.clear()
        self._logger.debug("清空所有过滤规则", "FilterNode")

    def set_match_mode(self, mode: str) -> None:
        """设置匹配模式

        Args:
            mode: 匹配模式 ("all" 或 "any")

        Raises:
            ValueError: 模式不支持时
        """
        if mode not in ("all", "any"):
            raise ValueError(f"match_mode 必须是 'all' 或 'any', 当前: {mode}")

        self._match_mode = mode
        self._logger.debug(f"设置匹配模式: {mode}", "FilterNode")

    def set_action(self, action: str) -> None:
        """设置动作

        Args:
            action: 动作 ("accept" 或 "reject")

        Raises:
            ValueError: 动作不支持时
        """
        if action not in ("accept", "reject"):
            raise ValueError(f"action 必须是 'accept' 或 'reject', 当前: {action}")

        self._action = action
        self._logger.debug(f"设置动作: {action}", "FilterNode")

    def process_batch(self, events: List[LogEvent]) -> NodeResult:
        """处理一批事件

        Args:
            events: 待处理的事件列表

        Returns:
            处理结果
        """
        if not events:
            return NodeResult(
                success=True,
                processed=0,
                message="没有事件需要处理",
            )

        if not self._rules:
            # 没有规则时，根据动作决定
            if self._action == "accept":
                filtered_events = events
            else:
                filtered_events = []
        else:
            # 应用过滤规则
            filtered_events = []
            for event in events:
                if self._should_accept(event):
                    filtered_events.append(event)

        # 更新统计
        accepted = len(filtered_events)
        rejected = len(events) - accepted
        self._accepted_count += accepted
        self._rejected_count += rejected

        self._logger.info(
            f"过滤完成 | 输入={len(events)}, 接受={accepted}, "
            f"拒绝={rejected}, 规则数={len(self._rules)}",
            "FilterNode"
        )

        return NodeResult(
            success=True,
            processed=len(events),
            skipped=rejected,
            message=f"过滤完成: 接受 {accepted} 条, 拒绝 {rejected} 条",
            data={"filtered_events": filtered_events},
        )

    def _should_accept(self, event: LogEvent) -> bool:
        """判断事件是否应该被接受

        Args:
            event: 日志事件

        Returns:
            是否接受
        """
        # 检查规则匹配
        matches = self._check_rules(event)

        # 根据匹配模式和动作决定
        if self._action == "accept":
            # 接受模式：匹配的接受
            return matches
        else:
            # 拒绝模式：不匹配的接受（即匹配的拒绝）
            return not matches

    def _check_rules(self, event: LogEvent) -> bool:
        """检查事件是否匹配规则

        Args:
            event: 日志事件

        Returns:
            是否匹配
        """
        if not self._rules:
            return False

        # 根据 match_mode 决定匹配逻辑
        if self._match_mode == "all":
            # 所有规则都匹配
            return all(rule.matches(event) for rule in self._rules)
        else:
            # 任一规则匹配
            return any(rule.matches(event) for rule in self._rules)

    def reset_statistics(self) -> None:
        """重置统计信息"""
        self._accepted_count = 0
        self._rejected_count = 0
        self._logger.debug("重置统计信息", "FilterNode")

    @property
    def statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        base_stats = super().statistics
        return {
            **base_stats,
            "accepted_count": self._accepted_count,
            "rejected_count": self._rejected_count,
            "rules_count": len(self._rules),
            "match_mode": self._match_mode,
            "action": self._action,
        }

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典

        Returns:
            节点配置字典
        """
        return {
            "name": self.name,
            "match_mode": self._match_mode,
            "action": self._action,
            "rules": [rule.to_dict() for rule in self._rules],
        }


# 导出
__all__ = ["FilterRule", "FilterNode"]
