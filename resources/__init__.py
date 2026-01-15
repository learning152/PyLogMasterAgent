# -*- coding: utf-8 -*-
"""资源模块初始化

提供资源文件的初始化和管理功能。
"""

import os
from pathlib import Path
from typing import Optional


class ResourceManager:
    """资源管理器

    负责资源文件的初始化和访问。
    """

    def __init__(self, resource_dir: Optional[Path] = None):
        """初始化资源管理器

        Args:
            resource_dir: 资源目录路径
        """
        if resource_dir is None:
            # 默认资源目录
            current_file = Path(__file__)
            self._resource_dir = current_file.parent
        else:
            self._resource_dir = Path(resource_dir)

        self._icons_dir = self._resource_dir / "icons"

    def initialize_icons(self) -> bool:
        """初始化图标文件

        使用IconGenerator生成图标文件。

        Returns:
            是否成功初始化
        """
        try:
            from src.ui.icon_generator import IconGenerator

            # 确保目录存在
            self._icons_dir.mkdir(parents=True, exist_ok=True)

            # 生成不同尺寸的应用图标
            sizes = [16, 32, 48, 64, 128, 256]
            for size in sizes:
                IconGenerator.save_icon_file(
                    self._icons_dir / f"app_icon_{size}.png",
                    size=size,
                    state="normal"
                )

            # 生成状态图标
            for state in ["normal", "stopped", "alert", "warning"]:
                IconGenerator.save_icon_file(
                    self._icons_dir / f"{state}.png",
                    size=256,
                    state=state
                )

            # 生成主应用图标
            IconGenerator.save_icon_file(
                self._resource_dir / "app_icon.png",
                size=256,
                state="normal"
            )

            return True

        except Exception as e:
            print(f"初始化图标失败: {e}")
            return False

    def get_icon_path(self, name: str) -> Path:
        """获取图标文件路径

        Args:
            name: 图标文件名

        Returns:
            图标文件的完整路径
        """
        return self._icons_dir / name

    def icon_exists(self, name: str) -> bool:
        """检查图标文件是否存在

        Args:
            name: 图标文件名

        Returns:
            文件是否存在
        """
        return self.get_icon_path(name).exists()

    def ensure_icons(self) -> None:
        """确保图标文件存在，不存在则生成"""
        if not self.icon_exists("app_icon_256.png"):
            self.initialize_icons()


# 全局资源管理器实例
_resource_manager: Optional[ResourceManager] = None


def get_resource_manager() -> ResourceManager:
    """获取全局资源管理器实例

    Returns:
        ResourceManager实例
    """
    global _resource_manager
    if _resource_manager is None:
        _resource_manager = ResourceManager()
        _resource_manager.ensure_icons()
    return _resource_manager


def initialize_resources() -> bool:
    """初始化所有资源文件

    Returns:
        是否成功初始化
    """
    manager = get_resource_manager()
    return manager.initialize_icons()
