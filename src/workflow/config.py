# -*- coding: utf-8 -*-
"""工作流配置

定义工作流的配置数据结构和加载器。
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

# YAML支持是可选的
try:
    import yaml
    YAML_AVAILABLE = True
except ImportError:
    YAML_AVAILABLE = False

from ..agent.app_logger import get_logger


@dataclass
class NodeConfig:
    """节点配置

    定义单个工作流节点的配置。

    Attributes:
        enabled: 是否启用
        class_name: 节点类名
        config: 节点特定配置
    """
    enabled: bool = True
    class_name: str = ""
    config: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "enabled": self.enabled,
            "class": self.class_name,
            "config": self.config,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "NodeConfig":
        """从字典创建实例"""
        return cls(
            enabled=data.get("enabled", True),
            class_name=data.get("class", ""),
            config=data.get("config", {}),
        )


@dataclass
class StopControlConfig:
    """停止控制配置

    定义线程停止行为的配置。

    Attributes:
        graceful_timeout: 优雅停止超时时间（秒），默认30秒
        force_timeout: 强制停止超时时间（秒），默认1秒
    """
    graceful_timeout: float = 30.0
    force_timeout: float = 1.0

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "graceful_timeout": self.graceful_timeout,
            "force_timeout": self.force_timeout,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StopControlConfig":
        """从字典创建实例"""
        return cls(
            graceful_timeout=data.get("graceful_timeout", 30.0),
            force_timeout=data.get("force_timeout", 1.0),
        )


@dataclass
class StorageConfig:
    """批量存储配置

    定义分析结果批量存储的配置。

    Attributes:
        batch_size: 批量保存大小，默认10个结果
        retry_count: 最大重试次数，默认3次
        retry_delay: 基础重试延迟（秒），默认1.0秒
    """
    batch_size: int = 10
    retry_count: int = 3
    retry_delay: float = 1.0

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "batch_size": self.batch_size,
            "retry_count": self.retry_count,
            "retry_delay": self.retry_delay,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StorageConfig":
        """从字典创建实例"""
        return cls(
            batch_size=data.get("batch_size", 10),
            retry_count=data.get("retry_count", 3),
            retry_delay=data.get("retry_delay", 1.0),
        )


@dataclass
class ConcurrencyConfig:
    """并发分析配置

    定义多线程并发分析的配置（TASK-5-8）。

    Attributes:
        local_model_concurrency: 本地模型并发数（默认为1，因为本地模型通常是单线程的）
        remote_api_concurrency: 第三方API并发数（默认为3，可提高吞吐量）
        adaptive_concurrency: 是否启用自适应并发（根据响应时间自动调整）
        max_concurrency: 最大并发数限制（自适应模式下）
        concurrency_timeout: 并发超时时间（秒）
    """
    local_model_concurrency: int = 1
    remote_api_concurrency: int = 3
    adaptive_concurrency: bool = False
    max_concurrency: int = 10
    concurrency_timeout: float = 30.0

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "local_model_concurrency": self.local_model_concurrency,
            "remote_api_concurrency": self.remote_api_concurrency,
            "adaptive_concurrency": self.adaptive_concurrency,
            "max_concurrency": self.max_concurrency,
            "concurrency_timeout": self.concurrency_timeout,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ConcurrencyConfig":
        """从字典创建实例"""
        return cls(
            local_model_concurrency=data.get("local_model_concurrency", 1),
            remote_api_concurrency=data.get("remote_api_concurrency", 3),
            adaptive_concurrency=data.get("adaptive_concurrency", False),
            max_concurrency=data.get("max_concurrency", 10),
            concurrency_timeout=data.get("concurrency_timeout", 30.0),
        )


@dataclass
class CompletionConfig:
    """完成条件配置

    定义工作流完成等待的配置。

    Attributes:
        workflow_timeout: 工作流总超时时间（秒），默认300秒（5分钟）
        check_interval: 完成检查间隔（秒），默认0.1秒
        log_progress_interval: 进度日志间隔（秒），默认30秒
        auto_reset: 完成后自动重置工作流状态（TASK-4-2），默认True
    """
    workflow_timeout: float = 300.0  # 5分钟
    check_interval: float = 0.1  # 100ms
    log_progress_interval: float = 30.0  # 30秒
    auto_reset: bool = True  # 完成后自动重置

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "workflow_timeout": self.workflow_timeout,
            "check_interval": self.check_interval,
            "log_progress_interval": self.log_progress_interval,
            "auto_reset": self.auto_reset,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CompletionConfig":
        """从字典创建实例"""
        return cls(
            workflow_timeout=data.get("workflow_timeout", 300.0),
            check_interval=data.get("check_interval", 0.1),
            log_progress_interval=data.get("log_progress_interval", 30.0),
            auto_reset=data.get("auto_reset", True),
        )


@dataclass
class WorkflowConfig:
    """工作流配置

    定义日志分析工作流的配置。

    Attributes:
        name: 工作流名称
        enabled: 是否启用工作流
        sources: 日志源列表
        batch_size: 单批采集的日志数量
        collect_interval: 批次间间隔（秒，已废弃，使用缓冲池控制节奏）
        startup_mode: 启动模式（incremental/full）
        max_events_per_source: 单源最大事件数
        ai_batch_size: 每批发送给AI分析的日志数量
        buffer_size: 缓冲池最大批次数（0=不限制，建议2）
        collector_startup_delay: 采集线程启动延迟（秒）
        sender_startup_delay: 发送线程启动延迟（秒）
        finish_timeout: 发送线程空闲超时时间（秒），默认60秒
        stop_control: 停止控制配置
        completion: 完成条件配置
        storage: 批量存储配置
        persistence: 状态持久化配置
        nodes: 节点配置字典
    """
    name: str = "log_analysis_pipeline"
    enabled: bool = True

    # 日志源配置
    sources: List[str] = field(default_factory=lambda: ["Application", "System", "Security", "Setup"])

    # 批次配置
    batch_size: int = 100  # 单批采集的日志数量
    collect_interval: int = 5  # 批次间间隔（已废弃，保留用于兼容）

    # AI分析配置
    ai_batch_size: int = 10  # 每批发送给AI的日志数量
    buffer_size: int = 2  # 缓冲池最大批次数，0=不限制

    # 采集配置
    startup_mode: str = "incremental"  # incremental | full
    max_events_per_source: int = 0  # 0=不限制

    # 线程启动延迟配置（异步工作流）
    collector_startup_delay: float = 0.5  # 采集线程启动延迟（秒）
    sender_startup_delay: float = 0.3  # 发送线程启动延迟（秒）

    # 完成条件配置
    finish_timeout: float = 60.0  # 发送线程空闲超时时间（秒），默认60秒

    # 停止控制配置
    stop_control: StopControlConfig = field(default_factory=StopControlConfig)

    # 完成条件配置
    completion: CompletionConfig = field(default_factory=CompletionConfig)

    # 批量存储配置
    storage: StorageConfig = field(default_factory=StorageConfig)

    # 并发分析配置（TASK-5-8）
    concurrency: ConcurrencyConfig = field(default_factory=ConcurrencyConfig)

    # 状态持久化配置
    persistence_enabled: bool = True
    persistence_interval: int = 10  # 状态保存间隔（秒）

    # 节点配置
    nodes: Dict[str, NodeConfig] = field(default_factory=dict)

    def __post_init__(self):
        """初始化后处理，设置默认节点配置"""
        if not self.nodes:
            self.nodes = {
                "collector": NodeConfig(
                    enabled=True,
                    class_name="BatchCollectorNode",
                    config={"max_retries": 3}
                ),
                "analyzer": NodeConfig(
                    enabled=True,
                    class_name="AIAnalyzerNode",
                    config={"timeout": 60, "fallback_enabled": True}
                ),
                "rules": NodeConfig(
                    enabled=True,
                    class_name="RuleEvaluationNode",
                    config={}
                ),
            }

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "name": self.name,
            "enabled": self.enabled,
            "sources": self.sources,
            "batch_size": self.batch_size,
            "collect_interval": self.collect_interval,
            "ai_batch_size": self.ai_batch_size,
            "buffer_size": self.buffer_size,
            "startup_mode": self.startup_mode,
            "max_events_per_source": self.max_events_per_source,
            "collector_startup_delay": self.collector_startup_delay,
            "sender_startup_delay": self.sender_startup_delay,
            "finish_timeout": self.finish_timeout,
            "stop_control": self.stop_control.to_dict(),
            "completion": self.completion.to_dict(),
            "storage": self.storage.to_dict(),
            "concurrency": self.concurrency.to_dict(),
            "persistence": {
                "enabled": self.persistence_enabled,
                "interval": self.persistence_interval,
            },
            "nodes": {
                name: node.to_dict() for name, node in self.nodes.items()
            },
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "WorkflowConfig":
        """从字典创建实例"""
        # 解析节点配置
        nodes_data = data.get("nodes", {})
        nodes = {}
        for node_name, node_data in nodes_data.items():
            nodes[node_name] = NodeConfig.from_dict(node_data)

        # 解析持久化配置
        persistence = data.get("persistence", {})
        persistence_enabled = persistence.get("enabled", True)
        persistence_interval = persistence.get("interval", 10)

        # 解析停止控制配置
        stop_control_data = data.get("stop_control", {})
        stop_control = StopControlConfig.from_dict(stop_control_data)

        # 解析完成条件配置
        completion_data = data.get("completion", {})
        completion = CompletionConfig.from_dict(completion_data)

        # 解析批量存储配置
        storage_data = data.get("storage", {})
        storage = StorageConfig.from_dict(storage_data)

        # 解析并发分析配置（TASK-5-8）
        concurrency_data = data.get("concurrency", {})
        concurrency = ConcurrencyConfig.from_dict(concurrency_data)

        return cls(
            name=data.get("name", "log_analysis_pipeline"),
            enabled=data.get("enabled", True),
            sources=data.get("sources", ["Application", "System", "Security"]),
            batch_size=data.get("batch_size", 100),
            collect_interval=data.get("collect_interval", 5),
            ai_batch_size=data.get("ai_batch_size", 10),
            buffer_size=data.get("buffer_size", 2),
            startup_mode=data.get("startup_mode", "incremental"),
            max_events_per_source=data.get("max_events_per_source", 0),
            collector_startup_delay=data.get("collector_startup_delay", 0.5),
            sender_startup_delay=data.get("sender_startup_delay", 0.3),
            finish_timeout=data.get("finish_timeout", 60.0),
            stop_control=stop_control,
            completion=completion,
            storage=storage,
            concurrency=concurrency,
            persistence_enabled=persistence_enabled,
            persistence_interval=persistence_interval,
            nodes=nodes,
        )

    def validate(self) -> List[str]:
        """验证配置有效性

        Returns:
            错误消息列表，空列表表示验证通过
        """
        errors = []

        # 验证批次大小
        if self.batch_size < 1:
            errors.append("批次大小必须 >= 1")
        if self.batch_size > 10000:
            errors.append("批次大小不能超过 10000")

        # 验证AI批次大小
        if self.ai_batch_size < 1:
            errors.append("AI批次大小必须 >= 1")
        if self.ai_batch_size > 1000:
            errors.append("AI批次大小不能超过 1000")

        # 验证缓冲池大小
        if self.buffer_size < 0:
            errors.append("缓冲池大小不能为负数")
        if self.buffer_size > 10:
            errors.append("缓冲池大小建议不超过 10，当前值较大可能占用过多内存")

        # 验证采集间隔
        if self.collect_interval < 1:
            errors.append("采集间隔必须 >= 1秒")
        if self.collect_interval > 3600:
            errors.append("采集间隔不能超过 3600秒（1小时）")

        # 验证线程启动延迟
        if self.collector_startup_delay < 0:
            errors.append("采集线程启动延迟不能为负数")
        if self.collector_startup_delay > 10:
            errors.append("采集线程启动延迟建议不超过 10秒")
        if self.sender_startup_delay < 0:
            errors.append("发送线程启动延迟不能为负数")
        if self.sender_startup_delay > 10:
            errors.append("发送线程启动延迟建议不超过 10秒")

        # 验证启动模式
        if self.startup_mode not in ("incremental", "full"):
            errors.append("启动模式必须是 'incremental' 或 'full'")

        # 验证日志源
        if not self.sources:
            errors.append("至少需要配置一个日志源")

        valid_sources = {"Application", "System", "Security", "Setup"}
        invalid_sources = set(self.sources) - valid_sources
        if invalid_sources:
            errors.append(f"无效的日志源: {', '.join(invalid_sources)}")

        # 验证节点配置
        required_nodes = {"collector", "analyzer", "rules"}
        missing_nodes = required_nodes - set(self.nodes.keys())
        if missing_nodes:
            errors.append(f"缺少必需的节点: {', '.join(missing_nodes)}")

        # 验证持久化间隔
        if self.persistence_interval < 1:
            errors.append("持久化间隔必须 >= 1秒")

        # 验证完成条件超时
        if self.finish_timeout < 1:
            errors.append("完成超时时间必须 >= 1秒")
        if self.finish_timeout > 600:
            errors.append("完成超时时间建议不超过 600秒（10分钟）")

        # 验证停止控制配置
        if self.stop_control.graceful_timeout < 1:
            errors.append("优雅停止超时时间必须 >= 1秒")
        if self.stop_control.graceful_timeout > 300:
            errors.append("优雅停止超时时间建议不超过 300秒（5分钟）")
        if self.stop_control.force_timeout < 0.1:
            errors.append("强制停止超时时间必须 >= 0.1秒")
        if self.stop_control.force_timeout > 10:
            errors.append("强制停止超时时间建议不超过 10秒")

        # 验证批量存储配置
        if self.storage.batch_size < 1:
            errors.append("批量保存大小必须 >= 1")
        if self.storage.batch_size > 100:
            errors.append("批量保存大小建议不超过 100")
        if self.storage.retry_count < 0:
            errors.append("重试次数不能为负数")
        if self.storage.retry_count > 10:
            errors.append("重试次数建议不超过 10次")
        if self.storage.retry_delay < 0.1:
            errors.append("重试延迟必须 >= 0.1秒")
        if self.storage.retry_delay > 60:
            errors.append("重试延迟建议不超过 60秒")

        # 验证完成条件配置
        if self.completion.workflow_timeout < 10:
            errors.append("工作流超时时间必须 >= 10秒")
        if self.completion.workflow_timeout > 3600:
            errors.append("工作流超时时间建议不超过 3600秒（1小时）")
        if self.completion.check_interval < 0.01:
            errors.append("完成检查间隔必须 >= 0.01秒")
        if self.completion.check_interval > 5:
            errors.append("完成检查间隔建议不超过 5秒")
        if self.completion.log_progress_interval < 1:
            errors.append("进度日志间隔必须 >= 1秒")

        # 验证并发分析配置（TASK-5-8）
        if self.concurrency.local_model_concurrency < 1:
            errors.append("本地模型并发数必须 >= 1")
        if self.concurrency.local_model_concurrency > 10:
            errors.append("本地模型并发数建议不超过 10")
        if self.concurrency.remote_api_concurrency < 1:
            errors.append("第三方API并发数必须 >= 1")
        if self.concurrency.remote_api_concurrency > 20:
            errors.append("第三方API并发数建议不超过 20")
        if self.concurrency.max_concurrency < 1:
            errors.append("最大并发数必须 >= 1")
        if self.concurrency.max_concurrency > 50:
            errors.append("最大并发数建议不超过 50")
        if self.concurrency.concurrency_timeout < 1:
            errors.append("并发超时时间必须 >= 1秒")
        if self.concurrency.concurrency_timeout > 300:
            errors.append("并发超时时间建议不超过 300秒（5分钟）")

        return errors

    def is_node_enabled(self, node_name: str) -> bool:
        """检查节点是否启用

        Args:
            node_name: 节点名称

        Returns:
            是否启用
        """
        node = self.nodes.get(node_name)
        return node.enabled if node else False

    def get_node_config(self, node_name: str) -> Dict[str, Any]:
        """获取节点配置

        Args:
            node_name: 节点名称

        Returns:
            节点配置字典
        """
        node = self.nodes.get(node_name)
        return node.config if node else {}

    def enable_node(self, node_name: str) -> None:
        """启用节点"""
        if node_name in self.nodes:
            self.nodes[node_name].enabled = True

    def disable_node(self, node_name: str) -> None:
        """禁用节点"""
        if node_name in self.nodes:
            self.nodes[node_name].enabled = False

    def get_enabled_nodes(self) -> List[str]:
        """获取所有启用的节点名称

        Returns:
            启用的节点名称列表
        """
        return [
            name for name, node in self.nodes.items()
            if node.enabled
        ]


class WorkflowConfigLoader:
    """工作流配置加载器

    负责从配置文件加载和保存工作流配置。
    支持 YAML 和 JSON 格式。
    """

    DEFAULT_CONFIG_PATH = Path("config/workflow_config.json")

    def __init__(self, config_path: Optional[Path] = None):
        """初始化配置加载器

        Args:
            config_path: 配置文件路径，默认为 config/workflow_config.json
        """
        self.config_path = Path(config_path) if config_path else self.DEFAULT_CONFIG_PATH
        self._logger = get_logger()

    def load(self) -> WorkflowConfig:
        """加载工作流配置

        Returns:
            工作流配置对象
        """
        if not self.config_path.exists():
            self._logger.info(
                f"工作流配置文件不存在，使用默认配置 | path={self.config_path}",
                "WorkflowConfig"
            )
            return WorkflowConfig()

        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                # 根据文件扩展名选择加载方式
                suffix = self.config_path.suffix.lower()
                if suffix == '.json':
                    data = json.load(f)
                elif suffix in ['.yaml', '.yml']:
                    if not YAML_AVAILABLE:
                        raise ValueError("YAML支持不可用，请安装pyyaml或使用JSON格式")
                    data = yaml.safe_load(f) or {}
                else:
                    # 默认尝试JSON
                    data = json.load(f)

            # 从配置结构中提取 workflow 配置
            workflow_data = data.get("workflow", {})

            # 添加 sources
            if "sources" in data:
                workflow_data["sources"] = data["sources"]

            # 添加 nodes
            if "nodes" in data:
                workflow_data["nodes"] = data["nodes"]

            # 添加 persistence
            if "persistence" in data:
                workflow_data["persistence"] = data["persistence"]

            config = WorkflowConfig.from_dict(workflow_data)

            # 验证配置
            errors = config.validate()
            if errors:
                self._logger.warning(
                    f"工作流配置验证失败 | errors={'; '.join(errors)}",
                    "WorkflowConfig"
                )

            self._logger.info(
                f"加载工作流配置成功 | name={config.name}, enabled={config.enabled}",
                "WorkflowConfig"
            )
            return config

        except Exception as e:
            self._logger.error(
                f"加载工作流配置失败 | path={self.config_path}, error={e}",
                "WorkflowConfig",
                exc=e
            )
            return WorkflowConfig()

    def save(self, config: WorkflowConfig) -> bool:
        """保存工作流配置

        Args:
            config: 工作流配置对象

        Returns:
            是否保存成功
        """
        try:
            # 确保配置目录存在
            self.config_path.parent.mkdir(parents=True, exist_ok=True)

            # 构建输出数据
            output_data = {
                "workflow": config.to_dict()
            }

            # 根据文件扩展名选择保存方式
            suffix = self.config_path.suffix.lower()
            with open(self.config_path, 'w', encoding='utf-8') as f:
                if suffix == '.json':
                    json.dump(output_data, f, ensure_ascii=False, indent=2)
                elif suffix in ['.yaml', '.yml']:
                    if not YAML_AVAILABLE:
                        raise ValueError("YAML支持不可用，请安装pyyaml或使用JSON格式")
                    yaml.safe_dump(
                        output_data,
                        f,
                        allow_unicode=True,
                        default_flow_style=False,
                        sort_keys=False
                    )
                else:
                    # 默认使用JSON
                    json.dump(output_data, f, ensure_ascii=False, indent=2)

            self._logger.info(
                f"保存工作流配置成功 | path={self.config_path}",
                "WorkflowConfig"
            )
            return True

        except Exception as e:
            self._logger.error(
                f"保存工作流配置失败 | path={self.config_path}, error={e}",
                "WorkflowConfig",
                exc=e
            )
            return False

    def reload(self) -> WorkflowConfig:
        """重新加载配置

        Returns:
            工作流配置对象
        """
        return self.load()


# 导出
__all__ = [
    "NodeConfig",
    "StopControlConfig",
    "ConcurrencyConfig",
    "CompletionConfig",
    "StorageConfig",
    "WorkflowConfig",
    "WorkflowConfigLoader",
]
