# -*- coding: utf-8 -*-
"""日志采集模块

导出所有采集器类。

Phase 04 变更：WindowsEventCollector 已被工作流节点替代。
"""

from .base import LogCollector, CollectorStatus, CollectorError

__all__ = [
    "LogCollector",
    "CollectorStatus",
    "CollectorError",
]
