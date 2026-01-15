# -*- coding: utf-8 -*-
"""告警历史记录

用于告警去重和抑制。
"""

import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import List, Optional, Tuple, Dict

from ..models.alert import Alert, AlertChannel
from ..agent.app_logger import get_logger


@dataclass
class AlertRecord:
    """告警记录

    用于历史追踪和去重判断。
    """
    alert_id: str
    rule_name: str
    event_id: int
    severity: str
    timestamp: datetime
    signature: str

    @property
    def age_seconds(self) -> float:
        """获取记录年龄（秒）"""
        return (datetime.now() - self.timestamp).total_seconds()


class AlertHistory:
    """告警历史记录器

    记录最近的告警，用于去重和抑制。
    """

    # 默认配置
    DEFAULT_MAX_RECORDS = 1000
    DEFAULT_DUPLICATE_WINDOW = 300  # 5分钟内相同告警视为重复
    DEFAULT_SUPPRESSION_COUNT = 5   # 同一规则N次告警后开始抑制
    DEFAULT_SUPPRESSION_PERIOD = 3600  # 抑制持续时间（秒）

    def __init__(
        self,
        max_records: int = DEFAULT_MAX_RECORDS,
        duplicate_window: int = DEFAULT_DUPLICATE_WINDOW,
        suppression_count: int = DEFAULT_SUPPRESSION_COUNT,
        suppression_period: int = DEFAULT_SUPPRESSION_PERIOD
    ):
        """初始化告警历史记录器

        Args:
            max_records: 最大记录数
            duplicate_window: 重复判断时间窗口（秒）
            suppression_count: 触发抑制的告警次数
            suppression_period: 抑制持续时间（秒）
        """
        self.max_records = max_records
        self.duplicate_window = duplicate_window
        self.suppression_count = suppression_count
        self.suppression_period = suppression_period

        # 使用deque存储最近告警
        self._records: deque[AlertRecord] = deque(maxlen=max_records)
        self._suppressed_rules: Dict[str, float] = {}  # rule -> suppressed_until

        self._logger = get_logger()

    def _create_signature(self, alert: Alert) -> str:
        """创建告警签名

        用于判断告警是否重复。
        """
        return f"{alert.rule_name}:{alert.event_id}:{alert.severity.name}"

    def should_send(self, alert: Alert) -> bool:
        """判断是否应该发送告警

        Args:
            alert: 告警对象

        Returns:
            是否应该发送
        """
        signature = self._create_signature(alert)

        # 检查是否被抑制
        if self._is_suppressed(alert.rule_name):
            self._logger.debug(
                f"告警被抑制: {alert.rule_name}",
                "AlertHistory"
            )
            return False

        # 检查是否重复
        if self._is_duplicate(signature):
            self._logger.debug(
                f"告警重复（{self.duplicate_window}秒内）: {signature}",
                "AlertHistory"
            )
            return False

        # 记录告警
        self._add_record(alert)

        # 检查是否需要抑制
        self._check_suppression(alert.rule_name)

        return True

    def _is_suppressed(self, rule_name: str) -> bool:
        """检查规则是否被抑制"""
        if rule_name not in self._suppressed_rules:
            return False

        suppressed_until = self._suppressed_rules[rule_name]
        if time.time() < suppressed_until:
            return True

        # 抑制期已过，清除
        del self._suppressed_rules[rule_name]
        return False

    def _is_duplicate(self, signature: str) -> bool:
        """检查是否重复告警"""
        now = datetime.now()
        cutoff = now - timedelta(seconds=self.duplicate_window)

        # 查找时间窗口内的相同签名
        for record in reversed(self._records):
            if record.timestamp < cutoff:
                break
            if record.signature == signature:
                return True

        return False

    def _add_record(self, alert: Alert) -> None:
        """添加告警记录"""
        record = AlertRecord(
            alert_id=alert.id,
            rule_name=alert.rule_name,
            event_id=alert.event_id,
            severity=alert.severity.name,
            timestamp=datetime.now(),
            signature=self._create_signature(alert)
        )
        self._records.append(record)

    def _check_suppression(self, rule_name: str) -> None:
        """检查是否需要抑制该规则"""
        # 统计最近该规则的告警次数
        recent_count = 0
        cutoff = datetime.now() - timedelta(seconds=self.suppression_period)

        for record in reversed(self._records):
            if record.timestamp < cutoff:
                break
            if record.rule_name == rule_name:
                recent_count += 1

        # 超过阈值，启动抑制
        if recent_count >= self.suppression_count:
            suppress_until = time.time() + self.suppression_period
            self._suppressed_rules[rule_name] = suppress_until
            self._logger.warning(
                f"规则 {rule_name} 告警过于频繁，抑制 {self.suppression_period} 秒",
                "AlertHistory"
            )

    def get_recent_alerts(self, limit: int = 100) -> List[AlertRecord]:
        """获取最近的告警记录

        Args:
            limit: 返回数量限制

        Returns:
            告警记录列表
        """
        return list(self._records)[-limit:]

    def get_alert_count(self, rule_name: Optional[str] = None) -> int:
        """获取告警数量

        Args:
            rule_name: 规则名称，None表示统计所有

        Returns:
            告警数量
        """
        if rule_name is None:
            return len(self._records)

        return sum(1 for r in self._records if r.rule_name == rule_name)

    def get_rule_statistics(self) -> Dict[str, int]:
        """获取各规则的告警统计"""
        stats = {}
        for record in self._records:
            stats[record.rule_name] = stats.get(record.rule_name, 0) + 1
        return stats

    def clear(self) -> None:
        """清空历史记录"""
        self._records.clear()
        self._suppressed_rules.clear()
        self._logger.info("告警历史已清空", "AlertHistory")

    def get_suppressed_rules(self) -> List[Tuple[str, float]]:
        """获取被抑制的规则列表

        Returns:
            (规则名, 剩余抑制秒数) 列表
        """
        result = []
        now = time.time()

        for rule_name, suppressed_until in list(self._suppressed_rules.items()):
            if now < suppressed_until:
                remaining = suppressed_until - now
                result.append((rule_name, remaining))
            else:
                # 清理过期记录
                del self._suppressed_rules[rule_name]

        return result

    def unsuppress_rule(self, rule_name: str) -> bool:
        """解除规则抑制

        Args:
            rule_name: 规则名称

        Returns:
            是否成功解除
        """
        if rule_name in self._suppressed_rules:
            del self._suppressed_rules[rule_name]
            self._logger.info(f"解除规则抑制: {rule_name}", "AlertHistory")
            return True
        return False
