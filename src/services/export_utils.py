# -*- coding: utf-8 -*-
"""分析结果导出工具

提供 CSV、JSON、Markdown 格式的导出功能。
"""

import csv
import io
import json
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Any, Optional

from ..models.analysis import (
    AnalysisResult,
    AnalysisStatus,
    ThreatLevel,
)


class AnalysisExportFormatter:
    """分析结果导出格式化工具

    职责：
    1. 将 AnalysisResult 列表转换为 CSV 格式
    2. 将 AnalysisResult 列表转换为 JSON 格式
    3. 将 AnalysisResult 列表转换为 Markdown 报告格式
    """

    # CSV 列名定义
    CSV_HEADERS = [
        "分析ID", "事件ID", "状态", "威胁等级", "威胁类型", "置信度",
        "摘要", "技术解释", "业务影响", "根因分析",
        "使用模型", "Token数", "耗时(ms)", "创建时间",
        "来源", "级别", "事件时间", "计算机"
    ]

    # 状态中文映射
    STATUS_TEXT: Dict[AnalysisStatus, str] = {
        AnalysisStatus.PENDING: "待处理",
        AnalysisStatus.ANALYZING: "分析中",
        AnalysisStatus.COMPLETED: "完成",
        AnalysisStatus.FAILED: "失败",
        AnalysisStatus.SKIPPED: "跳过",
    }

    # 威胁等级中文映射（按严重程度排序）
    THREAT_TEXT: Dict[ThreatLevel, str] = {
        ThreatLevel.NONE: "无",
        ThreatLevel.LOW: "低",
        ThreatLevel.MEDIUM: "中",
        ThreatLevel.HIGH: "高",
        ThreatLevel.CRITICAL: "严重",
    }

    # 威胁等级排序顺序（用于统计摘要）
    THREAT_LEVEL_ORDER = ["严重", "高", "中", "低", "无"]

    @classmethod
    def to_csv(cls, results: List[AnalysisResult]) -> str:
        """转换为 CSV 格式

        Args:
            results: 分析结果列表

        Returns:
            CSV 格式字符串
        """
        output = io.StringIO()
        writer = csv.writer(output)

        # 写入表头
        writer.writerow(cls.CSV_HEADERS)

        # 写入数据
        for result in results:
            row = cls._format_csv_row(result)
            writer.writerow(row)

        return output.getvalue()

    @classmethod
    def to_json(cls, results: List[AnalysisResult],
                filter_info: Optional[Dict[str, Any]] = None) -> str:
        """转换为 JSON 格式

        Args:
            results: 分析结果列表
            filter_info: 筛选条件信息（可选）

        Returns:
            JSON 格式字符串
        """
        export_data = {
            "export_time": datetime.now().isoformat(),
            "total_count": len(results),
            "filter_criteria": filter_info or {},
            "results": [r.to_dict() for r in results]
        }
        return json.dumps(export_data, ensure_ascii=False, indent=2)

    @classmethod
    def to_markdown(cls, results: List[AnalysisResult],
                    filter_info: Optional[Dict[str, Any]] = None) -> str:
        """转换为 Markdown 报告格式

        Args:
            results: 分析结果列表
            filter_info: 筛选条件信息（可选）

        Returns:
            Markdown 格式字符串
        """
        lines = []

        # 标题
        lines.append("# AI 分析结果导出报告")
        lines.append("")

        # 导出信息
        lines.append(f"**导出时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

        if filter_info:
            filter_parts = []
            if filter_info.get("threat_level") and filter_info["threat_level"] != "全部":
                filter_parts.append(f"威胁等级: {filter_info['threat_level']}")
            if filter_info.get("status") and filter_info["status"] != "全部":
                filter_parts.append(f"状态: {filter_info['status']}")
            if filter_info.get("start_date"):
                filter_parts.append(f"起始日期: {filter_info['start_date']}")
            if filter_parts:
                lines.append(f"**筛选条件**: {' | '.join(filter_parts)}")

        lines.append(f"**导出数量**: {len(results)} 条")
        lines.append("")
        lines.append("---")
        lines.append("")

        # 统计摘要
        lines.extend(cls._generate_summary_section(results))

        # 详细结果
        for i, result in enumerate(results, 1):
            lines.extend(cls._generate_result_section(result, i))

        return "\n".join(lines)

    @classmethod
    def _format_csv_row(cls, result: AnalysisResult) -> List[str]:
        """格式化单行为 CSV 列

        Args:
            result: 分析结果

        Returns:
            CSV 列值列表
        """
        threat_info = result.threat_info
        explanation = result.explanation
        metadata = result.metadata or {}

        return [
            result.id,
            str(result.event_id),
            cls.STATUS_TEXT.get(result.status, str(result.status)),
            cls.THREAT_TEXT.get(threat_info.threat_level, "无") if threat_info else "无",
            threat_info.threat_type if threat_info else "",
            f"{threat_info.confidence}%" if threat_info and threat_info.confidence else "",
            explanation.summary if explanation else "",
            cls._clean_text(explanation.technical_explanation if explanation else ""),
            cls._clean_text(explanation.business_impact if explanation else ""),
            cls._clean_text(explanation.root_cause if explanation else ""),
            result.model,
            str(result.tokens_used),
            str(result.duration_ms),
            result.created_at.strftime("%Y-%m-%d %H:%M:%S") if result.created_at else "",
            metadata.get("source", ""),
            metadata.get("level", ""),
            cls._format_event_time(metadata.get("event_time", "")),
            metadata.get("computer", ""),
        ]

    @classmethod
    def _clean_text(cls, text: str) -> str:
        """清理文本中的换行符和特殊字符

        Args:
            text: 原始文本

        Returns:
            清理后的文本
        """
        if not text:
            return ""
        return text.replace("\n", " ").replace("\r", " ").replace("\t", " ").strip()

    @classmethod
    def _format_event_time(cls, event_time: str) -> str:
        """格式化事件时间

        Args:
            event_time: ISO 格式时间字符串

        Returns:
            格式化后的时间字符串
        """
        if not event_time:
            return ""
        try:
            dt = datetime.fromisoformat(event_time)
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        except (ValueError, TypeError):
            return event_time[:19] if len(event_time) >= 19 else event_time

    @classmethod
    def _generate_summary_section(cls, results: List[AnalysisResult]) -> List[str]:
        """生成统计摘要部分

        Args:
            results: 分析结果列表

        Returns:
            Markdown 行列表
        """
        lines = ["## 统计摘要", ""]
        lines.append("| 统计项 | 数量 |")
        lines.append("|--------|------|")

        total = len(results)
        threat_count = sum(1 for r in results if r.is_threat)

        # 按威胁等级统计
        threat_level_count = cls._count_by_threat_level(results)

        # 按状态统计
        status_count = cls._count_by_status(results)

        # 计算平均耗时和总 Token
        durations = [r.duration_ms for r in results if r.duration_ms > 0]
        avg_duration = sum(durations) / len(durations) if durations else 0
        total_tokens = sum(r.tokens_used for r in results)

        lines.append(f"| 总计 | {total} |")
        lines.append(f"| 威胁事件 | {threat_count} |")

        # 威胁等级分布（按预定义顺序）
        if threat_level_count:
            for level in cls.THREAT_LEVEL_ORDER:
                count = threat_level_count.get(level, 0)
                if count > 0:
                    lines.append(f"| - {level}威胁 | {count} |")

        # 平均耗时
        if avg_duration > 0:
            lines.append(f"| 平均耗时 | {avg_duration:,.0f} ms |")

        # 总 Token
        if total_tokens > 0:
            lines.append(f"| 总 Token 使用 | {total_tokens:,} |")

        lines.append("")
        lines.append("---")
        lines.append("")

        return lines

    @classmethod
    def _count_by_threat_level(cls, results: List[AnalysisResult]) -> Dict[str, int]:
        """按威胁等级统计数量

        Args:
            results: 分析结果列表

        Returns:
            威胁等级到数量的映射
        """
        threat_level_count = {}
        for r in results:
            if r.threat_info:
                level = cls.THREAT_TEXT.get(r.threat_info.threat_level, "未知")
            else:
                level = "无"
            threat_level_count[level] = threat_level_count.get(level, 0) + 1
        return threat_level_count

    @classmethod
    def _count_by_status(cls, results: List[AnalysisResult]) -> Dict[str, int]:
        """按状态统计数量

        Args:
            results: 分析结果列表

        Returns:
            状态到数量的映射
        """
        status_count = {}
        for r in results:
            status = cls.STATUS_TEXT.get(r.status, str(r.status))
            status_count[status] = status_count.get(status, 0) + 1
        return status_count

    @classmethod
    def _generate_result_section(cls, result: AnalysisResult, index: int) -> List[str]:
        """生成单个结果部分

        Args:
            result: 分析结果
            index: 结果序号

        Returns:
            Markdown 行列表
        """
        lines = []

        # 标题和状态行
        lines.extend(cls._generate_result_header(result, index))

        # 解释部分
        if result.explanation:
            lines.extend(cls._generate_explanation_section(result.explanation))

        # 威胁信息
        if result.threat_info and result.threat_info.is_threat:
            lines.extend(cls._generate_threat_section(result.threat_info))

        # 元数据和原始事件
        if result.metadata:
            lines.extend(cls._generate_metadata_section(result.metadata))

        # 统计信息
        lines.extend(cls._generate_stats_section(result))

        return lines

    @classmethod
    def _generate_result_header(cls, result: AnalysisResult, index: int) -> List[str]:
        """生成结果标题和状态行

        Args:
            result: 分析结果
            index: 结果序号

        Returns:
            Markdown 行列表
        """
        threat_level_text = cls.THREAT_TEXT.get(
            result.threat_info.threat_level, "无"
        ) if result.threat_info else "无"
        status_text = cls.STATUS_TEXT.get(result.status, str(result.status))

        return [
            f"## {index}. 事件 #{result.event_id}",
            "",
            f"**状态**: {status_text} | "
            f"**威胁等级**: {threat_level_text} | "
            f"**模型**: {result.model or '-'}",
            ""
        ]

    @classmethod
    def _generate_explanation_section(cls, explanation: 'EventExplanation') -> List[str]:
        """生成解释部分

        Args:
            explanation: 事件解释

        Returns:
            Markdown 行列表
        """
        lines = []

        if explanation.summary:
            lines.extend(["### 事件摘要", "", explanation.summary, ""])

        if explanation.technical_explanation:
            lines.extend(["### 技术解释", "", explanation.technical_explanation, ""])

        if explanation.business_impact:
            lines.extend(["### 业务影响", "", explanation.business_impact, ""])

        if explanation.root_cause:
            lines.extend(["### 根因分析", "", explanation.root_cause, ""])

        return lines

    @classmethod
    def _generate_threat_section(cls, threat_info: 'ThreatInfo') -> List[str]:
        """生成威胁信息部分

        Args:
            threat_info: 威胁信息

        Returns:
            Markdown 行列表
        """
        lines = [
            "### 威胁信息",
            "",
            f"- **威胁类型**: {threat_info.threat_type}",
            f"- **置信度**: {threat_info.confidence}%",
        ]

        if threat_info.indicators:
            lines.append("- **威胁指标**:")
            for indicator in threat_info.indicators:
                lines.append(f"  - {indicator}")

        if threat_info.suggested_actions:
            lines.append("- **建议措施**:")
            for num, action in enumerate(threat_info.suggested_actions):
                lines.append(f"  {num + 1}. {action}")

        lines.append("")
        return lines

    @classmethod
    def _generate_metadata_section(cls, metadata: Dict[str, Any]) -> List[str]:
        """生成元数据部分

        Args:
            metadata: 元数据字典

        Returns:
            Markdown 行列表
        """
        lines = [
            "### 原始事件信息",
            "",
            f"- **来源**: {metadata.get('source', '-')}",
            f"- **级别**: {metadata.get('level', '-')}",
            f"- **计算机**: {metadata.get('computer', '-')}",
        ]

        event_time = metadata.get('event_time', '')
        if event_time:
            formatted_time = cls._format_event_time(event_time)
            lines.append(f"- **事件时间**: {formatted_time}")

        task_category = metadata.get('task_category', '')
        if task_category:
            lines.append(f"- **日志名称**: {task_category}")

        lines.append("")

        raw_description = metadata.get('raw_description', '')
        if raw_description:
            lines.extend([
                "### 原始事件描述",
                "",
                raw_description,
                ""
            ])

        return lines

    @classmethod
    def _generate_stats_section(cls, result: AnalysisResult) -> List[str]:
        """生成统计信息部分

        Args:
            result: 分析结果

        Returns:
            Markdown 行列表
        """
        return [
            "### 分析统计",
            "",
            f"- **Token 使用**: {result.tokens_used:,}",
            f"- **分析耗时**: {result.duration_ms} ms",
            "",
            "---",
            ""
        ]


__all__ = ["AnalysisExportFormatter"]
