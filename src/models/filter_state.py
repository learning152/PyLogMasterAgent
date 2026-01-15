# -*- coding: utf-8 -*-
"""筛选状态持久化模型

定义事件列表筛选条件的持久化数据结构。
支持序列化/反序列化和时间范围计算。
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional, Tuple

from .event_level import EventLevel
from .event_source import EventSource


@dataclass
class FilterState:
    """事件列表筛选状态

    用于持久化保存用户的事件列表筛选条件。

    Attributes:
        selected_source: 选中的日志源（单选）
        selected_levels: 选中的事件级别列表（多选）
        date_range_days: 时间范围（天数）
        max_count: 最大采集条数（逻辑为最近，默认100条）
        use_custom_time_range: 是否使用自定义时间范围
        custom_start_time: 自定义开始时间
        custom_end_time: 自定义结束时间
        keyword: 关键词搜索
        show_only_errors: 是否仅显示错误
    """

    # 日志源筛选（单选）
    selected_source: str = "Application"

    # 级别筛选（多选）- 存储级别名称
    selected_levels: List[str] = field(default_factory=lambda: [
        "Critical", "Error", "Warning", "Information"
    ])

    # 时间范围（天数）
    date_range_days: int = 7

    # 最大采集条数（逻辑为最近，默认100条）
    max_count: int = 100

    # 自定义时间范围
    use_custom_time_range: bool = False
    custom_start_time: Optional[str] = None  # ISO格式字符串
    custom_end_time: Optional[str] = None    # ISO格式字符串

    # 关键词搜索
    keyword: str = ""

    # 其他筛选选项
    show_only_errors: bool = False

    def to_dict(self) -> dict:
        """转换为字典

        Returns:
            包含所有字段的字典
        """
        return {
            "selected_source": self.selected_source,
            "selected_levels": self.selected_levels,
            "date_range_days": self.date_range_days,
            "max_count": self.max_count,
            "use_custom_time_range": self.use_custom_time_range,
            "custom_start_time": self.custom_start_time,
            "custom_end_time": self.custom_end_time,
            "keyword": self.keyword,
            "show_only_errors": self.show_only_errors,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "FilterState":
        """从字典创建实例

        Args:
            data: 包含筛选状态的字典

        Returns:
            FilterState实例
        """
        return cls(
            selected_source=data.get("selected_source", "Application"),
            selected_levels=data.get("selected_levels", [
                "Critical", "Error", "Warning", "Information"
            ]),
            date_range_days=data.get("date_range_days", 7),
            max_count=data.get("max_count", 100),
            use_custom_time_range=data.get("use_custom_time_range", False),
            custom_start_time=data.get("custom_start_time"),
            custom_end_time=data.get("custom_end_time"),
            keyword=data.get("keyword", ""),
            show_only_errors=data.get("show_only_errors", False),
        )

    def get_time_range(self) -> Tuple[datetime, datetime]:
        """获取时间范围

        根据配置计算查询的时间范围。

        Returns:
            (start_time, end_time) 元组

        Examples:
            >>> state = FilterState(date_range_days=7)
            >>> start, end = state.get_time_range()
            >>> assert (end - start).days <= 7
        """
        end_time = datetime.now()

        # date_range_days=0 表示全部时间（不限制时间范围）
        if self.date_range_days == 0:
            # 使用一个非常早的日期表示"全部时间"
            start_time = datetime.fromtimestamp(0)
            return start_time, end_time

        if self.use_custom_time_range:
            # 使用自定义时间范围
            if self.custom_start_time:
                try:
                    start_time = datetime.fromisoformat(self.custom_start_time)
                except (ValueError, TypeError):
                    start_time = end_time - timedelta(days=self.date_range_days)
            else:
                start_time = end_time - timedelta(days=self.date_range_days)

            if self.custom_end_time:
                try:
                    end_time = datetime.fromisoformat(self.custom_end_time)
                except (ValueError, TypeError):
                    end_time = datetime.now()
        else:
            # 使用相对时间范围
            start_time = end_time - timedelta(days=self.date_range_days)

        return start_time, end_time

    def get_selected_source_enum(self) -> EventSource:
        """获取选中的日志源枚举

        Returns:
            EventSource枚举值，无效时返回默认值
        """
        source = EventSource.from_channel(self.selected_source)
        return source if source else EventSource.get_default_source()

    def get_selected_level_enums(self) -> Tuple[EventLevel, ...]:
        """获取选中的级别枚举元组

        Returns:
            EventLevel枚举元组
        """
        levels = []
        for name in self.selected_levels:
            level = EventLevel.from_string(name)
            if level:
                levels.append(level)
        return tuple(levels) if levels else EventLevel.get_default_levels()

    def set_source(self, source: EventSource) -> None:
        """设置日志源

        Args:
            source: EventSource枚举值
        """
        self.selected_source = source.channel_name

    def set_levels(self, levels: Tuple[EventLevel, ...]) -> None:
        """设置级别列表

        Args:
            levels: EventLevel枚举元组
        """
        self.selected_levels = [level.en_name for level in levels]

    def is_default(self) -> bool:
        """判断是否为默认状态

        Returns:
            True表示使用默认值
        """
        default = FilterState()
        return (
            self.selected_source == default.selected_source and
            self.selected_levels == default.selected_levels and
            self.date_range_days == default.date_range_days and
            self.keyword == default.keyword and
            not self.use_custom_time_range and
            not self.show_only_errors
        )

    @classmethod
    def get_default(cls) -> "FilterState":
        """获取默认筛选状态

        Returns:
            默认的FilterState实例
        """
        return cls()

    def validate(self) -> List[str]:
        """验证筛选状态有效性

        Returns:
            错误消息列表，空列表表示验证通过
        """
        errors = []

        # 验证日志源
        if EventSource.from_channel(self.selected_source) is None:
            errors.append(f"无效的日志源: {self.selected_source}")

        # 验证级别列表
        if not self.selected_levels:
            errors.append("至少需要选择一个事件级别")

        for level_name in self.selected_levels:
            if EventLevel.from_string(level_name) is None:
                errors.append(f"无效的事件级别: {level_name}")

        # 验证时间范围
        if self.date_range_days < 1:
            errors.append("时间范围必须 >= 1天")

        # 验证自定义时间范围
        if self.use_custom_time_range:
            if self.custom_start_time:
                try:
                    datetime.fromisoformat(self.custom_start_time)
                except ValueError:
                    errors.append(f"无效的开始时间格式: {self.custom_start_time}")

            if self.custom_end_time:
                try:
                    datetime.fromisoformat(self.custom_end_time)
                except ValueError:
                    errors.append(f"无效的结束时间格式: {self.custom_end_time}")

        return errors


@dataclass
class FilterStateManager:
    """筛选状态管理器

    负责加载和保存筛选状态到配置文件。
    """

    config_path: Path = field(default_factory=lambda: Path("config/filter_state.yaml"))

    def load(self) -> FilterState:
        """加载筛选状态

        Returns:
            FilterState实例，加载失败时返回默认值
        """
        try:
            if self.config_path.exists():
                with open(self.config_path, "r", encoding="utf-8") as f:
                    # 尝试使用yaml，如果不可用则使用json
                    try:
                        import yaml
                        data = yaml.safe_load(f)
                    except ImportError:
                        import json
                        data = json.load(f)

                    if data:
                        return FilterState.from_dict(data)
        except Exception:
            pass  # 返回默认值

        return FilterState.get_default()

    def save(self, state: FilterState) -> bool:
        """保存筛选状态

        Args:
            state: 要保存的筛选状态

        Returns:
            是否保存成功
        """
        try:
            # 确保配置目录存在
            self.config_path.parent.mkdir(parents=True, exist_ok=True)

            with open(self.config_path, "w", encoding="utf-8") as f:
                # 尝试使用yaml，如果不可用则使用json
                try:
                    import yaml
                    yaml.safe_dump(state.to_dict(), f, allow_unicode=True)
                except ImportError:
                    import json
                    json.dump(state.to_dict(), f, ensure_ascii=False, indent=2)

            return True
        except Exception:
            return False

    def reset(self) -> bool:
        """重置为默认状态

        Returns:
            是否重置成功
        """
        try:
            if self.config_path.exists():
                self.config_path.unlink()
            return True
        except Exception:
            return False
