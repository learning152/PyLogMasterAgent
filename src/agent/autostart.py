# -*- coding: utf-8 -*-
"""开机自启动管理模块

提供 Windows 开机自启动功能：
- 检查自启动状态
- 启用/禁用自启动
- 支持用户级和系统级启动项
"""

import winreg
from pathlib import Path
from typing import Optional

from ..agent.app_logger import get_logger


class AutoStartManager:
    """开机自启动管理器

    使用 Windows 注册表管理开机自启动。
    """

    # 注册表路径
    RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"

    # 注册表中的键名
    APP_KEY_NAME = "PyLogMasterAgent"

    def __init__(self, exe_path: Optional[str] = None):
        """初始化自启动管理器

        Args:
            exe_path: 可执行文件路径，如果为None则自动获取
        """
        self._logger = get_logger()

        if exe_path:
            self._exe_path = Path(exe_path)
        else:
            # 自动获取当前可执行文件路径
            import sys
            if getattr(sys, 'frozen', False):
                # 打包后的可执行文件
                self._exe_path = Path(sys.executable)
            else:
                # 开发环境中的Python脚本
                self._exe_path = Path(sys.argv[0]).resolve()

        self._logger.debug(
            f"自启动管理器初始化，程序路径: {self._exe_path}",
            "AutoStartManager"
        )

    def is_enabled(self) -> bool:
        """检查是否已启用开机自启动

        Returns:
            是否已启用自启动
        """
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                self.RUN_KEY_PATH,
                0,
                winreg.KEY_READ
            ) as key:
                value, _ = winreg.QueryValueEx(key, self.APP_KEY_NAME)
                # 检查值是否指向当前程序
                if value:
                    return str(self._exe_path) in str(value)
                return False
        except FileNotFoundError:
            return False
        except Exception as e:
            self._logger.warning(
                f"检查自启动状态失败: {e}",
                "AutoStartManager"
            )
            return False

    def enable(self) -> bool:
        """启用开机自启动

        Returns:
            是否成功启用
        """
        try:
            # 构建命令行，确保使用正确的工作目录
            cmd_line = f'"{self._exe_path}"'

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                self.RUN_KEY_PATH,
                0,
                winreg.KEY_SET_VALUE
            ) as key:
                winreg.SetValueEx(
                    key,
                    self.APP_KEY_NAME,
                    0,
                    winreg.REG_SZ,
                    cmd_line
                )

            self._logger.info(
                f"开机自启动已启用，程序: {self._exe_path}",
                "AutoStartManager"
            )
            return True

        except Exception as e:
            self._logger.error(
                f"启用开机自启动失败: {e}",
                "AutoStartManager",
                exc=e
            )
            return False

    def disable(self) -> bool:
        """禁用开机自启动

        Returns:
            是否成功禁用
        """
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                self.RUN_KEY_PATH,
                0,
                winreg.KEY_SET_VALUE
            ) as key:
                winreg.DeleteValue(key, self.APP_KEY_NAME)

            self._logger.info(
                "开机自启动已禁用",
                "AutoStartManager"
            )
            return True

        except FileNotFoundError:
            # 键不存在，认为已禁用
            return True
        except Exception as e:
            self._logger.error(
                f"禁用开机自启动失败: {e}",
                "AutoStartManager",
                exc=e
            )
            return False

    def toggle(self) -> bool:
        """切换开机自启动状态

        Returns:
            切换后的状态（True=已启用）
        """
        if self.is_enabled():
            self.disable()
            return False
        else:
            return self.enable()

    def get_exe_path(self) -> Path:
        """获取程序路径

        Returns:
            程序可执行文件路径
        """
        return self._exe_path

    def is_supported(self) -> bool:
        """检查系统是否支持自启动功能

        Returns:
            是否支持自启动
        """
        # Windows系统都支持
        import platform
        return platform.system() == "Windows"
