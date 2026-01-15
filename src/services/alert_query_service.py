# -*- coding: utf-8 -*-
"""告警查询服务

封装告警的查询逻辑。
符合分层架构规范：UI → Service → Repository → Storage
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional, Dict, Any

from ..models.alert import Alert, AlertStatus, AlertStatistics, Severity
from ..repository.alert_repository import AlertRepository
from ..agent.app_logger import get_logger


@dataclass
class AlertQueryResult:
    """告警查询结果

    封装查询返回的数据和统计信息。

    Attributes:
        alerts: 告警列表
        total_count: 总记录数
        filtered_count: 筛选后的记录数
        execution_time_ms: 查询执行耗时（毫秒）
    """
    alerts: List[Alert] = field(default_factory=list)
    total_count: int = 0
    filtered_count: int = 0
    execution_time_ms: int = 0

    @property
    def has_results(self) -> bool:
        """是否有结果"""
        return len(self.alerts) > 0

    @property
    def success(self) -> bool:
        """查询是否成功"""
        return True


class AlertQueryService:
    """告警查询服务

    职责（单一职责原则）：
    1. 查询封装：封装告警查询逻辑
    2. 统计提供：提供告警统计信息
    3. 缓存管理：管理告警查询缓存（待实现）

    架构位置：
        UI (Dashboard) → AlertQueryService → AlertRepository → SQLite

    使用示例:
        >>> service = AlertQueryService(repository)
        >>> result = service.get_recent_alerts(limit=50)
        >>> print(f"查询到 {result.filtered_count} 条告警")
    """

    def __init__(self, repository: AlertRepository):
        """初始化查询服务

        Args:
            repository: 告警数据仓库
        """
        self._repository = repository
        self._logger = get_logger()
        self._cache: Optional[List[Alert]] = None
        self._cache_time: Optional[datetime] = None
        self._cache_ttl_seconds = 5  # 缓存5秒

    def get_recent_alerts(
        self,
        limit: int = 50,
        use_cache: bool = True
    ) -> AlertQueryResult:
        """获取最近的告警

        用于 Dashboard 启动时加载历史告警。

        Args:
            limit: 返回数量限制
            use_cache: 是否使用缓存

        Returns:
            AlertQueryResult 查询结果
        """
        start_time = datetime.now()

        try:
            # 检查缓存
            if use_cache and self._is_cache_valid():
                alerts = self._cache[:limit]
                execution_time = int((datetime.now() - start_time).total_seconds() * 1000)

                self._logger.debug(
                    f"从缓存获取告警: {len(alerts)} 条",
                    "AlertQueryService"
                )

                return AlertQueryResult(
                    alerts=alerts,
                    total_count=len(self._cache),
                    filtered_count=len(alerts),
                    execution_time_ms=execution_time
                )

            # 从数据库查询
            alerts = self._repository.get_recent_alerts(limit=limit)

            # 更新缓存
            self._update_cache(alerts)

            execution_time = int((datetime.now() - start_time).total_seconds() * 1000)

            self._logger.info(
                f"查询最近告警: 返回 {len(alerts)} 条, 耗时 {execution_time}ms",
                "AlertQueryService"
            )

            return AlertQueryResult(
                alerts=alerts,
                total_count=len(alerts),
                filtered_count=len(alerts),
                execution_time_ms=execution_time
            )

        except Exception as e:
            execution_time = int((datetime.now() - start_time).total_seconds() * 1000)
            self._logger.error(f"查询最近告警失败: {e}", "AlertQueryService", exc=e)

            return AlertQueryResult(
                alerts=[],
                filtered_count=0,
                execution_time_ms=execution_time
            )

    def get_active_alerts(
        self,
        limit: int = 100,
        use_cache: bool = True
    ) -> AlertQueryResult:
        """获取活跃告警

        Args:
            limit: 返回数量限制
            use_cache: 是否使用缓存

        Returns:
            AlertQueryResult 查询结果
        """
        start_time = datetime.now()

        try:
            alerts = self._repository.get_active_alerts_from_db(limit=limit)

            execution_time = int((datetime.now() - start_time).total_seconds() * 1000)

            self._logger.info(
                f"查询活跃告警: 返回 {len(alerts)} 条, 耗时 {execution_time}ms",
                "AlertQueryService"
            )

            return AlertQueryResult(
                alerts=alerts,
                filtered_count=len(alerts),
                execution_time_ms=execution_time
            )

        except Exception as e:
            execution_time = int((datetime.now() - start_time).total_seconds() * 1000)
            self._logger.error(f"查询活跃告警失败: {e}", "AlertQueryService", exc=e)

            return AlertQueryResult(
                alerts=[],
                filtered_count=0,
                execution_time_ms=execution_time
            )

    def query_alerts(
        self,
        status: Optional[AlertStatus] = None,
        severity: Optional[Severity] = None,
        rule_name: Optional[str] = None,
        limit: int = 100,
        offset: int = 0
    ) -> AlertQueryResult:
        """查询告警

        Args:
            status: 状态过滤
            severity: 严重级别过滤
            rule_name: 规则名称过滤
            limit: 返回数量限制
            offset: 偏移量

        Returns:
            AlertQueryResult 查询结果
        """
        start_time = datetime.now()

        try:
            alerts = self._repository.query_alerts(
                status=status,
                severity=severity,
                rule_name=rule_name,
                limit=limit,
                offset=offset
            )

            execution_time = int((datetime.now() - start_time).total_seconds() * 1000)

            return AlertQueryResult(
                alerts=alerts,
                filtered_count=len(alerts),
                execution_time_ms=execution_time
            )

        except Exception as e:
            execution_time = int((datetime.now() - start_time).total_seconds() * 1000)
            self._logger.error(f"查询告警失败: {e}", "AlertQueryService", exc=e)

            return AlertQueryResult(
                alerts=[],
                filtered_count=0,
                execution_time_ms=execution_time
            )

    def get_alert_stats(self, days: int = 7) -> AlertStatistics:
        """获取告警统计

        Args:
            days: 统计天数

        Returns:
            AlertStatistics 统计信息
        """
        try:
            return self._repository.get_alert_stats(days=days)
        except Exception as e:
            self._logger.error(f"获取告警统计失败: {e}", "AlertQueryService", exc=e)
            return AlertStatistics()

    def get_alert(self, alert_id: str) -> Optional[Alert]:
        """获取单个告警

        Args:
            alert_id: 告警ID

        Returns:
            Alert 对象或 None
        """
        try:
            return self._repository.get_alert(alert_id)
        except Exception as e:
            self._logger.error(f"获取告警失败: {e}", "AlertQueryService", exc=e)
            return None

    def update_alert_status(
        self,
        alert_id: str,
        status: AlertStatus,
        by: str = "System"
    ) -> bool:
        """更新告警状态

        Args:
            alert_id: 告警ID
            status: 新状态
            by: 操作人

        Returns:
            是否更新成功
        """
        try:
            # 清除缓存
            self._invalidate_cache()

            return self._repository.update_alert_status(alert_id, status, by)
        except Exception as e:
            self._logger.error(f"更新告警状态失败: {e}", "AlertQueryService", exc=e)
            return False

    def save_alert(self, alert: Alert) -> bool:
        """保存告警

        Args:
            alert: 告警对象

        Returns:
            是否保存成功
        """
        try:
            # 清除缓存
            self._invalidate_cache()

            return self._repository.save_alert(alert)
        except Exception as e:
            self._logger.error(f"保存告警失败: {e}", "AlertQueryService", exc=e)
            return False

    def get_repository(self) -> AlertRepository:
        """获取数据仓库

        允许外部直接访问仓库（保持向后兼容）。

        Returns:
            AlertRepository 实例
        """
        return self._repository

    def _is_cache_valid(self) -> bool:
        """检查缓存是否有效"""
        if self._cache is None or self._cache_time is None:
            return False

        age = (datetime.now() - self._cache_time).total_seconds()
        return age < self._cache_ttl_seconds

    def _update_cache(self, alerts: List[Alert]) -> None:
        """更新缓存"""
        self._cache = alerts
        self._cache_time = datetime.now()

    def _invalidate_cache(self) -> None:
        """使缓存失效"""
        self._cache = None
        self._cache_time = None


# 导出
__all__ = ["AlertQueryService", "AlertQueryResult"]
