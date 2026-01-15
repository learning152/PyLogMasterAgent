# -*- coding: utf-8 -*-
"""AI 模型管理器

提供 AI 模型配置的增删改查、持久化、激活模型切换等功能。
集成 SecureStorage 实现 API Key 安全存储。
"""

import asyncio
import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional, List, Dict, Any

# httpx 是可选依赖
try:
    import httpx
    HTTPX_AVAILABLE = True
except ImportError:
    HTTPX_AVAILABLE = False

from ..models.ai_model import AIModelConfig, AIModelCollection, ModelProvider
from .secure_storage import get_secure_storage
from ..agent.app_logger import get_logger


class ModelValidationError(Exception):
    """模型配置验证错误"""
    pass


class ModelNotFoundError(Exception):
    """模型不存在错误"""
    pass


class DuplicateModelIdError(Exception):
    """模型 ID 重复错误"""
    pass


class ConnectionStatus(Enum):
    """连接状态枚举"""
    SUCCESS = "success"
    FAILED = "failed"
    TIMEOUT = "timeout"
    NETWORK_ERROR = "network_error"
    AUTH_ERROR = "auth_error"
    UNKNOWN_ERROR = "unknown_error"


@dataclass
class ConnectionTestResult:
    """连接测试结果

    Attributes:
        success: 是否成功
        status: 连接状态
        message: 状态消息
        duration_ms: 耗时（毫秒）
        model_info: 模型信息
        error_details: 错误详情
    """
    success: bool
    status: ConnectionStatus
    message: str
    duration_ms: float
    model_info: Dict[str, Any] = field(default_factory=dict)
    error_details: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "success": self.success,
            "status": self.status.value,
            "message": self.message,
            "duration_ms": self.duration_ms,
            "model_info": self.model_info,
            "error_details": self.error_details,
            "timestamp": datetime.now().isoformat(),
        }


class AIModelManager:
    """AI 模型管理器

    负责管理多个 AI 模型配置，提供 CRUD 操作、持久化、
    激活模型切换等功能。

    Features:
        - 模型的增删改查
        - API Key 加密存储
        - 持久化到 JSON 文件
        - 激活模型管理
        - 配置验证
        - 详细的日志记录
    """

    _DEFAULT_CONFIG_DIR = "config"
    _DEFAULT_CONFIG_FILE = "ai_models.json"

    def __init__(
        self,
        config_path: Optional[Path] = None,
        auto_load: bool = True
    ):
        """初始化模型管理器

        Args:
            config_path: 配置文件路径，默认为 config/ai_models.json
            auto_load: 是否自动加载已有配置
        """
        if config_path is None:
            config_dir = Path(self._DEFAULT_CONFIG_DIR)
            config_dir.mkdir(parents=True, exist_ok=True)
            config_path = config_dir / self._DEFAULT_CONFIG_FILE

        self._config_path = Path(config_path)
        self._collection = AIModelCollection()
        self._secure_storage = get_secure_storage()
        self._logger = get_logger()

        if auto_load and self._config_path.exists():
            self.load()

    def add_model(self, model: AIModelConfig) -> None:
        """添加模型

        Args:
            model: 模型配置

        Raises:
            ModelValidationError: 配置验证失败
            DuplicateModelIdError: 模型 ID 已存在
        """
        # 验证配置
        errors = model.validate()
        if errors:
            error_msg = "; ".join(errors)
            self._logger.error(
                f"模型配置验证失败: {error_msg} | model_id={model.model_id}",
                "AIModelManager"
            )
            raise ModelValidationError(error_msg)

        # 检查 ID 是否已存在
        if self.get_model(model.model_id) is not None:
            self._logger.warning(
                f"模型 ID 已存在: {model.model_id}",
                "AIModelManager"
            )
            raise DuplicateModelIdError(f"model_id '{model.model_id}' 已存在")

        # 加密 API Key
        if model.api_key:
            model.api_key = self._secure_storage.encrypt_api_key(model.api_key)

        # 添加到集合
        self._collection.add_model(model)

        self._logger.info(
            f"添加模型成功 | model_id={model.model_id} | "
            f"name={model.name} | provider={model.provider.value}",
            "AIModelManager"
        )

    def remove_model(self, model_id: str) -> bool:
        """删除模型

        Args:
            model_id: 模型 ID

        Returns:
            是否删除成功

        Raises:
            ModelNotFoundError: 模型不存在
        """
        model = self.get_model(model_id)
        if model is None:
            self._logger.warning(
                f"删除模型失败，模型不存在: {model_id}",
                "AIModelManager"
            )
            raise ModelNotFoundError(f"model_id '{model_id}' 不存在")

        result = self._collection.remove_model(model_id)

        self._logger.info(
            f"删除模型 | model_id={model_id} | success={result}",
            "AIModelManager"
        )

        return result

    def get_model(self, model_id: str) -> Optional[AIModelConfig]:
        """获取指定模型

        Args:
            model_id: 模型 ID

        Returns:
            模型配置，不存在时返回 None
        """
        return self._collection.get_model(model_id)

    def get_model_with_decrypted_key(self, model_id: str) -> Optional[AIModelConfig]:
        """获取指定模型（解密 API Key）

        Args:
            model_id: 模型 ID

        Returns:
            模型配置（API Key 已解密），不存在时返回 None
        """
        model = self.get_model(model_id)
        if model is None:
            return None

        # 创建副本并解密 API Key
        model_dict = model.to_dict()
        if model_dict["api_key"]:
            try:
                model_dict["api_key"] = self._secure_storage.decrypt_api_key(
                    model_dict["api_key"]
                )
            except Exception as e:
                self._logger.warning(
                    f"解密 API Key 失败: {e} | model_id={model_id}",
                    "AIModelManager"
                )

        return AIModelConfig.from_dict(model_dict)

    def list_models(self) -> List[AIModelConfig]:
        """获取所有模型

        Returns:
            模型配置列表
        """
        return self._collection.list_models()

    def list_models_with_decrypted_keys(self) -> List[AIModelConfig]:
        """获取所有模型（解密 API Key）

        Returns:
            模型配置列表（API Key 已解密）
        """
        models = self.list_models()
        result = []

        for model in models:
            model_dict = model.to_dict()
            if model_dict["api_key"]:
                try:
                    model_dict["api_key"] = self._secure_storage.decrypt_api_key(
                        model_dict["api_key"]
                    )
                except Exception:
                    pass  # 解密失败保持原样
            result.append(AIModelConfig.from_dict(model_dict))

        return result

    def set_active_model(self, model_id: str) -> bool:
        """设置当前激活模型

        Args:
            model_id: 模型 ID

        Returns:
            是否设置成功

        Raises:
            ModelNotFoundError: 模型不存在
        """
        if self.get_model(model_id) is None:
            self._logger.warning(
                f"设置激活模型失败，模型不存在: {model_id}",
                "AIModelManager"
            )
            raise ModelNotFoundError(f"model_id '{model_id}' 不存在")

        result = self._collection.set_active_model(model_id)

        if result:
            self._logger.info(
                f"设置激活模型 | model_id={model_id}",
                "AIModelManager"
            )

        return result

    def get_active_model(self) -> Optional[AIModelConfig]:
        """获取当前激活的模型

        Returns:
            激活的模型配置，无激活模型时返回 None
        """
        return self._collection.get_active_model()

    def get_active_model_with_decrypted_key(self) -> Optional[AIModelConfig]:
        """获取当前激活的模型（解密 API Key）

        Returns:
            激活的模型配置（API Key 已解密），无激活模型时返回 None
        """
        model = self.get_active_model()
        if model is None:
            return None

        return self.get_model_with_decrypted_key(model.model_id)

    def clear_active_model(self) -> None:
        """清除激活模型状态"""
        old_id = self._collection.active_model_id
        self._collection.active_model_id = None

        self._logger.info(
            f"清除激活模型 | previous_model_id={old_id}",
            "AIModelManager"
        )

    def update_model(self, model_id: str, updates: Dict[str, Any]) -> None:
        """更新模型配置

        Args:
            model_id: 模型 ID
            updates: 要更新的字段字典

        Raises:
            ModelNotFoundError: 模型不存在
            ModelValidationError: 更新后的配置验证失败
        """
        model = self.get_model(model_id)
        if model is None:
            raise ModelNotFoundError(f"model_id '{model_id}' 不存在")

        # 应用更新
        for key, value in updates.items():
            if not hasattr(model, key):
                continue

            # 处理 provider 枚举
            if key == "provider" and isinstance(value, str):
                value = ModelProvider.from_string(value)

            # 处理 API Key 加密
            if key == "api_key" and value:
                value = self._secure_storage.encrypt_api_key(value)

            setattr(model, key, value)

        # 验证更新后的配置
        errors = model.validate()
        if errors:
            error_msg = "; ".join(errors)
            raise ModelValidationError(error_msg)

        self._logger.info(
            f"更新模型配置 | model_id={model_id} | fields={list(updates.keys())}",
            "AIModelManager"
        )

    def save(self, path: Optional[Path] = None) -> None:
        """保存配置到文件

        Args:
            path: 保存路径，默认使用初始化时的路径
        """
        save_path = Path(path) if path else self._config_path

        # 确保目录存在
        save_path.parent.mkdir(parents=True, exist_ok=True)

        # 转换为字典并保存
        data = self._collection.to_dict()
        with open(save_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

        self._logger.info(
            f"保存模型配置 | path={save_path} | "
            f"models_count={len(self._collection.models)}",
            "AIModelManager"
        )

    def load(self, path: Optional[Path] = None) -> None:
        """从文件加载配置

        Args:
            path: 加载路径，默认使用初始化时的路径

        Raises:
            ValueError: 文件格式错误
        """
        load_path = Path(path) if path else self._config_path

        if not load_path.exists():
            self._logger.warning(
                f"配置文件不存在，使用空配置: {load_path}",
                "AIModelManager"
            )
            return

        try:
            with open(load_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            self._collection = AIModelCollection.from_dict(data)

            self._logger.info(
                f"加载模型配置 | path={load_path} | "
                f"models_count={len(self._collection.models)} | "
                f"active_model_id={self._collection.active_model_id}",
                "AIModelManager"
            )

        except json.JSONDecodeError as e:
            self._logger.error(
                f"配置文件格式错误: {e}",
                "AIModelManager"
            )
            raise ValueError(f"配置文件格式错误: {e}")

    def is_empty(self) -> bool:
        """判断是否为空（无模型配置）"""
        return len(self._collection.models) == 0

    def count(self) -> int:
        """获取模型数量"""
        return len(self._collection.models)

    def get_connection_info(self, model_id: str) -> Dict[str, Any]:
        """获取模型连接信息（用于日志记录，脱敏 API Key）

        Args:
            model_id: 模型 ID

        Returns:
            连接信息字典

        Raises:
            ModelNotFoundError: 模型不存在
        """
        model = self.get_model(model_id)
        if model is None:
            raise ModelNotFoundError(f"model_id '{model_id}' 不存在")

        return model.get_connection_info()

    def export_to_dict(self) -> Dict[str, Any]:
        """导出为字典（用于备份或迁移）

        Returns:
            配置字典
        """
        return self._collection.to_dict()

    def import_from_dict(self, data: Dict[str, Any], merge: bool = False) -> None:
        """从字典导入配置

        Args:
            data: 配置字典
            merge: 是否合并（True）还是替换（False）

        Raises:
            ModelValidationError: 配置验证失败
        """
        if not merge:
            # 替换模式：直接加载
            self._collection = AIModelCollection.from_dict(data)
        else:
            # 合并模式：添加新模型
            temp_collection = AIModelCollection.from_dict(data)
            for model in temp_collection.models:
                try:
                    # 如果 ID 已存在则跳过
                    if self.get_model(model.model_id) is None:
                        self._collection.add_model(model)
                except Exception:
                    pass  # 跳过已存在的模型

        self._logger.info(
            f"导入配置 | merge={merge} | total_models={len(self._collection.models)}",
            "AIModelManager"
        )

    async def test_connection_async(
        self,
        model: Optional[AIModelConfig] = None,
        model_id: Optional[str] = None,
        timeout: Optional[int] = None
    ) -> ConnectionTestResult:
        """测试模型连接（异步）

        Args:
            model: 模型配置，如果为空则使用 model_id 获取
            model_id: 模型 ID
            timeout: 超时时间（秒），为空则使用模型配置的 timeout

        Returns:
            连接测试结果
        """
        if not HTTPX_AVAILABLE:
            return ConnectionTestResult(
                success=False,
                status=ConnectionStatus.UNKNOWN_ERROR,
                message="httpx 模块不可用，请安装: pip install httpx",
                duration_ms=0,
            )

        # 获取模型配置（确保 API Key 已解密）
        target_model = None
        if model is not None:
            # 如果传入了 model，需要解密其 API Key
            # 因为 get_model() 和 get_active_model() 返回的是加密的 API Key
            target_model = self.get_model_with_decrypted_key(model.model_id)
        elif model_id is not None:
            # 如果传入了 model_id，直接获取解密后的模型
            target_model = self.get_model_with_decrypted_key(model_id)

        if target_model is None:
            return ConnectionTestResult(
                success=False,
                status=ConnectionStatus.UNKNOWN_ERROR,
                message="模型配置不存在",
                duration_ms=0,
            )

        # 记录开始时间
        start_time = time.time()

        # 获取连接信息（用于日志）
        conn_info = target_model.get_connection_info()
        test_timeout = timeout or target_model.timeout

        self._logger.info(
            f"开始测试 AI 连接 | endpoint={conn_info['base_url']} | "
            f"model={conn_info['model']} | timeout={test_timeout}s",
            "AIModelManager"
        )

        try:
            # 构建 HTTP 客户端
            request_timeout = httpx.Timeout(test_timeout, connect=10.0)
            limits = httpx.Limits(max_keepalive_connections=5, max_connections=10)

            async with httpx.AsyncClient(
                timeout=request_timeout,
                limits=limits,
                base_url=target_model.base_url
            ) as client:
                # 构建请求头
                headers = {"Content-Type": "application/json"}
                if target_model.api_key:
                    headers["Authorization"] = f"Bearer {target_model.api_key}"

                # 尝试发送测试请求
                response = await self._send_test_request(
                    client,
                    target_model.model,
                    headers,
                    target_model.base_url
                )

            # 计算耗时
            duration_ms = (time.time() - start_time) * 1000

            # 处理响应
            if response.status_code == 200:
                self._logger.info(
                    f"AI连接测试成功 | endpoint={conn_info['base_url']} | "
                    f"model={conn_info['model']} | timeout={test_timeout}s | "
                    f"duration={duration_ms:.0f}ms",
                    "AIModelManager"
                )
                return ConnectionTestResult(
                    success=True,
                    status=ConnectionStatus.SUCCESS,
                    message="连接成功",
                    duration_ms=duration_ms,
                    model_info=conn_info,
                )
            elif response.status_code == 401:
                error_text = self._extract_error_message(response)
                self._logger.error(
                    f"AI连接测试失败 | endpoint={conn_info['base_url']} | "
                    f"model={conn_info['model']} | error=认证失败 (401)",
                    "AIModelManager"
                )
                return ConnectionTestResult(
                    success=False,
                    status=ConnectionStatus.AUTH_ERROR,
                    message=f"认证失败: {error_text}",
                    duration_ms=duration_ms,
                    model_info=conn_info,
                    error_details=error_text,
                )
            else:
                error_text = self._extract_error_message(response)
                self._logger.error(
                    f"AI连接测试失败 | endpoint={conn_info['base_url']} | "
                    f"model={conn_info['model']} | status={response.status_code} | "
                    f"error={error_text}",
                    "AIModelManager"
                )
                return ConnectionTestResult(
                    success=False,
                    status=ConnectionStatus.FAILED,
                    message=f"请求失败 (HTTP {response.status_code}): {error_text}",
                    duration_ms=duration_ms,
                    model_info=conn_info,
                    error_details=error_text,
                )

        except httpx.TimeoutException:
            duration_ms = (time.time() - start_time) * 1000
            self._logger.error(
                f"AI连接测试超时 | endpoint={conn_info['base_url']} | "
                f"model={conn_info['model']} | timeout={test_timeout}s",
                "AIModelManager"
            )
            return ConnectionTestResult(
                success=False,
                status=ConnectionStatus.TIMEOUT,
                message=f"连接超时（超过 {test_timeout} 秒）",
                duration_ms=duration_ms,
                model_info=conn_info,
            )

        except httpx.NetworkError as e:
            duration_ms = (time.time() - start_time) * 1000
            self._logger.error(
                f"AI连接测试失败 | endpoint={conn_info['base_url']} | "
                f"model={conn_info['model']} | error=网络错误: {e}",
                "AIModelManager"
            )
            return ConnectionTestResult(
                success=False,
                status=ConnectionStatus.NETWORK_ERROR,
                message=f"网络错误: {e}",
                duration_ms=duration_ms,
                model_info=conn_info,
                error_details=str(e),
            )

        except Exception as e:
            duration_ms = (time.time() - start_time) * 1000
            self._logger.error(
                f"AI连接测试失败 | endpoint={conn_info['base_url']} | "
                f"model={conn_info['model']} | error=未知错误: {e}",
                "AIModelManager",
                exc=e
            )
            return ConnectionTestResult(
                success=False,
                status=ConnectionStatus.UNKNOWN_ERROR,
                message=f"未知错误: {e}",
                duration_ms=duration_ms,
                model_info=conn_info,
                error_details=str(e),
            )

    async def _send_test_request(
        self,
        client: httpx.AsyncClient,
        model: str,
        headers: Dict[str, str],
        base_url: str = ""
    ) -> httpx.Response:
        """发送测试请求

        尝试使用不同的端点测试连接：
        1. 首先尝试 /models（OpenAI API 标准）
        2. 如果失败，尝试 /chat/completions

        Args:
            client: HTTP 客户端
            model: 模型名称
            headers: 请求头
            base_url: 基础 URL（用于判断模型类型）

        Returns:
            HTTP 响应

        Raises:
            httpx.HTTPError: 请求失败
        """
        # 首先尝试 GET /models
        try:
            response = await client.get("/models", headers=headers)
            if response.status_code == 200:
                return response
        except Exception:
            pass

        # 如果 /models 失败，尝试发送一个简单的 chat 请求
        # 判断是否为文心模型（通过 base_url 判断）
        is_wenxin = base_url and "qianfan" in base_url.lower()

        if is_wenxin:
            # 文心模型使用 max_completion_tokens
            request_data = {
                "model": model,
                "messages": [{"role": "user", "content": "test"}],
                "max_completion_tokens": 1,
            }
        else:
            request_data = {
                "model": model,
                "messages": [{"role": "user", "content": "test"}],
                "max_tokens": 1,
            }
        return await client.post("/chat/completions", headers=headers, json=request_data)

    def _extract_error_message(self, response: httpx.Response) -> str:
        """从响应中提取错误消息

        Args:
            response: HTTP 响应

        Returns:
            错误消息字符串
        """
        try:
            data = response.json()
            # 尝试多种可能的错误字段
            if "error" in data:
                error = data["error"]
                if isinstance(error, dict):
                    return error.get("message", str(error))
                return str(error)
            if "message" in data:
                return data["message"]
            if "detail" in data:
                return data["detail"]
        except Exception:
            pass

        # 如果无法解析 JSON，返回原始文本的前 200 字符
        return response.text[:200] if response.text else "无错误信息"

    def test_connection(
        self,
        model: Optional[AIModelConfig] = None,
        model_id: Optional[str] = None,
        timeout: Optional[int] = None
    ) -> ConnectionTestResult:
        """测试模型连接（同步）

        Args:
            model: 模型配置，如果为空则使用 model_id 获取
            model_id: 模型 ID
            timeout: 超时时间（秒），为空则使用模型配置的 timeout

        Returns:
            连接测试结果
        """
        if not HTTPX_AVAILABLE:
            return ConnectionTestResult(
                success=False,
                status=ConnectionStatus.UNKNOWN_ERROR,
                message="httpx 模块不可用，请安装: pip install httpx",
                duration_ms=0,
            )

        try:
            import asyncio
            return asyncio.run(self.test_connection_async(model, model_id, timeout))
        except Exception as e:
            return ConnectionTestResult(
                success=False,
                status=ConnectionStatus.UNKNOWN_ERROR,
                message=f"测试失败: {e}",
                duration_ms=0,
            )


# 全局单例实例
_global_model_manager: Optional[AIModelManager] = None


def get_model_manager() -> AIModelManager:
    """获取全局模型管理器实例（单例模式）

    Returns:
        AIModelManager 实例
    """
    global _global_model_manager
    if _global_model_manager is None:
        _global_model_manager = AIModelManager()
    return _global_model_manager
