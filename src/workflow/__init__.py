"""
PyLogMaster Agent - 工作流模块

本模块实现日志分析的工作流引擎，采用批次驱动采集、并行支线处理的架构。
"""

__version__ = "1.0.0"

# 导出配置
from .config import (
    NodeConfig,
    WorkflowConfig,
    WorkflowConfigLoader,
)

# 导出流水线
from .pipeline import (
    Pipeline,
    PipelineStatus,
    PipelineResult,
    PipelineStatistics,
)

# 导出状态管理
from .state import (
    StateChangeType,
    StateChangeEvent,
    StateManager,
)

# 导出引擎
from .engine import (
    WorkflowEngineSignals,
    EngineStatistics,
    WorkflowEngine,
)

# 导出数据模型
from .models import (
    LogBatch,
    PoolStatus,
)

# 导出缓存池
from .cache import (
    BatchCache,
)

# 导出线程
from .threads import (
    CollectorThread,
    SenderThread,
)

# 导出通知器
from .notifier import (
    CompletionNotifier,
)

__all__ = [
    # 配置
    "NodeConfig",
    "WorkflowConfig",
    "WorkflowConfigLoader",
    # 流水线
    "Pipeline",
    "PipelineStatus",
    "PipelineResult",
    "PipelineStatistics",
    # 状态管理
    "StateChangeType",
    "StateChangeEvent",
    "StateManager",
    # 引擎
    "WorkflowEngineSignals",
    "EngineStatistics",
    "WorkflowEngine",
    # 数据模型
    "LogBatch",
    "PoolStatus",
    # 缓存池
    "BatchCache",
    # 线程
    "CollectorThread",
    "SenderThread",
    # 通知器
    "CompletionNotifier",
]
