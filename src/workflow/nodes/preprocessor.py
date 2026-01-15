# -*- coding: utf-8 -*-
"""日志预处理节点 - 字段提取

从日志事件中提取关键字段，减少数据量并提高后续处理效率。
使用正则表达式提取常见模式：IP地址、URL、用户ID、错误代码等。
"""

import re
from datetime import datetime
from typing import Dict, List, Optional, Pattern, Any
from pathlib import Path

from .base import ProcessorNode, NodeResult
from ...models.log_event import LogEvent
from ...agent.app_logger import get_logger


# 默认提取规则
DEFAULT_EXTRACTION_RULES = {
    "ip_address": r"\b(?:\d{1,3}\.){3}\d{1,3}\b",
    "url": r"https?://[^\s]+",
    "user_id": r"user[=_][a-zA-Z0-9_-]+",
    "error_code": r"error(?:_code)?[=_](\d+)",
    "session_id": r"session(?:_id)?[=_][a-fA-F0-9-]+",
    "file_path": r"[A-Z]:\\(?:[^\\]+\\)*[^\\]+",
    "email": r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b",
    "mac_address": r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b",
    "port": r"port[=_](\d+)",
    "process_id": r"\bpid[=_](\d+)\b|\bprocess[=_](\d+)\b",
}


class FieldExtractorNode(ProcessorNode):
    """字段提取预处理节点

    从日志事件中提取关键字段，支持自定义提取规则。
    提取的字段会被添加到事件的描述中，便于后续处理和分析。

    Attributes:
        extraction_rules: 提取规则字典（字段名 -> 正则表达式）
        target_fields: 需要保留的目标字段列表
        extract_all: 是否提取所有规则匹配的字段
        overwrite_description: 是否覆盖原始描述（默认False，追加到描述中）

    Examples:
        >>> # 使用默认规则
        >>> extractor = FieldExtractorNode("field_extractor")
        >>>
        >>> # 自定义规则
        >>> extractor = FieldExtractorNode(
        ...     "field_extractor",
        ...     config={
        ...         "extraction_rules": {
        ...             "ip": r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b",
        ...             "url": r"https?://\S+"
        ...         },
        ...         "overwrite_description": False
        ...     }
        ... )
    """

    # 提取字段的存储键（在description中标记）
    EXTRACTED_FIELDS_MARKER = "[EXTRACTED]"

    def __init__(self, name: str = "field_extractor", config: Optional[Dict[str, Any]] = None):
        """初始化字段提取节点

        Args:
            name: 节点名称
            config: 配置字典，包含:
                - extraction_rules: 自定义提取规则字典（覆盖默认规则）
                - additional_rules: 额外的提取规则（与默认规则合并）
                - target_fields: 目标字段列表（只提取这些字段）
                - extract_all: 是否提取所有字段（默认True）
                - overwrite_description: 是否覆盖原始描述（默认False）
                - enable_field_filtering: 是否启用字段过滤以减少数据量（默认False）
        """
        super().__init__(name, config)

        # 配置参数
        custom_rules = config.get("extraction_rules", {}) if config else {}
        additional_rules = config.get("additional_rules", {}) if config else {}
        self._target_fields = config.get("target_fields", []) if config else []
        self._extract_all = config.get("extract_all", True) if config else True
        self._overwrite_description = config.get("overwrite_description", False) if config else False
        self._enable_field_filtering = config.get("enable_field_filtering", False) if config else False

        # 合并提取规则：默认规则 + 额外规则 + 自定义规则（覆盖）
        self._extraction_rules = {**DEFAULT_EXTRACTION_RULES}
        if additional_rules:
            self._extraction_rules.update(additional_rules)
        if custom_rules:
            self._extraction_rules.update(custom_rules)

        # 统计信息
        self._extraction_stats = {
            "total_processed": 0,
            "total_extracted": 0,
            "field_counts": {},
            "reduction_ratio": 0.0,  # 数据减少比例
        }

        # 初始化logger（必须在_compile_patterns之前）
        self._logger = get_logger()

        # 编译正则表达式缓存
        self._compiled_patterns: Dict[str, Pattern] = {}
        self._compile_patterns()
        self._logger.info(
            f"FieldExtractorNode初始化完成 | name={name}, "
            f"rules={len(self._extraction_rules)}, target_fields={len(self._target_fields)}, "
            f"enable_filtering={self._enable_field_filtering}",
            "Preprocessor"
        )

    def _compile_patterns(self) -> None:
        """编译正则表达式模式"""
        try:
            for field_name, pattern in self._extraction_rules.items():
                self._compiled_patterns[field_name] = re.compile(pattern)
                self._logger.debug(f"编译提取规则 | field={field_name}, pattern={pattern}", "Preprocessor")
        except Exception as e:
            self._logger.error(f"编译正则表达式失败: {e}", "Preprocessor", exc=e)

    @property
    def extraction_rules(self) -> Dict[str, str]:
        """获取提取规则"""
        return self._extraction_rules.copy()

    @property
    def statistics(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            **super().statistics,
            "extraction_stats": self._extraction_stats.copy(),
            "rules_count": len(self._extraction_rules),
        }

    def add_extraction_rule(self, name: str, pattern: str) -> None:
        """添加提取规则

        Args:
            name: 规则名称（字段名）
            pattern: 正则表达式模式
        """
        try:
            compiled = re.compile(pattern)
            self._extraction_rules[name] = pattern
            self._compiled_patterns[name] = compiled
            self._logger.info(f"添加提取规则 | name={name}, pattern={pattern}", "Preprocessor")
        except Exception as e:
            self._logger.error(f"添加提取规则失败 | name={name}, error={e}", "Preprocessor", exc=e)

    def remove_extraction_rule(self, name: str) -> bool:
        """移除提取规则

        Args:
            name: 规则名称

        Returns:
            是否成功移除
        """
        if name in self._extraction_rules:
            del self._extraction_rules[name]
            if name in self._compiled_patterns:
                del self._compiled_patterns[name]
            self._logger.info(f"移除提取规则 | name={name}", "Preprocessor")
            return True
        return False

    def set_target_fields(self, fields: List[str]) -> None:
        """设置目标字段列表

        只提取列表中的字段。设置为空列表表示提取所有字段。

        Args:
            fields: 字段名列表
        """
        self._target_fields = fields.copy()
        self._logger.info(f"设置目标字段 | fields={fields}", "Preprocessor")

    def process_batch(self, events: List[LogEvent]) -> NodeResult:
        """处理一批事件，提取关键字段

        Args:
            events: 待处理的事件列表

        Returns:
            处理结果
        """
        if not events:
            return NodeResult(
                success=True,
                processed=0,
                message="无事件需要处理"
            )

        start_time = datetime.now()
        processed = 0
        errors = 0
        extracted_count = 0
        original_size = 0
        filtered_size = 0

        try:
            # 处理每个事件
            for event in events:
                try:
                    # 计算原始大小（描述长度）
                    original_size += len(event.description) if event.description else 0

                    # 提取字段
                    extracted = self.extract_fields(event)

                    if extracted:
                        # 更新事件描述
                        self._update_event_description(event, extracted)
                        extracted_count += len(extracted)

                        # 更新统计
                        for field_name in extracted.keys():
                            self._extraction_stats["field_counts"][field_name] = \
                                self._extraction_stats["field_counts"].get(field_name, 0) + 1

                    # 字段过滤（如果启用）
                    if self._enable_field_filtering and self._target_fields:
                        self._filter_event_fields(event)

                    # 计算处理后大小
                    filtered_size += len(event.description) if event.description else 0

                    processed += 1

                except Exception as e:
                    self._logger.error(
                        f"处理事件失败 | event_id={event.event_id}, error={e}",
                        "Preprocessor",
                        exc=e
                    )
                    errors += 1

            # 计算减少比例
            if original_size > 0:
                reduction = (original_size - filtered_size) / original_size
                self._extraction_stats["reduction_ratio"] = reduction

            # 更新统计
            self._extraction_stats["total_processed"] += len(events)
            self._extraction_stats["total_extracted"] += extracted_count

            duration_ms = int((datetime.now() - start_time).total_seconds() * 1000)

            self._logger.info(
                f"字段提取完成 | events={len(events)}, processed={processed}, "
                f"extracted_fields={extracted_count}, errors={errors}, "
                f"reduction={reduction*100:.1f}%, 耗时={duration_ms}ms",
                "Preprocessor"
            )

            return NodeResult(
                success=(errors == 0),
                processed=processed,
                errors=errors,
                message=f"字段提取完成 | 提取={extracted_count}个字段, 减少比例={reduction*100:.1f}%",
                data={
                    "extracted_count": extracted_count,
                    "reduction_ratio": reduction,
                    "duration_ms": duration_ms,
                },
            )

        except Exception as e:
            self._logger.error(f"批量处理异常: {e}", "Preprocessor", exc=e)
            return NodeResult(
                success=False,
                processed=processed,
                errors=len(events) - processed,
                message=f"批量处理异常: {str(e)}"
            )

    def extract_fields(self, event: LogEvent) -> Dict[str, Any]:
        """从单个事件中提取字段

        Args:
            event: 日志事件

        Returns:
            提取的字段字典
        """
        extracted = {}

        # 构建待提取字段列表
        fields_to_extract = self._target_fields if self._target_fields else self._extraction_rules.keys()

        # 从各个字段中提取
        texts_to_search = [
            event.description or "",
            event.source or "",
            event.task_category or "",
            event.raw_xml or "",
        ]

        for field_name in fields_to_extract:
            if field_name not in self._compiled_patterns:
                continue

            pattern = self._compiled_patterns[field_name]

            # 在所有文本中搜索
            for text in texts_to_search:
                if not text:
                    continue

                matches = pattern.findall(text)
                if matches:
                    # 如果正则有分组，返回分组内容；否则返回完整匹配
                    if field_name in extracted:
                        # 已存在，追加新匹配
                        if isinstance(extracted[field_name], list):
                            extracted[field_name].extend(matches)
                        else:
                            extracted[field_name] = [extracted[field_name]] + matches
                    else:
                        # 首次匹配
                        if len(matches) == 1:
                            extracted[field_name] = matches[0]
                        else:
                            extracted[field_name] = matches

                    # 找到第一个匹配后，继续下一个字段
                    break

        return extracted

    def _update_event_description(self, event: LogEvent, extracted: Dict[str, Any]) -> None:
        """更新事件描述，添加提取的字段

        Args:
            event: 日志事件
            extracted: 提取的字段字典
        """
        if not extracted:
            return

        # 将提取的字段格式化为JSON字符串
        import json
        extracted_json = json.dumps(extracted, ensure_ascii=False)

        if self._overwrite_description:
            # 完全覆盖原始描述
            event.description = f"{self.EXTRACTED_FIELDS_MARKER} {extracted_json}"
        else:
            # 追加到原始描述
            separator = "\n\n" if event.description else ""
            event.description = f"{event.description}{separator}{self.EXTRACTED_FIELDS_MARKER} {extracted_json}"

    def _filter_event_fields(self, event: LogEvent) -> None:
        """过滤事件字段，只保留目标字段

        通过删除非目标字段的数据来减少数据量。

        Args:
            event: 日志事件
        """
        # 如果没有指定目标字段，跳过过滤
        if not self._target_fields:
            return

        # 过滤策略：保留原始描述的前N个字符，其余使用提取的字段替代
        max_original_length = 200  # 保留原始描述的前200个字符

        if event.description and len(event.description) > max_original_length:
            # 检查是否已有提取的字段标记
            if self.EXTRACTED_FIELDS_MARKER in event.description:
                # 已有提取字段，保留提取字段部分
                extracted_start = event.description.find(self.EXTRACTED_FIELDS_MARKER)
                event.description = event.description[extracted_start:]
            else:
                # 截断原始描述
                event.description = event.description[:max_original_length] + "..."

        # 清理raw_xml以减少数据量（保留结构但删除详细内容）
        if event.raw_xml and len(event.raw_xml) > 500:
            event.raw_xml = event.raw_xml[:500] + "..."

    def reset_statistics(self) -> None:
        """重置统计信息"""
        self._extraction_stats = {
            "total_processed": 0,
            "total_extracted": 0,
            "field_counts": {},
            "reduction_ratio": 0.0,
        }
        self._logger.debug("统计信息已重置", "Preprocessor")


# 导出
__all__ = ["FieldExtractorNode", "DEFAULT_EXTRACTION_RULES"]
