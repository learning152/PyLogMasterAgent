# -*- coding: utf-8 -*-
"""批量存储模块

提供批量存储分析结果的功能。
"""

from .result_batch_storage import (
    FlushTrigger,
    StorageStats,
    ResultBatchStorage,
)

__all__ = [
    "FlushTrigger",
    "StorageStats",
    "ResultBatchStorage",
]
