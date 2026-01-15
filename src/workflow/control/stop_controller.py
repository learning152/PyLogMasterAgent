"""
停止控制器

统一管理线程的停止逻辑，支持优雅/强制两种模式。
"""

from datetime import datetime
from typing import Optional

from src.workflow.models.stop_mode import StopMode


class StopController:
    """停止控制器

    职责：
    - 统一管理线程的停止逻辑
    - 支持优雅停止（完成当前工作）和强制停止（立即终止）
    - 提供停止状态查询和剩余时间计算
    - 支持状态重置

    状态机：
        NONE ──request_stop(force=False)──→ STOPPING ──超时或force=True──→ FORCING
                                                                  ↑
                                                                  │
                                                                reset()
    """

    def __init__(
        self,
        graceful_timeout: float = 30.0,
        force_timeout: float = 1.0
    ):
        """初始化停止控制器

        Args:
            graceful_timeout: 优雅停止超时时间（秒），默认 30 秒
            force_timeout: 强制停止超时时间（秒），默认 1 秒
        """
        self._stop_mode: StopMode = StopMode.NONE
        self._stop_requested: bool = False
        self._graceful_timeout: float = graceful_timeout
        self._force_timeout: float = force_timeout
        self._stop_start_time: Optional[datetime] = None

    def request_stop(self, force: bool = False) -> None:
        """请求停止

        Args:
            force: 是否强制停止（True = 立即停止，False = 优雅停止）

        行为：
        - force=False: 切换到 STOPPING 模式，记录开始时间
        - force=True: 切换到 FORCING 模式，立即停止
        """
        self._stop_requested = True

        if force:
            self._stop_mode = StopMode.FORCING
        else:
            # 如果不是强制停止，且当前不是停止模式，才设置为 STOPPING
            # 这样避免重复设置 _stop_start_time
            if self._stop_mode == StopMode.NONE:
                self._stop_mode = StopMode.STOPPING
                self._stop_start_time = datetime.now()

    def is_stop_requested(self) -> bool:
        """是否已请求停止

        Returns:
            是否已请求停止
        """
        return self._stop_requested

    def should_exit_gracefully(self) -> bool:
        """是否应该优雅退出

        优雅退出条件：
        1. 收到停止请求
        2. 当前是 STOPPING 模式
        3. 未超过优雅停止超时时间

        Returns:
            是否应该优雅退出（False 表示继续处理当前工作）
        """
        if not self._stop_requested:
            return False

        if self._stop_mode != StopMode.STOPPING:
            return False

        # 检查是否超时
        if self._stop_start_time is None:
            return False

        elapsed = (datetime.now() - self._stop_start_time).total_seconds()
        return elapsed >= self._graceful_timeout

    def should_exit_forcefully(self) -> bool:
        """是否应该强制退出

        Returns:
            是否应该强制退出
        """
        return self._stop_requested and self._stop_mode == StopMode.FORCING

    def should_exit_now(self) -> bool:
        """是否应该立即退出

        综合判断优雅和强制停止条件。

        Returns:
            是否应该立即退出
        """
        return self.should_exit_gracefully() or self.should_exit_forcefully()

    def get_remaining_time(self) -> float:
        """获取优雅停止剩余时间

        Returns:
            剩余时间（秒），如果未请求停止或已超时返回 0.0
        """
        if not self._stop_requested:
            return 0.0

        if self._stop_mode != StopMode.STOPPING:
            return 0.0

        if self._stop_start_time is None:
            return 0.0

        elapsed = (datetime.now() - self._stop_start_time).total_seconds()
        remaining = self._graceful_timeout - elapsed

        return max(0.0, remaining)

    def get_stop_mode(self) -> StopMode:
        """获取当前停止模式

        Returns:
            当前停止模式
        """
        return self._stop_mode

    def reset(self) -> None:
        """重置状态

        将停止控制器重置到初始状态（NONE 模式）。
        """
        self._stop_mode = StopMode.NONE
        self._stop_requested = False
        self._stop_start_time = None

    def __repr__(self) -> str:
        """返回调试信息"""
        return (
            f"StopController(mode={self._stop_mode.value}, "
            f"requested={self._stop_requested}, "
            f"remaining={self.get_remaining_time():.1f}s)"
        )
