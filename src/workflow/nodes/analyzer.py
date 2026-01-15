# -*- coding: utf-8 -*-
"""AI分析节点

调用AI分析器处理批次事件，支持批量分析和降级策略。
采用串行+批量发送模式：将采集的事件按固定大小分批，串行发送给AI处理。

集成 AIModelManager 支持第三方 AI 模型接入。
"""

import asyncio
import json
from datetime import datetime
from typing import List, Optional, Dict, Any, Set, Union
from concurrent.futures import ThreadPoolExecutor, Future
from threading import Lock, Event
import queue
import time

from PyQt5.QtCore import QObject, pyqtSignal

from .base import ProcessorNode, NodeResult
from ...models.log_event import LogEvent
from ...models.analysis import (
    AnalysisResult,
    AnalysisStatus,
    ThreatLevel,
    ThreatInfo,
    EventExplanation,
)
from ...agent.app_logger import get_logger

# 导入 AI 相关模块
try:
    from ...ai.model_manager import AIModelManager, get_model_manager
    from ...models.ai_model import AIModelConfig
    AI_MODEL_MANAGER_AVAILABLE = True
except ImportError:
    AI_MODEL_MANAGER_AVAILABLE = False

try:
    from ...ai.local_analyzer import LocalAIAnalyzer
    AI_ANALYZER_AVAILABLE = True
except ImportError:
    AI_ANALYZER_AVAILABLE = False

try:
    from ...ai.config import AIConfig, AIConfigManager
    AI_CONFIG_AVAILABLE = True
except ImportError:
    AI_CONFIG_AVAILABLE = False


class AIAnalyzerNodeSignals(QObject):
    """AI分析节点信号"""

    # 模型切换信号
    model_changed = pyqtSignal(str, str)  # (old_model_id, new_model_id)

    # 分析状态信号
    analysis_started = pyqtSignal(int)  # (事件数量)
    analysis_completed = pyqtSignal(int, int)  # (成功数量, 失败数量)

    # 降级事件信号
    fallback_triggered = pyqtSignal(str)  # (原因)


class AIAnalyzerNode(ProcessorNode):
    """AI分析节点

    调用AI分析器处理批次事件，支持批量分析、超时处理和降级策略。
    采用串行+批量发送模式，避免LM请求队列堆积。

    集成 AIModelManager 支持第三方 AI 模型接入：
    - 自动从 AIModelManager 获取激活模型
    - 支持模型切换时的热重载
    - 向后兼容旧的 AIConfig 配置
    """

    def __init__(self, name: str = "ai_analyzer", config: Optional[Dict[str, Any]] = None):
        """初始化AI分析节点

        Args:
            name: 节点名称
            config: 节点配置，包含:
                - ai_config: AI配置对象（AIConfig 或 AIModelConfig，向后兼容）
                - model_manager: AIModelManager 实例（可选，默认使用全局单例）
                - use_model_manager: 是否使用 AIModelManager（默认 True）
                - timeout: 分析超时时间（秒）
                - enabled: 是否启用AI分析
                - skip_on_unavailable: AI不可用时是否跳过（降级策略）
                - fallback_on_error: 连续错误时是否降级（默认 True）
                - max_consecutive_errors: 最大连续错误数（默认 5）
                - ai_batch_size: 每批发送给AI的日志数量（默认10）
        """
        super().__init__(name, config)

        # 配置参数
        self._timeout = config.get("timeout", 30) if config else 30
        self._enabled = config.get("enabled", True) if config else True
        self._skip_on_unavailable = config.get("skip_on_unavailable", True) if config else True
        self._fallback_on_error = config.get("fallback_on_error", True) if config else True
        self._max_consecutive_errors = config.get("max_consecutive_errors", 5) if config else 5
        self._ai_batch_size = config.get("ai_batch_size", 10) if config else 10

        # AIModelManager 集成
        self._use_model_manager = config.get("use_model_manager", True) if config else True
        self._model_manager: Optional[AIModelManager] = None
        self._current_model_id: Optional[str] = None

        # 旧的 AIConfig 支持（向后兼容）
        self._ai_config = config.get("ai_config") if config else None
        self._config_type: str = "unknown"  # "model_manager", "model_config", "aiconfig"

        # AI分析器（延迟初始化）
        self._analyzer = None
        self._analyzer_lock = Lock()

        # 信号对象
        self.signals = AIAnalyzerNodeSignals()

        # 分析统计
        self._analysis_stats = {
            "total_analyzed": 0,
            "total_success": 0,
            "total_failed": 0,
            "total_skipped": 0,
            "total_threats": 0,
            "total_tokens": 0,
            "total_duration_ms": 0,
            "model_switches": 0,
            "fallback_count": 0,
        }

        # 降级状态
        self._in_fallback_mode: bool = False
        self._fallback_reason: str = ""

        # 分析结果缓存（用于后续存储）
        self._results_cache: List[AnalysisResult] = []

        # 跟踪运行中的任务，用于取消
        self._pending_futures: Set[Future] = set()
        self._futures_lock = Lock()

        # 停止标志
        self._stop_requested = Event()

        self._logger = get_logger()

        # 初始化模型管理器连接
        self._init_model_connection()

        self._logger.info(
            f"AIAnalyzerNode初始化完成 | enabled={self._enabled}, "
            f"use_model_manager={self._use_model_manager}, "
            f"ai_batch_size={self._ai_batch_size}, skip_on_unavailable={self._skip_on_unavailable}",
            "Analyzer"
        )

    def _init_model_connection(self) -> None:
        """初始化模型管理器连接"""
        # AI_MODEL_CONFIG_AVAILABLE 与 AI_MODEL_MANAGER_AVAILABLE 同步
        # 因为它们在同一个 try/except 块中导入
        AI_MODEL_CONFIG_AVAILABLE = AI_MODEL_MANAGER_AVAILABLE

        if not AI_MODEL_MANAGER_AVAILABLE or not self._use_model_manager:
            # 回退到旧的 AIConfig
            if self._ai_config is not None:
                if AI_MODEL_CONFIG_AVAILABLE and isinstance(self._ai_config, AIModelConfig):
                    self._config_type = "model_config"
                    self._current_model_id = self._ai_config.model_id
                    self._logger.info(
                        f"使用直接传入的 AIModelConfig | model_id={self._current_model_id}",
                        "Analyzer"
                    )
                elif AI_CONFIG_AVAILABLE and isinstance(self._ai_config, AIConfig):
                    self._config_type = "aiconfig"
                    self._logger.info("使用旧的 AIConfig 配置", "Analyzer")
            else:
                # 尝试从 AIConfigManager 加载
                if AI_CONFIG_AVAILABLE:
                    try:
                        config_manager = AIConfigManager()
                        config_manager.load()
                        self._ai_config = config_manager.get_config()
                        self._config_type = "aiconfig"
                        self._logger.info("从 AIConfigManager 加载配置", "Analyzer")
                    except Exception as e:
                        self._logger.warning(f"无法加载 AIConfig: {e}", "Analyzer")
                self._current_model_id = None
            return

        # 使用 AIModelManager
        try:
            # 获取传入的 model_manager 或使用全局单例
            # 首先检查 config 中是否有 model_manager 键
            explicit_manager = self._config.get("model_manager") if self._config else None
            if explicit_manager and isinstance(explicit_manager, AIModelManager):
                self._model_manager = explicit_manager
            elif AI_MODEL_MANAGER_AVAILABLE and isinstance(self._ai_config, AIModelManager):
                self._model_manager = self._ai_config
            else:
                self._model_manager = get_model_manager()

            # 尝试获取当前激活的模型
            active_model = self._model_manager.get_active_model()
            if active_model:
                self._current_model_id = active_model.model_id
                self._config_type = "model_manager"
                self._logger.info(
                    f"从 AIModelManager 获取激活模型 | model_id={self._current_model_id}, "
                    f"provider={active_model.provider.value}, model={active_model.model}",
                    "Analyzer"
                )
            else:
                # 无激活模型，尝试使用第一个可用模型
                models = self._model_manager.list_models()
                if models:
                    self._current_model_id = models[0].model_id
                    self._model_manager.set_active_model(self._current_model_id)
                    self._config_type = "model_manager"
                    self._logger.info(
                        f"设置第一个可用模型为激活 | model_id={self._current_model_id}",
                        "Analyzer"
                    )
                else:
                    self._logger.warning(
                        "AIModelManager 中无可用模型，AI 分析功能将被禁用",
                        "Analyzer"
                    )
                    self._enabled = False
                    self._current_model_id = None

        except Exception as e:
            self._logger.error(f"初始化 AIModelManager 失败: {e}", "Analyzer")
            self._use_model_manager = False
            self._current_model_id = None

    def cleanup(self) -> None:
        """清理资源，取消所有正在运行的任务"""
        # 设置停止标志，中断正在进行的分析
        self._stop_requested.set()

        with self._futures_lock:
            for future in self._pending_futures:
                if not future.done():
                    future.cancel()
            self._pending_futures.clear()

        self._logger.debug("AIAnalyzerNode资源已清理", "Analyzer")

    def _run_async_analysis(self, coro) -> Any:
        """在新的事件循环中运行异步分析任务

        为每个任务创建独立的事件循环，并确保正确清理。
        添加超时控制防止任务无限期挂起。

        Args:
            coro: 协程对象

        Returns:
            协程的返回值
        """
        # 为每个任务创建独立的事件循环
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            # 使用 wait_for 添加超时控制，防止任务无限期挂起
            # 超时时间 = 配置的超时时间 + 10秒缓冲
            timeout = self._timeout + 10
            return loop.run_until_complete(asyncio.wait_for(coro, timeout=timeout))
        except asyncio.TimeoutError:
            self._logger.warning(
                f"异步分析任务超时 | timeout={timeout}s",
                "Analyzer"
            )
            raise
        finally:
            # 确保所有待处理的任务完成或取消
            try:
                # 获取所有待处理的任务
                pending = asyncio.all_tasks(loop)
                if pending:
                    # 取消剩余任务
                    for task in pending:
                        if not task.done():
                            task.cancel()

                    # 等待取消完成（最多等待2秒）
                    try:
                        loop.run_until_complete(
                            asyncio.wait_for(
                                asyncio.gather(*pending, return_exceptions=True),
                                timeout=2.0
                            )
                        )
                    except (asyncio.TimeoutError, RuntimeError):
                        # 如果超时或循环已停止，强制停止
                        pass
            except (RuntimeError, Exception) as e:
                # 循环可能已关闭，忽略错误
                self._logger.debug(
                    f"清理异步任务时出现异常 | error={e}",
                    "Analyzer"
                )
            finally:
                # 关闭循环
                try:
                    loop.close()
                except Exception:
                    # 循环可能已关闭，忽略错误
                    pass

    def _track_future(self, future: Future) -> None:
        """跟踪正在运行的任务

        Args:
            future: Future对象
        """
        with self._futures_lock:
            self._pending_futures.add(future)

        # 完成后自动移除
        def remove_future(f: Future):
            with self._futures_lock:
                self._pending_futures.discard(f)

        future.add_done_callback(remove_future)

    @property
    def statistics(self) -> Dict[str, Any]:
        """获取分析统计信息"""
        return {
            "total_processed": self._total_processed,
            "total_errors": self._total_errors,
            "error_count": self._error_count,
            "consecutive_errors": self._consecutive_errors,
            "analysis_stats": self._analysis_stats,
        }

    @property
    def analysis_stats(self) -> Dict[str, Any]:
        """获取分析统计"""
        return self._analysis_stats.copy()

    @property
    def results_cache(self) -> List[AnalysisResult]:
        """获取分析结果缓存"""
        return self._results_cache.copy()

    def clear_results_cache(self) -> None:
        """清空结果缓存"""
        self._results_cache.clear()

    def can_execute(self) -> bool:
        """检查是否可以执行

        需要满足：启用、未暂停、连续错误未超限、AI可用

        Returns:
            是否可以执行
        """
        if not self._enabled:
            return False

        # 检查降级模式
        if self._in_fallback_mode and not self._skip_on_unavailable:
            # 在降级模式下，不跳过，但会失败
            pass
        elif self._in_fallback_mode and self._skip_on_unavailable:
            self._logger.debug("处于降级模式，跳过分析", "Analyzer")
            return False

        # 检查AI分析器是否可用
        if not self._is_ai_available():
            if self._skip_on_unavailable:
                self._logger.debug("AI不可用，跳过分析", "Analyzer")
                return False
            # 不跳过，但会失败

        return super().can_execute()

    def _is_ai_available(self) -> bool:
        """检查AI是否可用

        Returns:
            AI是否可用
        """
        try:
            # 检查是否有可用模型
            if self._use_model_manager and AI_MODEL_MANAGER_AVAILABLE:
                if self._model_manager:
                    active_model = self._model_manager.get_active_model()
                    if active_model:
                        return True
                    # 检查是否有任何模型
                    return self._model_manager.count() > 0
                return False

            # 回退到旧的检查逻辑
            if self._analyzer is None:
                self._init_analyzer()

            # 检查配置（兼容字典和对象）
            if self._analyzer and self._analyzer.config:
                if isinstance(self._analyzer.config, dict):
                    return self._analyzer.config.get("enabled", False)
                return getattr(self._analyzer.config, 'enabled', True)

            return False

        except Exception as e:
            self._logger.debug(f"AI可用性检查失败: {e}", "Analyzer")
            return False

    def _init_analyzer(self) -> bool:
        """初始化 AI 分析器

        Returns:
            是否初始化成功
        """
        if not AI_ANALYZER_AVAILABLE:
            self._logger.warning("LocalAIAnalyzer 不可用", "Analyzer")
            return False

        try:
            analyzer_config = None

            # 优先使用 AIModelManager
            if self._use_model_manager and AI_MODEL_MANAGER_AVAILABLE and self._model_manager:
                # 获取当前激活的模型（解密 API Key）
                active_model = self._model_manager.get_active_model_with_decrypted_key()
                if active_model:
                    analyzer_config = active_model
                    self._current_model_id = active_model.model_id
                    self._config_type = "model_manager"
                    self._logger.info(
                        f"使用 AIModelManager 激活模型初始化分析器 | "
                        f"model_id={self._current_model_id}, model={active_model.model}",
                        "Analyzer"
                    )
                else:
                    self._logger.warning("AIModelManager 中无激活模型", "Analyzer")
                    return False
            elif self._ai_config:
                # 使用传入的配置
                if AI_MODEL_CONFIG_AVAILABLE and isinstance(self._ai_config, AIModelConfig):
                    analyzer_config = self._ai_config
                    self._current_model_id = self._ai_config.model_id
                    self._config_type = "model_config"
                    self._logger.info(
                        f"使用 AIModelConfig 初始化分析器 | model_id={self._current_model_id}",
                        "Analyzer"
                    )
                elif AI_CONFIG_AVAILABLE:
                    # 兼容旧的 AIConfig
                    if isinstance(self._ai_config, dict):
                        from ...ai.config import AIConfigManager
                        config_manager = AIConfigManager()
                        config_manager.load()
                        analyzer_config = config_manager.get_config()
                    else:
                        analyzer_config = self._ai_config
                    self._config_type = "aiconfig"
                    self._logger.info("使用旧的 AIConfig 初始化分析器", "Analyzer")

            if analyzer_config is None:
                self._logger.warning("无可用配置，无法初始化分析器", "Analyzer")
                return False

            # 创建分析器
            self._analyzer = LocalAIAnalyzer(analyzer_config)
            return True

        except Exception as e:
            self._logger.error(f"初始化分析器失败: {e}", "Analyzer")
            return False

    def reload_model(self, model_id: Optional[str] = None) -> bool:
        """重新加载模型配置（支持热切换）

        Args:
            model_id: 新的模型 ID，如果为 None 则使用当前激活模型

        Returns:
            是否重载成功
        """
        if not AI_MODEL_MANAGER_AVAILABLE or not self._model_manager:
            self._logger.warning("AIModelManager 不可用，无法切换模型", "Analyzer")
            return False

        try:
            old_model_id = self._current_model_id

            # 确定新模型 ID
            if model_id is None:
                # 使用激活模型
                active_model = self._model_manager.get_active_model()
                if not active_model:
                    self._logger.warning("无激活模型，无法重载", "Analyzer")
                    return False
                new_model_id = active_model.model_id
            else:
                new_model_id = model_id
                # 验证模型存在
                if self._model_manager.get_model(new_model_id) is None:
                    self._logger.warning(f"模型不存在: {new_model_id}", "Analyzer")
                    return False

            # 如果模型未变化，无需重载
            if old_model_id == new_model_id and self._analyzer is not None:
                self._logger.debug(f"模型未变化，无需重载 | model_id={new_model_id}", "Analyzer")
                return True

            # 清理旧分析器
            with self._analyzer_lock:
                self._analyzer = None

            # 设置新激活模型
            if model_id is not None:
                self._model_manager.set_active_model(new_model_id)

            # 重新初始化分析器
            if self._init_analyzer():
                self._current_model_id = new_model_id
                self._analysis_stats["model_switches"] += 1

                # 退出降级模式
                if self._in_fallback_mode:
                    self._in_fallback_mode = False
                    self._fallback_reason = ""
                    self._logger.info("退出降级模式，模型切换成功", "Analyzer")

                self._logger.info(
                    f"模型切换成功 | old_model={old_model_id}, new_model={new_model_id}",
                    "Analyzer"
                )

                # 发射信号
                self.signals.model_changed.emit(old_model_id or "", new_model_id)

                return True
            else:
                self._logger.error(f"模型切换后初始化分析器失败 | model_id={new_model_id}", "Analyzer")
                return False

        except Exception as e:
            self._logger.error(f"重载模型失败: {e}", "Analyzer")
            return False

    def switch_to_model(self, model_id: str) -> bool:
        """切换到指定模型（快捷方法）

        Args:
            model_id: 目标模型 ID

        Returns:
            是否切换成功
        """
        return self.reload_model(model_id)

    def get_current_model_id(self) -> Optional[str]:
        """获取当前使用的模型 ID

        Returns:
            当前模型 ID，无模型时返回 None
        """
        return self._current_model_id

    def get_model_info(self) -> Dict[str, Any]:
        """获取当前模型信息

        Returns:
            模型信息字典
        """
        info = {
            "model_id": self._current_model_id,
            "config_type": self._config_type,
            "enabled": self._enabled,
            "in_fallback": self._in_fallback_mode,
            "available": self._is_ai_available(),
        }

        # 获取详细模型信息
        if self._use_model_manager and AI_MODEL_MANAGER_AVAILABLE and self._model_manager:
            if self._current_model_id:
                try:
                    conn_info = self._model_manager.get_connection_info(self._current_model_id)
                    info.update(conn_info)
                except Exception:
                    pass
        elif self._analyzer and hasattr(self._analyzer, 'get_model_info'):
            try:
                model_info = self._analyzer.get_model_info()
                info.update(model_info)
            except Exception:
                pass

        return info

    def _enter_fallback_mode(self, reason: str) -> None:
        """进入降级模式

        Args:
            reason: 降级原因
        """
        if not self._in_fallback_mode:
            self._in_fallback_mode = True
            self._fallback_reason = reason
            self._analysis_stats["fallback_count"] += 1

            self._logger.warning(
                f"进入降级模式 | reason={reason}",
                "Analyzer"
            )

            # 发射信号
            self.signals.fallback_triggered.emit(reason)

    def _exit_fallback_mode(self) -> None:
        """退出降级模式"""
        if self._in_fallback_mode:
            self._in_fallback_mode = False
            self._fallback_reason = ""
            self._logger.info("退出降级模式", "Analyzer")

    def process_batch(self, events: List[LogEvent]) -> NodeResult:
        """处理一批事件（AI分析）

        采用串行+批量发送模式：
        - 将事件按 ai_batch_size 分批
        - 串行发送，每批处理完成后再发送下一批
        - 避免LM请求队列堆积

        Args:
            events: 待处理的事件列表

        Returns:
            处理结果
        """
        if not events:
            return NodeResult(
                success=True,
                processed=0,
                message="无事件需要分析"
            )

        # 检查AI是否可用
        if not self._is_ai_available():
            if self._skip_on_unavailable:
                # 降级：跳过分析，标记为跳过
                skipped = len(events)
                self._analysis_stats["total_skipped"] += skipped

                # 创建跳过状态的结果
                for event in events:
                    result = AnalysisResult(
                        id=f"skipped_{event.event_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}",
                        event_id=event.event_id,
                        status=AnalysisStatus.SKIPPED,
                        model="",
                        explanation=EventExplanation(
                            summary="AI分析被跳过（不可用）",
                        ),
                    )
                    self._results_cache.append(result)

                return NodeResult(
                    success=True,
                    processed=0,
                    skipped=skipped,
                    message=f"AI不可用，跳过 {skipped} 个事件"
                )
            else:
                # 不跳过，返回失败
                return NodeResult(
                    success=False,
                    processed=0,
                    errors=1,
                    message="AI分析器不可用"
                )

        # 使用串行+批量分析模式
        return self._analyze_serial_batches(events)

    def _analyze_serial_batches(self, events: List[LogEvent]) -> NodeResult:
        """串行批量分析事件

        将事件按 ai_batch_size 分批，串行发送给AI处理。
        每批处理完成后再发送下一批，避免LM请求队列堆积。

        Args:
            events: 待分析的事件列表

        Returns:
            处理结果
        """
        # 计算分批
        batch_size = self._ai_batch_size
        total_events = len(events)
        batches = [events[i:i + batch_size] for i in range(0, total_events, batch_size)]

        # 提取日志源信息
        sources_in_batch = sorted(set(e.source for e in events))
        source_counts = {}
        for e in events:
            source_counts[e.source] = source_counts.get(e.source, 0) + 1
        source_info = ", ".join([f"{s}={source_counts[s]}" for s in sources_in_batch])

        self._logger.info(
            f"开始串行批量分析 | 日志源={source_info}, 总事件={total_events}, 批次数={len(batches)}, "
            f"每批大小={batch_size}",
            "Analyzer"
        )

        processed = 0
        errors = 0
        all_results: List[AnalysisResult] = []
        total_tokens = 0
        total_duration_ms = 0

        # 重置停止标志
        self._stop_requested.clear()

        try:
            # 初始化分析器（如果未初始化）
            if self._analyzer is None:
                if not self._init_analyzer():
                    self._enter_fallback_mode("分析器初始化失败")
                    # 降级：跳过分析
                    skipped = len(events)
                    self._analysis_stats["total_skipped"] += skipped
                    return NodeResult(
                        success=True,
                        processed=0,
                        skipped=skipped,
                        message=f"分析器初始化失败，跳过 {skipped} 个事件"
                    )

            # 发射分析开始信号
            self.signals.analysis_started.emit(total_events)

            # 获取当前模型信息用于日志
            model_info = self.get_model_info()
            model_display = model_info.get("model", self._current_model_id or "unknown")

            for batch_idx, batch_events in enumerate(batches):
                # 检查是否请求停止
                if self._stop_requested.is_set():
                    self._logger.warning(
                        f"分析被中断 | 已处理 {batch_idx}/{len(batches)} 批",
                        "Analyzer"
                    )
                    # 为未处理的事件创建跳过结果
                    for event in batch_events:
                        result = AnalysisResult(
                            id=f"skipped_{event.event_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}",
                            event_id=event.event_id,
                            status=AnalysisStatus.SKIPPED,
                            model="",
                            explanation=EventExplanation(
                                summary="分析被中断（工作流停止）",
                            ),
                        )
                        all_results.append(result)
                    continue

                try:
                    start_time = datetime.now()

                    # 构建批量提示词
                    prompt = self._build_batch_prompt(batch_events)

                    # 使用新的事件循环运行异步分析
                    with ThreadPoolExecutor(max_workers=1) as executor:
                        future = executor.submit(
                            self._run_async_analysis,
                            self._analyzer.analyze_single(prompt)
                        )
                        self._track_future(future)

                        # 等待结果，期间检查停止标志
                        ai_result = future.result(timeout=self._timeout)

                    duration_ms = int((datetime.now() - start_time).total_seconds() * 1000)
                    total_duration_ms += duration_ms

                    if ai_result.success:
                        total_tokens += ai_result.tokens_used

                        # 解析批量结果
                        batch_results = self._parse_batch_result(
                            ai_result.content, batch_events, duration_ms
                        )

                        batch_success = sum(1 for r in batch_results if r.status == AnalysisStatus.COMPLETED)
                        batch_threats = sum(1 for r in batch_results if r.is_threat)

                        processed += batch_success
                        all_results.extend(batch_results)

                        # 提取本批次的日志源信息
                        batch_sources = sorted(set(e.source for e in batch_events))
                        batch_source_info = ",".join(batch_sources)

                        self._logger.info(
                            f"批次 {batch_idx + 1}/{len(batches)} 分析完成 | "
                            f"日志源={batch_source_info}, 事件={len(batch_events)}, 成功={batch_success}, "
                            f"威胁={batch_threats}, 耗时={duration_ms}ms, tokens={ai_result.tokens_used}, "
                            f"model={model_display}",
                            "Analyzer"
                        )

                        # 成功后重置连续错误计数
                        if self._consecutive_errors > 0:
                            self._consecutive_errors = 0

                    else:
                        # AI分析失败，标记本批所有事件为失败
                        for event in batch_events:
                            result = AnalysisResult(
                                id=f"failed_{event.event_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}",
                                event_id=event.event_id,
                                status=AnalysisStatus.FAILED,
                                error_message=ai_result.error,
                                model=ai_result.model,
                                duration_ms=duration_ms,
                            )
                            all_results.append(result)
                            errors += 1

                        self._logger.error(
                            f"批次 {batch_idx + 1}/{len(batches)} 分析失败: {ai_result.error} | model={model_display}",
                            "Analyzer"
                        )

                        # 检查是否需要进入降级模式
                        if self._fallback_on_error:
                            self._consecutive_errors += 1
                            if self._consecutive_errors >= self._max_consecutive_errors:
                                self._enter_fallback_mode(f"连续错误达到阈值 ({self._consecutive_errors})")
                                # 跳过剩余批次
                                remaining = sum(len(b) for b in batches[batch_idx + 1:])
                                self._analysis_stats["total_skipped"] += remaining
                                break

                except Exception as e:
                    self._logger.error(
                        f"批次 {batch_idx + 1}/{len(batches)} 分析异常: {e} | model={model_display}",
                        "Analyzer"
                    )
                    # 标记本批所有事件为失败
                    for event in batch_events:
                        result = AnalysisResult(
                            id=f"failed_{event.event_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}",
                            event_id=event.event_id,
                            status=AnalysisStatus.FAILED,
                            error_message=str(e),
                        )
                        all_results.append(result)
                        errors += 1

                    # 检查是否需要进入降级模式
                    if self._fallback_on_error:
                        self._consecutive_errors += 1
                        if self._consecutive_errors >= self._max_consecutive_errors:
                            self._enter_fallback_mode(f"连续异常达到阈值 ({self._consecutive_errors})")
                            break

            # 更新统计
            self._analysis_stats["total_analyzed"] += total_events
            self._analysis_stats["total_success"] += processed
            self._analysis_stats["total_failed"] += errors
            self._analysis_stats["total_tokens"] += total_tokens
            self._analysis_stats["total_duration_ms"] += total_duration_ms
            self._analysis_stats["total_threats"] += sum(1 for r in all_results if r.is_threat)

            self._results_cache.extend(all_results)

            # 发射分析完成信号
            self.signals.analysis_completed.emit(processed, errors)

            self._logger.info(
                f"串行批量分析完成 | 总事件={total_events}, 成功={processed}, "
                f"失败={errors}, 威胁={sum(1 for r in all_results if r.is_threat)}, "
                f"总耗时={total_duration_ms}ms, 总tokens={total_tokens}, model={model_display}",
                "Analyzer"
            )

            return NodeResult(
                success=(errors == 0),
                processed=processed,
                errors=errors,
                message=f"串行批量分析完成 | 成功={processed}, 失败={errors}, 批次数={len(batches)}",
                data={
                    "batch_count": len(batches),
                    "duration_ms": total_duration_ms,
                    "tokens_used": total_tokens,
                    "model_id": self._current_model_id,
                },
            )

        except Exception as e:
            self._logger.error(f"串行批量分析异常: {e}", "Analyzer")
            return NodeResult(
                success=False,
                processed=processed,
                errors=total_events - processed,
                message=f"串行批量分析异常: {str(e)}"
            )

    def _analyze_batch(self, events: List[LogEvent]) -> NodeResult:
        """批量分析事件

        Args:
            events: 待分析的事件列表

        Returns:
            处理结果
        """
        try:
            start_time = datetime.now()

            # 构建批量分析提示词
            prompt = self._build_batch_prompt(events)

            # 使用新的事件循环运行异步分析
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(
                    self._run_async_analysis,
                    self._analyzer.analyze_single(prompt)
                )
                self._track_future(future)
                ai_result = future.result(timeout=self._timeout)

            duration_ms = int((datetime.now() - start_time).total_seconds() * 1000)

            if ai_result.success:
                # 解析批量分析结果
                results = self._parse_batch_result(ai_result.content, events, duration_ms)

                success_count = sum(1 for r in results if r.status == AnalysisStatus.COMPLETED)
                threat_count = sum(1 for r in results if r.is_threat)

                self._analysis_stats["total_analyzed"] += len(events)
                self._analysis_stats["total_success"] += success_count
                self._analysis_stats["total_threats"] += threat_count
                self._analysis_stats["total_tokens"] += ai_result.tokens_used
                self._analysis_stats["total_duration_ms"] += duration_ms

                self._results_cache.extend(results)

                return NodeResult(
                    success=True,
                    processed=len(events),
                    message=f"批量分析完成 | 成功={success_count}, 威胁={threat_count}",
                    data={
                        "batch_analyzed": True,
                        "duration_ms": duration_ms,
                        "tokens_used": ai_result.tokens_used,
                    },
                )
            else:
                # AI分析失败，标记所有事件为失败
                for event in events:
                    result = AnalysisResult(
                        id=f"failed_{event.event_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}",
                        event_id=event.event_id,
                        status=AnalysisStatus.FAILED,
                        error_message=ai_result.error,
                        model=ai_result.model,
                    )
                    self._results_cache.append(result)

                self._analysis_stats["total_analyzed"] += len(events)
                self._analysis_stats["total_failed"] += len(events)

                return NodeResult(
                    success=False,
                    processed=0,
                    errors=len(events),
                    message=f"批量分析失败: {ai_result.error}"
                )

        except Exception as e:
            self._logger.error(f"批量分析异常: {e}", "Analyzer")
            return NodeResult(
                success=False,
                processed=0,
                errors=len(events),
                message=f"批量分析异常: {str(e)}"
            )

    def _analyze_individual(self, events: List[LogEvent]) -> NodeResult:
        """逐个分析事件

        Args:
            events: 待分析的事件列表

        Returns:
            处理结果
        """
        processed = 0
        errors = 0
        results: List[AnalysisResult] = []

        try:
            from ...ai.local_analyzer import LocalAIAnalyzer

            for event in events:
                try:
                    start_time = datetime.now()

                    # 构建单个事件的提示词
                    prompt = self._build_event_prompt(event)

                    # 使用新的事件循环运行异步分析
                    with ThreadPoolExecutor(max_workers=1) as executor:
                        future = executor.submit(
                            self._run_async_analysis,
                            self._analyzer.analyze_single(prompt)
                        )
                        self._track_future(future)
                        ai_result = future.result(timeout=self._timeout)

                    duration_ms = int((datetime.now() - start_time).total_seconds() * 1000)

                    if ai_result.success:
                        result = self._parse_single_result(
                            ai_result.content, event, duration_ms, ai_result.model
                        )
                        results.append(result)

                        if result.status == AnalysisStatus.COMPLETED:
                            processed += 1
                            if result.is_threat:
                                self._analysis_stats["total_threats"] += 1
                        else:
                            errors += 1

                        self._analysis_stats["total_tokens"] += ai_result.tokens_used

                    else:
                        # 分析失败
                        result = AnalysisResult(
                            id=f"failed_{event.event_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}",
                            event_id=event.event_id,
                            status=AnalysisStatus.FAILED,
                            error_message=ai_result.error,
                            model=ai_result.model,
                            duration_ms=duration_ms,
                        )
                        results.append(result)
                        errors += 1

                except Exception as e:
                    self._logger.error(f"事件分析异常 | event_id={event.event_id}, error={e}", "Analyzer")
                    result = AnalysisResult(
                        id=f"failed_{event.event_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}",
                        event_id=event.event_id,
                        status=AnalysisStatus.FAILED,
                        error_message=str(e),
                    )
                    results.append(result)
                    errors += 1

            # 更新统计
            self._analysis_stats["total_analyzed"] += len(events)
            self._analysis_stats["total_success"] += processed
            self._analysis_stats["total_failed"] += errors

            self._results_cache.extend(results)

            success = errors == 0
            return NodeResult(
                success=success,
                processed=processed,
                errors=errors,
                message=f"逐个分析完成 | 成功={processed}, 失败={errors}"
            )

        except Exception as e:
            self._logger.error(f"逐个分析异常: {e}", "Analyzer")
            return NodeResult(
                success=False,
                processed=0,
                errors=len(events),
                message=f"逐个分析异常: {str(e)}"
            )

    def _build_event_prompt(self, event: LogEvent) -> str:
        """构建单个事件的分析提示词

        Args:
            event: 日志事件

        Returns:
            提示词
        """
        return f"""请分析以下Windows事件日志，识别潜在的安全威胁。

事件详情：
- 事件ID: {event.event_id}
- 时间: {event.timestamp.isoformat()}
- 级别: {event.level}
- 来源: {event.source}
- 类别: {event.task_category}
- 描述: {event.description}

请提供：
1. 事件的技术含义
2. 是否存在安全风险
3. 威胁类型（如果存在）
4. 建议的响应措施

请以结构化的JSON格式返回分析结果：
```json
{{
  "summary": "事件摘要",
  "technical_explanation": "技术解释",
  "is_threat": false,
  "threat_type": "",
  "threat_level": "NONE",
  "confidence": 0,
  "suggested_actions": []
}}
```
"""

    def _build_batch_prompt(self, events: List[LogEvent]) -> str:
        """构建批量分析提示词

        将批量日志事件按事件ID聚合后发送给 AI。
        使用汇总分析策略：无价值日志按事件ID汇总为一条结果，有价值日志详细分析。

        优化策略：
        1. 按事件ID聚合，相同ID的多条日志合并处理
        2. 有价值日志（错误/警告/异常）：返回详细分析结果
        3. 无价值日志（正常操作）：按事件ID汇总为一条简要说明结果

        Args:
            events: 日志事件列表

        Returns:
            提示词
        """
        if not events:
            return "无事件需要分析。"

        # 按事件ID聚合
        from collections import defaultdict
        event_groups = defaultdict(lambda: {
            "count": 0,
            "levels": set(),
            "sources": set(),
            "descriptions": [],
            "latest_time": None,
            "sample_event": None
        })

        for event in events:
            eid = event.event_id
            event_groups[eid]["count"] += 1
            event_groups[eid]["levels"].add(event.level)
            event_groups[eid]["sources"].add(event.source)
            if event.description:
                event_groups[eid]["descriptions"].append(event.description[:200])
            if event_groups[eid]["latest_time"] is None or event.timestamp > event_groups[eid]["latest_time"]:
                event_groups[eid]["latest_time"] = event.timestamp
            event_groups[eid]["sample_event"] = event

        # 构建聚合后的事件数据
        grouped_events = []
        for eid, info in sorted(event_groups.items(), key=lambda x: x[1]["count"], reverse=True):
            levels_str = ", ".join(sorted(info["levels"]))
            sources_str = ", ".join(sorted(list(info["sources"])[:3]))  # 最多显示3个来源
            if len(info["sources"]) > 3:
                sources_str += f" 等{len(info['sources'])}个"

            # 判断分析类型：详细分析 or 简要汇总
            # 需要详细分析的条件：错误、警告、Failure、Critical、或出现次数过多
            needs_detailed = (
                "Error" in info["levels"] or
                "Warning" in info["levels"] or
                "Failure" in levels_str or
                "Critical" in levels_str or
                info["count"] >= 10  # 出现10次以上需要详细分析
            )

            event_dict = {
                "event_id": eid,
                "count": info["count"],
                "levels": levels_str,
                "sources": sources_str,
                "latest_time": info["latest_time"].isoformat(),
                "analysis_type": "detailed" if needs_detailed else "summary",
                "description": info["descriptions"][0] if info["descriptions"] else ""
            }
            grouped_events.append(event_dict)

        # 统计
        detailed_count = sum(1 for e in grouped_events if e["analysis_type"] == "detailed")
        summary_count = len(grouped_events) - detailed_count

        events_data = json.dumps(grouped_events, ensure_ascii=False, indent=2)

        return f"""你是一个专业的Windows日志安全分析专家。请分析以下Windows事件日志批次。

## 批次信息
- 原始事件数: {len(events)} 条
- 唯一事件ID数: {len(grouped_events)} 个
- 需要详细分析: {detailed_count} 个
- 简要汇总说明: {summary_count} 个

## 事件数据（按事件ID聚合）
```json
{events_data}
```

## 分析策略

请对每类事件采用不同的分析深度：

**1. 详细分析 (analysis_type="detailed")**
- 包含错误、警告或异常高频的事件
- 返回完整的技术解释、风险评估和建议措施

**2. 简要汇总 (analysis_type="summary")**
- 正常的操作系统事件（如服务启动、定期任务等）
- 返回一句话说明这是什么正常操作，无需关注

## 输出格式

请以JSON格式返回，**每个事件ID都要返回一条分析结果**：
```json
{{
  "summary": "批次分析摘要",
  "risk_assessment": "低/中/高/严重",
  "findings": [
    {{
      "event_id": 事件ID数字,
      "occurrence_count": 该ID出现次数,
      "analysis_type": "详细分析" 或 "简要汇总",

      // 以下是详细分析字段 (analysis_type="详细分析" 时填写)
      "technical_explanation": "技术解释，包括事件含义、触发条件、相关组件",
      "normal_behavior": "正常情况下该事件的频率和含义",
      "is_threat": false,
      "threat_type": "威胁类型",
      "risk_level": "无/低/中/高/严重",
      "confidence": 80,
      "recommended_actions": ["建议1"],
      "related_events": [相关事件ID],

      // 以下是简要汇总字段 (analysis_type="简要汇总" 时填写)
      "brief_summary": "一句话说明：这是XX的正常操作，无需关注"
    }}
  ]
}}
```

## 简要汇总示例
对于正常事件，brief_summary 可以是：
- "软件保护服务的定期计划任务，正常操作"
- "Windows更新服务的正常启动事件"
- "系统时间同步服务的正常日志"

注意：
- **每个事件ID都要返回一条 finding**
- event_id 必须是输入中的事件ID数字
- 简要汇总的事件设置 is_threat=false, risk_level="无"
"""

    def _parse_single_result(
        self,
        content: str,
        event: LogEvent,
        duration_ms: int,
        model: str,
    ) -> AnalysisResult:
        """解析单个事件的分析结果

        Args:
            content: AI返回的内容
            event: 原始事件
            duration_ms: 分析耗时
            model: 使用的模型

        Returns:
            分析结果
        """
        # 构建包含原始事件信息的元数据
        event_metadata = {
            "source": event.source,
            "level": event.level,
            "event_time": event.timestamp.isoformat() if event.timestamp else None,
            "task_category": event.task_category,
            "computer": event.computer,
            "record_number": event.record_number,
            "raw_description": event.description[:500] if event.description else None,
        }

        try:
            # 尝试提取JSON
            json_start = content.find("{")
            json_end = content.rfind("}") + 1

            if json_start >= 0 and json_end > json_start:
                json_str = content[json_start:json_end]
                data = json.loads(json_str)

                # 解析威胁信息
                threat_info = None
                if data.get("is_threat") or data.get("threat_level") != "NONE":
                    threat_info = ThreatInfo(
                        is_threat=data.get("is_threat", False),
                        threat_type=data.get("threat_type", ""),
                        threat_level=self._parse_threat_level(data.get("threat_level")),
                        confidence=data.get("confidence", 0),
                        suggested_actions=data.get("suggested_actions", []),
                    )

                # 解析解释
                explanation = EventExplanation(
                    summary=data.get("summary", ""),
                    technical_explanation=data.get("technical_explanation", ""),
                )

                return AnalysisResult(
                    id=f"analysis_{event.event_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}",
                    event_id=event.event_id,
                    status=AnalysisStatus.COMPLETED,
                    explanation=explanation,
                    threat_info=threat_info,
                    model=model,
                    duration_ms=duration_ms,
                    metadata=event_metadata,
                )

        except Exception as e:
            self._logger.debug(f"解析AI结果失败: {e}", "Analyzer")

        # 解析失败，返回基本结果
        return AnalysisResult(
            id=f"analysis_{event.event_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}",
            event_id=event.event_id,
            status=AnalysisStatus.COMPLETED,
            explanation=EventExplanation(
                summary=content[:500] if content else "无分析内容",
            ),
            model=model,
            duration_ms=duration_ms,
            metadata=event_metadata,
        )

    def _parse_batch_result(
        self,
        content: str,
        events: List[LogEvent],
        duration_ms: int,
    ) -> List[AnalysisResult]:
        """解析批量分析结果

        Args:
            content: AI返回的内容
            events: 原始事件列表
            duration_ms: 分析耗时

        Returns:
            分析结果列表
        """
        results = []

        try:
            # 尝试提取JSON
            json_start = content.find("{")
            json_end = content.rfind("}") + 1

            if json_start >= 0 and json_end > json_start:
                json_str = content[json_start:json_end]
                data = json.loads(json_str)

                # 解析摘要
                summary = data.get("summary", "")

                # 为每个事件创建结果
                findings = data.get("findings", [])

                # 创建事件ID到结果的映射
                findings_map = {f["event_id"]: f for f in findings}

                # 按事件ID分组原始事件，用于获取样本事件
                from collections import defaultdict
                events_by_id = defaultdict(list)
                for event in events:
                    events_by_id[event.event_id].append(event)

                # 为每个finding创建分析结果
                for event_id, finding in findings_map.items():
                    # 获取该事件ID的第一个样本事件
                    sample_events = events_by_id.get(event_id, [])
                    sample_event = sample_events[0] if sample_events else None

                    if not sample_event:
                        continue

                    # 构建包含原始事件信息的元数据
                    event_metadata = {
                        "source": sample_event.source,
                        "level": sample_event.level,
                        "event_time": sample_event.timestamp.isoformat() if sample_event.timestamp else None,
                        "task_category": sample_event.task_category,
                        "computer": sample_event.computer,
                        "raw_description": sample_event.description[:500] if sample_event.description else None,
                        "occurrence_count": finding.get("occurrence_count", len(sample_events)),
                    }

                    # 解析威胁信息
                    threat_info = None
                    is_threat = finding.get("is_threat", False)
                    risk_level = finding.get("risk_level", "无")

                    # 判断是否是威胁：is_threat=true 或 risk_level 不是"无"/"低"
                    if is_threat or risk_level not in ("无", "低", "NONE", "Low"):
                        # 处理建议措施 - 可能是字符串或数组
                        actions = finding.get("recommended_actions", [])
                        if isinstance(actions, str):
                            actions = [actions]

                        threat_info = ThreatInfo(
                            is_threat=True,
                            threat_type=finding.get("threat_type", ""),
                            threat_level=self._parse_risk_level(risk_level),
                            confidence=finding.get("confidence", 80),
                            suggested_actions=actions,
                        )

                    # 解析解释信息 - 检查是详细分析还是简要汇总
                    brief_summary = finding.get("brief_summary", "")
                    technical_explanation = finding.get("technical_explanation", "")
                    normal_behavior = finding.get("normal_behavior", "")

                    if brief_summary:
                        # 简要汇总模式
                        full_explanation = f"[汇总说明] {brief_summary}"
                        if len(sample_events) > 1:
                            full_explanation += f"\n\n该事件ID在本批次中出现 {len(sample_events)} 次。"
                    else:
                        # 详细分析模式
                        if normal_behavior:
                            full_explanation = f"{technical_explanation}\n\n正常行为: {normal_behavior}"
                        else:
                            full_explanation = technical_explanation
                        if len(sample_events) > 1:
                            full_explanation += f"\n\n该事件ID在本批次中出现 {len(sample_events)} 次。"

                    explanation = EventExplanation(
                        summary=summary,
                        technical_explanation=full_explanation,
                    )

                    results.append(AnalysisResult(
                        id=f"analysis_{event_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}",
                        event_id=event_id,
                        status=AnalysisStatus.COMPLETED,
                        explanation=explanation,
                        threat_info=threat_info,
                        duration_ms=duration_ms,
                        metadata=event_metadata,
                    ))

            else:
                # 无法解析JSON，为每个事件创建基本结果
                for event in events:
                    event_metadata = {
                        "source": event.source,
                        "level": event.level,
                        "event_time": event.timestamp.isoformat() if event.timestamp else None,
                        "task_category": event.task_category,
                        "computer": event.computer,
                    }
                    results.append(AnalysisResult(
                        id=f"analysis_{event.event_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}",
                        event_id=event.event_id,
                        status=AnalysisStatus.COMPLETED,
                        explanation=EventExplanation(summary=content[:500]),
                        duration_ms=duration_ms,
                        metadata=event_metadata,
                    ))

        except Exception as e:
            self._logger.error(f"解析批量结果失败: {e}", "Analyzer")
            # 解析失败，返回空结果
            pass

        return results

    def _parse_threat_level(self, level_str: str) -> ThreatLevel:
        """解析威胁等级字符串

        Args:
            level_str: 威胁等级字符串

        Returns:
            威胁等级枚举
        """
        level_map = {
            "无": ThreatLevel.NONE,
            "低": ThreatLevel.LOW,
            "中": ThreatLevel.MEDIUM,
            "高": ThreatLevel.HIGH,
            "严重": ThreatLevel.CRITICAL,
            "NONE": ThreatLevel.NONE,
            "LOW": ThreatLevel.LOW,
            "MEDIUM": ThreatLevel.MEDIUM,
            "HIGH": ThreatLevel.HIGH,
            "CRITICAL": ThreatLevel.CRITICAL,
        }
        return level_map.get(level_str, ThreatLevel.NONE)

    def _parse_risk_level(self, risk_str: str) -> ThreatLevel:
        """解析风险等级字符串

        Args:
            risk_str: 风险等级字符串

        Returns:
            威胁等级枚举
        """
        if not risk_str:
            return ThreatLevel.NONE

        # 标准化输入（去除首尾空格，转大写）
        risk_normalized = risk_str.strip().upper() if risk_str else ""

        risk_map = {
            # 中文
            "无": ThreatLevel.NONE,
            "无需关注": ThreatLevel.NONE,
            "低": ThreatLevel.LOW,
            "中": ThreatLevel.MEDIUM,
            "高": ThreatLevel.HIGH,
            "严重": ThreatLevel.CRITICAL,
            # 英文
            "NONE": ThreatLevel.NONE,
            "LOW": ThreatLevel.LOW,
            "MEDIUM": ThreatLevel.MEDIUM,
            "HIGH": ThreatLevel.HIGH,
            "CRITICAL": ThreatLevel.CRITICAL,
        }
        return risk_map.get(risk_normalized, ThreatLevel.NONE)


# 导出
__all__ = ["AIAnalyzerNode"]
