# -*- coding: utf-8 -*-
"""事件列表配置模型

定义事件列表的配置数据结构。
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import List


@dataclass
class EventConfig:
    """事件列表配置

    Attributes:
        default_source: 默认日志源 (Application/System/Security/Setup)
        default_time_range_days: 默认时间范围（天数）
        show_verbose: 是否显示 Verbose 级别
        use_color_level: 是否使用彩色级别
        page_size: 单页最大事件数
        auto_refresh: 是否自动刷新
    """

    default_source: str = "Application"
    default_time_range_days: int = 7
    show_verbose: bool = False
    use_color_level: bool = True
    page_size: int = 500
    auto_refresh: bool = False

    def to_dict(self) -> dict:
        """转换为字典

        Returns:
            配置字典
        """
        return {
            "default_source": self.default_source,
            "default_time_range_days": self.default_time_range_days,
            "show_verbose": self.show_verbose,
            "use_color_level": self.use_color_level,
            "page_size": self.page_size,
            "auto_refresh": self.auto_refresh,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "EventConfig":
        """从字典创建实例

        Args:
            data: 配置字典

        Returns:
            EventConfig实例
        """
        return cls(
            default_source=data.get("default_source", "Application"),
            default_time_range_days=data.get("default_time_range_days", 7),
            show_verbose=data.get("show_verbose", False),
            use_color_level=data.get("use_color_level", True),
            page_size=data.get("page_size", 500),
            auto_refresh=data.get("auto_refresh", False),
        )

    @classmethod
    def get_default(cls) -> "EventConfig":
        """获取默认配置

        Returns:
            默认的EventConfig实例
        """
        return cls()

    def save(self, config_path: Path) -> bool:
        """保存配置到文件

        Args:
            config_path: 配置文件路径

        Returns:
            是否保存成功
        """
        try:
            import json

            config_path.parent.mkdir(parents=True, exist_ok=True)

            with open(config_path, "w", encoding="utf-8") as f:
                json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)

            return True
        except Exception:
            return False

    @classmethod
    def load(cls, config_path: Path) -> "EventConfig":
        """从文件加载配置

        Args:
            config_path: 配置文件路径

        Returns:
            EventConfig实例，加载失败返回默认值
        """
        try:
            if config_path.exists():
                import json

                with open(config_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    return cls.from_dict(data)
        except Exception:
            pass

        return cls.get_default()
