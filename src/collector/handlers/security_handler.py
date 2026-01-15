# -*- coding: utf-8 -*-
"""Security日志源处理器

处理Windows Security事件日志。
Security日志使用特殊格式，需要通过关键字推断事件级别。
"""

from typing import Optional, Dict, Any

from .base_handler import SourceHandler, HandlerResult
from ...models.log_event import LogEvent
from ...models.event_level import EventLevel
from ...models.event_source import EventSource


class SecurityHandler(SourceHandler):
    """Security日志源处理器

    处理Windows Security事件日志。
    Security日志没有标准Level字段，需要通过关键字推断级别。
    """

    # Security日志关键字到级别的映射
    # 用于从Security日志的描述或关键字推断级别
    KEYWORD_MAPPING: Dict[str, EventLevel] = {
        # 审核失败 → WARNING（潜在安全问题）
        "审核失败": EventLevel.WARNING,
        "failure": EventLevel.WARNING,
        "failed": EventLevel.WARNING,
        "denied": EventLevel.WARNING,
        "拒绝": EventLevel.WARNING,

        # 审核成功 → INFO（正常操作）
        "审核成功": EventLevel.INFO,
        "success": EventLevel.INFO,
        "succeeded": EventLevel.INFO,

        # 特殊安全事件 → CRITICAL
        "特权": EventLevel.CRITICAL,
        "privilege": EventLevel.CRITICAL,
        "管理员": EventLevel.CRITICAL,
        "administrator": EventLevel.CRITICAL,
        "帐户": EventLevel.CRITICAL,
        "account": EventLevel.CRITICAL,

        # 清除日志 → CRITICAL（可能恶意行为）
        "清除": EventLevel.CRITICAL,
        "clear": EventLevel.CRITICAL,
        "delete": EventLevel.CRITICAL,

        # 特殊登录事件
        "登录": EventLevel.INFO,
        "logon": EventLevel.INFO,
        "注销": EventLevel.INFO,
        "logoff": EventLevel.INFO,

        # 特权使用
        "特权使用": EventLevel.WARNING,
        "privileged": EventLevel.WARNING,
    }

    @property
    def source_type(self) -> EventSource:
        """返回处理器对应的日志源类型"""
        return EventSource.SECURITY

    @property
    def channel_name(self) -> str:
        """返回Windows事件日志通道名称"""
        return "Security"

    def can_handle(self, channel: str) -> bool:
        """判断是否能处理指定通道"""
        return channel.lower() in ("security", "安全")

    def extract_level(self, event_data: Dict[str, Any]) -> Optional[EventLevel]:
        """从原始事件数据提取事件级别

        Security日志通过关键字推断级别：
        1. 优先通过描述中的关键字推断
        2. 如果没有匹配的关键字，尝试从原始level字段推断
        3. 默认返回INFO
        """
        # 1. 通过描述中的关键字推断
        description = self._extract_description(event_data)
        if description:
            description_lower = description.lower()
            for keyword, level in self.KEYWORD_MAPPING.items():
                if keyword.lower() in description_lower:
                    return level

        # 2. 尝试从原始level推断
        if "level" in event_data:
            level_str = event_data["level"]
            return EventLevel.from_string(level_str)

        # 3. 默认INFO
        return EventLevel.INFO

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

            # 提取级别（通过关键字推断）
            level = self.extract_level(event_data)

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
                channel="security"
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

    def infer_level_from_keywords(self, description: str) -> EventLevel:
        """从描述文本推断事件级别

        Args:
            description: 事件描述文本

        Returns:
            推断出的EventLevel
        """
        if not description:
            return EventLevel.INFO

        description_lower = description.lower()
        for keyword, level in self.KEYWORD_MAPPING.items():
            if keyword.lower() in description_lower:
                return level

        return EventLevel.INFO
