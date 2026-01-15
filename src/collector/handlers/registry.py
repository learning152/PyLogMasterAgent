# -*- coding: utf-8 -*-
"""日志源处理器注册表

管理所有日志源处理器的注册、查找和调用。
"""

from typing import Dict, Optional, Type, List
from pathlib import Path

from .base_handler import SourceHandler, HandlerResult
from ...models.event_source import EventSource
from ...agent.app_logger import get_logger


# 全局注册表实例
_registry: Optional["SourceHandlerRegistry"] = None


class SourceHandlerRegistry:
    """日志源处理器注册表

    管理所有日志源处理器的注册、查找和调用。

    职责：
    1. 处理器注册：注册新的日志源处理器
    2. 处理器查找：根据通道名称查找处理器
    3. 处理器调用：调用处理器处理事件
    4. 自动发现：自动发现并注册内置处理器
    """

    def __init__(self):
        """初始化注册表"""
        self._handlers: Dict[str, SourceHandler] = {}
        self._handlers_by_source: Dict[EventSource, SourceHandler] = {}
        self._logger = get_logger()

        # 自动注册内置处理器
        self._register_builtin_handlers()

    def _register_builtin_handlers(self) -> None:
        """自动注册内置处理器"""
        try:
            from .application_handler import ApplicationHandler
            from .system_handler import SystemHandler
            from .security_handler import SecurityHandler
            from .setup_handler import SetupHandler

            self.register(ApplicationHandler())
            self.register(SystemHandler())
            self.register(SecurityHandler())
            self.register(SetupHandler())

            self._logger.info(
                f"内置处理器注册完成: {len(self._handlers)} 个",
                "HandlerRegistry"
            )
        except ImportError as e:
            self._logger.warning(f"内置处理器导入失败: {e}", "HandlerRegistry")

    def register(self, handler: SourceHandler) -> None:
        """注册处理器

        Args:
            handler: 处理器实例
        """
        handler_name = handler.get_name()
        channel = handler.channel_name
        source_type = handler.source_type

        self._handlers[channel.lower()] = handler
        self._handlers_by_source[source_type] = handler

        self._logger.debug(
            f"注册处理器: {handler_name} -> {channel}",
            "HandlerRegistry"
        )

    def register_class(self, handler_class: Type[SourceHandler]) -> None:
        """注册处理器类（自动实例化）

        Args:
            handler_class: 处理器类
        """
        handler = handler_class()
        self.register(handler)

    def unregister(self, channel: str) -> bool:
        """注销处理器

        Args:
            channel: 通道名称

        Returns:
            是否注销成功
        """
        channel_lower = channel.lower()
        if channel_lower in self._handlers:
            handler = self._handlers[channel_lower]
            del self._handlers[channel_lower]

            # 从source映射中移除
            if handler.source_type in self._handlers_by_source:
                del self._handlers_by_source[handler.source_type]

            self._logger.debug(f"注销处理器: {channel}", "HandlerRegistry")
            return True
        return False

    def get_handler(self, channel: str) -> Optional[SourceHandler]:
        """根据通道名称获取处理器

        Args:
            channel: 通道名称

        Returns:
            处理器实例，未找到返回None
        """
        return self._handlers.get(channel.lower())

    def get_handler_by_source(self, source: EventSource) -> Optional[SourceHandler]:
        """根据EventSource获取处理器

        Args:
            source: EventSource枚举

        Returns:
            处理器实例，未找到返回None
        """
        return self._handlers_by_source.get(source)

    def get_all_handlers(self) -> Dict[str, SourceHandler]:
        """获取所有已注册的处理器

        Returns:
            {通道名称: 处理器}字典
        """
        return self._handlers.copy()

    def get_enabled_channels(self) -> List[str]:
        """获取所有已启用处理器的通道名称

        Returns:
            通道名称列表
        """
        return [
            handler.channel_name
            for handler in self._handlers.values()
            if handler.is_enabled()
        ]

    def can_handle(self, channel: str) -> bool:
        """判断是否有处理器能处理指定通道

        Args:
            channel: 通道名称

        Returns:
            是否有处理器能处理
        """
        return channel.lower() in self._handlers

    def normalize_event(
        self,
        channel: str,
        event_data: Dict
    ) -> HandlerResult:
        """使用对应处理器标准化事件

        Args:
            channel: 通道名称
            event_data: 原始事件数据

        Returns:
            HandlerResult
        """
        handler = self.get_handler(channel)
        if handler is None:
            return HandlerResult(
                success=False,
                event=None,
                handler_name="None",
                error=f"未找到通道 {channel} 的处理器"
            )

        if not handler.is_enabled():
            return HandlerResult(
                success=False,
                event=None,
                handler_name=handler.get_name(),
                error=f"处理器 {handler.get_name()} 已禁用"
            )

        return handler.normalize_event(event_data)

    def extract_level(self, channel: str, event_data: Dict) -> Optional:
        """使用对应处理器提取事件级别

        Args:
            channel: 通道名称
            event_data: 原始事件数据

        Returns:
            EventLevel或None
        """
        handler = self.get_handler(channel)
        if handler is None or not handler.is_enabled():
            return None
        return handler.extract_level(event_data)

    def enable_handler(self, channel: str) -> bool:
        """启用处理器

        Args:
            channel: 通道名称

        Returns:
            是否成功
        """
        handler = self.get_handler(channel)
        if handler:
            handler.enable()
            self._logger.debug(f"启用处理器: {channel}", "HandlerRegistry")
            return True
        return False

    def disable_handler(self, channel: str) -> bool:
        """禁用处理器

        Args:
            channel: 通道名称

        Returns:
            是否成功
        """
        handler = self.get_handler(channel)
        if handler:
            handler.disable()
            self._logger.debug(f"禁用处理器: {channel}", "HandlerRegistry")
            return True
        return False

    def get_stats(self) -> Dict:
        """获取所有处理器的统计信息

        Returns:
            {处理器名称: 统计信息}字典
        """
        return {
            handler.get_name(): handler.get_stats()
            for handler in self._handlers.values()
        }

    def reset_all_stats(self) -> None:
        """重置所有处理器的统计信息"""
        for handler in self._handlers.values():
            handler.reset_stats()

    def discover_and_register(self, plugin_dir: Optional[Path] = None) -> int:
        """发现并注册外部插件处理器

        Args:
            plugin_dir: 插件目录路径，None表示只使用内置处理器

        Returns:
            新注册的处理器数量
        """
        if plugin_dir is None or not plugin_dir.exists():
            return 0

        count = 0
        # TODO: 实现插件发现逻辑
        # 可以通过importlib动态加载插件模块
        self._logger.info(f"外部插件发现功能待实现: {plugin_dir}", "HandlerRegistry")
        return count


def get_registry() -> SourceHandlerRegistry:
    """获取全局注册表实例（单例模式）

    Returns:
        SourceHandlerRegistry实例
    """
    global _registry
    if _registry is None:
        _registry = SourceHandlerRegistry()
    return _registry


def reset_registry() -> None:
    """重置全局注册表（主要用于测试）"""
    global _registry
    _registry = None
