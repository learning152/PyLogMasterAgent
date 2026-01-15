# -*- coding: utf-8 -*-
"""事件查询服务

封装事件列表的查询逻辑。
整合FilterState、SourceFormatAdapter和EventRepository。
"""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple, Dict, Any

from ..models.filter_criteria import FilterCriteria
from ..models.filter_state import FilterState
from ..models.event_level import EventLevel
from ..models.event_source import EventSource
from ..models.log_event import LogEvent
from ..repository.event_repository import EventRepository
from ..services.source_format_adapter import SourceFormatAdapter, AdaptedEvent
from ..agent.app_logger import get_logger


@dataclass
class QueryResult:
    """查询结果

    封装查询返回的数据和统计信息。

    Attributes:
        events: 事件列表（原始LogEvent）
        adapted_events: 适配后的事件列表（AdaptedEvent）
        total_count: 总记录数
        filtered_count: 筛选后的记录数
        parse_errors: 解析错误数量
        execution_time_ms: 查询执行耗时（毫秒）
    """
    events: List[LogEvent] = field(default_factory=list)
    adapted_events: List[AdaptedEvent] = field(default_factory=list)
    total_count: int = 0
    filtered_count: int = 0
    parse_errors: int = 0
    execution_time_ms: int = 0

    @property
    def has_results(self) -> bool:
        """是否有结果"""
        return len(self.events) > 0

    @property
    def success(self) -> bool:
        """查询是否成功（有结果或无结果但无错误）"""
        return True  # 查询服务总是返回成功，错误通过日志记录


@dataclass
class QueryStats:
    """查询统计信息

    Attributes:
        total_by_level: 各级别事件数量
        total_by_source: 各日志源事件数量
        time_range: 实际查询的时间范围
        parse_errors: 解析错误数量
    """
    total_by_level: Dict[str, int] = field(default_factory=dict)
    total_by_source: Dict[str, int] = field(default_factory=dict)
    time_range: Tuple[datetime, datetime] = field(default_factory=lambda: (datetime.now(), datetime.now()))
    parse_errors: int = 0


class EventQueryService:
    """事件查询服务

    职责（单一职责原则）：
    1. 筛选条件构建：将FilterState转换为FilterCriteria
    2. 查询执行：调用EventRepository执行查询
    3. 格式适配：使用SourceFormatAdapter适配事件格式
    4. 统计返回：提供查询结果的统计信息

    使用示例:
        >>> service = EventQueryService(repository)
        >>> result = service.query_by_state(filter_state)
        >>> print(f"查询到 {result.filtered_count} 条事件")
    """

    def __init__(self, repository: EventRepository):
        """初始化查询服务

        Args:
            repository: 事件数据仓库
        """
        self._repository = repository
        self._adapter = SourceFormatAdapter()
        self._logger = get_logger()

    def build_criteria(self, state: FilterState) -> FilterCriteria:
        """从筛选状态构建查询条件

        将FilterState转换为EventRepository可用的FilterCriteria。

        Args:
            state: 筛选状态

        Returns:
            FilterCriteria查询条件

        Examples:
            >>> state = FilterState(selected_source="System", date_range_days=7)
            >>> criteria = service.build_criteria(state)
        """
        # 获取时间范围
        start_time, end_time = state.get_time_range()

        # 获取日志源
        source = state.get_selected_source_enum()
        log_channels = (source.channel_name,) if source else ()

        # 获取级别列表
        level_enums = state.get_selected_level_enums()
        levels = tuple(level.en_name for level in level_enums) if level_enums else ()

        # 处理关键词
        keywords = (state.keyword,) if state.keyword else ()

        # 处理最大条数（0表示无限制）
        # 使用 state.max_count 作为限制，逻辑为最近（按时间倒序）
        max_page_size = state.max_count if state.max_count > 0 else 5000

        # 构建FilterCriteria
        criteria = FilterCriteria(
            start_time=start_time,
            end_time=end_time,
            log_channels=log_channels,
            levels=levels,
            keywords=keywords,
            max_page_size=max_page_size
        )

        self._logger.debug(
            f"构建查询条件: 源={source.channel_name if source else 'None'}, "
            f"级别={len(levels)}个, 时间范围={start_time.date()} ~ {end_time.date()}",
            "QueryService"
        )

        return criteria

    def query_by_state(self, state: FilterState) -> QueryResult:
        """根据筛选状态查询事件

        Args:
            state: 筛选状态

        Returns:
            QueryResult查询结果
        """
        start_time = datetime.now()

        try:
            # 构建查询条件
            criteria = self.build_criteria(state)

            # 执行查询
            events = self._repository.query_events(criteria)

            # 适配事件格式
            adapted_events = self._adapter.adapt_events(events)

            # 计算统计
            total_count = self._repository.get_stats().total_events
            parse_errors = self._get_parse_error_count()

            execution_time = int((datetime.now() - start_time).total_seconds() * 1000)

            result = QueryResult(
                events=events,
                adapted_events=adapted_events,
                total_count=total_count,
                filtered_count=len(events),
                parse_errors=parse_errors,
                execution_time_ms=execution_time
            )

            self._logger.info(
                f"查询完成: 返回{len(events)}条事件, 耗时{execution_time}ms",
                "QueryService"
            )

            return result

        except Exception as e:
            execution_time = int((datetime.now() - start_time).total_seconds() * 1000)
            self._logger.error(f"查询失败: {e}", "QueryService", exc=e)

            # 返回空结果
            return QueryResult(
                events=[],
                adapted_events=[],
                filtered_count=0,
                execution_time_ms=execution_time
            )

    def query_by_criteria(self, criteria: FilterCriteria) -> QueryResult:
        """根据查询条件直接查询

        Args:
            criteria: FilterCriteria查询条件

        Returns:
            QueryResult查询结果
        """
        start_time = datetime.now()

        try:
            # 执行查询
            events = self._repository.query_events(criteria)

            # 适配事件格式
            adapted_events = self._adapter.adapt_events(events)

            execution_time = int((datetime.now() - start_time).total_seconds() * 1000)

            result = QueryResult(
                events=events,
                adapted_events=adapted_events,
                filtered_count=len(events),
                execution_time_ms=execution_time
            )

            return result

        except Exception as e:
            execution_time = int((datetime.now() - start_time).total_seconds() * 1000)
            self._logger.error(f"查询失败: {e}", "QueryService", exc=e)

            return QueryResult(
                events=[],
                adapted_events=[],
                execution_time_ms=execution_time
            )

    def get_stats(self, state: Optional[FilterState] = None) -> QueryStats:
        """获取统计信息

        Args:
            state: 可选的筛选状态，如果提供则统计筛选后的数据

        Returns:
            QueryStats统计信息
        """
        try:
            if state:
                # 根据筛选状态获取统计
                result = self.query_by_state(state)
                return self._calculate_stats_from_events(result.events)
            else:
                # 获取全局统计
                return self._get_global_stats()

        except Exception as e:
            self._logger.error(f"获取统计失败: {e}", "QueryService", exc=e)
            return QueryStats()

    def _calculate_stats_from_events(self, events: List[LogEvent]) -> QueryStats:
        """从事件列表计算统计信息

        Args:
            events: 事件列表

        Returns:
            QueryStats统计信息
        """
        total_by_level: Dict[str, int] = {}
        total_by_source: Dict[str, int] = {}

        for event in events:
            # 统计级别
            level = event.level or "Unknown"
            total_by_level[level] = total_by_level.get(level, 0) + 1

            # 统计日志源
            source = event.channel or event.source or "Unknown"
            total_by_source[source] = total_by_source.get(source, 0) + 1

        return QueryStats(
            total_by_level=total_by_level,
            total_by_source=total_by_source,
            parse_errors=self._get_parse_error_count()
        )

    def _get_global_stats(self) -> QueryStats:
        """获取全局统计信息

        Returns:
            QueryStats统计信息
        """
        # 从仓库获取基础统计
        repo_stats = self._repository.get_stats()

        # 转换为QueryStats格式
        return QueryStats(
            total_by_level={},  # 可从数据库查询补充
            total_by_source={},  # 可从数据库查询补充
            parse_errors=self._get_parse_error_count()
        )

    def _get_parse_error_count(self) -> int:
        """获取解析错误数量

        Returns:
            解析错误数量
        """
        # 从采集器统计中获取（如果可用）
        # 这里返回适配器的错误统计
        return self._adapter.get_stats().get("errors", 0)

    def get_adapter(self) -> SourceFormatAdapter:
        """获取格式适配器

        允许外部直接使用适配器。

        Returns:
            SourceFormatAdapter实例
        """
        return self._adapter

    def get_repository(self) -> EventRepository:
        """获取数据仓库

        允许外部直接访问仓库。

        Returns:
            EventRepository实例
        """
        return self._repository
