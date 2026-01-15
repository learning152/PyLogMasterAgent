# -*- coding: utf-8 -*-
"""条件评估器

提供高效的条件匹配和评估功能。
"""

import re
from typing import Any, Dict, List, Optional

from ..models.rule import Condition, Operator
from ..models.log_event import LogEvent
from .window_counter import WindowCounter


class ConditionEvaluator:
    """条件评估器

    提供高效的条件匹配功能。
    """

    def __init__(self):
        """初始化评估器"""
        self._window_counters: Dict[str, WindowCounter] = {}
        self._compiled_regex: Dict[str, re.Pattern] = {}

    def evaluate_condition(
        self,
        condition: Condition,
        event: LogEvent,
        context: Optional[Dict] = None
    ) -> bool:
        """评估单个条件

        Args:
            condition: 要评估的条件
            event: 日志事件
            context: 可选的上下文信息

        Returns:
            条件是否匹配
        """
        if context is None:
            context = {}

        # 处理count_in_window运算符
        if condition.operator == Operator.COUNT_IN_WINDOW:
            return self._evaluate_count_in_window(condition, event, context)

        # 获取字段值
        field_value = self._get_field_value(event, condition.field)
        if field_value is None:
            return False

        # 根据运算符进行匹配
        return self._match_operator(condition.operator, field_value, condition.value)

    def evaluate_conditions(
        self,
        conditions: List[Condition],
        event: LogEvent,
        context: Optional[Dict] = None
    ) -> bool:
        """评估多个条件（AND逻辑）

        Args:
            conditions: 条件列表
            event: 日志事件
            context: 可选的上下文信息

        Returns:
            所有条件是否都匹配
        """
        if context is None:
            context = {}

        return all(self.evaluate_condition(cond, event, context) for cond in conditions)

    def _evaluate_count_in_window(
        self,
        condition: Condition,
        event: LogEvent,
        context: Dict
    ) -> bool:
        """评估时间窗口计数条件

        Args:
            condition: 条件
            event: 日志事件
            context: 上下文信息

        Returns:
            条件是否匹配
        """
        # 获取窗口计数器
        window_key = f"{condition.field}_{condition.window_seconds}"
        if window_key not in self._window_counters:
            self._window_counters[window_key] = WindowCounter(condition.window_seconds)

        counter = self._window_counters[window_key]

        # 构建事件key（基于字段值）
        field_value = self._get_field_value(event, condition.field)
        if field_value is None:
            return False
        event_key = f"{condition.field}_{field_value}"

        # 添加当前事件
        counter.add_event(event_key, event.timestamp)

        # 获取计数
        count = counter.get_count(event_key)
        context[f"count_{condition.field}"] = count

        # 比较计数
        return self._compare_count(count, condition.value)

    def _compare_count(self, actual: int, expected: Any) -> bool:
        """比较计数值

        Args:
            actual: 实际计数
            expected: 期望值（可能是比较表达式）

        Returns:
            是否满足条件
        """
        if isinstance(expected, dict):
            # 支持 {"operator": ">", "value": 5} 格式
            if "operator" in expected and "value" in expected:
                op = expected.get("operator", "==")
                val = expected.get("value", 0)
                return self._match_operator(Operator.from_string(op), actual, val)

            # 支持 {">": 2} 格式
            for op_str, val in expected.items():
                return self._match_operator(Operator.from_string(op_str), actual, val)

        elif isinstance(expected, str):
            # 支持字符串比较 ">5"
            if expected.startswith(">"):
                return actual > int(expected[1:])
            elif expected.startswith("<"):
                return actual < int(expected[1:])
            elif expected.startswith(">="):
                return actual >= int(expected[2:])
            elif expected.startswith("<="):
                return actual <= int(expected[2:])
            elif expected.startswith("!="):
                return actual != int(expected[2:])
            else:
                return actual == int(expected)
        else:
            return actual == int(expected)

    def _get_field_value(self, event: LogEvent, field: str) -> Any:
        """获取事件字段值

        Args:
            event: 日志事件
            field: 字段名

        Returns:
            字段值，不存在则返回None
        """
        # 支持嵌套字段访问（如 "computer.name"）
        if "." in field:
            parts = field.split(".")
            value = getattr(event, parts[0], None)
            for part in parts[1:]:
                if isinstance(value, dict):
                    value = value.get(part)
                else:
                    value = getattr(value, part, None) if value else None
                if value is None:
                    break
            return value

        value = getattr(event, field, None)

        # 特殊处理：channel 字段为空时，使用 task_category 作为回退
        # 这是为了兼容旧数据，其中日志通道名称存储在 task_category 中
        if field == "channel" and not value:
            value = getattr(event, "task_category", None)

        return value

    def _match_operator(self, operator: Operator, field_value: Any, expected: Any) -> bool:
        """根据运算符匹配

        Args:
            operator: 运算符
            field_value: 字段值
            expected: 期望值

        Returns:
            是否匹配
        """
        if operator == Operator.EQUAL:
            return field_value == expected
        elif operator == Operator.NOT_EQUAL:
            return field_value != expected
        elif operator == Operator.GREATER:
            try:
                return field_value > expected
            except TypeError:
                return False
        elif operator == Operator.LESS:
            try:
                return field_value < expected
            except TypeError:
                return False
        elif operator == Operator.GREATER_EQUAL:
            try:
                return field_value >= expected
            except TypeError:
                return False
        elif operator == Operator.LESS_EQUAL:
            try:
                return field_value <= expected
            except TypeError:
                return False
        elif operator == Operator.IN:
            return field_value in expected
        elif operator == Operator.NOT_IN:
            return field_value not in expected
        elif operator == Operator.CONTAINS:
            return str(expected).lower() in str(field_value).lower()
        elif operator == Operator.NOT_CONTAINS:
            return str(expected).lower() not in str(field_value).lower()
        elif operator == Operator.REGEX:
            return self._regex_match(expected, field_value)
        return False

    def _regex_match(self, pattern: str, value: str) -> bool:
        """正则匹配

        Args:
            pattern: 正则表达式
            value: 要匹配的值

        Returns:
            是否匹配
        """
        # 缓存编译后的正则
        if pattern not in self._compiled_regex:
            try:
                self._compiled_regex[pattern] = re.compile(pattern)
            except re.error:
                return False

        try:
            return bool(self._compiled_regex[pattern].search(str(value)))
        except Exception:
            return False

    def cleanup_windows(self) -> None:
        """清理所有过期窗口事件"""
        for counter in self._window_counters.values():
            counter.cleanup_all()

    def clear_counters(self) -> None:
        """清除所有计数器"""
        self._window_counters.clear()

    def get_counter_stats(self) -> Dict[str, int]:
        """获取计数器统计

        Returns:
            统计信息字典
        """
        return {
            key: counter.get_total_count()
            for key, counter in self._window_counters.items()
        }
