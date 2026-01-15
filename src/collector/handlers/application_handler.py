# -*- coding: utf-8 -*-
"""Application日志源处理器

处理Windows Application事件日志。
使用标准格式，有Level字段。
"""

from typing import Optional, Dict, Any

try:
    import win32con
    WIN32_AVAILABLE = True
except ImportError:
    WIN32_AVAILABLE = False

from .base_handler import SourceHandler, HandlerResult
from ...models.log_event import LogEvent
from ...models.event_level import EventLevel
from ...models.event_source import EventSource


class ApplicationHandler(SourceHandler):
    """Application日志源处理器

    处理Windows Application事件日志。
    使用标准格式，直接从EventType字段获取级别。
    """

    # 标准格式级别映射
    LEVEL_MAP = {
        "Error": EventLevel.ERROR,
        "Warning": EventLevel.WARNING,
        "Information": EventLevel.INFO,
        "Success": EventLevel.INFO,
        "Failure": EventLevel.ERROR,
    }

    # win32con常量映射
    if WIN32_AVAILABLE:
        WIN32_LEVEL_MAP = {
            win32con.EVENTLOG_ERROR_TYPE: EventLevel.ERROR,
            win32con.EVENTLOG_WARNING_TYPE: EventLevel.WARNING,
            win32con.EVENTLOG_INFORMATION_TYPE: EventLevel.INFO,
            win32con.EVENTLOG_AUDIT_SUCCESS: EventLevel.INFO,
            win32con.EVENTLOG_AUDIT_FAILURE: EventLevel.ERROR,
        }

    @property
    def source_type(self) -> EventSource:
        """返回处理器对应的日志源类型"""
        return EventSource.APPLICATION

    @property
    def channel_name(self) -> str:
        """返回Windows事件日志通道名称"""
        return "Application"

    def can_handle(self, channel: str) -> bool:
        """判断是否能处理指定通道"""
        return channel.lower() in ("application", "应用程序")

    def extract_level(self, event_data: Dict[str, Any]) -> Optional[EventLevel]:
        """从原始事件数据提取事件级别"""
        # 优先使用EventType字段
        if "EventType" in event_data:
            event_type = event_data["EventType"]
            return self.WIN32_LEVEL_MAP.get(event_type) if WIN32_AVAILABLE else None

        # 尝试从level字符串获取
        if "level" in event_data:
            level_str = event_data["level"]
            return EventLevel.from_string(level_str)

        return None

    def normalize_event(self, event_data: Dict[str, Any]) -> HandlerResult:
        """将原始事件数据标准化为LogEvent"""
        try:
            # 提取基本信息
            event_id = int(event_data.get("EventID", 0))
            if event_id < 0:
                self._record_skip()
                return HandlerResult(
                    success=False,
                    event=None,
                    handler_name=self.get_name(),
                    error=f"无效的事件ID: {event_id}"
                )

            # 提取级别
            level = self.extract_level(event_data)
            if level is None:
                # 尝试从EventType映射
                event_type = event_data.get("EventType", "")
                level_str = self.LEVEL_MAP.get(event_type, EventLevel.INFO)
                level = level_str if isinstance(level_str, EventLevel) else EventLevel.from_string(str(level_str))

            # 构建LogEvent
            event = LogEvent(
                timestamp=event_data.get("timestamp"),
                event_id=event_id,
                level=level.en_name if level else "Information",
                source=event_data.get("SourceName", ""),
                task_category=event_data.get("Category", ""),
                description=self._extract_description(event_data),
                computer=event_data.get("ComputerName", ""),
                user=event_data.get("User"),
                channel="application"
            )

            self._record_success()
            return HandlerResult(
                success=True,
                event=event,
                handler_name=self.get_name()
            )

        except Exception as e:
            self._record_error()
            return HandlerResult(
                success=False,
                event=None,
                handler_name=self.get_name(),
                error=str(e)
            )

    def _extract_description(self, event_data: Dict[str, Any]) -> str:
        """提取事件描述"""
        if "StringInserts" in event_data and event_data["StringInserts"]:
            if isinstance(event_data["StringInserts"], list):
                return "\n".join(event_data["StringInserts"])
            return str(event_data["StringInserts"])
        return ""
