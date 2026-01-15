# -*- coding: utf-8 -*-
"""统计异常检测器

基于统计学方法的异常检测，使用Z-Score和时间模式分析。
"""

import math
from typing import List, Optional

from .base import AnomalyDetector
from .baseline import BaselineLearner, BaselineData
from ..models.log_event import LogEvent
from ..models.agent_models import AnomalyResult
from ..agent.app_logger import get_logger


class StatisticalAnomalyDetector(AnomalyDetector):
    """统计异常检测器

    使用Z-Score和时间模式进行异常检测。
    """

    # Z-Score阈值配置
    DEFAULT_Z_THRESHOLD = 3.0  # 标准差阈值

    def __init__(self, threshold: float = 0.7, z_threshold: float = DEFAULT_Z_THRESHOLD):
        """初始化统计异常检测器

        Args:
            threshold: 异常判定阈值 (0-1之间)
            z_threshold: Z-Score标准差阈值
        """
        super().__init__(threshold)
        self.z_threshold = z_threshold
        self.baseline_learner = BaselineLearner()
        self._logger = get_logger()

        # 统计数据
        self._event_id_mean: float = 0.0
        self._event_id_std: float = 0.0
        self._hourly_mean: float = 0.0
        self._hourly_std: float = 0.0

    def learn_baseline(self, events: List[LogEvent]) -> None:
        """学习正常基线

        Args:
            events: 用于学习基线的正常事件列表
        """
        if not events:
            raise ValueError("事件列表不能为空")

        # 学习基线数据
        self.baseline_learner.learn(events)
        baseline = self.baseline_learner.get_baseline()

        if baseline:
            # 计算事件ID频率的统计值
            freqs = [
                baseline.get_event_id_frequency(eid)
                for eid in baseline.event_id_counts.keys()
            ]
            if freqs:
                self._event_id_mean = sum(freqs) / len(freqs)
                variance = sum((f - self._event_id_mean) ** 2 for f in freqs) / len(freqs)
                self._event_id_std = math.sqrt(variance)

            # 计算小时分布的统计值
            hourly_vals = list(baseline.hourly_distribution.values())
            if hourly_vals:
                self._hourly_mean = sum(hourly_vals) / len(hourly_vals)
                variance = sum((h - self._hourly_mean) ** 2 for h in hourly_vals) / len(hourly_vals)
                self._hourly_std = math.sqrt(variance)

        self._is_trained = True
        self._logger.info(
            f"统计异常检测器训练完成: {len(events)} 个事件, "
            f"阈值={self.threshold}, Z阈值={self.z_threshold}",
            "StatisticalAnomalyDetector"
        )

    def detect(self, event: LogEvent) -> AnomalyResult:
        """检测单个事件是否异常

        Args:
            event: 要检测的日志事件

        Returns:
            异常检测结果
        """
        if not self._is_trained:
            return AnomalyResult(
                score=0.0,
                reasons=["检测器未训练"],
                is_anomaly=False,
                threshold=self.threshold
            )

        baseline = self.baseline_learner.get_baseline()
        if not baseline:
            return AnomalyResult(
                score=0.0,
                reasons=["无基线数据"],
                is_anomaly=False,
                threshold=self.threshold
            )

        reasons = []
        score = 0.0

        # 检查1: 罕见事件ID
        event_id_freq = baseline.get_event_id_frequency(event.event_id)
        if baseline.is_rare_event_id(event.event_id):
            rarity_score = 1.0 - event_id_freq * 100  # 放大罕见程度
            rarity_score = min(rarity_score, 1.0)
            score = max(score, rarity_score * 0.4)
            reasons.append(f"罕见事件ID: {event.event_id} (频率: {event_id_freq:.4f})")

        # 检查2: 事件ID频率Z-Score异常
        if self._event_id_std > 0:
            z_score = abs(event_id_freq - self._event_id_mean) / self._event_id_std
            if z_score > self.z_threshold:
                anomaly_score = min((z_score - self.z_threshold) / 3, 1.0) * 0.3
                score = max(score, anomaly_score)
                reasons.append(f"事件ID频率异常: Z-Score={z_score:.2f}")

        # 检查3: 异常时间模式
        if event.timestamp:
            hour = event.timestamp.hour
            hour_freq = baseline.get_hourly_frequency(hour)
            if self._hourly_std > 0:
                # 简化的时间异常检测
                if hour_freq < 0.01:  # 该时段很少活动
                    time_anomaly = 0.2
                    score = max(score, time_anomaly)
                    reasons.append(f"异常时间模式: {hour}:00 (频率: {hour_freq:.4f})")

        # 检查4: 罕见事件来源
        source_freq = baseline.get_source_frequency(event.source)
        if source_freq < 0.001:
            source_anomaly = 0.15
            score = max(score, source_anomaly)
            reasons.append(f"罕见事件来源: {event.source}")

        # 检查5: 错误级别异常
        if event.level in ("错误", "Error", "严重", "Critical"):
            error_anomaly = 0.1
            score = max(score, error_anomaly)
            reasons.append(f"错误级别事件: {event.level}")

        is_anomaly = score >= self.threshold

        return AnomalyResult(
            score=round(score, 4),
            reasons=reasons if reasons else ["正常模式"],
            is_anomaly=is_anomaly,
            threshold=self.threshold,
            metadata={
                "event_id": event.event_id,
                "event_id_frequency": event_id_freq,
                "source": event.source,
                "source_frequency": source_freq,
                "level": event.level
            }
        )

    def detect_batch(self, events: List[LogEvent]) -> List[AnomalyResult]:
        """批量检测事件

        Args:
            events: 要检测的事件列表

        Returns:
            异常检测结果列表
        """
        return [self.detect(event) for event in events]

    def set_z_threshold(self, z_threshold: float) -> None:
        """设置Z-Score阈值

        Args:
            z_threshold: 新的Z-Score阈值

        Raises:
            ValueError: 如果阈值不在有效范围内
        """
        if z_threshold <= 0:
            raise ValueError("Z-Score阈值必须大于0")
        self.z_threshold = z_threshold
        self._logger.info(f"Z-Score阈值已设置为 {z_threshold}", "StatisticalAnomalyDetector")

    def get_baseline_stats(self) -> Optional[dict]:
        """获取基线统计信息

        Returns:
            统计信息字典
        """
        baseline = self.baseline_learner.get_baseline()
        if not baseline:
            return None

        return {
            "total_events": baseline.total_events,
            "unique_event_ids": len(baseline.event_id_counts),
            "unique_sources": len(baseline.source_counts),
            "event_id_mean_freq": self._event_id_mean,
            "event_id_std_freq": self._event_id_std,
            "learning_period_days": baseline.learning_period_days
        }

    def reset(self) -> None:
        """重置检测器状态"""
        super().reset()
        self.baseline_learner = BaselineLearner()
        self._event_id_mean = 0.0
        self._event_id_std = 0.0
        self._hourly_mean = 0.0
        self._hourly_std = 0.0
        self._logger.info("统计异常检测器已重置", "StatisticalAnomalyDetector")
