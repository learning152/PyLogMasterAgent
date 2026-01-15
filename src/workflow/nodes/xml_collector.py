# -*- coding: utf-8 -*-
"""XML 格式日志采集器

支持将 XML 格式日志文件解析为 LogEvent 对象。
支持自定义字段映射配置。
"""

import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict, Any

from ...models.log_event import LogEvent
from ...agent.app_logger import get_logger


class XmlLogCollector:
    """XML 日志采集器

    从 XML 文件中读取日志条目并转换为 LogEvent 对象。
    支持自定义字段映射，将 XML 元素/属性映射到 LogEvent 字段。
    """

    # 默认字段映射配置
    DEFAULT_FIELD_MAPPING = {
        "@timestamp": "timestamp",    # XML 属性 -> LogEvent.timestamp
        "@time": "timestamp",         # 备用时间属性
        "timestamp": "timestamp",     # XML 元素 -> LogEvent.timestamp
        "time": "timestamp",          # 备用时间元素
        "@event_id": "event_id",      # XML 属性 -> LogEvent.event_id
        "event_id": "event_id",       # XML 元素 -> LogEvent.event_id
        "@id": "event_id",            # 备用 ID 属性
        "id": "event_id",             # 备用 ID 元素
        "@level": "level",            # XML 属性 -> LogEvent.level
        "level": "level",             # XML 元素 -> LogEvent.level
        "@severity": "level",         # 备用级别属性
        "severity": "level",          # 备用级别元素
        "@source": "source",          # XML 属性 -> LogEvent.source
        "source": "source",           # XML 元素 -> LogEvent.source
        "@logger": "source",          # 备用来源属性
        "logger": "source",           # 备用来源元素
        "@message": "description",    # XML 属性 -> LogEvent.description
        "message": "description",     # XML 元素 -> LogEvent.description
        "msg": "description",         # 备用消息元素
        "@category": "task_category", # XML 属性 -> LogEvent.task_category
        "category": "task_category",  # XML 元素 -> LogEvent.task_category
        "@computer": "computer",      # XML 属性 -> LogEvent.computer
        "computer": "computer",       # XML 元素 -> LogEvent.computer
        "@host": "computer",          # 备用主机属性
        "host": "computer",           # 备用主机元素
    }

    def __init__(
        self,
        field_mapping: Optional[Dict[str, str]] = None,
        entry_tag: str = "entry",
        encoding: str = "utf-8"
    ):
        """初始化 XML 日志采集器

        Args:
            field_mapping: 字段映射配置，格式: {"XML字段": "LogEvent字段"}
                          以 @ 开头的键表示 XML 属性，否则表示 XML 子元素
                          如果为 None，使用默认映射
            entry_tag: XML 日志条目的标签名（默认 "entry"）
            encoding: 文件编码（默认 "utf-8"）
        """
        self._field_mapping = field_mapping or self.DEFAULT_FIELD_MAPPING.copy()
        self._entry_tag = entry_tag
        self._encoding = encoding
        self._logger = get_logger()

        # 统计信息
        self._parse_errors = 0
        self._total_parsed = 0

        self._logger.debug(
            f"XmlLogCollector初始化完成 | entry_tag={entry_tag}, "
            f"mapping_count={len(self._field_mapping)}",
            "XmlCollector"
        )

    def collect_from_file(self, file_path: Path) -> List[LogEvent]:
        """从 XML 文件采集日志事件

        Args:
            file_path: XML 日志文件路径

        Returns:
            解析成功的事件列表
        """
        if not isinstance(file_path, Path):
            file_path = Path(file_path)

        if not file_path.exists():
            self._logger.error(
                f"XML文件不存在 | file={file_path}",
                "XmlCollector"
            )
            return []

        if not file_path.is_file():
            self._logger.error(
                f"路径不是文件 | file={file_path}",
                "XmlCollector"
            )
            return []

        events: List[LogEvent] = []

        try:
            # 解析 XML 文件
            tree = ET.parse(file_path)
            root = tree.getroot()

            # 查找所有日志条目
            for entry_element in root.iter(self._entry_tag):
                event = self.parse_xml_entry(entry_element)
                if event:
                    events.append(event)
                    self._total_parsed += 1
                else:
                    self._parse_errors += 1

            self._logger.info(
                f"XML采集完成 | file={file_path.name}, "
                f"events={len(events)}, errors={self._parse_errors}",
                "XmlCollector"
            )

        except ET.ParseError as e:
            self._logger.error(
                f"XML解析失败 | file={file_path.name}, error={e}",
                "XmlCollector",
                exc=e
            )
        except Exception as e:
            self._logger.error(
                f"读取XML文件异常 | file={file_path.name}, error={e}",
                "XmlCollector",
                exc=e
            )

        return events

    def parse_xml_entry(self, element: ET.Element) -> Optional[LogEvent]:
        """解析 XML 日志条目并转换为 LogEvent

        Args:
            element: XML 元素对象

        Returns:
            LogEvent 对象，解析失败返回 None
        """
        try:
            # 提取字段数据
            field_data: Dict[str, Any] = {}

            # 遍历字段映射配置
            for xml_field, event_field in self._field_mapping.items():
                value = None

                if xml_field.startswith("@"):
                    # XML 属性（去掉 @ 前缀）
                    attr_name = xml_field[1:]
                    value = element.get(attr_name)
                else:
                    # XML 子元素
                    child = element.find(xml_field)
                    if child is not None:
                        # 如果子元素有文本内容，获取文本
                        if child.text and child.text.strip():
                            value = child.text.strip()
                        # 如果子元素有属性，也可以获取属性
                        # 这里简化处理，只获取文本

                # 保存有效值
                if value is not None:
                    field_data[event_field] = value

            # 转换字段为 LogEvent 类型
            timestamp = self._parse_timestamp(field_data.get("timestamp"))
            event_id = self._parse_event_id(field_data.get("event_id"))
            level = field_data.get("level", "Information")
            source = field_data.get("source", "Unknown")
            task_category = field_data.get("task_category", "")
            description = field_data.get("description", "")
            computer = field_data.get("computer")
            raw_xml = ET.tostring(element, encoding="unicode")

            # 验证必需字段
            if timestamp is None:
                self._logger.debug(
                    f"缺少时间戳 | element={element.tag}, "
                    f"available_fields={list(field_data.keys())}",
                    "XmlCollector"
                )
                return None

            if not event_id:
                # event_id 可以为 0，但不能是 None 或空字符串
                event_id = 0

            if not source or source == "Unknown":
                # source 是必需字段，不允许使用默认值
                # 这样可以过滤掉缺少 source 的无效条目
                self._logger.debug(
                    f"缺少有效来源 | element={element.tag}, source={source}",
                    "XmlCollector"
                )
                return None

            # 创建 LogEvent 对象
            event = LogEvent(
                timestamp=timestamp,
                event_id=event_id,
                level=level,
                source=source,
                task_category=task_category or source,
                description=description or f"Event from {source}",
                raw_xml=raw_xml,
                computer=computer,
                channel="XML",  # XML 日志源
                record_number=0,  # XML 文件没有 record_number
            )

            return event

        except Exception as e:
            self._logger.error(
                f"解析XML条目失败 | element={element.tag}, error={e}",
                "XmlCollector",
                exc=e
            )
            return None

    def _parse_timestamp(self, value: Any) -> Optional[datetime]:
        """解析时间戳

        支持多种格式：
        - ISO 8601: 2026-01-05T10:30:00Z
        - 带时区: 2026-01-05 10:30:00+08:00
        - 简单格式: 2026-01-05 10:30:00
        - Unix 时间戳: 1736085000

        Args:
            value: 时间值

        Returns:
            datetime 对象，解析失败返回 None
        """
        if value is None:
            return None

        # 如果已经是 datetime 对象
        if isinstance(value, datetime):
            return value

        # 如果是数字（Unix 时间戳）
        if isinstance(value, (int, float)):
            try:
                # 使用 UTC 时间解析 Unix 时间戳
                import calendar
                return datetime.utcfromtimestamp(value)
            except (ValueError, OSError):
                return None

        # 如果是字符串，尝试多种格式
        if isinstance(value, str):
            # ISO 8601 格式
            if "T" in value:
                try:
                    # 处理时区
                    if value.endswith("Z"):
                        value = value[:-1] + "+00:00"
                    return datetime.fromisoformat(value)
                except ValueError:
                    pass

            # 常见格式列表
            formats = [
                "%Y-%m-%d %H:%M:%S",       # 2026-01-05 10:30:00
                "%Y-%m-%d %H:%M:%S.%f",   # 2026-01-05 10:30:00.123
                "%Y/%m/%d %H:%M:%S",       # 2026/01/05 10:30:00
                "%d/%m/%Y %H:%M:%S",       # 05/01/2026 10:30:00
                "%m/%d/%Y %H:%M:%S",       # 01/05/2026 10:30:00
            ]

            for fmt in formats:
                try:
                    return datetime.strptime(value, fmt)
                except ValueError:
                    continue

        return None

    def _parse_event_id(self, value: Any) -> int:
        """解析事件 ID

        Args:
            value: 事件 ID 值

        Returns:
            整数事件 ID，解析失败返回 0
        """
        if value is None:
            return 0

        if isinstance(value, int):
            return value

        if isinstance(value, str):
            try:
                return int(value)
            except ValueError:
                return 0

        return 0

    @property
    def field_mapping(self) -> Dict[str, str]:
        """获取字段映射配置"""
        return self._field_mapping.copy()

    def set_field_mapping(self, mapping: Dict[str, str]) -> None:
        """设置字段映射配置

        Args:
            mapping: 新的字段映射配置
        """
        self._field_mapping = mapping.copy()
        self._logger.debug(
            f"字段映射已更新 | mapping_count={len(mapping)}",
            "XmlCollector"
        )

    @property
    def statistics(self) -> Dict[str, int]:
        """获取统计信息"""
        return {
            "total_parsed": self._total_parsed,
            "parse_errors": self._parse_errors,
        }

    def reset_statistics(self) -> None:
        """重置统计信息"""
        self._parse_errors = 0
        self._total_parsed = 0


# 导出
__all__ = ["XmlLogCollector"]
