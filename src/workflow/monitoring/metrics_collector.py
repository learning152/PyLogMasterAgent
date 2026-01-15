"""
监控指标收集器

本模块实现指标收集器，负责：
1. 收集系统资源指标（CPU、内存、磁盘）
2. 收集工作流指标（事件数、批次数）
3. 计算性能指标（速率、平均时间）
4. 提供指标历史查询
5. 通过 PyQt5 信号实时推送指标更新

作者: PyLogMaster Agent
创建时间: 2026-01-05
"""

from pathlib import Path
from datetime import datetime
from typing import Dict, List, Callable, Optional
import threading
import time

from PyQt5.QtCore import QObject, pyqtSignal

try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False

from .metrics import SystemMetrics, MetricValue

from src.agent.app_logger import log_ui_action, log_ui_error


class MetricsCollector(QObject):
    """监控指标收集器

    负责收集和管理所有监控指标，提供实时更新和历史查询功能。

    功能:
        - 自动收集系统资源指标（CPU、内存、磁盘）
        - 接收工作流指标更新
        - 计算性能指标（速率、平均时间）
        - 通过信号推送指标更新
        - 保存指标历史记录

    信号:
        metrics_updated: 指标整体更新
        metric_changed: 单个指标变更
    """

    # 信号定义
    metrics_updated = pyqtSignal(object)  # SystemMetrics
    metric_changed = pyqtSignal(str, float, str)  # name, value, unit

    def __init__(self, parent=None):
        """初始化收集器

        Args:
            parent: 父 QObject
        """
        super().__init__(parent)

        # 当前指标
        self._metrics = SystemMetrics()

        # 自定义收集器注册表
        self._collectors: Dict[str, Callable[[], float]] = {}

        # 历史记录
        self._history: List[SystemMetrics] = []
        self._max_history = 1000

        # 线程安全锁
        self._lock = threading.Lock()

        # 时间记录（用于计算速率）
        self._last_collection_time: Optional[float] = None
        self._last_events_collected = 0
        self._last_events_analyzed = 0

        # 累积分析时间（用于计算平均值）
        self._total_analysis_time = 0.0
        self._analysis_count = 0

        # 注册默认收集器
        self._register_default_collectors()

    def _register_default_collectors(self) -> None:
        """注册默认指标收集器"""
        self.register_collector("cpu_usage", self._collect_cpu_usage)
        self.register_collector("memory_usage", self._collect_memory_usage)
        self.register_collector("disk_usage", self._collect_disk_usage)
        self.register_collector("active_threads", self._collect_active_threads)

    def register_collector(self, name: str, func: Callable[[], float]) -> None:
        """注册自定义指标收集器

        Args:
            name: 指标名称
            func: 收集函数，返回指标值
        """
        self._collectors[name] = func

    def unregister_collector(self, name: str) -> None:
        """取消注册收集器

        Args:
            name: 指标名称
        """
        if name in self._collectors:
            del self._collectors[name]

    # ==================== 系统资源收集 ====================

    def _collect_cpu_usage(self) -> float:
        """收集 CPU 使用率"""
        if not PSUTIL_AVAILABLE:
            return 0.0
        try:
            return psutil.cpu_percent(interval=0.1)
        except Exception as e:
            log_ui_error("MetricsCollector", "收集 CPU 使用率", str(e))
            return 0.0

    def _collect_memory_usage(self) -> float:
        """收集内存使用量（MB）"""
        if not PSUTIL_AVAILABLE:
            return 0.0
        try:
            process = psutil.Process()
            return process.memory_info().rss / 1024 / 1024  # 转换为 MB
        except Exception as e:
            log_ui_error("MetricsCollector", "收集内存使用量", str(e))
            return 0.0

    def _collect_disk_usage(self) -> float:
        """收集磁盘使用量（MB）"""
        try:
            # 统计 data 目录大小
            data_dir = Path("data")
            if data_dir.exists():
                total_size = sum(
                    f.stat().st_size for f in data_dir.rglob("*") if f.is_file()
                )
                return total_size / 1024 / 1024  # 转换为 MB
            return 0.0
        except Exception as e:
            log_ui_error("MetricsCollector", "收集磁盘使用量", str(e))
            return 0.0

    def _collect_active_threads(self) -> float:
        """收集活跃线程数"""
        if not PSUTIL_AVAILABLE:
            return 0.0
        try:
            process = psutil.Process()
            return float(process.num_threads())
        except Exception as e:
            log_ui_error("MetricsCollector", "收集活跃线程数", str(e))
            return 0.0

    # ==================== 指标收集 ====================

    def _collect_system_metrics(self) -> None:
        """收集系统资源指标"""
        for name, collector in self._collectors.items():
            try:
                value = collector()
                self.update_metric(name, value)
            except Exception as e:
                log_ui_error("MetricsCollector", f"收集指标 {name}", str(e))

    def _calculate_performance_metrics(self) -> None:
        """计算性能指标（速率、平均时间）"""
        current_time = time.time()

        # 首次收集，仅记录时间
        if self._last_collection_time is None:
            self._last_collection_time = current_time
            self._last_events_collected = self._metrics.events_collected
            self._last_events_analyzed = self._metrics.events_analyzed
            return

        # 计算时间间隔
        elapsed = current_time - self._last_collection_time
        if elapsed <= 0:
            return

        # 计算采集速率
        collected_diff = (
            self._metrics.events_collected - self._last_events_collected
        )
        self._metrics.collection_rate = collected_diff / elapsed if elapsed > 0 else 0.0

        # 计算分析速率
        analyzed_diff = self._metrics.events_analyzed - self._last_events_analyzed
        self._metrics.analysis_rate = analyzed_diff / elapsed if elapsed > 0 else 0.0

        # 计算平均分析时间
        if self._analysis_count > 0:
            self._metrics.avg_analysis_time = (
                self._total_analysis_time / self._analysis_count
            )

        # 更新记录
        self._last_collection_time = current_time
        self._last_events_collected = self._metrics.events_collected
        self._last_events_analyzed = self._metrics.events_analyzed

    # ==================== 公共接口 ====================

    def collect(self) -> SystemMetrics:
        """收集所有指标

        执行完整的指标收集流程：
        1. 收集系统资源指标
        2. 计算性能指标
        3. 保存历史记录
        4. 发射更新信号

        Returns:
            当前指标副本
        """
        with self._lock:
            # 收集系统资源指标
            self._collect_system_metrics()

            # 计算性能指标
            self._calculate_performance_metrics()

            # 更新时间戳
            self._metrics.timestamp = datetime.now()

            # 保存历史
            self._history.append(self._metrics.copy())
            if len(self._history) > self._max_history:
                self._history.pop(0)

            # 发射信号
            self.metrics_updated.emit(self._metrics.copy())

            return self._metrics.copy()

    def update_metric(
        self, name: str, value: float, unit: str = "", emit_signal: bool = True
    ) -> None:
        """更新单个指标

        Args:
            name: 指标名称
            value: 指标值
            unit: 指标单位
            emit_signal: 是否发射变更信号
        """
        with self._lock:
            if hasattr(self._metrics, name):
                setattr(self._metrics, name, value)
                if emit_signal:
                    self.metric_changed.emit(name, value, unit)

    def increment_events_collected(self, count: int = 1) -> None:
        """增加已采集事件数

        Args:
            count: 增加数量
        """
        with self._lock:
            self._metrics.events_collected += count
            self.metric_changed.emit(
                "events_collected", float(self._metrics.events_collected), "count"
            )

    def increment_events_analyzed(self, count: int = 1) -> None:
        """增加已分析事件数

        Args:
            count: 增加数量
        """
        with self._lock:
            self._metrics.events_analyzed += count
            self.metric_changed.emit(
                "events_analyzed", float(self._metrics.events_analyzed), "count"
            )

    def increment_batches_processed(self, count: int = 1) -> None:
        """增加已处理批次数

        Args:
            count: 增加数量
        """
        with self._lock:
            self._metrics.batches_processed += count
            self.metric_changed.emit(
                "batches_processed", float(self._metrics.batches_processed), "count"
            )

    def record_analysis_time(self, duration_ms: float) -> None:
        """记录分析耗时（用于计算平均值）

        Args:
            duration_ms: 分析耗时（毫秒）
        """
        with self._lock:
            self._total_analysis_time += duration_ms
            self._analysis_count += 1

    def update_queue_size(self, size: int) -> None:
        """更新队列大小

        Args:
            size: 队列大小
        """
        with self._lock:
            self._metrics.queue_size = size
            self.metric_changed.emit("queue_size", float(size), "count")

    def increment_error_count(self, count: int = 1) -> None:
        """增加错误计数

        Args:
            count: 增加数量
        """
        with self._lock:
            self._metrics.error_count += count
            self.metric_changed.emit(
                "error_count", float(self._metrics.error_count), "count"
            )

    def get_metrics(self) -> SystemMetrics:
        """获取当前指标

        Returns:
            当前指标副本
        """
        with self._lock:
            return self._metrics.copy()

    def get_history(self, limit: int = 100) -> List[SystemMetrics]:
        """获取历史指标

        Args:
            limit: 返回记录数限制

        Returns:
            历史指标列表（最新的 limit 条）
        """
        with self._lock:
            return self._history[-limit:] if limit > 0 else self._history.copy()

    def reset(self) -> None:
        """重置所有指标"""
        with self._lock:
            self._metrics = SystemMetrics()
            self._history.clear()
            self._last_collection_time = None
            self._last_events_collected = 0
            self._last_events_analyzed = 0
            self._total_analysis_time = 0.0
            self._analysis_count = 0

            log_ui_action("MetricsCollector", "重置指标", {})
