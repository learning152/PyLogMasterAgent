# -*- coding: utf-8 -*-
"""JSON 格式日志采集器

支持从 JSON Lines 格式的日志文件中采集日志，并将 JSON 字段映射到 LogEvent 结构。
"""

import json
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict, Any

from .base import CollectorNode, NodeResult
from ...models.log_event import LogEvent
from ...agent.app_logger import get_logger


class JsonLogCollector(CollectorNode):
    """JSON 格式日志采集器

    从 JSON Lines 格式的日志文件中采集日志，支持自定义字段映射。
    每行一条 JSON 记录，字段可以映射到 LogEvent 的属性。

    Attributes:
        field_mapping: JSON 字段到 LogEvent 字段的映射
        default_source: 默认日志源名称
        default_level: 默认日志级别
    """

    # 默认字段映射配置
    DEFAULT_FIELD_MAPPING = {
        "timestamp": "timestamp",      # JSON 时间字段 -> LogEvent.timestamp
        "event_id": "event_id",        # JSON 事件ID字段 -> LogEvent.event_id
        "level": "level",              # JSON 级别字段 -> LogEvent.level
        "source": "source",            # JSON 源字段 -> LogEvent.source
        "message": "description",      # JSON 消息字段 -> LogEvent.description
        "task_category": "task_category",  # JSON 任务类别 -> LogEvent.task_category
        "computer": "computer",        # JSON 计算机字段 -> LogEvent.computer
        "user": "user",                # JSON 用户字段 -> LogEvent.user
        "channel": "channel",          # JSON 通道字段 -> LogEvent.channel
    }

    # 时间格式列表（按优先级排序）
    TIME_FORMATS = [
        "%Y-%m-%dT%H:%M:%S.%fZ",       # ISO 8601 with microseconds (UTC)
        "%Y-%m-%dT%H:%M:%SZ",          # ISO 8601 (UTC)
        "%Y-%m-%d %H:%M:%S.%f",        # Datetime with microseconds
        "%Y-%m-%d %H:%M:%S",           # Datetime
        "%Y-%m-%dT%H:%M:%S.%f",        # ISO 8601 with microseconds (no timezone)
        "%Y-%m-%dT%H:%M:%S",           # ISO 8601 (no timezone)
        "%d/%m/%Y %H:%M:%S",           # DD/MM/YYYY HH:MM:SS
        "%m/%d/%Y %H:%M:%S",           # MM/DD/YYYY HH:MM:SS
    ]

    def __init__(
        self,
        name: str = "json_collector",
        config: Optional[Dict[str, Any]] = None
    ):
        """初始化 JSON 日志采集器

        Args:
            name: 节点名称
            config: 配置字典，包含:
                - field_mapping: 字段映射字典 (JSON字段 -> LogEvent字段)
                - file_path: 日志文件路径
                - batch_size: 批次大小
                - default_source: 默认日志源
                - default_level: 默认日志级别
        """
        super().__init__(name, config)

        # 配置参数
        self._file_path: Optional[Path] = None
        if config and "file_path" in config:
            self._file_path = Path(config["file_path"])

        self._batch_size = config.get("batch_size", 100) if config else 100
        self._default_source = config.get("default_source", "JSON") if config else "JSON"
        self._default_level = config.get("default_level", "Information") if config else "Information"

        # 字段映射配置
        mapping_config = config.get("field_mapping", {}) if config else {}
        self._field_mapping = {**self.DEFAULT_FIELD_MAPPING, **mapping_config}

        # 文件读取位置跟踪
        self._last_position = 0  # 上次读取的字节位置

        # 统计信息
        self._parse_errors = 0
        self._invalid_json_lines = []

        self._logger = get_logger()
        self._logger.info(
            f"JsonLogCollector初始化完成 | name={name}, "
            f"file_path={self._file_path}, batch_size={self._batch_size}",
            "JsonCollector"
        )

    def can_execute(self) -> bool:
        """检查是否可以执行

        Returns:
            是否可以执行。节点必须启用、未暂停、且连续错误未超过阈值、文件路径已设置
        """
        if not super().can_execute():
            return False

        if not self._file_path:
            return False

        return True

    @property
    def field_mapping(self) -> Dict[str, str]:
        """获取字段映射配置"""
        return self._field_mapping.copy()

    @property
    def file_path(self) -> Optional[Path]:
        """获取当前日志文件路径"""
        return self._file_path

    def set_file_path(self, file_path: Path) -> None:
        """设置日志文件路径

        Args:
            file_path: 日志文件路径
        """
        self._file_path = Path(file_path)
        self._last_position = 0  # 重置读取位置
        self._logger.debug(f"设置日志文件路径: {file_path}", "JsonCollector")

    def set_field_mapping(self, mapping: Dict[str, str]) -> None:
        """设置字段映射

        Args:
            mapping: 字段映射字典 (JSON字段 -> LogEvent字段)
        """
        self._field_mapping = {**self.DEFAULT_FIELD_MAPPING, **mapping}
        self._logger.debug(f"更新字段映射: {self._field_mapping}", "JsonCollector")

    def collect_from_file(self, file_path: Path) -> List[LogEvent]:
        """从指定文件采集日志

        Args:
            file_path: 日志文件路径

        Returns:
            采集到的事件列表
        """
        if not file_path.exists():
            self._logger.error(f"日志文件不存在: {file_path}", "JsonCollector")
            return []

        events = []
        line_number = 0
        current_position = 0
        start_time = datetime.now()

        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                # 从上次位置继续读取
                f.seek(self._last_position)
                current_position = self._last_position

                while True:
                    # 记录行开始位置
                    line_start = f.tell()

                    # 读取一行
                    line = f.readline()
                    if not line:  # EOF
                        break

                    line_number += 1
                    line = line.strip()
                    current_position = f.tell()

                    # 跳过空行
                    if not line:
                        continue

                    # 解析 JSON 行
                    event = self.parse_json_line(line)
                    if event:
                        events.append(event)

                    # 达到批次大小
                    if len(events) >= self._batch_size:
                        break

                # 更新最后位置
                self._last_position = current_position

        except Exception as e:
            self._logger.error(
                f"读取日志文件失败 | file={file_path}, error={e}",
                "JsonCollector",
                exc=e
            )
            return []

        # 记录采集日志
        duration_ms = (datetime.now() - start_time).total_seconds() * 1000
        self._logger.info(
            f"JSON日志采集完成 | file={file_path.name}, events={len(events)}, "
            f"lines={line_number}, 耗时={duration_ms:.1f}ms",
            "JsonCollector"
        )

        return events

    def collect(self, batch_size: Optional[int] = None) -> List[LogEvent]:
        """采集一批日志事件

        Args:
            batch_size: 批次大小，默认使用配置值

        Returns:
            采集到的事件列表
        """
        if not self._file_path:
            self._logger.warning("未设置日志文件路径", "JsonCollector")
            return []

        batch_size = batch_size or self._batch_size
        self._batch_size = batch_size

        return self.collect_from_file(self._file_path)

    def parse_json_line(self, json_line: str) -> Optional[LogEvent]:
        """解析单行 JSON 并转换为 LogEvent

        Args:
            json_line: JSON 格式的日志行

        Returns:
            LogEvent 对象，解析失败返回 None
        """
        try:
            # 解析 JSON
            data = json.loads(json_line)

            # 提取字段
            timestamp = self._extract_timestamp(data)
            event_id = self._extract_field(data, "event_id", 0)
            level = self._extract_field(data, "level", self._default_level)
            source = self._extract_field(data, "source", self._default_source)
            description = self._extract_field(data, "message", "")
            task_category = self._extract_field(data, "task_category", source)
            computer = self._extract_field(data, "computer", None)
            user = self._extract_field(data, "user", None)
            channel = self._extract_field(data, "channel", source)

            # 如果没有描述，尝试使用其他字段
            if not description:
                description = self._extract_field(data, "description", json_line[:100])

            # 验证必需字段
            if not timestamp:
                self._parse_errors += 1
                self._logger.debug(
                    f"缺少时间戳字段，跳过此行: {json_line[:50]}...",
                    "JsonCollector"
                )
                return None

            # 创建 LogEvent
            event = LogEvent(
                timestamp=timestamp,
                event_id=int(event_id) if event_id else 0,
                level=str(level),
                source=str(source),
                task_category=str(task_category),
                description=str(description),
                raw_xml=json_line,  # 保存原始 JSON
                computer=str(computer) if computer else None,
                user=str(user) if user else None,
                channel=str(channel),
                record_number=0,  # JSON 日志没有记录号
            )

            return event

        except json.JSONDecodeError as e:
            self._parse_errors += 1
            self._invalid_json_lines.append(json_line[:50])
            self._logger.debug(
                f"JSON解析失败 | line={json_line[:50]}..., error={e}",
                "JsonCollector"
            )
            return None

        except Exception as e:
            self._parse_errors += 1
            self._logger.error(
                f"解析JSON行失败 | line={json_line[:50]}..., error={e}",
                "JsonCollector",
                exc=e
            )
            return None

    def _extract_field(
        self,
        data: Dict[str, Any],
        target_field: str,
        default: Any = None
    ) -> Any:
        """从 JSON 数据中提取字段

        根据字段映射配置，从 JSON 数据中提取对应字段的值。

        Args:
            data: JSON 解析后的字典
            target_field: LogEvent 字段名
            default: 默认值

        Returns:
            字段值
        """
        # 首先检查数据中是否直接有目标字段名
        if target_field in data:
            return data[target_field]

        # 查找映射到目标字段的 JSON 字段名
        # field_mapping: JSON字段 -> LogEvent字段
        for json_key, log_event_field in self._field_mapping.items():
            if log_event_field == target_field and json_key in data:
                return data[json_key]

        return default

    def _extract_timestamp(self, data: Dict[str, Any]) -> Optional[datetime]:
        """从 JSON 数据中提取时间戳

        支持多种时间格式，自动尝试解析。

        Args:
            data: JSON 解析后的字典

        Returns:
            datetime 对象，解析失败返回 None
        """
        # 查找时间字段
        time_value = self._extract_field(data, "timestamp")
        if not time_value:
            return None

        # 如果已经是 datetime 对象
        if isinstance(time_value, datetime):
            return time_value

        # 如果是整数/浮点数（Unix 时间戳）
        if isinstance(time_value, (int, float)):
            try:
                # 处理秒级和毫秒级时间戳
                if time_value > 1e10:  # 毫秒级时间戳
                    time_value = time_value / 1000
                return datetime.fromtimestamp(time_value)
            except (ValueError, OSError):
                pass

        # 如果是字符串，尝试多种格式
        if isinstance(time_value, str):
            for fmt in self.TIME_FORMATS:
                try:
                    return datetime.strptime(time_value, fmt)
                except ValueError:
                    continue

        return None

    def reset_position(self) -> None:
        """重置文件读取位置

        下次采集将从文件开头开始。
        """
        self._last_position = 0
        self._logger.debug("重置文件读取位置", "JsonCollector")

    @property
    def statistics(self) -> Dict[str, Any]:
        """获取采集统计信息"""
        base_stats = super().statistics
        return {
            **base_stats,
            "parse_errors": self._parse_errors,
            "file_path": str(self._file_path) if self._file_path else None,
            "last_position": self._last_position,
        }


# 导出
__all__ = ["JsonLogCollector"]
