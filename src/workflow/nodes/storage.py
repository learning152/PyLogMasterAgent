# -*- coding: utf-8 -*-
"""结果存储节点

将事件和分析结果存入数据库，支持重试机制和存储统计。
"""

import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict, Any

from .base import ProcessorNode, NodeResult
from ...models.log_event import LogEvent
from ...models.analysis import AnalysisResult
from ...repository.analysis_repository import AnalysisRepository
from ...repository.event_repository import EventRepository
from ...agent.app_logger import get_logger


class ResultStoreNode(ProcessorNode):
    """结果存储节点

    将事件和分析结果存入数据库，支持重试机制和存储统计。
    """

    def __init__(self, name: str = "result_store", config: Optional[Dict[str, Any]] = None):
        """初始化结果存储节点

        Args:
            name: 节点名称
            config: 节点配置，包含:
                - db_path: 数据库路径
                - max_retries: 最大重试次数（默认3）
                - retry_delay_ms: 重试延迟（毫秒）
                - store_events: 是否存储原始事件（默认False）
                - store_analysis: 是否存储分析结果（默认True）
        """
        super().__init__(name, config)

        # 配置
        self._db_path = Path(config.get("db_path", "data/logs.db")) if config else Path("data/logs.db")
        self._max_retries = config.get("max_retries", 3) if config else 3
        self._retry_delay_ms = config.get("retry_delay_ms", 1000) if config else 1000
        self._store_events = config.get("store_events", False) if config else False
        self._store_analysis = config.get("store_analysis", True) if config else True

        # 初始化仓库
        self._analysis_repo: Optional[AnalysisRepository] = None
        self._event_repo: Optional[EventRepository] = None
        if self._store_analysis:
            self._analysis_repo = AnalysisRepository(self._db_path)
        if self._store_events:
            self._event_repo = EventRepository(self._db_path)

        # 存储统计
        self._storage_stats = {
            "total_stored": 0,
            "total_failed": 0,
            "total_retries": 0,
            "last_store_time": None,
        }

        self._logger = get_logger()
        self._logger.info(
            f"ResultStoreNode初始化完成 | store_events={self._store_events}, store_analysis={self._store_analysis}",
            "Storage"
        )

    @property
    def statistics(self) -> Dict[str, Any]:
        """获取存储统计信息"""
        return {
            "total_processed": self._total_processed,
            "total_errors": self._total_errors,
            "error_count": self._error_count,
            "consecutive_errors": self._consecutive_errors,
            "storage_stats": self._storage_stats,
        }

    @property
    def storage_stats(self) -> Dict[str, Any]:
        """获取存储统计"""
        return self._storage_stats.copy()

    def process_batch(self, events: List[LogEvent]) -> NodeResult:
        """处理一批事件（存储）

        Args:
            events: 待处理的事件列表（异步模式下可为空）

        Returns:
            处理结果
        """
        # 从上下文获取分析结果
        analysis_results = self._context.get_shared("analysis_results", [])

        # 如果没有分析结果且没有事件，返回空结果
        if not analysis_results and not events:
            return NodeResult(
                success=True,
                processed=0,
                message="无数据需要存储"
            )

        stored = 0
        failed = 0
        retries = 0

        # 存储分析结果
        if self._store_analysis and analysis_results:
            for result in analysis_results:
                if self._store_with_retry(result):
                    stored += 1
                else:
                    failed += 1
                    retries += self._max_retries  # 记录最多重试次数

        # 存储原始事件
        if self._store_events and events and self._event_repo:
            try:
                self._logger.info(
                    f"开始保存原始事件 | count={len(events)}",
                    "Storage"
                )
                saved = self._event_repo.save_events(events)
                self._logger.info(
                    f"保存原始事件成功 | count={saved}",
                    "Storage"
                )
            except Exception as e:
                self._logger.error(f"保存原始事件失败 | error={e}", "Storage", exc=e)
                failed += len(events)

        # 更新统计
        self._storage_stats["total_stored"] += stored
        self._storage_stats["total_failed"] += failed
        self._storage_stats["total_retries"] += retries
        self._storage_stats["last_store_time"] = datetime.now().isoformat()

        success = failed == 0
        message = f"存储完成 | 成功={stored}, 失败={failed}"

        # 使用 INFO 级别记录存储结果（确保用户可见）
        if stored > 0:
            self._logger.info(
                f"保存分析结果成功 | count={stored}, failed={failed}",
                "Storage"
            )

        return NodeResult(
            success=success,
            processed=stored,
            errors=failed,
            message=message,
            data={
                "retries": retries,
                "stored_results": stored,
            },
        )

    def _store_with_retry(self, result: AnalysisResult) -> bool:
        """带重试的存储

        Args:
            result: 分析结果

        Returns:
            是否存储成功
        """
        if not self._analysis_repo:
            return False

        for attempt in range(self._max_retries + 1):
            try:
                if self._analysis_repo.save_result(result):
                    return True

                # 最后一次尝试失败
                if attempt == self._max_retries:
                    self._logger.warning(
                        f"存储失败（重试{self._max_retries}次后） | result_id={result.id}",
                        "Storage"
                    )
                    return False

                # 等待后重试
                if self._retry_delay_ms > 0:
                    time.sleep(self._retry_delay_ms / 1000)

            except Exception as e:
                self._logger.error(
                    f"存储异常（尝试{attempt + 1}/{self._max_retries + 1}） | error={e}",
                    "Storage"
                )
                if attempt == self._max_retries:
                    return False

        return False

    def set_analysis_results(self, results: List[AnalysisResult]) -> None:
        """设置分析结果到上下文

        Args:
            results: 分析结果列表
        """
        self._context.set_shared("analysis_results", results)

    def get_storage_statistics(self) -> Dict[str, Any]:
        """获取存储统计信息

        Returns:
            统计信息
        """
        if self._analysis_repo:
            return self._analysis_repo.get_statistics()
        return {}

    def query_results(
        self,
        status: Optional[str] = None,
        has_threat: Optional[bool] = None,
        limit: int = 100,
    ) -> List[AnalysisResult]:
        """查询分析结果

        Args:
            status: 状态过滤
            has_threat: 是否有威胁过滤
            limit: 返回数量限制

        Returns:
            分析结果列表
        """
        if not self._analysis_repo:
            return []

        from ...models.analysis import AnalysisStatus

        status_enum = None
        if status:
            try:
                status_enum = AnalysisStatus[status]
            except KeyError:
                pass

        return self._analysis_repo.get_results(
            status=status_enum,
            has_threat=has_threat,
            limit=limit,
        )

    def query_threats(self, limit: int = 100) -> List[AnalysisResult]:
        """查询威胁事件结果

        Args:
            limit: 返回数量限制

        Returns:
            威胁事件分析结果列表
        """
        if not self._analysis_repo:
            return []

        return self._analysis_repo.get_threat_results(limit=limit)


class MockStorageNode(ProcessorNode):
    """模拟存储节点（用于测试）

    不实际存储到数据库，只记录统计。
    """

    def __init__(self, name: str = "mock_storage", config: Optional[Dict[str, Any]] = None):
        """初始化模拟存储节点

        Args:
            name: 节点名称
            config: 节点配置
        """
        super().__init__(name, config)

        # 模拟存储
        self._stored_results: List[AnalysisResult] = []
        self._stored_events: List[LogEvent] = []

        self._logger = get_logger()
        self._logger.debug("MockStorageNode初始化完成", "Storage")

    @property
    def stored_results(self) -> List[AnalysisResult]:
        """获取已存储的分析结果"""
        return self._stored_results.copy()

    @property
    def stored_events(self) -> List[LogEvent]:
        """获取已存储的事件"""
        return self._stored_events.copy()

    def process_batch(self, events: List[LogEvent]) -> NodeResult:
        """处理一批事件（模拟存储）

        Args:
            events: 待处理的事件列表

        Returns:
            处理结果
        """
        if not events:
            return NodeResult(
                success=True,
                processed=0,
                message="无事件需要存储"
            )

        # 获取上下文中的分析结果
        analysis_results = self._context.get_shared("analysis_results", [])

        # 记录存储
        self._stored_events.extend(events)
        self._stored_results.extend(analysis_results)

        return NodeResult(
            success=True,
            processed=len(events),
            message=f"模拟存储完成 | events={len(events)}, results={len(analysis_results)}"
        )

    def clear(self) -> None:
        """清空存储"""
        self._stored_results.clear()
        self._stored_events.clear()

    def set_analysis_results(self, results: List[AnalysisResult]) -> None:
        """设置分析结果到上下文

        Args:
            results: 分析结果列表
        """
        self._context.set_shared("analysis_results", results)


# 导出
__all__ = [
    "ResultStoreNode",
    "MockStorageNode",
]
