# -*- coding: utf-8 -*-
"""日志源处理器插件模块

提供可扩展的日志源处理器插件架构。
每个日志源（Application、System、Security、Setup）都有独立的处理器实现。
"""

from .base_handler import SourceHandler, HandlerResult
from .registry import SourceHandlerRegistry, get_registry, reset_registry
from .application_handler import ApplicationHandler
from .system_handler import SystemHandler
from .security_handler import SecurityHandler
from .setup_handler import SetupHandler

__all__ = [
    "SourceHandler",
    "HandlerResult",
    "SourceHandlerRegistry",
    "get_registry",
    "reset_registry",
    "ApplicationHandler",
    "SystemHandler",
    "SecurityHandler",
    "SetupHandler",
]
