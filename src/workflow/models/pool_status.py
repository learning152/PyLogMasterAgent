# -*- coding: utf-8 -*-
"""缓存池状态数据模型

定义批次缓存池的状态数据结构。
"""

from dataclasses import dataclass, field
from typing import Any, Dict


@dataclass
class PoolStatus:
    """缓存池状态

    表示批次缓存池的当前状态，用于监控和调试。

    Attributes:
        capacity: 缓存池容量（最大批次数）
        current_size: 当前批次数
        total_batches_put: 总放入批次数
        total_batches_got: 总取出批次数
        is_empty: 池是否为空
        is_full: 池是否已满
    """
    capacity: int = 10
    current_size: int = 0
    total_batches_put: int = 0
    total_batches_got: int = 0

    def __post_init__(self):
        """验证数据有效性"""
        if self.capacity <= 0:
            raise ValueError("capacity 必须为正整数")
        if self.current_size < 0:
            raise ValueError("current_size 不能为负数")
        if self.total_batches_put < 0:
            raise ValueError("total_batches_put 不能为负数")
        if self.total_batches_got < 0:
            raise ValueError("total_batches_got 不能为负数")

    @property
    def available_slots(self) -> int:
        """获取可用槽位数"""
        return max(0, self.capacity - self.current_size)

    @property
    def is_empty(self) -> bool:
        """池是否为空"""
        return self.current_size == 0

    @property
    def is_full(self) -> bool:
        """池是否已满"""
        return self.current_size >= self.capacity

    @property
    def utilization_rate(self) -> float:
        """获取利用率（0.0 - 1.0）"""
        if self.capacity == 0:
            return 0.0
        return min(1.0, self.current_size / self.capacity)

    @property
    def utilization_percent(self) -> int:
        """获取利用率百分比（0 - 100）"""
        return int(self.utilization_rate * 100)

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式

        Returns:
            包含所有字段的字典
        """
        return {
            "capacity": self.capacity,
            "current_size": self.current_size,
            "available_slots": self.available_slots,
            "total_batches_put": self.total_batches_put,
            "total_batches_got": self.total_batches_got,
            "is_empty": self.is_empty,
            "is_full": self.is_full,
            "utilization_rate": round(self.utilization_rate, 2),
            "utilization_percent": self.utilization_percent,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PoolStatus":
        """从字典创建 PoolStatus 实例

        Args:
            data: 包含状态数据的字典

        Returns:
            PoolStatus 实例
        """
        return cls(
            capacity=data.get("capacity", 10),
            current_size=data.get("current_size", 0),
            total_batches_put=data.get("total_batches_put", 0),
            total_batches_got=data.get("total_batches_got", 0),
        )

    @classmethod
    def create(cls, capacity: int) -> "PoolStatus":
        """创建新的缓存池状态

        Args:
            capacity: 缓存池容量

        Returns:
            PoolStatus 实例
        """
        return cls(capacity=capacity)

    def __str__(self) -> str:
        """返回状态的字符串表示"""
        return (
            f"PoolStatus(size={self.current_size}/{self.capacity}, "
            f"available={self.available_slots}, "
            f"utilization={self.utilization_percent}%, "
            f"put={self.total_batches_put}, "
            f"got={self.total_batches_got})"
        )


# 导出所有公共类
__all__ = [
    "PoolStatus",
]
