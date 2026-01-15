# -*- coding: utf-8 -*-
"""日志采集器基础类

定义日志采集器的抽象接口。
"""

from typing import List, Optional
from enum import Enum, auto


class CollectorStatus(Enum):
    """采集器状态枚举"""
    STOPPED = auto()      # 已停止
    STARTING = auto()     # 启动中
    RUNNING = auto()      # 运行中
    STOPPING = auto()     # 停止中
    ERROR = auto()        # 错误状态


class CollectorError(Exception):
    """采集器异常"""
    pass


class LogCollector:
    """日志采集器抽象基类

    定义所有日志采集器必须实现的接口。
    注意：不使用ABC以避免与QThread的元类冲突。
    """

    def __init__(self, name: str):
        """初始化采集器

        Args:
            name: 采集器名称
        """
        self.name = name
        self._status = CollectorStatus.STOPPED
        self._error_message: Optional[str] = None

    @property
    def status(self) -> CollectorStatus:
        """获取采集器状态"""
        return self._status

    @property
    def is_running(self) -> bool:
        """是否正在运行"""
        return self._status == CollectorStatus.RUNNING

    @property
    def error_message(self) -> Optional[str]:
        """获取错误消息"""
        return self._error_message

    def start(self) -> bool:
        """启动采集器

        Returns:
            是否启动成功
        """
        raise NotImplementedError("子类必须实现start方法")

    def stop(self) -> bool:
        """停止采集器

        Returns:
            是否停止成功
        """
        raise NotImplementedError("子类必须实现stop方法")

    def collect(self) -> List:
        """执行一次采集

        Returns:
            采集到的数据列表
        """
        raise NotImplementedError("子类必须实现collect方法")

    def _set_status(self, status: CollectorStatus, error: Optional[str] = None) -> None:
        """设置状态

        Args:
            status: 新状态
            error: 错误消息（如果有）
        """
        self._status = status
        self._error_message = error
