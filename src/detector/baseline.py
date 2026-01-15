# -*- coding: utf-8 -*-
"""基线学习器

用于学习正常日志模式的基线数据。
"""

import json
from collections import defaultdict, Counter
from datetime import datetime, time
from pathlib import Path
from typing import List, Dict, Any, Optional

from ..models.log_event import LogEvent
from ..agent.app_logger import get_logger


class BaselineData:
    """基线数据模型

    存储从正常事件中学习到的统计特征。
    """

    def __init__(self):
        """初始化基线数据"""
        # 事件ID频率统计
        self.event_id_counts: Counter = Counter()
        self.total_events: int = 0

        # 事件来源频率统计
        self.source_counts: Counter = Counter()

        # 每小时事件分布 (0-23)
        self.hourly_distribution: Dict[int, int] = defaultdict(int)

        # 事件级别分布
        self.level_distribution: Counter = Counter()

        # 用户活动统计
        self.user_activity: Counter = Counter()

        # 计算机名称统计
        self.computer_counts: Counter = Counter()

        # 通道分布
        self.channel_counts: Counter = Counter()

        # 学习时间
        self.learned_at: Optional[datetime] = None
        self.learning_period_days: float = 0.0

    def add_event(self, event: LogEvent) -> None:
        """添加事件到基线数据

        Args:
            event: 日志事件
        """
        self.total_events += 1
        self.event_id_counts[event.event_id] += 1
        self.source_counts[event.source] += 1
        self.level_distribution[event.level] += 1

        if event.timestamp:
            self.hourly_distribution[event.timestamp.hour] += 1

        if event.user:
            self.user_activity[event.user] += 1

        if event.computer:
            self.computer_counts[event.computer] += 1

        if event.channel:
            self.channel_counts[event.channel] += 1

    def finalize(self, start_time: datetime, end_time: datetime) -> None:
        """完成基线学习

        Args:
            start_time: 学习开始时间
            end_time: 学习结束时间
        """
        self.learned_at = datetime.now()
        period = end_time - start_time
        self.learning_period_days = period.total_seconds() / 86400

    def get_event_id_frequency(self, event_id: int) -> float:
        """获取事件ID频率

        Args:
            event_id: 事件ID

        Returns:
            频率 (0-1之间)
        """
        if self.total_events == 0:
            return 0.0
        return self.event_id_counts.get(event_id, 0) / self.total_events

    def get_hourly_frequency(self, hour: int) -> float:
        """获取小时频率

        Args:
            hour: 小时 (0-23)

        Returns:
            频率 (0-1之间)
        """
        if self.total_events == 0:
            return 0.0
        return self.hourly_distribution.get(hour, 0) / self.total_events

    def get_source_frequency(self, source: str) -> float:
        """获取来源频率

        Args:
            source: 事件来源

        Returns:
            频率 (0-1之间)
        """
        if self.total_events == 0:
            return 0.0
        return self.source_counts.get(source, 0) / self.total_events

    def is_rare_event_id(self, event_id: int, threshold: float = 0.01) -> bool:
        """判断事件ID是否罕见

        Args:
            event_id: 事件ID
            threshold: 罕见阈值

        Returns:
            是否罕见
        """
        freq = self.get_event_id_frequency(event_id)
        return freq < threshold

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "event_id_counts": dict(self.event_id_counts),
            "total_events": self.total_events,
            "source_counts": dict(self.source_counts),
            "hourly_distribution": self.hourly_distribution,
            "level_distribution": dict(self.level_distribution),
            "user_activity": dict(self.user_activity),
            "computer_counts": dict(self.computer_counts),
            "channel_counts": dict(self.channel_counts),
            "learned_at": self.learned_at.isoformat() if self.learned_at else None,
            "learning_period_days": self.learning_period_days
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BaselineData":
        """从字典创建实例"""
        baseline = cls()
        baseline.event_id_counts = Counter(data.get("event_id_counts", {}))
        baseline.total_events = data.get("total_events", 0)
        baseline.source_counts = Counter(data.get("source_counts", {}))
        baseline.hourly_distribution = data.get("hourly_distribution", {})
        baseline.level_distribution = Counter(data.get("level_distribution", {}))
        baseline.user_activity = Counter(data.get("user_activity", {}))
        baseline.computer_counts = Counter(data.get("computer_counts", {}))
        baseline.channel_counts = Counter(data.get("channel_counts", {}))

        learned_at = data.get("learned_at")
        if learned_at:
            baseline.learned_at = datetime.fromisoformat(learned_at)
        baseline.learning_period_days = data.get("learning_period_days", 0.0)

        return baseline


class BaselineLearner:
    """基线学习器

    从正常日志事件中学习基线模式。
    """

    def __init__(self):
        """初始化基线学习器"""
        self.baseline: Optional[BaselineData] = None
        self._logger = get_logger()

    def learn(self, events: List[LogEvent]) -> BaselineData:
        """学习基线

        Args:
            events: 正常事件列表

        Returns:
            学习到的基线数据
        """
        if not events:
            raise ValueError("事件列表不能为空")

        self.baseline = BaselineData()

        start_time = None
        end_time = None

        for event in events:
            self.baseline.add_event(event)

            if event.timestamp:
                if start_time is None or event.timestamp < start_time:
                    start_time = event.timestamp
                if end_time is None or event.timestamp > end_time:
                    end_time = event.timestamp

        if start_time and end_time:
            self.baseline.finalize(start_time, end_time)

        self._logger.info(
            f"基线学习完成: {self.baseline.total_events} 个事件, "
            f"{len(self.baseline.event_id_counts)} 个不同事件ID",
            "BaselineLearner"
        )

        return self.baseline

    def save(self, path: Path) -> bool:
        """保存基线数据

        Args:
            path: 保存路径

        Returns:
            是否保存成功
        """
        if self.baseline is None:
            self._logger.warning("没有可保存的基线数据", "BaselineLearner")
            return False

        try:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(self.baseline.to_dict(), f, ensure_ascii=False, indent=2)

            self._logger.info(f"基线数据已保存到 {path}", "BaselineLearner")
            return True

        except Exception as e:
            self._logger.error(f"保存基线数据失败: {e}", "BaselineLearner", exc=e)
            return False

    def load(self, path: Path) -> bool:
        """加载基线数据

        Args:
            path: 加载路径

        Returns:
            是否加载成功
        """
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            self.baseline = BaselineData.from_dict(data)

            self._logger.info(
                f"基线数据已从 {path} 加载: {self.baseline.total_events} 个事件",
                "BaselineLearner"
            )
            return True

        except Exception as e:
            self._logger.error(f"加载基线数据失败: {e}", "BaselineLearner", exc=e)
            return False

    def get_baseline(self) -> Optional[BaselineData]:
        """获取当前基线数据

        Returns:
            基线数据，如果未学习则返回None
        """
        return self.baseline

    def is_ready(self) -> bool:
        """检查基线是否已准备好

        Returns:
            是否有可用的基线数据
        """
        return self.baseline is not None and self.baseline.total_events > 0
