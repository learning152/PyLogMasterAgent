"""
工作流节点

节点是工作流的基本处理单元，负责采集、处理数据。
"""

from src.workflow.nodes.base import (
    NodeStatus,
    NodeContext,
    NodeResult,
    WorkflowNode,
    CollectorNode,
    ProcessorNode,
)

from src.workflow.nodes.collector import (
    LogCollectorNode,
    MockCollectorNode,
)

from src.workflow.nodes.json_collector import (
    JsonLogCollector,
)

from src.workflow.nodes.xml_collector import (
    XmlLogCollector,
)

from src.workflow.nodes.analyzer import (
    AIAnalyzerNode,
)

from src.workflow.nodes.storage import (
    ResultStoreNode,
    MockStorageNode,
)

from src.workflow.nodes.filter_node import (
    FilterRule,
    FilterNode,
)

from src.workflow.nodes.preprocessor import (
    FieldExtractorNode,
    DEFAULT_EXTRACTION_RULES,
)

from src.workflow.nodes.rule_evaluation import (
    RuleEvaluationNode,
)

__all__ = [
    # 基类
    "NodeStatus",
    "NodeContext",
    "NodeResult",
    "WorkflowNode",
    "CollectorNode",
    "ProcessorNode",
    # 采集节点
    "LogCollectorNode",
    "MockCollectorNode",
    "JsonLogCollector",
    "XmlLogCollector",
    # 分析节点
    "AIAnalyzerNode",
    # 存储节点
    "ResultStoreNode",
    "MockStorageNode",
    # 过滤节点
    "FilterRule",
    "FilterNode",
    # 预处理节点
    "FieldExtractorNode",
    "DEFAULT_EXTRACTION_RULES",
    # 规则评估节点
    "RuleEvaluationNode",
]
