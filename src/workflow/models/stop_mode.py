"""
停止模式枚举

定义工作流停止的不同模式。
"""

from enum import Enum


class StopMode(Enum):
    """停止模式枚举

    定义工作流停止的三种模式：
    - NONE: 未停止，正常运行
    - STOPPING: 优雅停止中，允许完成当前工作
    - FORCING: 强制停止中，立即终止
    """

    NONE = "none"          # 未停止
    STOPPING = "stopping"  # 优雅停止中
    FORCING = "forcing"    # 强制停止中

    def __str__(self) -> str:
        """返回字符串表示"""
        return self.value
