# -*- coding: utf-8 -*-
"""AI提示词模板

定义各种AI分析任务的提示词模板。
"""

from typing import List, Dict, Any
from datetime import datetime


class PromptTemplates:
    """AI提示词模板类"""

    # 安全分析提示词（优化版：更简洁，JSON格式要求更明确）
    SECURITY_ANALYSIS_PROMPT = """你是Windows日志安全分析专家。分析以下日志并返回JSON结果。

分析重点：
1. 认证失败：连续失败的登录尝试
2. 权限提升：异常的权限变更
3. 恶意软件：可疑进程和行为
4. 数据泄露：大量数据访问
5. 系统入侵：配置篡改、后门

事件日志：
{events}

请直接返回JSON对象（不要用markdown代码块包裹）：
{{
  "summary": "总体分析摘要",
  "risk_level": "低/中/高/严重",
  "findings": [
    {{
      "event_id": 事件ID,
      "risk_level": "风险级别",
      "threat_type": "威胁类型",
      "description": "详细描述",
      "recommendation": "响应建议"
    }}
  ]
}}
"""

    # 事件解释提示词
    EVENT_EXPLANATION_PROMPT = """你是一个Windows系统日志分析专家。请解释以下Windows事件日志的含义。

事件详情：
- 事件ID: {event_id}
- 事件级别: {level}
- 事件来源: {source}
- 任务类别: {task_category}
- 描述: {description}
- 计算机: {computer}
- 用户: {user}
- 时间: {timestamp}

请提供：
1. 事件的技术含义
2. 该事件的常见场景
3. 是否需要关注
4. 相关的事件ID

回答格式：
- **技术含义**：[解释]
- **常见场景**：[场景列表]
- **关注程度**：[无需关注/需要关注/需要立即处理]
- **相关事件**：[相关事件ID列表]
"""

    # 问答提示词模板
    CHAT_PROMPT_TEMPLATE = """你是一个Windows日志分析助手，帮助用户理解和分析Windows事件日志。

当前上下文 - 最近的事件：
{context}

用户问题：{question}

请基于提供的日志信息回答用户的问题。如果日志信息不足以回答，请说明需要什么额外信息。
"""

    # 批量分析提示词（优化版）
    BATCH_ANALYSIS_PROMPT = """分析Windows事件日志批次，识别异常模式和潜在威胁。

批次信息：
- 事件总数: {total_events}
- 时间范围: {time_range}
- 涉及主机: {hosts}

事件列表：
{events}

分析维度：事件频率、时间模式、用户行为、系统状态异常。

请直接返回JSON对象（不要用markdown代码块包裹）：
{{
  "total_events_analyzed": 数量,
  "anomalies_found": 数量,
  "risk_assessment": "低/中/高/严重",
  "patterns": [
    {{
      "pattern_type": "模式类型",
      "description": "模式描述",
      "severity": "严重程度",
      "affected_events": [事件ID列表]
    }}
  ],
  "recommendations": ["建议列表"]
}}
"""

    # 趋势分析提示词
    TREND_ANALYSIS_PROMPT = """请分析以下Windows事件日志的趋势变化。

时间范围：{time_range}
统计周期：{period}

统计数据：
{statistics}

请分析：
1. 事件数量趋势
2. 错误率变化趋势
3. 安全相关事件趋势
4. 异常事件趋势

提供趋势预测和建议。
"""

    @classmethod
    def format_security_analysis(cls, events: List[Dict[str, Any]]) -> str:
        """格式化安全分析提示词

        Args:
            events: 事件列表

        Returns:
            格式化后的提示词
        """
        events_text = "\n".join([
            f"- [{e.get('timestamp', '')}] ID:{e.get('event_id')} "
            f"{e.get('level', '')} - {e.get('description', '')[:80]}"
            for e in events[:50]  # 限制事件数量
        ])

        return cls.SECURITY_ANALYSIS_PROMPT.format(events=events_text)

    @classmethod
    def format_event_explanation(
        cls,
        event_id: int,
        level: str,
        source: str,
        task_category: str,
        description: str,
        computer: str = "",
        user: str = "",
        timestamp: str = ""
    ) -> str:
        """格式化事件解释提示词

        Args:
            event_id: 事件ID
            level: 事件级别
            source: 事件来源
            task_category: 任务类别
            description: 事件描述
            computer: 计算机名
            user: 用户名
            timestamp: 时间戳

        Returns:
            格式化后的提示词
        """
        return cls.EVENT_EXPLANATION_PROMPT.format(
            event_id=event_id,
            level=level,
            source=source,
            task_category=task_category,
            description=description,
            computer=computer or "未知",
            user=user or "未知",
            timestamp=timestamp or "未知"
        )

    @classmethod
    def format_chat_prompt(cls, question: str, context: str = "") -> str:
        """格式化聊天提示词

        Args:
            question: 用户问题
            context: 上下文信息

        Returns:
            格式化后的提示词
        """
        return cls.CHAT_PROMPT_TEMPLATE.format(
            context=context or "无上下文信息",
            question=question
        )

    @classmethod
    def format_batch_analysis(
        cls,
        events: List[Dict[str, Any]],
        time_range: str,
        hosts: List[str]
    ) -> str:
        """格式化批量分析提示词

        Args:
            events: 事件列表
            time_range: 时间范围
            hosts: 主机列表

        Returns:
            格式化后的提示词
        """
        events_text = "\n".join([
            f"- [{e.get('timestamp', '')}] ID:{e.get('event_id')} "
            f"Level:{e.get('level')} - {e.get('description', '')[:60]}"
            for e in events[:100]
        ])

        return cls.BATCH_ANALYSIS_PROMPT.format(
            total_events=len(events),
            time_range=time_range,
            hosts=", ".join(hosts) if hosts else "未知",
            events=events_text
        )


class PromptBuilder:
    """提示词构建器

    用于构建复杂的AI分析提示词。
    """

    def __init__(self):
        """初始化构建器"""
        self._sections = []
        self._context = {}

    def add_context(self, key: str, value: Any) -> "PromptBuilder":
        """添加上下文信息

        Args:
            key: 上下文键
            value: 上下文值

        Returns:
            自身
        """
        self._context[key] = value
        return self

    def add_section(self, title: str, content: str) -> "PromptBuilder":
        """添加提示词段落

        Args:
            title: 段落标题
            content: 段落内容

        Returns:
            自身
        """
        self._sections.append((title, content))
        return self

    def add_events_summary(self, events: List[Dict]) -> "PromptBuilder":
        """添加事件摘要

        Args:
            events: 事件列表

        Returns:
            自身
        """
        if not events:
            return self.add_section("事件摘要", "无事件")

        summary = f"总数: {len(events)} 个事件\n"

        # 统计事件ID分布
        from collections import Counter
        event_ids = Counter(e.get("event_id") for e in events)
        summary += "\n事件ID分布:\n"
        for eid, count in event_ids.most_common(10):
            summary += f"  - ID {eid}: {count} 次\n"

        # 统计级别分布
        levels = Counter(e.get("level") for e in events)
        summary += "\n级别分布:\n"
        for level, count in levels.most_common():
            summary += f"  - {level}: {count} 次\n"

        return self.add_section("事件摘要", summary)

    def add_analysis_requirements(self, requirements: List[str]) -> "PromptBuilder":
        """添加分析要求

        Args:
            requirements: 要求列表

        Returns:
            自身
        """
        content = "分析要求:\n" + "\n".join(f"- {r}" for r in requirements)
        return self.add_section("分析要求", content)

    def add_output_format(self, format_spec: str) -> "PromptBuilder":
        """添加输出格式说明

        Args:
            format_spec: 格式说明

        Returns:
            自身
        """
        return self.add_section("输出格式", format_spec)

    def build(self) -> str:
        """构建最终的提示词

        Returns:
            完整的提示词
        """
        parts = []

        # 添加系统角色
        parts.append("你是一个专业的Windows日志分析专家。")
        parts.append("")

        # 添加上下文
        if self._context:
            parts.append("## 上下文信息")
            for key, value in self._context.items():
                parts.append(f"- {key}: {value}")
            parts.append("")

        # 添加各段落
        for title, content in self._sections:
            parts.append(f"## {title}")
            parts.append(content)
            parts.append("")

        return "\n".join(parts)


# 预定义的提示词快捷方式
def get_security_prompt(events: List[Dict]) -> str:
    """获取安全分析提示词"""
    return PromptTemplates.format_security_analysis(events)


def get_explanation_prompt(event_data: Dict) -> str:
    """获取事件解释提示词"""
    return PromptTemplates.format_event_explanation(
        event_id=event_data.get("event_id", 0),
        level=event_data.get("level", ""),
        source=event_data.get("source", ""),
        task_category=event_data.get("task_category", ""),
        description=event_data.get("description", ""),
        computer=event_data.get("computer", ""),
        user=event_data.get("user", ""),
        timestamp=event_data.get("timestamp", "")
    )


def get_chat_prompt(question: str, context: str = "") -> str:
    """获取聊天提示词"""
    return PromptTemplates.format_chat_prompt(question, context)
