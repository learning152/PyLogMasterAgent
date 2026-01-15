# -*- coding: utf-8 -*-
"""报告生成器

生成日报、周报、月报等各类日志分析报告。
"""

from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field

from ..agent.app_logger import get_logger
from ..models.alert import AlertStatistics


@dataclass
class ReportData:
    """报告数据

    Attributes:
        start_time: 报告开始时间
        end_time: 报告结束时间
        total_events: 总事件数
        event_stats: 事件统计
        alert_stats: 告警统计
        anomaly_stats: 异常检测统计
        ai_summary: AI分析摘要
    """
    start_time: datetime
    end_time: datetime
    total_events: int = 0
    event_stats: Dict[str, int] = field(default_factory=dict)
    alert_stats: Optional[AlertStatistics] = None
    anomaly_stats: Dict[str, Any] = field(default_factory=dict)
    ai_summary: str = ""
    top_events: List[tuple] = field(default_factory=list)
    top_sources: List[tuple] = field(default_factory=list)


class ReportGenerator:
    """报告生成器

    生成各类日志分析报告。
    """

    def __init__(self):
        """初始化报告生成器"""
        self._logger = get_logger()

    def generate_daily_report(
        self,
        data: ReportData,
        output_path: Optional[Path] = None
    ) -> str:
        """生成日报

        Args:
            data: 报告数据
            output_path: 输出路径（可选）

        Returns:
            报告内容（Markdown格式）
        """
        self._logger.info("开始生成日报", "ReportGenerator")

        report = self._generate_markdown_report(
            data,
            title="日志分析日报",
            period=self._format_period(data.start_time, data.end_time)
        )

        if output_path:
            self._save_report(report, output_path)

        return report

    def generate_weekly_report(
        self,
        data: ReportData,
        output_path: Optional[Path] = None
    ) -> str:
        """生成周报

        Args:
            data: 报告数据
            output_path: 输出路径（可选）

        Returns:
            报告内容（Markdown格式）
        """
        self._logger.info("开始生成周报", "ReportGenerator")

        report = self._generate_markdown_report(
            data,
            title="日志分析周报",
            period=self._format_period(data.start_time, data.end_time)
        )

        if output_path:
            self._save_report(report, output_path)

        return report

    def generate_monthly_report(
        self,
        data: ReportData,
        output_path: Optional[Path] = None
    ) -> str:
        """生成月报

        Args:
            data: 报告数据
            output_path: 输出路径（可选）

        Returns:
            报告内容（Markdown格式）
        """
        self._logger.info("开始生成月报", "ReportGenerator")

        report = self._generate_markdown_report(
            data,
            title="日志分析月报",
            period=self._format_period(data.start_time, data.end_time)
        )

        if output_path:
            self._save_report(report, output_path)

        return report

    def _generate_markdown_report(
        self,
        data: ReportData,
        title: str,
        period: str
    ) -> str:
        """生成Markdown格式报告

        Args:
            data: 报告数据
            title: 报告标题
            period: 时间周期

        Returns:
            Markdown格式的报告内容
        """
        lines = []

        # 标题
        lines.append(f"# {title}")
        lines.append("")
        lines.append(f"**时间周期**: {period}")
        lines.append(f"**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append("")

        # 摘要
        lines.append("## 摘要")
        lines.append("")
        lines.append(f"- **总事件数**: {data.total_events:,}")
        if data.alert_stats:
            lines.append(f"- **告警总数**: {data.alert_stats.total}")
            lines.append(f"- **活跃告警**: {data.alert_stats.active}")
            lines.append(f"- **已解决告警**: {data.alert_stats.resolved}")
        lines.append("")

        # 事件统计
        lines.append("## 事件统计")
        lines.append("")
        if data.event_stats:
            lines.append("| 统计项 | 数量 |")
            lines.append("|--------|------|")
            for key, value in data.event_stats.items():
                # 跳过嵌套字典，只格式化数值类型
                if isinstance(value, dict):
                    continue
                elif isinstance(value, (int, float)):
                    lines.append(f"| {key} | {value:,} |")
                else:
                    lines.append(f"| {key} | {value} |")
            lines.append("")

        # 热门事件
        if data.top_events:
            lines.append("### 热门事件ID")
            lines.append("")
            lines.append("| 事件ID | 数量 | 占比 |")
            lines.append("|--------|------|------|")
            for event_id, count, pct in data.top_events[:10]:
                lines.append(f"| {event_id} | {count} | {pct:.1%} |")
            lines.append("")

        # 热门来源
        if data.top_sources:
            lines.append("### 热门事件来源")
            lines.append("")
            lines.append("| 来源 | 数量 | 占比 |")
            lines.append("|------|------|------|")
            for source, count, pct in data.top_sources[:10]:
                lines.append(f"| {source} | {count} | {pct:.1%} |")
            lines.append("")

        # 告警汇总
        if data.alert_stats:
            lines.append("## 告警汇总")
            lines.append("")

            if data.alert_stats.by_severity:
                lines.append("### 按严重级别")
                lines.append("")
                lines.append("| 级别 | 数量 |")
                lines.append("|------|------|")
                severity_names = {
                    "INFO": "信息",
                    "WARNING": "警告",
                    "HIGH": "高危",
                    "CRITICAL": "严重"
                }
                for severity, count in sorted(data.alert_stats.by_severity.items(), key=lambda x: -x[1]):
                    name = severity_names.get(severity, severity)
                    lines.append(f"| {name} | {count} |")
                lines.append("")

            if data.alert_stats.by_rule:
                lines.append("### 按触发规则")
                lines.append("")
                lines.append("| 规则 | 数量 |")
                lines.append("|------|------|")
                for rule, count in sorted(data.alert_stats.by_rule.items(), key=lambda x: -x[1])[:10]:
                    lines.append(f"| {rule} | {count} |")
                lines.append("")

        # 异常检测
        if data.anomaly_stats:
            lines.append("## 异常检测")
            lines.append("")
            for key, value in data.anomaly_stats.items():
                lines.append(f"- **{key}**: {value}")
            lines.append("")

        # AI分析
        if data.ai_summary:
            lines.append("## AI分析结论")
            lines.append("")
            lines.append(data.ai_summary)
            lines.append("")

        return "\n".join(lines)

    def _format_period(self, start: datetime, end: datetime) -> str:
        """格式化时间周期"""
        if start.date() == end.date():
            # 单日
            return start.strftime("%Y-%m-%d")
        else:
            # 多日
            return f"{start.strftime('%Y-%m-%d')} ~ {end.strftime('%Y-%m-%d')}"

    def _save_report(self, content: str, path: Path) -> None:
        """保存报告到文件

        Args:
            content: 报告内容
            path: 保存路径
        """
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            self._logger.info(f"报告已保存: {path}", "ReportGenerator")
        except Exception as e:
            self._logger.error(f"保存报告失败: {e}", "ReportGenerator", exc=e)

    def create_report_data(
        self,
        events: List[Dict],
        alerts: List,
        anomalies: List
    ) -> ReportData:
        """从原始数据创建报告数据

        Args:
            events: 事件列表
            alerts: 告警列表
            anomalies: 异常列表

        Returns:
            报告数据对象
        """
        if not events:
            return ReportData(
                start_time=datetime.now() - timedelta(days=1),
                end_time=datetime.now()
            )

        # 确定时间范围
        timestamps = [e.get("timestamp") for e in events if e.get("timestamp")]
        if timestamps:
            start_time = min(timestamps) if isinstance(timestamps[0], datetime) else datetime.now()
            end_time = max(timestamps) if isinstance(timestamps[0], datetime) else datetime.now()
        else:
            start_time = datetime.now() - timedelta(days=1)
            end_time = datetime.now()

        # 统计事件
        event_stats = {}
        event_counts = {}
        source_counts = {}

        for event in events:
            # 按级别统计
            level = event.get("level", "Unknown")
            event_stats[level] = event_stats.get(level, 0) + 1

            # 按事件ID统计
            event_id = event.get("event_id", 0)
            event_counts[event_id] = event_counts.get(event_id, 0) + 1

            # 按来源统计
            source = event.get("source", "Unknown")
            source_counts[source] = source_counts.get(source, 0) + 1

        # 热门事件
        total = len(events)
        top_events = [
            (eid, count, count / total)
            for eid, count in sorted(event_counts.items(), key=lambda x: -x[1])[:10]
        ]

        # 热门来源
        top_sources = [
            (src, count, count / total)
            for src, count in sorted(source_counts.items(), key=lambda x: -x[1])[:10]
        ]

        return ReportData(
            start_time=start_time,
            end_time=end_time,
            total_events=total,
            event_stats=event_stats,
            top_events=top_events,
            top_sources=top_sources
        )
