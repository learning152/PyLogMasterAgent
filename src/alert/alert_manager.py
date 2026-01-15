# -*- coding: utf-8 -*-
"""告警管理器

负责告警的创建、发送、确认和解决。
"""

from datetime import datetime
from typing import List, Optional, Callable

from ..models.alert import Alert, AlertChannel, AlertStatistics, AlertSummary, AlertStatus
from ..models.agent_models import Severity
from .history import AlertHistory
from .channels import ChannelManager, ChannelResult
from ..agent.app_logger import get_logger


class AlertManager:
    """告警管理器

    负责管理告警的完整生命周期。
    """

    def __init__(
        self,
        history: Optional[AlertHistory] = None,
        channel_manager: Optional[ChannelManager] = None
    ):
        """初始化告警管理器

        Args:
            history: 告警历史记录器
            channel_manager: 通道管理器
        """
        self.history = history or AlertHistory()
        self.channel_manager = channel_manager or ChannelManager()
        self._logger = get_logger()

        # 活跃告警存储
        self._active_alerts: dict = {}  # alert_id -> Alert
        self._all_alerts: List[Alert] = []

    def send_alert(
        self,
        rule_name: str,
        severity: Severity,
        title: str,
        description: str,
        event_id: int,
        event_timestamp: datetime,
        channel: AlertChannel = AlertChannel.DESKTOP,
        metadata: dict = None
    ) -> Optional[Alert]:
        """发送告警

        Args:
            rule_name: 规则名称
            severity: 严重级别
            title: 告警标题
            description: 告警描述
            event_id: 事件ID
            event_timestamp: 事件时间戳
            channel: 告警通道
            metadata: 附加元数据

        Returns:
            发送的告警对象，如果被抑制则返回None
        """
        # 创建告警
        alert = Alert(
            id="",
            rule_name=rule_name,
            severity=severity,
            status=AlertStatus.ACTIVE,
            title=title,
            description=description,
            event_id=event_id,
            event_timestamp=event_timestamp,
            channel=channel,
            metadata=metadata or {}
        )

        # 检查是否应该发送
        if not self.history.should_send(alert):
            self._logger.debug(
                f"告警被抑制或重复: {rule_name}",
                "AlertManager"
            )
            return None

        # 存储告警
        self._active_alerts[alert.id] = alert
        self._all_alerts.append(alert)

        # 发送到通道
        result = self.channel_manager.send_to_channel(alert, channel)
        if result.success:
            alert.add_channel(channel)
            self._logger.info(
                f"告警已发送: [{severity.display_name}] {title}",
                "AlertManager"
            )
        else:
            self._logger.error(
                f"告警发送失败: {result.error}",
                "AlertManager"
            )

        return alert

    def acknowledge_alert(self, alert_id: str, by: str = "System") -> bool:
        """确认告警

        Args:
            alert_id: 告警ID
            by: 确认人

        Returns:
            是否成功
        """
        alert = self._active_alerts.get(alert_id)
        if not alert:
            self._logger.warning(f"告警不存在: {alert_id}", "AlertManager")
            return False

        if alert.status != AlertStatus.ACTIVE:
            self._logger.warning(
                f"告警状态不是活跃，无法确认: {alert.status.display_name}",
                "AlertManager"
            )
            return False

        alert.acknowledge(by)
        self._logger.info(f"告警已确认: {alert.title}", "AlertManager")
        return True

    def resolve_alert(self, alert_id: str, by: str = "System") -> bool:
        """解决告警

        Args:
            alert_id: 告警ID
            by: 解决人

        Returns:
            是否成功
        """
        alert = self._active_alerts.get(alert_id)
        if not alert:
            # 检查是否已在历史中
            for a in self._all_alerts:
                if a.id == alert_id:
                    a.resolve(by)
                    self._logger.info(f"历史告警已解决: {a.title}", "AlertManager")
                    return True
            self._logger.warning(f"告警不存在: {alert_id}", "AlertManager")
            return False

        alert.resolve(by)

        # 从活跃列表中移除
        del self._active_alerts[alert_id]

        self._logger.info(f"告警已解决: {alert.title}", "AlertManager")
        return True

    def get_alert(self, alert_id: str) -> Optional[Alert]:
        """获取告警

        Args:
            alert_id: 告警ID

        Returns:
            告警对象或None
        """
        # 先查活跃列表
        alert = self._active_alerts.get(alert_id)
        if alert:
            return alert

        # 查历史
        for a in self._all_alerts:
            if a.id == alert_id:
                return a

        return None

    def get_active_alerts(self) -> List[Alert]:
        """获取活跃告警列表

        Returns:
            活跃告警列表
        """
        return list(self._active_alerts.values())

    def get_all_alerts(self) -> List[Alert]:
        """获取所有告警列表

        Returns:
            所有告警列表
        """
        return self._all_alerts.copy()

    def get_alert_summaries(self) -> List[AlertSummary]:
        """获取告警摘要列表

        Returns:
            告警摘要列表
        """
        return [AlertSummary.from_alert(a) for a in self._all_alerts]

    def get_statistics(self) -> AlertStatistics:
        """获取告警统计

        Returns:
            告警统计对象
        """
        stats = AlertStatistics(total=len(self._all_alerts))

        # 统计各状态数量
        for alert in self._all_alerts:
            if alert.status == AlertStatus.ACTIVE:
                stats.active += 1
            elif alert.status == AlertStatus.ACKNOWLEDGED:
                stats.acknowledged += 1
            elif alert.status == AlertStatus.RESOLVED:
                stats.resolved += 1

            # 按严重级别统计
            severity_name = alert.severity.name
            stats.by_severity[severity_name] = \
                stats.by_severity.get(severity_name, 0) + 1

            # 按规则统计
            stats.by_rule[alert.rule_name] = \
                stats.by_rule.get(alert.rule_name, 0) + 1

        # 计算平均解决时间
        resolved_alerts = [a for a in self._all_alerts if a.duration_minutes is not None]
        if resolved_alerts:
            total_minutes = sum(a.duration_minutes for a in resolved_alerts)
            stats.avg_resolution_time = total_minutes / len(resolved_alerts)

        return stats

    def acknowledge_all(self, by: str = "System") -> int:
        """确认所有活跃告警

        Args:
            by: 确认人

        Returns:
            确认的告警数量
        """
        count = 0
        for alert in list(self._active_alerts.values()):
            if alert.status == AlertStatus.ACTIVE:
                alert.acknowledge(by)
                count += 1

        if count > 0:
            self._logger.info(f"已确认 {count} 个告警", "AlertManager")

        return count

    def resolve_all(self, by: str = "System") -> int:
        """解决所有活跃告警

        Args:
            by: 解决人

        Returns:
            解决的告警数量
        """
        count = len(self._active_alerts)
        self._active_alerts.clear()

        for alert in self._all_alerts:
            if alert.status == AlertStatus.ACTIVE:
                alert.resolve(by)

        if count > 0:
            self._logger.info(f"已解决 {count} 个告警", "AlertManager")

        return count

    def clear_history(self) -> None:
        """清空告警历史"""
        self._all_alerts.clear()
        self._active_alerts.clear()
        self.history.clear()
        self._logger.info("告警历史已清空", "AlertManager")

    def get_suppressed_rules(self) -> List[tuple]:
        """获取被抑制的规则列表

        Returns:
            (规则名, 剩余抑制秒数) 列表
        """
        return self.history.get_suppressed_rules()

    def unsuppress_rule(self, rule_name: str) -> bool:
        """解除规则抑制

        Args:
            rule_name: 规则名称

        Returns:
            是否成功
        """
        return self.history.unsuppress_rule(rule_name)

    def configure_channel(
        self,
        channel_type: AlertChannel,
        enabled: bool = True
    ) -> bool:
        """配置通道

        Args:
            channel_type: 通道类型
            enabled: 是否启用

        Returns:
            是否成功
        """
        if enabled:
            return self.channel_manager.enable_channel(channel_type)
        else:
            return self.channel_manager.disable_channel(channel_type)

    def set_tray_icon(self, tray_icon) -> None:
        """设置托盘图标到桌面通知通道

        Args:
            tray_icon: QSystemTrayIcon 实例
        """
        self.channel_manager.set_tray_icon(tray_icon)

    def get_channel_manager(self) -> ChannelManager:
        """获取通道管理器

        Returns:
            通道管理器实例
        """
        return self.channel_manager
