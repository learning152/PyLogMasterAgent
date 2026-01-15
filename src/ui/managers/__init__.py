# -*- coding: utf-8 -*-
"""UI管理器模块

将MainWindow的职责拆分到独立的管理器类中，提高代码的可维护性和可测试性。
"""

from .base_manager import BaseManager
from .monitoring_manager import MonitoringManager
from .event_handler import EventHandler
from .menu_controller import MenuController

__all__ = [
    "BaseManager",
    "MonitoringManager",
    "EventHandler",
    "MenuController",
]
