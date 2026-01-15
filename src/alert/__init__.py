"""告警管理模块"""

from .alert_manager import AlertManager
from .history import AlertHistory, AlertRecord
from .channels import (
    ChannelManager,
    ChannelResult,
    LogChannel,
    MockDesktopChannel,
    MockTrayIconChannel,
    MockEmailChannel,
    CallbackChannel
)

__all__ = [
    "AlertManager",
    "AlertHistory",
    "AlertRecord",
    "ChannelManager",
    "ChannelResult",
    "LogChannel",
    "MockDesktopChannel",
    "MockTrayIconChannel",
    "MockEmailChannel",
    "CallbackChannel"
]
