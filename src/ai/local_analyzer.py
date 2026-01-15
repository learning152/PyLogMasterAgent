# -*- coding: utf-8 -*-
"""本地AI分析器

使用本地或云端AI模型进行日志分析。
支持第三方 AI 模型接入。
"""

import asyncio
import json
import re
from datetime import datetime
from typing import List, Dict, Any, Optional, Callable, Union
from dataclasses import dataclass

# httpx是可选依赖
try:
    import httpx
    HTTPX_AVAILABLE = True
except ImportError:
    HTTPX_AVAILABLE = False

from .config import AIConfig, AIConfigManager
from .prompts import PromptTemplates, PromptBuilder
from ..agent.app_logger import get_logger

# 导入新的模型配置（如果可用）
try:
    from ..models.ai_model import AIModelConfig, ModelProvider
    AI_MODEL_CONFIG_AVAILABLE = True
except ImportError:
    AI_MODEL_CONFIG_AVAILABLE = False


@dataclass
class AnalysisResult:
    """分析结果

    Attributes:
        success: 是否成功
        content: 分析内容
        error: 错误信息
        model: 使用的模型
        tokens_used: 使用的token数
        duration: 分析耗时（秒）
    """
    success: bool
    content: str
    error: str = ""
    model: str = ""
    tokens_used: int = 0
    duration: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "success": self.success,
            "content": self.content,
            "error": self.error,
            "model": self.model,
            "tokens_used": self.tokens_used,
            "duration": self.duration
        }


@dataclass
class BatchProgress:
    """批处理进度

    Attributes:
        current_batch: 当前批次
        total_batches: 总批次数
        completed_items: 已完成项目数
        total_items: 总项目数
    """
    current_batch: int
    total_batches: int
    completed_items: int
    total_items: int

    @property
    def progress_percent(self) -> float:
        """获取进度百分比"""
        if self.total_items == 0:
            return 0.0
        return (self.completed_items / self.total_items) * 100


ProgressCallback = Callable[[BatchProgress], None]


class LocalAIAnalyzer:
    """本地AI分析器

    使用httpx异步客户端进行AI分析。
    支持两种配置类型：
    - AIConfig: 原有配置格式（向后兼容）
    - AIModelConfig: 新的模型配置格式（支持第三方模型）
    """

    def __init__(self, config: Optional[Union[AIConfig, 'AIModelConfig']] = None):
        """初始化分析器

        Args:
            config: AI配置（AIConfig 或 AIModelConfig），
                    如果不提供则从配置管理器加载默认配置
        """
        if not HTTPX_AVAILABLE:
            self._logger = get_logger()
            self._logger.warning("httpx模块不可用，AI分析功能将受限", "LocalAIAnalyzer")

        self._logger = get_logger()
        self._client: Optional[Any] = None
        self._semaphore: Optional[asyncio.Semaphore] = None

        # 处理不同类型的配置
        if config is None:
            # 从配置管理器加载默认配置
            config_manager = AIConfigManager()
            config_manager.load()
            self.config = config_manager.get_config()
            self._config_type = "aiconfig"
        elif AI_MODEL_CONFIG_AVAILABLE and isinstance(config, AIModelConfig):
            # 使用新的 AIModelConfig
            self.config = config
            self._config_type = "model_config"
        else:
            # 使用原有的 AIConfig
            self.config = config
            self._config_type = "aiconfig"

    @property
    def model_config(self) -> Optional['AIModelConfig']:
        """获取 AIModelConfig 类型的配置（如果适用）

        Returns:
            AIModelConfig 实例或 None
        """
        if AI_MODEL_CONFIG_AVAILABLE and self._config_type == "model_config":
            return self.config
        return None

    @property
    def ai_config(self) -> Optional[AIConfig]:
        """获取 AIConfig 类型的配置（如果适用）

        Returns:
            AIConfig 实例或 None
        """
        if self._config_type == "aiconfig":
            return self.config
        return None

    def _get_max_concurrent(self) -> int:
        """获取最大并发数（兼容两种配置类型）"""
        if self._config_type == "model_config":
            # AIModelConfig 使用 concurrency
            return getattr(self.config, 'concurrency', 3)
        else:
            # AIConfig 优先使用 max_concurrent，回退到 concurrency
            if hasattr(self.config, 'max_concurrent'):
                return self.config.max_concurrent
            elif hasattr(self.config, 'concurrency'):
                return self.config.concurrency
        return 3  # 默认值

    def _get_provider_name(self) -> str:
        """获取提供商名称（用于日志和认证头部）

        Returns:
            提供商名称字符串
        """
        if self._config_type == "model_config":
            # AIModelConfig 的 provider 是枚举
            provider = self.config.provider
            return provider.value if hasattr(provider, 'value') else str(provider)
        else:
            # AIConfig 的 provider 是枚举
            provider = self.config.provider
            return provider.value if hasattr(provider, 'value') else str(provider)

    def _is_local_provider(self) -> bool:
        """判断是否为本地提供商

        Returns:
            是否为本地模型提供商
        """
        provider = self._get_provider_name().upper()
        return provider in ("LOCAL", "LM_STUDIO", "LMSTUDIO", "OLLAMA")

    def _get_semaphore(self) -> asyncio.Semaphore:
        """获取或创建信号量"""
        if self._semaphore is None:
            self._semaphore = asyncio.Semaphore(self._get_max_concurrent())
        return self._semaphore

    async def __aenter__(self):
        """异步上下文管理器入口"""
        await self._start_client()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """异步上下文管理器出口"""
        await self._stop_client()

    async def _start_client(self) -> None:
        """启动HTTP客户端"""
        if not HTTPX_AVAILABLE:
            raise RuntimeError("httpx模块不可用，请安装: pip install httpx")

        if self._client is None:
            # 获取 base_url 和 timeout（兼容两种配置类型）
            base_url = self._get_base_url()
            timeout = self._get_timeout()

            timeout_config = httpx.Timeout(timeout, connect=10.0)
            limits = httpx.Limits(max_keepalive_connections=20, max_connections=100)
            self._client = httpx.AsyncClient(
                timeout=timeout_config,
                limits=limits,
                base_url=base_url
            )

    def _get_base_url(self) -> str:
        """获取 base_url（兼容两种配置类型）

        Returns:
            API 基础 URL
        """
        return getattr(self.config, 'base_url', 'http://localhost:1234/v1')

    def _get_timeout(self) -> int:
        """获取超时时间（兼容两种配置类型）

        Returns:
            超时时间（秒）
        """
        return getattr(self.config, 'timeout', 60)

    def _get_model_name(self) -> str:
        """获取模型名称（兼容两种配置类型）

        Returns:
            模型名称
        """
        return getattr(self.config, 'model', 'local-model')

    def _get_api_key(self) -> str:
        """获取 API Key（兼容两种配置类型）

        Returns:
            API Key 字符串
        """
        return getattr(self.config, 'api_key', '')

    async def _stop_client(self) -> None:
        """停止HTTP客户端"""
        if self._client:
            await self._client.aclose()
            self._client = None

    def _get_headers(self) -> Dict[str, str]:
        """获取请求头（支持不同提供商的认证格式）

        Returns:
            请求头字典
        """
        headers = {
            "Content-Type": "application/json"
        }

        api_key = self._get_api_key()
        if not api_key:
            return headers

        provider = self._get_provider_name().upper()

        # 根据提供商设置不同的认证格式
        if provider in ("OPENAI", "LOCAL", "LM_STUDIO", "LMSTUDIO", "OLLAMA",
                        "QWEN", "TONGYI", "WENXIN", "ERNIE", "GLM", "CUSTOM"):
            # 标准 Bearer Token 格式（OpenAI 兼容）
            headers["Authorization"] = f"Bearer {api_key}"

        elif provider in ("CLAUDE", "ANTHROPIC"):
            # Anthropic Claude 使用 x-api-key
            headers["x-api-key"] = api_key
            # Claude 还需要特定版本
            headers["anthropic-version"] = "2023-06-01"

        elif provider in ("GEMINI", "GOOGLE"):
            # Google Gemini 使用 key 查询参数（在 URL 中处理）
            # 这里在头部添加备用
            headers["x-goog-api-key"] = api_key

        return headers

    @staticmethod
    def _extract_json(content: str) -> str:
        """从AI响应中提取JSON内容

        处理模型可能在JSON外添加额外文本的情况。

        Args:
            content: AI返回的原始内容

        Returns:
            提取的JSON字符串
        """
        if not content:
            return content

        content = content.strip()

        # 尝试直接解析
        try:
            json.loads(content)
            return content
        except json.JSONDecodeError:
            pass

        # 尝试提取 ```json ... ``` 代码块
        json_block_match = re.search(r'```json\s*(.*?)\s*```', content, re.DOTALL)
        if json_block_match:
            return json_block_match.group(1).strip()

        # 尝试提取 ``` ... ``` 代码块
        code_block_match = re.search(r'```\s*(.*?)\s*```', content, re.DOTALL)
        if code_block_match:
            return code_block_match.group(1).strip()

        # 尝试找到第一个 { 和最后一个 } 之间的内容
        first_brace = content.find('{')
        last_brace = content.rfind('}')
        if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
            return content[first_brace:last_brace + 1]

        # 如果都失败，返回原始内容
        return content

    async def analyze_single(
        self,
        prompt: str,
        system_prompt: Optional[str] = None
    ) -> AnalysisResult:
        """分析单个请求

        Args:
            prompt: 用户提示词
            system_prompt: 系统提示词

        Returns:
            分析结果
        """
        # 检查是否启用
        enabled = getattr(self.config, 'enabled', True)
        if not enabled:
            return AnalysisResult(
                success=False,
                content="",
                error="AI功能未启用"
            )

        start_time = asyncio.get_event_loop().time()
        client_created = False

        try:
            # 创建客户端（每次创建新实例避免跨线程问题）
            if not HTTPX_AVAILABLE:
                raise RuntimeError("httpx模块不可用，请安装: pip install httpx")

            # 使用辅助方法获取配置
            base_url = self._get_base_url()
            timeout = self._get_timeout()
            model_name = self._get_model_name()

            timeout_config = httpx.Timeout(timeout, connect=10.0)
            limits = httpx.Limits(max_keepalive_connections=5, max_connections=10)
            client = httpx.AsyncClient(
                timeout=timeout_config,
                limits=limits,
                base_url=base_url
            )
            client_created = True

            # 构建请求
            messages = []
            if system_prompt:
                messages.append({"role": "system", "content": system_prompt})
            messages.append({"role": "user", "content": prompt})

            # 获取请求参数（兼容两种配置类型）
            request_params = self._get_request_params()
            request_data = {
                "model": model_name,
                "messages": messages,
                **request_params
            }

            # 发送请求
            async with self._get_semaphore():
                response = await client.post(
                    "/chat/completions",
                    headers=self._get_headers(),
                    json=request_data
                )

            duration = asyncio.get_event_loop().time() - start_time

            if response.status_code == 200:
                data = response.json()

                # 调试日志：记录原始响应结构
                self._logger.debug(
                    f"AI原始响应: keys={list(data.keys())}, "
                    f"has_choices={len(data.get('choices', [])) > 0}, "
                    f"has_usage={'usage' in data}",
                    "LocalAIAnalyzer"
                )

                raw_content = data.get("choices", [{}])[0].get("message", {}).get("content", "")

                # 调试日志：记录原始内容
                if not raw_content:
                    self._logger.warning(
                        f"AI返回空内容: response_keys={list(data.keys())}, "
                        f"choices_count={len(data.get('choices', []))}",
                        "LocalAIAnalyzer"
                    )
                else:
                    self._logger.debug(
                        f"AI原始内容长度: {len(raw_content)}, 前100字符={raw_content[:100]}",
                        "LocalAIAnalyzer"
                    )

                tokens = data.get("usage", {}).get("total_tokens", 0)

                # 清理JSON格式（处理模型可能添加的额外文本）
                content = self._extract_json(raw_content)

                self._logger.debug(
                    f"AI分析完成: {len(content)} 字符, {tokens} tokens",
                    "LocalAIAnalyzer"
                )

                return AnalysisResult(
                    success=True,
                    content=content,
                    model=model_name,
                    tokens_used=tokens,
                    duration=duration
                )
            else:
                error_text = response.text[:200]
                self._logger.error(
                    f"AI请求失败: {response.status_code} - {error_text}",
                    "LocalAIAnalyzer"
                )

                return AnalysisResult(
                    success=False,
                    content="",
                    error=f"HTTP {response.status_code}: {error_text}",
                    duration=duration
                )

        except asyncio.TimeoutError:
            self._logger.error("AI请求超时", "LocalAIAnalyzer")
            return AnalysisResult(
                success=False,
                content="",
                error="请求超时"
            )

        except RuntimeError as e:
            # 检查是否是事件循环关闭错误
            if "Event loop is closed" in str(e):
                self._logger.warning(f"AI分析被中断（事件循环已关闭）", "LocalAIAnalyzer")
                return AnalysisResult(
                    success=False,
                    content="",
                    error="分析被中断（监控已停止）"
                )
            self._logger.error(f"AI分析异常: {e}", "LocalAIAnalyzer")
            return AnalysisResult(
                success=False,
                content="",
                error=str(e)
            )

        except Exception as e:
            self._logger.error(f"AI分析异常: {e}", "LocalAIAnalyzer", exc=e)
            return AnalysisResult(
                success=False,
                content="",
                error=str(e)
            )

        finally:
            # 确保客户端被正确关闭，避免资源泄漏
            if client_created:
                try:
                    # 使用 aclose() 而不是 close()，确保异步清理完成
                    await asyncio.shield(self._safe_close_client(client))
                except (asyncio.CancelledError, RuntimeError):
                    # 如果事件循环已关闭或任务被取消，忽略错误
                    pass
                except Exception:
                    # 其他错误也忽略，避免在 finally 中抛出异常
                    pass

    def _get_request_params(self) -> Dict[str, Any]:
        """获取请求参数（兼容两种配置类型）

        根据不同提供商使用正确的参数名：
        - 文心 (WENXIN/ERNIE): 使用 max_completion_tokens，范围 [1, 2048]
        - 其他提供商: 使用 max_tokens

        Returns:
            请求参数字典
        """
        if self._config_type == "model_config":
            # AIModelConfig 只有模型参数，业务参数由调用方提供
            max_tokens = getattr(self.config, 'max_tokens', 4096)
            provider = self._get_provider_name().upper()

            # 文心模型使用 max_completion_tokens 而不是 max_tokens
            # 且范围限制为 [1, 2048]
            if provider in ("WENXIN", "ERNIE"):
                # 限制在文心模型允许的范围内
                max_completion_tokens = min(max_tokens, 2048)
                return {"max_completion_tokens": max_completion_tokens}

            return {"max_tokens": max_tokens}
        else:
            # AIConfig 有 get_request_params 方法
            if hasattr(self.config, 'get_request_params'):
                return self.config.get_request_params()
            return {}

    def _get_batch_size(self) -> int:
        """获取批处理大小（兼容两种配置类型）

        Returns:
            批处理大小
        """
        if self._config_type == "model_config":
            # AIModelConfig 不包含 batch_size，由调用方提供或使用默认值
            return 10  # 默认值
        else:
            # AIConfig 包含 batch_size
            return getattr(self.config, 'batch_size', 10)

    async def _safe_close_client(self, client) -> None:
        """安全关闭客户端

        Args:
            client: httpx.AsyncClient 实例
        """
        try:
            await client.aclose()
        except (RuntimeError, asyncio.CancelledError):
            # 事件循环已关闭或任务被取消，忽略
            pass

    async def analyze_batch(
        self,
        prompts: List[str],
        system_prompt: Optional[str] = None,
        progress_callback: Optional[ProgressCallback] = None
    ) -> List[AnalysisResult]:
        """批量分析

        Args:
            prompts: 提示词列表
            system_prompt: 系统提示词
            progress_callback: 进度回调函数

        Returns:
            分析结果列表
        """
        if not prompts:
            return []

        # 分批处理（兼容两种配置类型）
        batch_size = self._get_batch_size()
        batches = [
            prompts[i:i + batch_size]
            for i in range(0, len(prompts), batch_size)
        ]

        total_batches = len(batches)
        results: List[AnalysisResult] = []
        completed = 0

        for batch_idx, batch in enumerate(batches):
            # 并发处理当前批次
            batch_results = await self._analyze_batch_with_limit(
                batch,
                system_prompt
            )
            results.extend(batch_results)
            completed += len(batch)

            # 报告进度
            if progress_callback:
                progress = BatchProgress(
                    current_batch=batch_idx + 1,
                    total_batches=total_batches,
                    completed_items=completed,
                    total_items=len(prompts)
                )
                try:
                    progress_callback(progress)
                except Exception:
                    pass

        self._logger.info(
            f"批量分析完成: {len(prompts)} 个请求, "
            f"{sum(1 for r in results if r.success)} 个成功",
            "LocalAIAnalyzer"
        )

        return results

    async def _analyze_batch_with_limit(
        self,
        prompts: List[str],
        system_prompt: Optional[str] = None
    ) -> List[AnalysisResult]:
        """分析单个批次（带并发限制）

        Args:
            prompts: 提示词列表
            system_prompt: 系统提示词

        Returns:
            分析结果列表
        """
        tasks = [
            self.analyze_single(prompt, system_prompt)
            for prompt in prompts
        ]
        return await asyncio.gather(*tasks)

    def analyze_security(
        self,
        events: List[Dict[str, Any]]
    ) -> AnalysisResult:
        """分析安全事件（同步接口）

        Args:
            events: 事件列表

        Returns:
            分析结果
        """
        prompt = PromptTemplates.format_security_analysis(events)
        system_prompt = "你是一个专业的Windows日志安全分析专家。"

        return asyncio.run(self.analyze_single(prompt, system_prompt))

    def explain_event(
        self,
        event_data: Dict[str, Any]
    ) -> AnalysisResult:
        """解释事件（同步接口）

        Args:
            event_data: 事件数据

        Returns:
            分析结果
        """
        prompt = PromptTemplates.format_event_explanation(
            event_id=event_data.get("event_id", 0),
            level=event_data.get("level", ""),
            source=event_data.get("source", ""),
            task_category=event_data.get("task_category", ""),
            description=event_data.get("description", ""),
            computer=event_data.get("computer", ""),
            user=event_data.get("user", ""),
            timestamp=event_data.get("timestamp", "")
        )

        return asyncio.run(self.analyze_single(prompt))

    def chat(
        self,
        question: str,
        context: str = ""
    ) -> AnalysisResult:
        """问答交互（同步接口）

        Args:
            question: 用户问题
            context: 上下文信息

        Returns:
            分析结果
        """
        prompt = PromptTemplates.format_chat_prompt(question, context)
        return asyncio.run(self.analyze_single(prompt))

    def is_available(self) -> bool:
        """检查AI服务是否可用

        Returns:
            是否可用
        """
        # 检查是否启用（兼容两种配置类型）
        enabled = getattr(self.config, 'enabled', True)
        if not enabled:
            return False

        if not HTTPX_AVAILABLE:
            return False

        try:
            async def check():
                try:
                    await self._start_client()
                    # 使用GET /models 或 /health 检查服务可用性
                    response = await self._client.get("/models", timeout=5.0)
                    return response.status_code == 200
                except Exception:
                    return False
                finally:
                    await self._stop_client()

            # 尝试在新的事件循环中运行（适用于后台线程）
            try:
                loop = asyncio.get_running_loop()
                # 如果已有运行中的循环，创建新线程运行
                import threading
                result = [False]

                def run_in_new_loop():
                    try:
                        new_loop = asyncio.new_event_loop()
                        asyncio.set_event_loop(new_loop)
                        result[0] = new_loop.run_until_complete(check())
                        new_loop.close()
                    except Exception:
                        result[0] = False

                thread = threading.Thread(target=run_in_new_loop, daemon=True)
                thread.start()
                thread.join(timeout=10)  # 最多等待10秒
                return result[0]
            except RuntimeError:
                # 没有运行中的循环，直接使用 asyncio.run
                return asyncio.run(check())

        except Exception:
            return False

    def get_model_info(self) -> Dict[str, Any]:
        """获取模型信息（兼容两种配置类型）

        Returns:
            模型信息
        """
        provider = self._get_provider_name()
        model = self._get_model_name()
        base_url = self._get_base_url()
        enabled = getattr(self.config, 'enabled', True)

        # 如果是 ModelProvider 枚举，获取显示名称
        if AI_MODEL_CONFIG_AVAILABLE and self._config_type == "model_config":
            provider_display = self.config.provider.display_name()
        else:
            provider_display = provider

        return {
            "provider": provider_display,
            "model": model,
            "base_url": base_url,
            "enabled": enabled,
            "available": self.is_available(),
            "config_type": self._config_type,
        }


class MockAIAnalyzer:
    """模拟AI分析器（用于测试）"""

    def __init__(self, config: Optional[AIConfig] = None):
        """初始化模拟分析器"""
        self._logger = get_logger()
        self.config = config or AIConfig()

    async def analyze_single(
        self,
        prompt: str,
        system_prompt: Optional[str] = None
    ) -> AnalysisResult:
        """模拟分析单个请求"""
        await asyncio.sleep(0.1)  # 模拟网络延迟

        # 根据提示词内容返回模拟结果
        if "安全" in prompt or "security" in prompt.lower():
            content = json.dumps({
                "summary": "模拟安全分析结果",
                "risk_level": "低",
                "findings": []
            }, ensure_ascii=False)
        elif "解释" in prompt or "explain" in prompt.lower():
            content = "**技术含义**: 这是一个模拟的解释\n**常见场景**: 测试场景\n**关注程度**: 无需关注"
        else:
            content = f"模拟分析结果: {prompt[:50]}..."

        return AnalysisResult(
            success=True,
            content=content,
            model="mock-model",
            duration=0.1
        )

    async def analyze_batch(
        self,
        prompts: List[str],
        system_prompt: Optional[str] = None,
        progress_callback: Optional[ProgressCallback] = None
    ) -> List[AnalysisResult]:
        """模拟批量分析"""
        results = []
        total = len(prompts)

        for i, prompt in enumerate(prompts):
            result = await self.analyze_single(prompt, system_prompt)
            results.append(result)

            if progress_callback:
                progress_callback(BatchProgress(
                    current_batch=1,
                    total_batches=1,
                    completed_items=i + 1,
                    total_items=total
                ))

        return results

    def is_available(self) -> bool:
        """模拟可用性检查"""
        return True
