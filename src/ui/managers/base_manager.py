# -*- coding: utf-8 -*-
"""管理器基类

定义所有管理器的公共接口。
"""

from typing import Optional, Dict, Any
from pathlib import Path

from PyQt5.QtCore import QObject, pyqtSignal

from ...agent.app_logger import get_logger


class BaseManager(QObject):
    """管理器基类

    所有管理器的公共基类，定义公共接口和生命周期管理。
    """

    # 通用信号
    error_occurred = pyqtSignal(str)  # 错误发生
    status_changed = pyqtSignal(str, str)  # 状态变化 (状态, 描述)

    def __init__(self, name: str):
        """初始化管理器

        Args:
            name: 管理器名称（用于日志）
        """
        super().__init__()
        self._name = name
        self._logger = get_logger()
        self._initialized = False
        self._enabled = True

    @property
    def name(self) -> str:
        """获取管理器名称"""
        return self._name

    @property
    def is_initialized(self) -> bool:
        """是否已初始化"""
        return self._initialized

    @property
    def is_enabled(self) -> bool:
        """是否已启用"""
        return self._enabled

    def initialize(self) -> bool:
        """初始化管理器

        Returns:
            是否初始化成功
        """
        if self._initialized:
            self._logger.warning(f"{self._name} 已初始化", self._name)
            return True

        try:
            if self._on_initialize():
                self._initialized = True
                self._logger.info(f"{self._name} 初始化完成", self._name)
                return True
            return False
        except Exception as e:
            self._logger.error(f"{self._name} 初始化失败: {e}", self._name, exc=e)
            self.error_occurred.emit(f"{self._name} 初始化失败: {e}")
            return False

    def shutdown(self) -> bool:
        """关闭管理器

        Returns:
            是否关闭成功
        """
        if not self._initialized:
            return True

        try:
            if self._on_shutdown():
                self._initialized = False
                self._logger.info(f"{self._name} 已关闭", self._name)
                return True
            return False
        except Exception as e:
            self._logger.error(f"{self._name} 关闭失败: {e}", self._name, exc=e)
            return False

    def enable(self) -> None:
        """启用管理器"""
        self._enabled = True
        self._logger.debug(f"{self._name} 已启用", self._name)

    def disable(self) -> None:
        """禁用管理器"""
        self._enabled = False
        self._logger.debug(f"{self._name} 已禁用", self._name)

    def get_status(self) -> Dict[str, Any]:
        """获取管理器状态

        Returns:
            状态信息字典
        """
        return {
            "name": self._name,
            "initialized": self._initialized,
            "enabled": self._enabled,
        }

    def reset(self) -> None:
        """重置管理器状态"""
        self.shutdown()
        self._enabled = True
        self._logger.debug(f"{self._name} 已重置", self._name)

    # 子类实现的抽象方法

    def _on_initialize(self) -> bool:
        """初始化实现（子类实现）

        Returns:
            是否成功
        """
        return True

    def _on_shutdown(self) -> bool:
        """关闭实现（子类实现）

        Returns:
            是否成功
        """
        return True
