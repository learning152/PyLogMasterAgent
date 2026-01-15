# -*- coding: utf-8 -*-
"""仪表盘状态持久化模型

定义仪表盘状态的持久化数据结构，用于实时显示系统状态。
"""

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from ..agent.app_logger import get_logger


@dataclass
class DashboardStatus:
    """仪表盘状态

    用于持久化保存仪表盘的实时状态。

    Attributes:
        ai_connected: AI连接状态（1=已连接，0=未连接）
        ai_connection_time: AI最后连接时间
        agent_running: Agent运行状态
        collector_running: 采集器运行状态
        last_update_time: 最后更新时间
    """

    # AI连接状态（1=已连接，0=未连接）
    ai_connected: int = 0

    # AI最后连接时间（ISO格式字符串）
    ai_connection_time: Optional[str] = None

    # Agent运行状态
    agent_running: bool = False

    # 采集器运行状态
    collector_running: bool = False

    # 最后更新时间（ISO格式字符串）
    last_update_time: Optional[str] = None

    def to_dict(self) -> dict:
        """转换为字典

        Returns:
            包含所有字段的字典
        """
        return {
            "ai_connected": self.ai_connected,
            "ai_connection_time": self.ai_connection_time,
            "agent_running": self.agent_running,
            "collector_running": self.collector_running,
            "last_update_time": self.last_update_time,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DashboardStatus":
        """从字典创建实例

        Args:
            data: 包含仪表盘状态的字典

        Returns:
            DashboardStatus实例
        """
        return cls(
            ai_connected=data.get("ai_connected", 0),
            ai_connection_time=data.get("ai_connection_time"),
            agent_running=data.get("agent_running", False),
            collector_running=data.get("collector_running", False),
            last_update_time=data.get("last_update_time"),
        )

    def is_ai_connected(self) -> bool:
        """检查AI是否已连接

        Returns:
            True表示已连接
        """
        return self.ai_connected == 1

    def set_ai_connected(self, connected: bool) -> None:
        """设置AI连接状态

        Args:
            connected: 是否已连接
        """
        self.ai_connected = 1 if connected else 0
        self.ai_connection_time = datetime.now().isoformat() if connected else None
        self.last_update_time = datetime.now().isoformat()


@dataclass
class DashboardStatusManager:
    """仪表盘状态管理器

    负责加载、保存和管理仪表盘状态。
    """

    config_path: Path = field(default_factory=lambda: Path("config/dashboard_status.json"))
    _logger = get_logger()

    def load(self, quiet: bool = True) -> DashboardStatus:
        """加载仪表盘状态

        Args:
            quiet: 是否静默加载（不记录日志），默认True避免日志噪音

        Returns:
            DashboardStatus实例，加载失败时返回默认值
        """
        try:
            if self.config_path.exists():
                with open(self.config_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if data:
                    status = DashboardStatus.from_dict(data)
                    if not quiet:
                        self._logger.debug(f"仪表盘状态已加载: ai_connected={status.ai_connected}", "DashboardStatusManager")
                    return status
        except Exception as e:
            self._logger.warning(f"加载仪表盘状态失败: {e}", "DashboardStatusManager")

        return DashboardStatus()

    def save(self, status: DashboardStatus, quiet: bool = True) -> bool:
        """保存仪表盘状态

        Args:
            status: 要保存的仪表盘状态
            quiet: 是否静默保存（不记录日志），默认True避免日志噪音

        Returns:
            是否保存成功
        """
        try:
            # 确保配置目录存在
            self.config_path.parent.mkdir(parents=True, exist_ok=True)

            # 更新最后更新时间
            status.last_update_time = datetime.now().isoformat()

            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(status.to_dict(), f, ensure_ascii=False, indent=2)

            if not quiet:
                self._logger.debug(f"仪表盘状态已保存: ai_connected={status.ai_connected}", "DashboardStatusManager")
            return True

        except Exception as e:
            self._logger.error(f"保存仪表盘状态失败: {e}", "DashboardStatusManager", exc=e)
            return False

    def set_ai_connected(self, connected: bool, log: bool = True) -> bool:
        """设置AI连接状态并保存

        Args:
            connected: 是否已连接
            log: 是否记录日志，默认True

        Returns:
            是否保存成功
        """
        status = self.load(quiet=True)
        status.set_ai_connected(connected)
        if log:
            self._logger.info(f"AI连接状态已更新: connected={connected}", "DashboardStatusManager")
        return self.save(status, quiet=True)

    def reset_ai_status(self) -> bool:
        """重置AI状态为未连接

        在程序关闭前调用。

        Returns:
            是否保存成功
        """
        status = self.load(quiet=True)
        status.ai_connected = 0
        status.ai_connection_time = None
        status.last_update_time = datetime.now().isoformat()
        return self.save(status, quiet=True)

    def get_ai_status(self) -> bool:
        """获取AI连接状态

        Returns:
            True表示已连接
        """
        status = self.load(quiet=True)
        return status.is_ai_connected()

    def set_agent_running(self, running: bool) -> bool:
        """设置Agent运行状态并保存

        Args:
            running: 是否运行中

        Returns:
            是否保存成功
        """
        status = self.load(quiet=True)
        status.agent_running = running
        status.last_update_time = datetime.now().isoformat()
        return self.save(status, quiet=True)

    def get_agent_status(self) -> bool:
        """获取Agent运行状态

        Returns:
            True表示运行中
        """
        status = self.load(quiet=True)
        return status.agent_running

    def set_collector_running(self, running: bool) -> bool:
        """设置采集器运行状态并保存

        Args:
            running: 是否运行中

        Returns:
            是否保存成功
        """
        status = self.load(quiet=True)
        status.collector_running = running
        status.last_update_time = datetime.now().isoformat()
        return self.save(status, quiet=True)

    def get_collector_status(self) -> bool:
        """获取采集器运行状态

        Returns:
            True表示运行中
        """
        status = self.load(quiet=True)
        return status.collector_running
