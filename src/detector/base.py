# -*- coding: utf-8 -*-
"""异常检测器基类

定义异常检测器的抽象接口。
"""

from abc import ABC, abstractmethod
from typing import List, Optional

from ..models.log_event import LogEvent
from ..models.agent_models import AnomalyResult


class AnomalyDetector(ABC):
    """异常检测器抽象基类

    定义异常检测器的通用接口。
    """

    def __init__(self, threshold: float = 0.7):
        """初始化检测器

        Args:
            threshold: 异常判定阈值 (0-1之间)
        """
        self.threshold = threshold
        self._is_trained = False

    @abstractmethod
    def detect(self, event: LogEvent) -> AnomalyResult:
        """检测单个事件是否异常

        Args:
            event: 要检测的日志事件

        Returns:
            异常检测结果
        """
        pass

    @abstractmethod
    def detect_batch(self, events: List[LogEvent]) -> List[AnomalyResult]:
        """批量检测事件

        Args:
            events: 要检测的事件列表

        Returns:
            异常检测结果列表
        """
        pass

    @abstractmethod
    def learn_baseline(self, events: List[LogEvent]) -> None:
        """学习正常基线

        Args:
            events: 用于学习基线的正常事件列表
        """
        pass

    @property
    def is_trained(self) -> bool:
        """检测器是否已训练"""
        return self._is_trained

    def set_threshold(self, threshold: float) -> None:
        """设置异常判定阈值

        Args:
            threshold: 新的阈值 (0-1之间)

        Raises:
            ValueError: 如果阈值不在有效范围内
        """
        if not 0 <= threshold <= 1:
            raise ValueError("阈值必须在0-1之间")
        self.threshold = threshold

    def reset(self) -> None:
        """重置检测器状态"""
        self._is_trained = False
