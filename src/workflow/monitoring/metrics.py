"""
监控指标定义

本模块定义监控系统的核心数据结构，包括：
- MetricValue: 单个指标值
- SystemMetrics: 系统指标集合

作者: PyLogMaster Agent
创建时间: 2026-01-05
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List
import copy


@dataclass
class MetricValue:
    """指标值

    表示单个监控指标的值、单位和时间戳。

    Attributes:
        name: 指标名称
        value: 指标值
        unit: 指标单位（如 %、MB、events/s 等）
        timestamp: 指标采集时间
        tags: 指标标签（用于分组和过滤）
    """

    name: str
    value: float
    unit: str
    timestamp: datetime = field(default_factory=datetime.now)
    tags: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        """转换为字典"""
        return {
            "name": self.name,
            "value": self.value,
            "unit": self.unit,
            "timestamp": self.timestamp.isoformat(),
            "tags": self.tags,
        }

    def __str__(self) -> str:
        """字符串表示"""
        return f"{self.name}={self.value}{self.unit} @ {self.timestamp.strftime('%H:%M:%S')}"


@dataclass
class SystemMetrics:
    """系统指标

    包含工作流监控的所有关键指标，分为四类：
    1. 工作流指标：采集和分析进度
    2. 性能指标：处理速率和时间
    3. 资源指标：系统资源使用
    4. 状态指标：运行状态

    Attributes:
        events_collected: 已采集事件数
        events_analyzed: 已分析事件数
        batches_processed: 已处理批次数
        collection_rate: 采集速率 (events/s)
        analysis_rate: 分析速率 (events/s)
        avg_analysis_time: 平均分析时间 (ms)
        cpu_usage: CPU 使用率 (%)
        memory_usage: 内存使用 (MB)
        disk_usage: 磁盘使用 (MB)
        active_threads: 活跃线程数
        queue_size: 队列大小
        error_count: 错误计数
        timestamp: 指标采集时间
    """

    # 工作流指标
    events_collected: int = 0  # 已采集事件数
    events_analyzed: int = 0  # 已分析事件数
    batches_processed: int = 0  # 已处理批次数

    # 性能指标
    collection_rate: float = 0.0  # 采集速率 (events/s)
    analysis_rate: float = 0.0  # 分析速率 (events/s)
    avg_analysis_time: float = 0.0  # 平均分析时间 (ms)

    # 资源指标
    cpu_usage: float = 0.0  # CPU 使用率 (%)
    memory_usage: float = 0.0  # 内存使用 (MB)
    disk_usage: float = 0.0  # 磁盘使用 (MB)

    # 状态指标
    active_threads: int = 0  # 活跃线程数
    queue_size: int = 0  # 队列大小
    error_count: int = 0  # 错误计数

    timestamp: datetime = field(default_factory=datetime.now)

    def copy(self) -> "SystemMetrics":
        """创建副本"""
        return copy.deepcopy(self)

    def to_dict(self) -> Dict:
        """转换为字典"""
        return {
            "workflow": {
                "events_collected": self.events_collected,
                "events_analyzed": self.events_analyzed,
                "batches_processed": self.batches_processed,
            },
            "performance": {
                "collection_rate": self.collection_rate,
                "analysis_rate": self.analysis_rate,
                "avg_analysis_time": self.avg_analysis_time,
            },
            "resources": {
                "cpu_usage": self.cpu_usage,
                "memory_usage": self.memory_usage,
                "disk_usage": self.disk_usage,
            },
            "status": {
                "active_threads": self.active_threads,
                "queue_size": self.queue_size,
                "error_count": self.error_count,
            },
            "timestamp": self.timestamp.isoformat(),
        }

    def get_metric_values(self) -> List[MetricValue]:
        """获取所有指标值列表"""
        metrics = []

        # 工作流指标
        metrics.append(
            MetricValue("events_collected", float(self.events_collected), "count")
        )
        metrics.append(
            MetricValue("events_analyzed", float(self.events_analyzed), "count")
        )
        metrics.append(
            MetricValue("batches_processed", float(self.batches_processed), "count")
        )

        # 性能指标
        metrics.append(
            MetricValue("collection_rate", self.collection_rate, "events/s")
        )
        metrics.append(MetricValue("analysis_rate", self.analysis_rate, "events/s"))
        metrics.append(
            MetricValue("avg_analysis_time", self.avg_analysis_time, "ms")
        )

        # 资源指标
        metrics.append(MetricValue("cpu_usage", self.cpu_usage, "%"))
        metrics.append(MetricValue("memory_usage", self.memory_usage, "MB"))
        metrics.append(MetricValue("disk_usage", self.disk_usage, "MB"))

        # 状态指标
        metrics.append(
            MetricValue("active_threads", float(self.active_threads), "count")
        )
        metrics.append(MetricValue("queue_size", float(self.queue_size), "count"))
        metrics.append(MetricValue("error_count", float(self.error_count), "count"))

        return metrics

    def __str__(self) -> str:
        """字符串表示（摘要）"""
        return (
            f"SystemMetrics @ {self.timestamp.strftime('%H:%M:%S')}:\n"
            f"  Workflow: {self.events_collected} collected, "
            f"{self.events_analyzed} analyzed, {self.batches_processed} batches\n"
            f"  Performance: {self.collection_rate:.1f} ev/s, "
            f"{self.analysis_rate:.1f} ev/s, {self.avg_analysis_time:.1f}ms avg\n"
            f"  Resources: CPU {self.cpu_usage:.1f}%, "
            f"MEM {self.memory_usage:.1f}MB, DISK {self.disk_usage:.1f}MB\n"
            f"  Status: {self.active_threads} threads, "
            f"{self.queue_size} queued, {self.error_count} errors"
        )
