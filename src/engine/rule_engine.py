# -*- coding: utf-8 -*-
"""规则引擎

核心规则引擎，负责加载规则并评估事件。
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Callable

# YAML是可选依赖
try:
    import yaml
    YAML_AVAILABLE = True
except ImportError:
    YAML_AVAILABLE = False

from ..models.rule import Rule, Condition, Action, Operator, RuleGroup
from ..models.log_event import LogEvent
from ..models.agent_models import Severity
from ..repository.rule_repository import RuleRepository
from ..agent.app_logger import get_logger
from .evaluator import ConditionEvaluator


class RuleEvaluationResult:
    """规则评估结果

    Attributes:
        matched: 是否有规则匹配
        triggered_rules: 触发的规则列表
        actions: 要执行的动作列表
        evaluation_time: 评估耗时（毫秒）
    """

    def __init__(
        self,
        matched: bool = False,
        triggered_rules: List[Rule] = None,
        actions: List[Action] = None,
        evaluation_time: float = 0.0
    ):
        self.matched = matched
        self.triggered_rules = triggered_rules or []
        self.actions = actions or []
        self.evaluation_time = evaluation_time

    def add_triggered_rule(self, rule: Rule) -> None:
        """添加触发的规则"""
        self.triggered_rules.append(rule)
        self.matched = True
        self.actions.extend(rule.actions)


class RuleEngine:
    """规则引擎

    负责加载规则并评估事件是否触发规则。

    Attributes:
        rules: 加载的规则列表
        evaluator: 条件评估器
        repository: 规则仓库
    """

    def __init__(self, db_path: Path):
        """初始化规则引擎

        Args:
            db_path: 数据库路径
        """
        self.rules: Dict[str, Rule] = {}
        self.rule_groups: Dict[str, RuleGroup] = {}
        self.evaluator = ConditionEvaluator()
        self.repository = RuleRepository(db_path)
        self._logger = get_logger()
        self._event_callbacks: List[Callable[[Rule, LogEvent], None]] = []

        # 加载数据库中的规则
        self._load_rules_from_db()

        # 加载默认的日志级别告警规则（如果不存在）
        self._ensure_default_rules()

        self._logger.info(f"规则引擎初始化完成，加载 {len(self.rules)} 条规则", "RuleEngine")

    def _load_rules_from_db(self) -> None:
        """从数据库加载规则"""
        try:
            loaded_rules = self.repository.load_rules(enabled_only=False)
            for rule in loaded_rules:
                self.rules[rule.name] = rule

                # 按分类组织
                if rule.category not in self.rule_groups:
                    self.rule_groups[rule.category] = RuleGroup(
                        name=rule.category,
                        description=f"{rule.category}规则组"
                    )
                self.rule_groups[rule.category].add_rule(rule)

        except Exception as e:
            self._logger.error(f"从数据库加载规则失败: {e}", "RuleEngine", exc=e)

    def _ensure_default_rules(self) -> None:
        """确保默认的日志级别告警规则已加载

        如果默认规则不存在，则自动添加到数据库和内存中。
        """
        try:
            from .default_rules import get_default_log_level_rules

            default_rules = get_default_log_level_rules()
            added_count = 0

            for rule in default_rules:
                # 只添加不存在的规则
                if rule.name not in self.rules:
                    # 保存到数据库
                    try:
                        self.repository.save_rule(rule)
                    except Exception as e:
                        self._logger.warning(f"保存默认规则到数据库失败: {e}", "RuleEngine")

                    # 添加到内存
                    self.rules[rule.name] = rule

                    # 添加到分组
                    if rule.category not in self.rule_groups:
                        self.rule_groups[rule.category] = RuleGroup(
                            name=rule.category,
                            description=f"{rule.category}规则组"
                        )
                    self.rule_groups[rule.category].add_rule(rule)

                    added_count += 1

            if added_count > 0:
                self._logger.info(f"添加 {added_count} 条默认日志级别告警规则", "RuleEngine")

        except Exception as e:
            self._logger.error(f"加载默认规则失败: {e}", "RuleEngine", exc=e)

    def evaluate(self, event: LogEvent) -> RuleEvaluationResult:
        """评估事件

        Args:
            event: 要评估的日志事件

        Returns:
            评估结果
        """
        import time
        start_time = time.time()

        result = RuleEvaluationResult()
        context = {}

        # 清理窗口计数器
        self.evaluator.cleanup_windows()

        # 遍历所有启用的规则
        for rule in self.rules.values():
            if not rule.enabled:
                continue

            try:
                if self.evaluator.evaluate_conditions(rule.conditions, event, context):
                    result.add_triggered_rule(rule)
                    self._logger.debug(
                        f"规则触发: {rule.name} - {rule.description}",
                        "RuleEngine"
                    )

                    # 调用回调
                    for callback in self._event_callbacks:
                        try:
                            callback(rule, event)
                        except Exception:
                            pass

            except Exception as e:
                self._logger.error(
                    f"评估规则 {rule.name} 时出错: {e}",
                    "RuleEngine",
                    exc=e
                )

        result.evaluation_time = (time.time() - start_time) * 1000

        return result

    def evaluate_batch(self, events: List[LogEvent]) -> List[RuleEvaluationResult]:
        """批量评估事件

        Args:
            events: 要评估的事件列表

        Returns:
            评估结果列表（每个事件一个结果）
        """
        results = []
        context = {}

        # 清理窗口计数器
        self.evaluator.cleanup_windows()

        for event in events:
            result = RuleEvaluationResult()
            matched = False

            # 遍历所有启用的规则
            for rule in self.rules.values():
                if not rule.enabled:
                    continue

                try:
                    if self.evaluator.evaluate_conditions(rule.conditions, event, context):
                        result.add_triggered_rule(rule)
                        matched = True
                        self._logger.debug(
                            f"规则触发: {rule.name} - {rule.description}",
                            "RuleEngine"
                        )

                        # 调用回调（触发告警）
                        for callback in self._event_callbacks:
                            try:
                                callback(rule, event)
                            except Exception as e:
                                self._logger.debug(f"回调执行失败: {e}", "RuleEngine")

                except Exception as e:
                    self._logger.error(
                        f"评估规则 {rule.name} 时出错: {e}",
                        "RuleEngine",
                        exc=e
                    )

            result.matched = matched
            results.append(result)

        return results

    def add_rule(self, rule: Rule) -> bool:
        """添加规则

        Args:
            rule: 要添加的规则

        Returns:
            是否添加成功
        """
        if rule.name in self.rules:
            self._logger.warning(f"规则 {rule.name} 已存在", "RuleEngine")
            return False

        try:
            # 保存到数据库
            self.repository.save_rule(rule)

            # 添加到内存
            self.rules[rule.name] = rule

            # 添加到分组
            if rule.category not in self.rule_groups:
                self.rule_groups[rule.category] = RuleGroup(name=rule.category)
            self.rule_groups[rule.category].add_rule(rule)

            self._logger.info(f"添加规则: {rule.name}", "RuleEngine")
            return True

        except Exception as e:
            self._logger.error(f"添加规则失败: {e}", "RuleEngine", exc=e)
            return False

    def remove_rule(self, rule_name: str) -> bool:
        """移除规则

        Args:
            rule_name: 规则名称

        Returns:
            是否移除成功
        """
        if rule_name not in self.rules:
            return False

        try:
            # 从数据库删除
            self.repository.delete_rule(rule_name)

            # 从分组移除
            rule = self.rules[rule_name]
            if rule.category in self.rule_groups:
                self.rule_groups[rule.category].remove_rule(rule_name)

            # 从内存移除
            del self.rules[rule_name]

            self._logger.info(f"移除规则: {rule_name}", "RuleEngine")
            return True

        except Exception as e:
            self._logger.error(f"移除规则失败: {e}", "RuleEngine", exc=e)
            return False

    def update_rule(self, rule: Rule) -> bool:
        """更新规则

        Args:
            rule: 更新后的规则

        Returns:
            是否更新成功
        """
        if rule.name not in self.rules:
            return self.add_rule(rule)

        try:
            rule.updated_at = datetime.now().isoformat()
            self.repository.save_rule(rule)
            self.rules[rule.name] = rule

            self._logger.info(f"更新规则: {rule.name}", "RuleEngine")
            return True

        except Exception as e:
            self._logger.error(f"更新规则失败: {e}", "RuleEngine", exc=e)
            return False

    def toggle_rule(self, rule_name: str, enabled: bool) -> bool:
        """切换规则状态

        Args:
            rule_name: 规则名称
            enabled: 是否启用

        Returns:
            是否切换成功
        """
        if rule_name not in self.rules:
            return False

        try:
            self.repository.toggle_rule(rule_name, enabled)
            self.rules[rule_name].enabled = enabled

            self._logger.info(
                f"规则 {rule_name} {'启用' if enabled else '禁用'}",
                "RuleEngine"
            )
            return True

        except Exception as e:
            self._logger.error(f"切换规则状态失败: {e}", "RuleEngine", exc=e)
            return False

    def get_rule(self, rule_name: str) -> Optional[Rule]:
        """获取规则

        Args:
            rule_name: 规则名称

        Returns:
            规则对象或None
        """
        return self.rules.get(rule_name)

    def get_all_rules(self, enabled_only: bool = False) -> List[Rule]:
        """获取所有规则

        Args:
            enabled_only: 是否只返回启用的规则

        Returns:
            规则列表
        """
        if enabled_only:
            return [r for r in self.rules.values() if r.enabled]
        return list(self.rules.values())

    def get_rules_by_category(self, category: str) -> List[Rule]:
        """按分类获取规则

        Args:
            category: 规则分类

        Returns:
            规则列表
        """
        return [
            r for r in self.rules.values()
            if r.category == category
        ]

    def get_categories(self) -> List[str]:
        """获取所有规则分类

        Returns:
            分类列表
        """
        return list(self.rule_groups.keys())

    def load_rules_from_yaml(self, yaml_path: Path) -> int:
        """从YAML文件加载规则

        Args:
            yaml_path: YAML文件路径

        Returns:
            加载的规则数量
        """
        if not YAML_AVAILABLE:
            self._logger.error("YAML模块不可用，请安装pyyaml", "RuleEngine")
            return 0

        try:
            with open(yaml_path, 'r', encoding='utf-8') as f:
                data = yaml.safe_load(f)

            count = 0
            for rule_data in data.get("rules", []):
                rule = Rule.from_dict(rule_data)
                if self.add_rule(rule):
                    count += 1

            self._logger.info(f"从YAML加载 {count} 条规则", "RuleEngine")
            return count

        except Exception as e:
            self._logger.error(f"从YAML加载规则失败: {e}", "RuleEngine", exc=e)
            return 0

    def save_rules_to_yaml(self, yaml_path: Path) -> bool:
        """保存规则到YAML文件

        Args:
            yaml_path: YAML文件路径

        Returns:
            是否保存成功
        """
        if not YAML_AVAILABLE:
            self._logger.error("YAML模块不可用，请安装pyyaml", "RuleEngine")
            return False

        try:
            data = {
                "version": "1.0",
                "rules": [r.to_dict() for r in self.rules.values()]
            }

            with open(yaml_path, 'w', encoding='utf-8') as f:
                yaml.dump(data, f, allow_unicode=True, default_flow_style=False)

            self._logger.info(f"保存 {len(self.rules)} 条规则到YAML", "RuleEngine")
            return True

        except Exception as e:
            self._logger.error(f"保存规则到YAML失败: {e}", "RuleEngine", exc=e)
            return False

    def load_rules_from_json(self, json_path: Path) -> int:
        """从JSON文件加载规则

        Args:
            json_path: JSON文件路径

        Returns:
            加载的规则数量
        """
        try:
            with open(json_path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            count = 0
            for rule_data in data.get("rules", []):
                rule = Rule.from_dict(rule_data)
                if self.add_rule(rule):
                    count += 1

            self._logger.info(f"从JSON加载 {count} 条规则", "RuleEngine")
            return count

        except Exception as e:
            self._logger.error(f"从JSON加载规则失败: {e}", "RuleEngine", exc=e)
            return 0

    def save_rules_to_json(self, json_path: Path) -> bool:
        """保存规则到JSON文件

        Args:
            json_path: JSON文件路径

        Returns:
            是否保存成功
        """
        try:
            data = {
                "version": "1.0",
                "rules": [r.to_dict() for r in self.rules.values()]
            }

            with open(json_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

            self._logger.info(f"保存 {len(self.rules)} 条规则到JSON", "RuleEngine")
            return True

        except Exception as e:
            self._logger.error(f"保存规则到JSON失败: {e}", "RuleEngine", exc=e)
            return False

    def import_rules(self, rules: List[Rule], overwrite: bool = False) -> int:
        """批量导入规则

        Args:
            rules: 规则列表
            overwrite: 是否覆盖已存在的规则

        Returns:
            导入的规则数量
        """
        return self.repository.import_rules(rules, overwrite)

    def get_stats(self) -> Dict[str, Any]:
        """获取规则引擎统计

        Returns:
            统计信息字典
        """
        stats = {
            "total_rules": len(self.rules),
            "enabled_rules": sum(1 for r in self.rules.values() if r.enabled),
            "disabled_rules": sum(1 for r in self.rules.values() if not r.enabled),
            "categories": len(self.rule_groups),
            "category_breakdown": {
                cat: len(self.rule_groups[cat].rules)
                for cat in self.rule_groups
            },
            "severity_breakdown": {},
            "counter_stats": self.evaluator.get_counter_stats()
        }

        # 按严重级别统计
        for rule in self.rules.values():
            severity = rule.severity.name
            stats["severity_breakdown"][severity] = \
                stats["severity_breakdown"].get(severity, 0) + 1

        return stats

    def add_event_callback(self, callback: Callable[[Rule, LogEvent], None]) -> None:
        """添加规则触发回调

        Args:
            callback: 回调函数，接收(rule, event)参数
        """
        self._event_callbacks.append(callback)

    def remove_event_callback(self, callback: Callable[[Rule, LogEvent], None]) -> None:
        """移除规则触发回调

        Args:
            callback: 要移除的回调函数
        """
        if callback in self._event_callbacks:
            self._event_callbacks.remove(callback)

    def clear_counters(self) -> None:
        """清除所有计数器"""
        self.evaluator.clear_counters()
        self._logger.info("清除所有计数器", "RuleEngine")

    def reload(self) -> None:
        """重新加载规则"""
        self._clear_and_load()
        self._logger.info("重新加载规则", "RuleEngine")

    def restore_default_rules(self) -> int:
        """恢复默认系统规则到出厂设置

        删除现有的所有系统规则，然后重新添加默认规则。
        自定义规则不受影响。

        Returns:
            恢复的规则数量
        """
        try:
            from .default_rules import get_default_log_level_rules

            default_rules = get_default_log_level_rules()
            count = self.repository.restore_default_rules(default_rules)

            # 重新加载规则到内存
            self._clear_and_load()

            self._logger.info(f"恢复出厂设置完成，恢复 {count} 条系统规则", "RuleEngine")
            return count

        except Exception as e:
            self._logger.error(f"恢复出厂设置失败: {e}", "RuleEngine", exc=e)
            return 0

    def _clear_and_load(self) -> None:
        """清除内存并从数据库重新加载规则"""
        self.rules.clear()
        self.rule_groups.clear()
        self.evaluator.clear_counters()
        self._load_rules_from_db()

    def get_system_rule_names(self) -> List[str]:
        """获取所有系统规则的名称列表

        Returns:
            系统规则名称列表
        """
        return [name for name, rule in self.rules.items() if rule.is_system]

    def get_custom_rule_names(self) -> List[str]:
        """获取所有自定义规则的名称列表

        Returns:
            自定义规则名称列表
        """
        return [name for name, rule in self.rules.items() if not rule.is_system]
