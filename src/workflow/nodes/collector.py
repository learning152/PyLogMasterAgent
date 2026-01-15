# -*- coding: utf-8 -*-
"""日志采集节点

批次驱动的日志采集节点，支持多日志源切换和偏移量跟踪。
"""

from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict, Any
import time
import traceback

try:
    import win32evtlog
    import win32con
    import win32evtlogutil
    import xml.etree.ElementTree as ET
    WIN32_AVAILABLE = True
    WEVTAPI_AVAILABLE = True
except ImportError:
    WIN32_AVAILABLE = False
    WEVTAPI_AVAILABLE = False

from .base import CollectorNode, NodeResult
from ...models.log_event import LogEvent
from ...repository.position_repository import PositionRepository
from ...agent.app_logger import get_logger


class LogCollectorNode(CollectorNode):
    """日志采集节点

    批次驱动的日志采集节点，从 Windows 事件日志中采集数据。
    支持多日志源切换和采集偏移量跟踪。
    """

    def __init__(self, name: str = "log_collector", config: Optional[Dict[str, Any]] = None):
        """初始化日志采集节点

        Args:
            name: 节点名称
            config: 节点配置，包含:
                - sources: 日志源列表，如 ["Application", "System", "Security"]
                - db_path: 数据库路径
                - batch_size: 批次大小
                - enable_position_tracking: 是否启用位置跟踪
        """
        super().__init__(name, config)

        # 规范化配置：确保 config 不为 None
        config = config or {}

        # 配置
        self._db_path = Path(config.get("db_path", "data/logs.db"))
        self._batch_size = config.get("batch_size", 100)
        self._enable_position_tracking = config.get("enable_position_tracking", True)

        # 日志源列表（从父类继承）
        self._sources: List[str] = config.get("sources", ["Application"])

        # 位置仓库（用于跟踪采集偏移量）
        if self._enable_position_tracking:
            self._position_repo = PositionRepository(self._db_path)
        else:
            self._position_repo = None

        # 采集统计
        self._collection_stats = {
            "total_collected": 0,
            "total_errors": 0,
            "last_collect_time": None,
            "source_stats": {source: 0 for source in self._sources},
        }

        # 事件级别映射
        self._level_map = {
            win32con.EVENTLOG_ERROR_TYPE: "Error",
            win32con.EVENTLOG_WARNING_TYPE: "Warning",
            win32con.EVENTLOG_INFORMATION_TYPE: "Information",
            win32con.EVENTLOG_AUDIT_SUCCESS: "Success",
            win32con.EVENTLOG_AUDIT_FAILURE: "Failure",
        } if WIN32_AVAILABLE else {}

        # 解析错误限流：避免相同错误导致日志爆炸
        self._parse_errors: Dict[str, int] = {}  # error_type -> count
        self._last_error_log_time: float = 0  # 上次记录错误日志的时间
        self._error_log_interval: float = 5.0  # 错误日志最小间隔（秒）
        self._max_error_summary_size: int = 10  # 摘要中显示的最大错误类型数

        self._logger = get_logger()
        self._logger.info(
            f"LogCollectorNode初始化完成 | sources={self._sources}, batch_size={self._batch_size}",
            "Collector"
        )

    @property
    def statistics(self) -> Dict[str, Any]:
        """获取采集统计信息"""
        return {
            "total_processed": self._total_processed,
            "total_errors": self._total_errors,
            "error_count": self._error_count,
            "consecutive_errors": self._consecutive_errors,
            "collection_stats": self._collection_stats,
        }

    @property
    def collection_stats(self) -> Dict[str, Any]:
        """获取采集统计"""
        return self._collection_stats.copy()

    def can_execute(self) -> bool:
        """检查是否可以执行

        需要满足：启用、未暂停、连续错误未超限、win32evtlog可用

        Returns:
            是否可以执行
        """
        if not WIN32_AVAILABLE:
            return False

        return super().can_execute()

    def collect(self, batch_size: Optional[int] = None) -> List[LogEvent]:
        """采集一批日志事件

        Args:
            batch_size: 批次大小，默认使用配置值

        Returns:
            采集到的事件列表
        """
        if not WIN32_AVAILABLE:
            self._logger.warning("win32evtlog模块不可用", "Collector")
            return []

        batch_size = batch_size or self._batch_size
        all_events: List[LogEvent] = []

        # 从当前日志源采集
        source = self.current_source
        events = self._collect_from_source(source, batch_size)
        all_events.extend(events)

        # 如果当前源没有事件，尝试切换到下一个源
        if not events and len(self._sources) > 1:
            next_source = self.switch_source()
            if next_source and next_source != source:
                self._logger.debug(f"切换日志源 | {source} -> {next_source}", "Collector")
                events = self._collect_from_source(next_source, batch_size)
                all_events.extend(events)

        return all_events

    def _collect_from_source(self, source: str, batch_size: int) -> List[LogEvent]:
        """从指定日志源采集事件

        Args:
            source: 日志源（通道）名称
            batch_size: 批次大小

        Returns:
            采集到的事件列表
        """
        events: List[LogEvent] = []
        handle = None

        try:
            # 打开事件日志
            handle = win32evtlog.OpenEventLog(None, source)

            # 读取事件（倒序：从最新到最旧）
            flags = win32evtlog.EVENTLOG_SEQUENTIAL_READ | win32evtlog.EVENTLOG_BACKWARDS_READ
            event_count = 0

            while event_count < batch_size:
                try:
                    raw_events = win32evtlog.ReadEventLog(handle, flags, 0)
                    if not raw_events:
                        break

                    for raw_event in raw_events:
                        event = self._parse_raw_event(raw_event, source)
                        if event:
                            events.append(event)
                            event_count += 1

                            # 更新采集位置（用于断点续传）
                            if event.record_number and self._position_repo:
                                self._position_repo.set_position(
                                    channel=source,
                                    record_id=event.event_id,
                                    record_number=event.record_number,
                                    record_count=1,
                                )

                            # 达到批次大小，停止采集
                            if event_count >= batch_size:
                                break

                except Exception as e:
                    self._logger.error(f"读取事件异常 | source={source}, error={e}", "Collector", exc=e)
                    break

            self._logger.debug(
                f"采集完成 | source={source}, events={len(events)}",
                "Collector"
            )

        except Exception as e:
            self._logger.error(f"采集失败 | source={source}, error={e}", "Collector", exc=e)
            self._collection_stats["total_errors"] += 1

        finally:
            if handle:
                win32evtlog.CloseEventLog(handle)

        # 更新统计
        self._collection_stats["total_collected"] += len(events)
        self._collection_stats["last_collect_time"] = datetime.now().isoformat()
        self._collection_stats["source_stats"][source] = (
            self._collection_stats["source_stats"].get(source, 0) + len(events)
        )

        return events

    def _convert_win32_time(self, time_value: Any) -> Optional[datetime]:
        """转换 win32evtlog 时间值为 Python datetime

        Args:
            time_value: win32evtlog 返回的时间值（可能是多种类型）

        Returns:
            Python datetime 对象，转换失败返回 None
        """
        try:
            # 类型1: 整数/浮点数（Unix 时间戳）
            if isinstance(time_value, (int, float)):
                return datetime.fromtimestamp(time_value)

            # 类型2: pywintypes.Time 对象（FILETIME 格式，有 Format() 方法）
            if hasattr(time_value, 'Format'):
                time_formats = ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M:%S.%f', '%a %b %d %H:%M:%S %Y')
                for fmt in time_formats:
                    try:
                        time_str = time_value.Format(fmt)
                        return datetime.strptime(time_str, fmt)
                    except Exception:
                        continue

            # 类型3: pywintypes.Time 对象的底层属性（seconds）
            if hasattr(time_value, 'seconds'):
                return datetime.fromtimestamp(time_value.seconds)

            # 类型4: 字符串格式
            if isinstance(time_value, str):
                time_formats = ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M:%S.%f',
                               '%a %b %d %H:%M:%S %Y', '%Y-%m-%dT%H:%M:%S')
                for fmt in time_formats:
                    try:
                        return datetime.strptime(time_value, fmt)
                    except Exception:
                        continue

            return None

        except Exception:
            return None

    def _log_parse_error(self, error_msg: str, error_type: str, exception: Optional[Exception] = None) -> None:
        """记录解析错误，带限流机制

        Args:
            error_msg: 错误消息
            error_type: 错误类型（用于去重统计）
            exception: 异常对象（用于记录堆栈）
        """
        # 统计错误
        error_count = self._parse_errors.get(error_type, 0) + 1
        self._parse_errors[error_type] = error_count

        # 首次出现此类型错误时，记录完整详细信息
        if error_count == 1:
            detail_msg = f"首次错误 | type={error_type}, msg={error_msg}"

            if exception:
                stack_trace = ''.join(traceback.format_exception(
                    type(exception), exception, exception.__traceback__
                ))
                detail_msg += f"\n堆栈信息:\n{stack_trace}"

            self._logger.error(detail_msg, "Collector")

        # 检查是否需要记录汇总日志（限流）
        current_time = time.time()
        if current_time - self._last_error_log_time >= self._error_log_interval:
            total_errors = sum(self._parse_errors.values())
            error_summary = ", ".join(
                f"{k}:{v}" for k, v in list(self._parse_errors.items())[:self._max_error_summary_size]
            )

            self._logger.error(
                f"解析错误汇总 | total={total_errors}, types={error_summary}",
                "Collector"
            )

            # 清空统计，重置计时
            self._parse_errors.clear()
            self._last_error_log_time = current_time

    def _parse_raw_event(self, raw_event: Any, source: str) -> Optional[LogEvent]:
        """解析原始事件数据

        Args:
            raw_event: win32evtlog 原始事件对象
            source: 日志源名称

        Returns:
            解析后的 LogEvent 对象，解析失败返回 None
        """
        try:
            # 提取事件字段（使用 getattr 防止属性缺失导致 AttributeError）
            event_id = getattr(raw_event, 'EventID', 0)
            record_number = getattr(raw_event, 'RecordNumber', 0)
            time_generated = getattr(raw_event, 'TimeGenerated', None)
            event_type = getattr(raw_event, 'EventType', None)
            level_str = self._level_map.get(event_type, "Information")

            # EventID 转换：Windows EventID 是32位无符号整数
            # 1. 将 pywin32 可能返回的有符号整数转为无符号
            if event_id < 0:
                event_id = event_id & 0xFFFFFFFF

            # 2. 提取真实的事件ID（低16位），去除 Qualifier（高16位）
            #    格式: (Qualifier << 16) | EventID
            #    例如: 0x40003012 的真实ID是 0x3012
            original_event_id = event_id
            event_id = event_id & 0xFFFF
            if original_event_id != event_id:
                self._logger.debug(
                    f"EventID 转换 | 原始={original_event_id} (0x{original_event_id:X}), "
                    f"真实ID={event_id} (0x{event_id:X})",
                    "Collector"
                )

            # 转换时间
            timestamp = self._convert_win32_time(time_generated)
            if timestamp is None:
                self._log_parse_error(
                    f"时间转换失败 | event_id={event_id}, source={source}, "
                    f"time_type={type(time_generated).__name__}, time_value={repr(time_generated)}",
                    "time_conversion_error"
                )
                return None

            # 提取字符串参数
            source_name = getattr(raw_event, 'SourceName', source)
            computer_name = getattr(raw_event, 'ComputerName', 'N/A')

            # 提取 StringParam（事件描述字符串列表）
            strings = []
            if hasattr(raw_event, 'StringParam') and raw_event.StringParam:
                try:
                    if isinstance(raw_event.StringParam, (tuple, list)):
                        strings = [str(s) if s is not None else '' for s in raw_event.StringParam]
                    else:
                        strings = [str(raw_event.StringParam)]
                except Exception:
                    strings = []

            # 提取 Data（二进制数据）
            data = None
            if hasattr(raw_event, 'Data'):
                try:
                    data = raw_event.Data
                except Exception:
                    data = None

            # 构建事件描述
            description = " | ".join(strings) if strings else ""
            if data:
                description += f" | Data: {repr(data)}"

            # 【修复】获取完整的事件 XML（如果 WEVTAPI 可用）
            raw_xml = f"{source_name}|{computer_name}|{description}"  # 默认值
            if WEVTAPI_AVAILABLE and hasattr(win32evtlogutil, 'RenderText'):
                try:
                    # 使用 win32evtlogutil 获取事件的 XML 表示
                    # RenderText 返回可读的文本格式
                    # RenderXML 返回 XML 格式
                    rendered_xml = win32evtlogutil.RenderText(raw_event, win32evtlog.EvtRenderEventXml)
                    if rendered_xml:
                        raw_xml = rendered_xml
                except Exception as e:
                    # 如果获取 XML 失败，使用默认的拼接字符串
                    self._logger.debug(
                        f"获取事件XML失败 | event_id={event_id}, error={e}",
                        "Collector"
                    )
                    raw_xml = f"{source_name}|{computer_name}|{description}"

            # 创建 LogEvent
            event = LogEvent(
                timestamp=timestamp,
                event_id=event_id,
                level=level_str,
                source=source_name,
                task_category=source,
                description=description or f"Event {event_id} from {source}",
                raw_xml=raw_xml,  # 使用完整的 XML 或拼接字符串
                computer=computer_name,
                channel=source,          # 设置 channel 为日志通道名称（System/Application/Security等）
                record_number=record_number,
            )

            return event

        except Exception as e:
            error_type = f"parse_error_{type(e).__name__}"
            event_id_for_log = getattr(raw_event, 'EventID', 'N/A') if raw_event else 'N/A'
            self._log_parse_error(
                f"解析事件失败 | event_id={event_id_for_log}, source={source}, error={e}",
                error_type,
                exception=e
            )
            return None

    def get_position(self, source: str) -> Optional[Dict[str, int]]:
        """获取指定日志源的采集位置

        Args:
            source: 日志源名称

        Returns:
            位置信息，包含 record_id, record_number, record_count
        """
        if not self._position_repo:
            return None
        return self._position_repo.get_position(source)

    def reset_position(self, source: Optional[str] = None) -> bool:
        """重置采集位置

        Args:
            source: 日志源名称，None 表示重置所有

        Returns:
            是否成功
        """
        if not self._position_repo:
            return True

        try:
            if source:
                self._position_repo.reset_position(source)
            else:
                for s in self._sources:
                    self._position_repo.reset_position(s)
            return True
        except Exception as e:
            self._logger.error(f"重置采集位置失败 | source={source}, error={e}", "Collector", exc=e)
            return False

    def execute(self, events: List[Any]) -> NodeResult:
        """采集节点不使用此方法，请使用 collect() 代替

        Args:
            events: 未使用

        Returns:
            错误结果
        """
        return NodeResult(
            success=False,
            message="采集节点应使用 collect() 方法"
        )


class MockCollectorNode(CollectorNode):
    """模拟采集节点（用于测试）

    返回预设的模拟事件数据。
    """

    def __init__(self, name: str = "mock_collector", config: Optional[Dict[str, Any]] = None):
        """初始化模拟采集节点

        Args:
            name: 节点名称
            config: 节点配置
        """
        super().__init__(name, config)

        # 规范化配置
        config = config or {}
        self._batch_size = config.get("batch_size", 100)

        # 模拟数据
        self._mock_events: List[LogEvent] = []
        self._mock_index = 0
        self._collect_count = 0

        # 生成模拟事件
        self._generate_mock_events()

        self._logger = get_logger()
        self._logger.debug("MockCollectorNode初始化完成", "Collector")

    def _generate_mock_events(self) -> None:
        """生成模拟事件"""
        from ...models.log_event import LogEvent

        templates = [
            ("System", "Information", "Service started"),
            ("System", "Warning", "Disk space low"),
            ("Application", "Error", "Application crashed"),
            ("Security", "Information", "Login successful"),
            ("Security", "Failure", "Login failed"),
        ]

        now = datetime.now()
        for i, (source, level, description) in enumerate(templates):
            event = LogEvent(
                timestamp=now,
                event_id=1000 + i,
                level=level,
                source=source,
                task_category=source,
                description=f"{description} (Event {i})",
                raw_xml=f"mock_event_{i}",
            )
            self._mock_events.append(event)

    def set_mock_events(self, events: List[LogEvent]) -> None:
        """设置模拟事件

        Args:
            events: 模拟事件列表
        """
        self._mock_events = events
        self._mock_index = 0

    def collect(self, batch_size: Optional[int] = None) -> List[LogEvent]:
        """采集一批模拟事件

        Args:
            batch_size: 批次大小

        Returns:
            模拟事件列表
        """
        batch_size = batch_size or self._batch_size

        # 第一次调用返回事件，后续返回空
        if self._collect_count > 0:
            return []

        self._collect_count += 1
        return self._mock_events[:batch_size]

    def reset(self) -> None:
        """重置节点状态"""
        super().reset()
        self._collect_count = 0
        self._mock_index = 0


# 导出
__all__ = [
    "LogCollectorNode",
    "MockCollectorNode",
]
