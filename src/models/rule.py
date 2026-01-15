# -*- coding: utf-8 -*-
"""规则引擎数据模型

定义规则、条件和动作的数据结构。
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Union
from enum import Enum, auto
import re

from .agent_models import Severity


class Operator(Enum):
    """条件运算符枚举"""
    EQUAL = auto()              # 等于 (==)
    NOT_EQUAL = auto()          # 不等于 (!=)
    GREATER = auto()            # 大于 (>)
    LESS = auto()               # 小于 (<)
    GREATER_EQUAL = auto()      # 大于等于 (>=)
    LESS_EQUAL = auto()         # 小于等于 (<=)
    IN = auto()                 # 包含于
    NOT_IN = auto()             # 不包含于 (not in)
    CONTAINS = auto()           # 字符串包含
    NOT_CONTAINS = auto()       # 字符串不包含
    REGEX = auto()              # 正则匹配
    COUNT_IN_WINDOW = auto()    # 时间窗口内计数

    # 运算符到字符串的映射（用于表达式显示）
    _STRING_MAP = {
        EQUAL: "==",
        NOT_EQUAL: "!=",
        GREATER: ">",
        LESS: "<",
        GREATER_EQUAL: ">=",
        LESS_EQUAL: "<=",
        IN: "in",
        NOT_IN: "not in",
        CONTAINS: "contains",
        NOT_CONTAINS: "not_contains",
        REGEX: "regex",
        COUNT_IN_WINDOW: "count_in_window",
    }

    def to_string(self) -> str:
        """获取运算符的字符串表示"""
        return self._STRING_MAP.get(self, str(self))

    @classmethod
    def from_string(cls, value: str) -> "Operator":
        """从字符串创建运算符实例"""
        mapping = {
            "==": cls.EQUAL,
            "=": cls.EQUAL,
            "!=": cls.NOT_EQUAL,
            ">": cls.GREATER,
            "<": cls.LESS,
            ">=": cls.GREATER_EQUAL,
            "<=": cls.LESS_EQUAL,
            "in": cls.IN,
            "not_in": cls.NOT_IN,
            "contains": cls.CONTAINS,
            "not_contains": cls.NOT_CONTAINS,
            "regex": cls.REGEX,
            "count_in_window": cls.COUNT_IN_WINDOW
        }
        result = mapping.get(value.lower())
        if result is None:
            raise ValueError(f"无法识别的运算符: {value}")
        return result


def _format_value(value: Any) -> str:
    """格式化值为字符串表达式

    Args:
        value: 要格式化的值

    Returns:
        格式化后的字符串
    """
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(repr(v) for v in value) + "]"
    return repr(value)


@dataclass
class Condition:
    """规则条件

    定义单个匹配条件。

    Attributes:
        field: 要检查的字段名（如event_id, level, source等）
        operator: 运算符
        value: 期望值（可以是单个值或列表）
        window_seconds: 时间窗口大小（仅用于count_in_window运算符）
    """
    field: str
    operator: Operator
    value: Any
    window_seconds: Optional[int] = None

    def __post_init__(self):
        """验证条件有效性"""
        if self.operator == Operator.COUNT_IN_WINDOW:
            if self.window_seconds is None or self.window_seconds <= 0:
                raise ValueError("count_in_window 运算符必须设置有效的 window_seconds")

    @property
    def expression(self) -> str:
        """获取条件的字符串表达式"""
        if self.operator == Operator.COUNT_IN_WINDOW:
            return self._format_count_in_window()

        return f"{self.field} {self.operator.to_string()} {_format_value(self.value)}"

    def _format_count_in_window(self) -> str:
        """格式化 count_in_window 表达式"""
        if isinstance(self.value, dict):
            op_str = list(self.value.keys())[0] if self.value else "=="
            val = list(self.value.values())[0] if self.value else 0
            return f"{self.field} count_in_window {op_str} {val} (window={self.window_seconds}s)"
        return f"{self.field} count_in_window {self.value} (window={self.window_seconds}s)"

    def evaluate(self, event: Any, context: Optional[Dict] = None) -> bool:
        """评估条件是否匹配

        Args:
            event: LogEvent实例
            context: 可选的上下文信息（用于count_in_window等）

        Returns:
            如果条件匹配返回True
        """
        field_value = getattr(event, self.field, None)
        if field_value is None:
            return False

        return self._evaluate_operator(field_value, context)

    def _evaluate_operator(self, field_value: Any, context: Optional[Dict]) -> bool:
        """根据运算符评估条件

        Args:
            field_value: 字段值
            context: 上下文信息

        Returns:
            是否匹配
        """
        op = self.operator

        if op == Operator.EQUAL:
            return field_value == self.value
        if op == Operator.NOT_EQUAL:
            return field_value != self.value
        if op == Operator.GREATER:
            return field_value > self.value
        if op == Operator.LESS:
            return field_value < self.value
        if op == Operator.GREATER_EQUAL:
            return field_value >= self.value
        if op == Operator.LESS_EQUAL:
            return field_value <= self.value
        if op == Operator.IN:
            return field_value in self.value
        if op == Operator.NOT_IN:
            return field_value not in self.value
        if op == Operator.CONTAINS:
            return str(self.value).lower() in str(field_value).lower()
        if op == Operator.NOT_CONTAINS:
            return str(self.value).lower() not in str(field_value).lower()
        if op == Operator.REGEX:
            try:
                return bool(re.search(self.value, str(field_value)))
            except re.error:
                return False
        if op == Operator.COUNT_IN_WINDOW:
            if context is None:
                return False
            count = context.get(f"count_{self.field}", 0)
            return self._compare(count, self.value)

        return False

    def _compare(self, actual: Any, expected: Any) -> bool:
        """比较数值（用于count_in_window）"""
        if isinstance(expected, str):
            op = Operator.from_string(expected)
            if op == Operator.GREATER:
                return actual > int(expected)
            if op == Operator.LESS:
                return actual < int(expected)
        return actual == expected

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "field": self.field,
            "operator": self.operator.name,
            "value": self.value,
            "window_seconds": self.window_seconds
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Condition":
        """从字典创建实例"""
        operator = Operator[data["operator"]] if isinstance(data["operator"], str) else data["operator"]
        return cls(
            field=data["field"],
            operator=operator,
            value=data["value"],
            window_seconds=data.get("window_seconds")
        )


@dataclass
class Action:
    """规则动作

    定义规则触发后执行的动作。

    Attributes:
        type: 动作类型（alert, log, ignore等）
        params: 动作参数
    """
    type: str
    params: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "type": self.type,
            "params": self.params
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Action":
        """从字典创建实例"""
        return cls(
            type=data["type"],
            params=data.get("params", {})
        )


@dataclass
class Rule:
    """检测规则

    定义一个完整的检测规则，包含条件和动作。

    Attributes:
        name: 规则名称（唯一标识）
        description: 规则描述
        conditions: 条件列表（所有条件都满足时才触发，AND逻辑）
        severity: 触发后的严重级别
        actions: 动作列表
        enabled: 是否启用
        category: 规则分类（用于UI分组显示）
        is_system: 是否为系统预置规则（系统规则可以一键恢复）
        created_at: 创建时间
        updated_at: 更新时间
    """
    name: str
    description: str
    conditions: List[Condition]
    severity: Severity
    actions: List[Action]
    enabled: bool = True
    category: str = "自定义"
    is_system: bool = False
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    def evaluate(self, event: Any, context: Optional[Dict] = None) -> bool:
        """评估事件是否匹配所有条件

        Args:
            event: LogEvent实例
            context: 可选的上下文信息

        Returns:
            如果所有条件都匹配返回True
        """
        if not self.enabled:
            return False

        return all(cond.evaluate(event, context) for cond in self.conditions)

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "name": self.name,
            "description": self.description,
            "conditions": [c.to_dict() for c in self.conditions],
            "severity": self.severity.name,
            "actions": [a.to_dict() for a in self.actions],
            "enabled": self.enabled,
            "category": self.category,
            "is_system": self.is_system,
            "created_at": self.created_at,
            "updated_at": self.updated_at
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Rule":
        """从字典创建实例"""
        conditions = [Condition.from_dict(c) for c in data.get("conditions", [])]
        actions = [Action.from_dict(a) for a in data.get("actions", [])]
        severity = Severity[data.get("severity", Severity.WARNING.name)]

        return cls(
            name=data["name"],
            description=data.get("description", ""),
            conditions=conditions,
            severity=severity,
            actions=actions,
            enabled=data.get("enabled", True),
            category=data.get("category", "自定义"),
            is_system=data.get("is_system", False),
            created_at=data.get("created_at"),
            updated_at=data.get("updated_at")
        )


@dataclass
class RuleGroup:
    """规则组

    用于组织和管理多个规则。

    Attributes:
        name: 组名
        description: 描述
        rules: 规则列表
    """
    name: str
    description: str = ""
    rules: List[Rule] = field(default_factory=list)

    def add_rule(self, rule: Rule) -> None:
        """添加规则"""
        self.rules.append(rule)

    def remove_rule(self, rule_name: str) -> bool:
        """移除规则"""
        self.rules = [r for r in self.rules if r.name != rule_name]
        return True

    def get_rule(self, rule_name: str) -> Optional[Rule]:
        """获取规则"""
        for rule in self.rules:
            if rule.name == rule_name:
                return rule
        return None

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "name": self.name,
            "description": self.description,
            "rules": [r.to_dict() for r in self.rules]
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RuleGroup":
        """从字典创建实例"""
        rules = [Rule.from_dict(r) for r in data.get("rules", [])]
        return cls(
            name=data["name"],
            description=data.get("description", ""),
            rules=rules
        )
