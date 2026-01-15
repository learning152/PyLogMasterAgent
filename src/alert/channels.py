# -*- coding: utf-8 -*-
"""告警通道

定义各种告警通知方式的实现。
"""

from abc import ABC, abstractmethod
from typing import List, Optional, Callable, Dict, Any
from dataclasses import dataclass
from datetime import datetime

from ..models.alert import Alert, AlertChannel as AlertChannelEnum
from ..agent.app_logger import get_logger


@dataclass
class ChannelResult:
    """通道发送结果"""
    success: bool
    channel: AlertChannelEnum
    error: str = ""
    sent_at: Optional[datetime] = None

    def __post_init__(self):
        if self.sent_at is None:
            self.sent_at = datetime.now()


class AlertChannelBase(ABC):
    """告警通道抽象基类"""

    def __init__(self):
        self._logger = get_logger()
        self._enabled = True

    @abstractmethod
    def send(self, alert: Alert) -> ChannelResult:
        """发送告警"""
        pass

    def is_enabled(self) -> bool:
        return self._enabled

    def enable(self) -> None:
        self._enabled = True

    def disable(self) -> None:
        self._enabled = False

    def get_name(self) -> str:
        return self.__class__.__name__


class LogChannel(AlertChannelBase):
    """日志通道"""

    def send(self, alert: Alert) -> ChannelResult:
        try:
            message = f"告警: [{alert.severity.display_name}] {alert.title} - {alert.description}"

            if alert.severity.name == "CRITICAL":
                self._logger.critical(message, "LogChannel")
            elif alert.severity.name == "HIGH":
                self._logger.error(message, "LogChannel")
            else:
                self._logger.warning(message, "LogChannel")

            return ChannelResult(success=True, channel=AlertChannelEnum.LOG)

        except Exception as e:
            self._logger.error(f"日志通道发送失败: {e}", "LogChannel", exc=e)
            return ChannelResult(
                success=False,
                channel=AlertChannelEnum.LOG,
                error=str(e)
            )


class DesktopNotificationChannel(AlertChannelBase):
    """桌面通知通道

    使用 QSystemTrayIcon.showMessage() 实现跨平台桌面通知。
    需要设置 tray_icon 实例才能显示通知。
    """

    def __init__(self):
        super().__init__()
        self._tray_icon = None  # QSystemTrayIcon 实例
        self._sent_alerts: List[Alert] = []  # 保留用于调试

    def set_tray_icon(self, tray_icon) -> None:
        """设置托盘图标实例

        Args:
            tray_icon: QSystemTrayIcon 实例
        """
        self._tray_icon = tray_icon
        self._logger.debug("托盘图标已设置", "DesktopNotificationChannel")

    def send(self, alert: Alert) -> ChannelResult:
        try:
            if not self._enabled:
                return ChannelResult(
                    success=False,
                    channel=AlertChannelEnum.DESKTOP,
                    error="通道已禁用"
                )

            # 记录告警（用于调试）
            self._sent_alerts.append(alert)

            # 如果有托盘图标，显示系统通知
            if self._tray_icon and hasattr(self._tray_icon, 'showMessage'):
                self._tray_icon.showMessage(
                    f"[{alert.severity.display_name}] {alert.title}",
                    alert.description,
                    msecs=5000  # 显示5秒
                )
                self._logger.info(f"[桌面通知] {alert.title}: {alert.description}", "DesktopNotificationChannel")
            else:
                # 没有托盘图标时，仅记录日志
                self._logger.warning(
                    f"桌面通知未显示（无托盘图标）: {alert.title}",
                    "DesktopNotificationChannel"
                )

            return ChannelResult(success=True, channel=AlertChannelEnum.DESKTOP)

        except Exception as e:
            self._logger.error(f"桌面通知发送失败: {e}", "DesktopNotificationChannel", exc=e)
            return ChannelResult(
                success=False,
                channel=AlertChannelEnum.DESKTOP,
                error=str(e)
            )

    def get_sent_alerts(self) -> List[Alert]:
        """获取已发送的告警列表（用于调试）"""
        return self._sent_alerts.copy()

    def clear(self) -> None:
        """清除告警历史"""
        self._sent_alerts.clear()


class MockDesktopChannel(DesktopNotificationChannel):
    """模拟桌面通知通道（保留用于兼容性，实际使用 DesktopNotificationChannel）"""

    def __init__(self):
        super().__init__()


class MockTrayIconChannel(AlertChannelBase):
    """模拟托盘图标通道"""

    def __init__(self):
        super().__init__()
        self._alert_count = 0
        self._last_alert: Optional[Alert] = None

    def send(self, alert: Alert) -> ChannelResult:
        try:
            if not self._enabled:
                return ChannelResult(
                    success=False,
                    channel=AlertChannelEnum.TRAY_ICON,
                    error="通道已禁用"
                )

            self._alert_count += 1
            self._last_alert = alert
            self._logger.info(f"[托盘图标] 活跃告警: {self._alert_count}", "MockTrayIconChannel")
            return ChannelResult(success=True, channel=AlertChannelEnum.TRAY_ICON)

        except Exception as e:
            return ChannelResult(
                success=False,
                channel=AlertChannelEnum.TRAY_ICON,
                error=str(e)
            )

    def get_alert_count(self) -> int:
        return self._alert_count

    def reset_count(self) -> None:
        self._alert_count = 0
        self._last_alert = None


class MockEmailChannel(AlertChannelBase):
    """模拟邮件通知通道"""

    def __init__(self, smtp_server: str = "", smtp_port: int = 25):
        super().__init__()
        self.smtp_server = smtp_server
        self.smtp_port = smtp_port
        self._recipients: List[str] = []
        self._sent_emails: List[dict] = []

    def set_recipients(self, recipients: List[str]) -> None:
        self._recipients = recipients

    def send(self, alert: Alert) -> ChannelResult:
        try:
            if not self._enabled:
                return ChannelResult(
                    success=False,
                    channel=AlertChannelEnum.EMAIL,
                    error="通道已禁用"
                )

            if not self._recipients:
                return ChannelResult(
                    success=False,
                    channel=AlertChannelEnum.EMAIL,
                    error="未配置收件人"
                )

            self._sent_emails.append({
                "to": self._recipients.copy(),
                "subject": f"[{alert.severity.display_name}] {alert.title}",
                "body": alert.description,
                "sent_at": datetime.now()
            })

            return ChannelResult(success=True, channel=AlertChannelEnum.EMAIL)

        except Exception as e:
            return ChannelResult(
                success=False,
                channel=AlertChannelEnum.EMAIL,
                error=str(e)
            )

    def get_sent_emails(self) -> List[dict]:
        return self._sent_emails.copy()

    def clear(self) -> None:
        self._sent_emails.clear()


class CallbackChannel(AlertChannelBase):
    """回调通道"""

    def __init__(self, callback: Optional[Callable[[Alert], None]] = None):
        super().__init__()
        self._callback = callback
        self._call_count = 0

    def set_callback(self, callback: Callable[[Alert], None]) -> None:
        self._callback = callback

    def send(self, alert: Alert) -> ChannelResult:
        try:
            if not self._enabled:
                return ChannelResult(
                    success=False,
                    channel=AlertChannelEnum.WEBHOOK,
                    error="通道已禁用"
                )

            if self._callback is None:
                return ChannelResult(
                    success=False,
                    channel=AlertChannelEnum.WEBHOOK,
                    error="未设置回调函数"
                )

            self._callback(alert)
            self._call_count += 1
            return ChannelResult(success=True, channel=AlertChannelEnum.WEBHOOK)

        except Exception as e:
            return ChannelResult(
                success=False,
                channel=AlertChannelEnum.WEBHOOK,
                error=str(e)
            )

    def get_call_count(self) -> int:
        return self._call_count


class ChannelManager:
    """通道管理器

    管理所有告警通道的注册、配置和发送。
    支持从配置文件加载通道配置。
    """

    # 通道名称到枚举的映射
    CHANNEL_NAME_MAP: Dict[str, AlertChannelEnum] = {
        "log": AlertChannelEnum.LOG,
        "desktop": AlertChannelEnum.DESKTOP,
        "tray_icon": AlertChannelEnum.TRAY_ICON,
        "email": AlertChannelEnum.EMAIL,
        "sms": AlertChannelEnum.SMS,
        "webhook": AlertChannelEnum.WEBHOOK,
    }

    def __init__(self):
        self._channels: Dict[AlertChannelEnum, AlertChannelBase] = {}
        self._logger = get_logger()
        self._register_default_channels()

    def _register_default_channels(self) -> None:
        """注册默认通道"""
        self._channels[AlertChannelEnum.LOG] = LogChannel()
        self._channels[AlertChannelEnum.DESKTOP] = DesktopNotificationChannel()
        self._channels[AlertChannelEnum.TRAY_ICON] = MockTrayIconChannel()
        self._channels[AlertChannelEnum.EMAIL] = MockEmailChannel()

    def load_config(self, config: Dict[str, Any]) -> None:
        """从配置加载通道设置

        Args:
            config: 告警配置字典，格式:
                {
                    "enabled": bool,
                    "channels": ["desktop", "tray_icon", ...],
                    "suppression_enabled": bool,
                    ...
                }
        """
        if not config:
            return

        # 首先禁用所有通道
        for channel in self._channels.values():
            channel.disable()

        # 根据配置启用指定通道
        enabled_channels = config.get("channels", [])
        for channel_name in enabled_channels:
            channel_type = self.CHANNEL_NAME_MAP.get(channel_name.lower())
            if channel_type:
                self.enable_channel(channel_type)
                self._logger.debug(f"从配置启用通道: {channel_name}", "ChannelManager")

        # 配置邮件收件人
        if "email_recipients" in config:
            email_channel = self.get_channel(AlertChannelEnum.EMAIL)
            if email_channel and hasattr(email_channel, "set_recipients"):
                email_channel.set_recipients(config["email_recipients"])

        # 配置Webhook
        if "webhook_url" in config:
            webhook_channel = self.get_channel(AlertChannelEnum.WEBHOOK)
            if webhook_channel and hasattr(webhook_channel, "set_url"):
                webhook_channel.set_url(config["webhook_url"])

        self._logger.info(
            f"通道配置加载完成，启用的通道: {enabled_channels}",
            "ChannelManager"
        )

    def get_enabled_channels(self) -> List[AlertChannelEnum]:
        """获取所有已启用的通道

        Returns:
            已启用的通道枚举列表
        """
        return [
            ct for ct, channel in self._channels.items()
            if channel.is_enabled()
        ]

    def get_enabled_channel_names(self) -> List[str]:
        """获取所有已启用通道的名称

        Returns:
            已启用通道名称列表
        """
        return [
            channel.get_name()
            for channel in self._channels.values()
            if channel.is_enabled()
        ]

    def register_channel(
        self,
        channel_type: AlertChannelEnum,
        channel: AlertChannelBase
    ) -> None:
        """注册通道（支持外部插件）

        Args:
            channel_type: 通道类型枚举
            channel: 通道实例
        """
        self._channels[channel_type] = channel
        self._logger.info(
            f"注册外部通道: {channel.get_name()}",
            "ChannelManager"
        )

    def unregister_channel(self, channel_type: AlertChannelEnum) -> bool:
        """注销通道

        Args:
            channel_type: 通道类型枚举

        Returns:
            是否成功注销
        """
        if channel_type in self._channels:
            channel = self._channels[channel_type]
            self._logger.info(
                f"注销通道: {channel.get_name()}",
                "ChannelManager"
            )
            del self._channels[channel_type]
            return True
        return False

    def get_channel(self, channel_type: AlertChannelEnum) -> Optional[AlertChannelBase]:
        """获取通道实例

        Args:
            channel_type: 通道类型枚举

        Returns:
            通道实例，未找到返回None
        """
        return self._channels.get(channel_type)

    def get_all_channels(self) -> Dict[AlertChannelEnum, AlertChannelBase]:
        """获取所有已注册的通道

        Returns:
            {通道类型: 通道实例}字典
        """
        return self._channels.copy()

    def send_to_channel(
        self,
        alert: Alert,
        channel_type: AlertChannelEnum
    ) -> ChannelResult:
        """发送告警到指定通道

        Args:
            alert: 告警对象
            channel_type: 通道类型枚举

        Returns:
            发送结果
        """
        channel = self.get_channel(channel_type)
        if channel is None:
            return ChannelResult(
                success=False,
                channel=channel_type,
                error="通道未注册"
            )
        if not channel.is_enabled():
            return ChannelResult(
                success=False,
                channel=channel_type,
                error="通道未启用"
            )
        return channel.send(alert)

    def send_to_channels(
        self,
        alert: Alert,
        channel_types: Optional[List[AlertChannelEnum]] = None
    ) -> List[ChannelResult]:
        """发送告警到多个通道

        Args:
            alert: 告警对象
            channel_types: 通道类型列表，None表示发送到所有已启用通道

        Returns:
            发送结果列表
        """
        if channel_types is None:
            channel_types = self.get_enabled_channels()
        return [self.send_to_channel(alert, ct) for ct in channel_types]

    def send_to_enabled_channels(self, alert: Alert) -> List[ChannelResult]:
        """发送告警到所有已启用的通道

        Args:
            alert: 告警对象

        Returns:
            发送结果列表
        """
        return self.send_to_channels(alert, None)

    def enable_channel(self, channel_type: AlertChannelEnum) -> bool:
        """启用通道

        Args:
            channel_type: 通道类型枚举

        Returns:
            是否成功
        """
        channel = self.get_channel(channel_type)
        if channel:
            channel.enable()
            self._logger.debug(f"启用通道: {channel_type.name}", "ChannelManager")
            return True
        return False

    def disable_channel(self, channel_type: AlertChannelEnum) -> bool:
        """禁用通道

        Args:
            channel_type: 通道类型枚举

        Returns:
            是否成功
        """
        channel = self.get_channel(channel_type)
        if channel:
            channel.disable()
            self._logger.debug(f"禁用通道: {channel_type.name}", "ChannelManager")
            return True
        return False

    def is_channel_enabled(self, channel_type: AlertChannelEnum) -> bool:
        """检查通道是否启用

        Args:
            channel_type: 通道类型枚举

        Returns:
            是否启用
        """
        channel = self.get_channel(channel_type)
        return channel.is_enabled() if channel else False

    def get_channel_stats(self) -> Dict[str, Dict[str, Any]]:
        """获取所有通道的统计信息

        Returns:
            {通道名称: 统计信息}字典
        """
        stats = {}
        for ct, channel in self._channels.items():
            channel_stats = {
                "name": channel.get_name(),
                "enabled": channel.is_enabled(),
            }
            # 添加通道特定的统计信息
            if hasattr(channel, "get_stats"):
                channel_stats.update(channel.get_stats())
            stats[ct.name] = channel_stats
        return stats

    def set_tray_icon(self, tray_icon) -> None:
        """设置托盘图标到桌面通知通道

        让桌面通知通道能够使用系统托盘显示通知。

        Args:
            tray_icon: QSystemTrayIcon 实例
        """
        desktop_channel = self.get_channel(AlertChannelEnum.DESKTOP)
        if desktop_channel and hasattr(desktop_channel, 'set_tray_icon'):
            desktop_channel.set_tray_icon(tray_icon)
            self._logger.info("托盘图标已设置到桌面通知通道", "ChannelManager")

    def get_desktop_channel(self) -> Optional["DesktopNotificationChannel"]:
        """获取桌面通知通道

        Returns:
            桌面通知通道实例，不存在返回 None
        """
        return self.get_channel(AlertChannelEnum.DESKTOP)

    @classmethod
    def channel_name_to_enum(cls, name: str) -> Optional[AlertChannelEnum]:
        """将通道名称转换为枚举

        Args:
            name: 通道名称

        Returns:
            通道枚举，未找到返回None
        """
        return cls.CHANNEL_NAME_MAP.get(name.lower())
