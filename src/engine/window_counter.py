# -*- coding: utf-8 -*-
"""时间窗口计数器

用于count_in_window条件的时间窗口计数。
"""

from collections import deque
from datetime import datetime
from typing import Dict, List


class WindowCounter:
    """时间窗口计数器

    用于跟踪指定时间窗口内的事件数量。
    使用deque自动清理过期事件。
    """

    def __init__(self, window_seconds: int = 60):
        """初始化窗口计数器

        Args:
            window_seconds: 时间窗口大小（秒）
        """
        self.window_seconds = window_seconds
        self._windows: Dict[str, deque] = {}

    def get_window(self, key: str) -> deque:
        """获取指定key的时间窗口

        Args:
            key: 窗口标识（通常是field_value的组合）

        Returns:
            存储时间戳的deque
        """
        if key not in self._windows:
            self._windows[key] = deque()
        return self._windows[key]

    def add_event(self, key: str, timestamp: datetime = None) -> None:
        """添加事件到窗口

        Args:
            key: 窗口标识
            timestamp: 事件时间戳，默认为当前时间
        """
        if timestamp is None:
            timestamp = datetime.now()

        window = self.get_window(key)
        window.append(timestamp)
        self._cleanup(window)

    def get_count(self, key: str, since: datetime = None) -> int:
        """获取指定key的计数

        Args:
            key: 窗口标识
            since: 起始时间，如果为None则使用window_seconds

        Returns:
            时间窗口内的事件数量
        """
        if key not in self._windows:
            return 0

        window = self._windows[key]
        self._cleanup(window)

        if since is not None:
            # 计算指定时间之后的事件数
            return sum(1 for ts in window if ts >= since)

        return len(window)

    def _cleanup(self, window: deque) -> None:
        """清理过期事件

        Args:
            window: 要清理的窗口
        """
        now = datetime.now()
        cutoff = now.timestamp() - self.window_seconds

        # 移除过期事件
        while window and window[0].timestamp() < cutoff:
            window.popleft()

    def cleanup_all(self) -> None:
        """清理所有窗口的过期事件"""
        for window in self._windows.values():
            self._cleanup(window)

    def clear(self, key: str = None) -> None:
        """清除窗口计数

        Args:
            key: 要清除的窗口标识，None表示清除所有
        """
        if key is None:
            self._windows.clear()
        elif key in self._windows:
            self._windows[key].clear()

    def get_all_keys(self) -> List[str]:
        """获取所有窗口标识

        Returns:
            所有窗口标识列表
        """
        return list(self._windows.keys())

    def get_total_count(self) -> int:
        """获取所有窗口的总事件数

        Returns:
            所有窗口的事件总数
        """
        self.cleanup_all()
        return sum(len(w) for w in self._windows.values())
