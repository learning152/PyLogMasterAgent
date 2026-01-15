"""Agent主程序模块"""

from .config_registry import ConfigRegistry, get_registry, get_config, set_config

__all__ = [
    "ConfigRegistry",
    "get_registry",
    "get_config",
    "set_config",
]
