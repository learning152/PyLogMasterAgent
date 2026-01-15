# -*- coding: utf-8 -*-
"""统一状态管理器

实现集中式状态管理，使用单例模式和观察者模式。
所有UI组件订阅状态变更信号，实现松耦合的状态同步。

职责：
1. 存储所有实时运行状态（Agent、Collector、AI、Database）
2. 通过PyQt信号通知状态变更
3. 与DashboardStatusManager集成，实现状态持久化
4. 提供状态查询接口

架构：
    UnifiedStateManager (单例)
        ├─ 状态存储 (_agent_running, _ai_connected, ...)
        ├─ 状态变更信号 (agent_status_changed, ...)
        └─ 持久化 (DashboardStatusManager)
"""

from typing import Optional
from PyQt5.QtCore import QObject, pyqtSignal

from ..models.dashboard_status import DashboardStatusManager
from ..agent.app_logger import get_logger


class UnifiedStateManager(QObject):
    """统一状态管理器（单例模式）

    提供集中式的状态管理，所有UI组件订阅状态变更信号。
    状态变更时自动通知所有订阅者，并持久化到配置文件。

    Example:
        >>> us = UnifiedStateManager()
        >>> us.set_agent_running(True)  # 自动发射信号+持久化
        >>> us.is_agent_running()       # True
        >>> # Dashboard和StatusBar会自动更新
    """

    _instance: Optional['UnifiedStateManager'] = None

    # ==================== 状态变更信号 ====================

    #: Agent运行状态变更 (running: bool)
    agent_status_changed = pyqtSignal(bool)

    #: 采集器运行状态变更 (running: bool)
    collector_status_changed = pyqtSignal(bool)

    #: AI连接状态变更 (connected: bool)
    ai_status_changed = pyqtSignal(bool)

    #: 数据库状态变更 (status: str, color: str)
    db_status_changed = pyqtSignal(str, str)

    #: 统计信息变更 (stats: dict)
    stats_changed = pyqtSignal(dict)

    # ==================== 单例模式 ====================

    def __new__(cls):
        """实现单例模式"""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        """初始化状态管理器

        注意：由于单例模式，__init__可能被多次调用，
        使用_initialized标志确保只初始化一次。
        """
        if self._initialized:
            return

        super().__init__()

        self._logger = get_logger()
        self._status_manager = DashboardStatusManager()

        # 内部状态存储
        self._agent_running: bool = False
        self._collector_running: bool = False
        self._ai_connected: bool = False
        self._db_status: str = "正常"
        self._db_color: str = "#4CAF50"
        self._stats: dict = {}

        # 从配置文件加载状态
        self._load_state()

        self._initialized = True
        self._logger.debug("UnifiedStateManager已初始化", "UnifiedStateManager")

    # ==================== 状态加载 ====================

    def _load_state(self) -> None:
        """从配置文件加载状态

        从DashboardStatusManager加载持久化的状态，
        更新内部状态变量但不发射信号（初始化阶段）。
        """
        try:
            status = self._status_manager.load(quiet=True)
            self._agent_running = status.agent_running
            self._collector_running = status.collector_running
            self._ai_connected = status.is_ai_connected()
            self._logger.debug(
                f"状态已加载: agent={self._agent_running}, "
                f"collector={self._collector_running}, "
                f"ai={self._ai_connected}",
                "UnifiedStateManager"
            )
        except Exception as e:
            self._logger.warning(f"加载状态失败: {e}", "UnifiedStateManager")
            # 保持默认值

    def reload_state(self) -> None:
        """重新加载状态（从配置文件）

        用于外部状态变更后同步，如配置文件被外部修改。
        发射所有状态变更信号以通知订阅者。
        """
        self._load_state()
        self.agent_status_changed.emit(self._agent_running)
        self.collector_status_changed.emit(self._collector_running)
        self.ai_status_changed.emit(self._ai_connected)
        self.db_status_changed.emit(self._db_status, self._db_color)
        self._logger.debug("状态已重新加载并通知订阅者", "UnifiedStateManager")

    # ==================== Agent状态 ====================

    def set_agent_running(self, running: bool) -> None:
        """设置Agent运行状态

        状态变更时会：
        1. 更新内部状态
        2. 持久化到配置文件
        3. 发射agent_status_changed信号

        Args:
            running: 是否运行中
        """
        if self._agent_running == running:
            return  # 状态未变化，不重复发射信号

        self._agent_running = running
        self._status_manager.set_agent_running(running)
        self.agent_status_changed.emit(running)
        self._logger.debug(f"Agent状态变更: running={running}", "UnifiedStateManager")

    def is_agent_running(self) -> bool:
        """获取Agent运行状态

        Returns:
            是否运行中
        """
        return self._agent_running

    # ==================== 采集器状态 ====================

    def set_collector_running(self, running: bool) -> None:
        """设置采集器运行状态

        Args:
            running: 是否运行中
        """
        if self._collector_running == running:
            return

        self._collector_running = running
        self._status_manager.set_collector_running(running)
        self.collector_status_changed.emit(running)
        self._logger.debug(f"采集器状态变更: running={running}", "UnifiedStateManager")

    def is_collector_running(self) -> bool:
        """获取采集器运行状态

        Returns:
            是否运行中
        """
        return self._collector_running

    # ==================== AI状态 ====================

    def set_ai_connected(self, connected: bool) -> None:
        """设置AI连接状态

        Args:
            connected: 是否已连接
        """
        if self._ai_connected == connected:
            return

        self._ai_connected = connected
        self._status_manager.set_ai_connected(connected)
        self.ai_status_changed.emit(connected)
        self._logger.debug(f"AI连接状态变更: connected={connected}", "UnifiedStateManager")

    def is_ai_connected(self) -> bool:
        """获取AI连接状态

        Returns:
            是否已连接
        """
        return self._ai_connected

    # ==================== 数据库状态 ====================

    def set_db_status(self, status: str, color: str = "#4CAF50") -> None:
        """设置数据库状态

        Args:
            status: 状态文本（如"正常"、"错误"）
            color: 状态颜色（十六进制，如"#4CAF50"表示绿色）
        """
        if self._db_status == status and self._db_color == color:
            return

        self._db_status = status
        self._db_color = color
        self.db_status_changed.emit(status, color)
        self._logger.debug(f"数据库状态变更: status={status}, color={color}", "UnifiedStateManager")

    def get_db_status(self) -> tuple:
        """获取数据库状态

        Returns:
            (status: str, color: str) 状态文本和颜色
        """
        return self._db_status, self._db_color

    # ==================== 统计信息 ====================

    def update_stats(self, stats: dict) -> None:
        """更新统计信息

        Args:
            stats: 统计信息字典，包含 total_events, today_events 等
        """
        self._stats = stats.copy() if stats else {}
        self.stats_changed.emit(self._stats)
        self._logger.debug(f"统计信息已更新: {self._stats}", "UnifiedStateManager")

    def get_stats(self) -> dict:
        """获取统计信息

        Returns:
            统计信息字典
        """
        return self._stats.copy()

    # ==================== 批量状态设置 ====================

    def set_monitoring_status(self, running: bool) -> None:
        """同时设置Agent和采集器状态（便捷方法）

        在启动/停止监控时使用，确保两个状态同步更新。

        Args:
            running: 是否运行中
        """
        # 先更新内部状态
        self._agent_running = running
        self._collector_running = running

        # 持久化
        self._status_manager.set_agent_running(running)
        self._status_manager.set_collector_running(running)

        # 发射信号
        self.agent_status_changed.emit(running)
        self.collector_status_changed.emit(running)

        self._logger.debug(f"监控状态变更: running={running}", "UnifiedStateManager")

    def set_all_status(
        self,
        agent_running: bool,
        collector_running: bool,
        ai_connected: bool,
        db_status: str = "正常",
        db_color: str = "#4CAF50"
    ) -> None:
        """批量设置所有状态（用于初始化或重置）

        Args:
            agent_running: Agent运行状态
            collector_running: 采集器运行状态
            ai_connected: AI连接状态
            db_status: 数据库状态文本
            db_color: 数据库状态颜色
        """
        # 更新内部状态
        self._agent_running = agent_running
        self._collector_running = collector_running
        self._ai_connected = ai_connected
        self._db_status = db_status
        self._db_color = db_color

        # 持久化
        self._status_manager.set_agent_running(agent_running)
        self._status_manager.set_collector_running(collector_running)
        self._status_manager.set_ai_connected(ai_connected)

        # 发射信号
        self.agent_status_changed.emit(agent_running)
        self.collector_status_changed.emit(collector_running)
        self.ai_status_changed.emit(ai_connected)
        self.db_status_changed.emit(db_status, db_color)

        self._logger.debug(
            f"所有状态已设置: agent={agent_running}, "
            f"collector={collector_running}, ai={ai_connected}",
            "UnifiedStateManager"
        )

    # ==================== 重置方法 ====================

    def reset(self) -> None:
        """重置所有状态为默认值

        用于程序关闭或测试重置。
        重置后所有状态为False/默认值，并发射信号通知订阅者。
        """
        self._agent_running = False
        self._collector_running = False
        self._ai_connected = False
        self._db_status = "正常"
        self._db_color = "#4CAF50"
        self._stats = {}

        # 重置持久化
        self._status_manager.reset_ai_status()
        self._status_manager.set_agent_running(False)
        self._status_manager.set_collector_running(False)

        # 发射信号
        self.agent_status_changed.emit(False)
        self.collector_status_changed.emit(False)
        self.ai_status_changed.emit(False)
        self.db_status_changed.emit("正常", "#4CAF50")
        self.stats_changed.emit({})

        self._logger.debug("所有状态已重置", "UnifiedStateManager")

    # ==================== 状态查询 ====================

    def get_all_status(self) -> dict:
        """获取所有状态（用于调试）

        Returns:
            包含所有状态的字典
        """
        return {
            "agent_running": self._agent_running,
            "collector_running": self._collector_running,
            "ai_connected": self._ai_connected,
            "db_status": self._db_status,
            "db_color": self._db_color,
            "stats": self._stats.copy(),
        }

    def is_monitoring(self) -> bool:
        """检查是否正在监控（Agent和采集器都在运行）

        Returns:
            是否正在监控
        """
        return self._agent_running and self._collector_running


# ==================== 便捷函数 ====================

def get_unified_state() -> UnifiedStateManager:
    """获取统一状态管理器实例（便捷函数）

    Returns:
        UnifiedStateManager单例实例
    """
    return UnifiedStateManager()
