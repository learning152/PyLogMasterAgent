# -*- coding: utf-8 -*-
"""用户界面模块

提供PyQt5界面组件：
- AgentMainWindow: 主窗口
- Dashboard: 监控仪表盘
- ConfigDialog: 配置对话框
- StatefulDialog: 支持状态持久化的对话框基类
- AIModelManagerWidget: AI 模型管理器界面
"""

from .main_window import AgentMainWindow
from .dashboard import Dashboard
from .config_dialog import ConfigDialog
from .stateful_dialog import StatefulDialog
from .ai_model_manager import (
    AIModelManagerWidget,
    AIModelListWidget,
    AIModelDetailWidget,
    AIModelEditDialog,
    ConnectionTestThread,
)

__all__ = [
    "AgentMainWindow",
    "Dashboard",
    "ConfigDialog",
    "StatefulDialog",
    "AIModelManagerWidget",
    "AIModelListWidget",
    "AIModelDetailWidget",
    "AIModelEditDialog",
    "ConnectionTestThread",
]
