# -*- coding: utf-8 -*-
"""AI 模型配置数据模型

定义用于多模型管理的 AIModelConfig 数据结构。
遵循单一职责原则，只包含模型相关参数。
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, List, Dict, Any
from enum import Enum
import json


class ModelProvider(Enum):
    """AI 模型提供商枚举

    扩展自原有的 AIProvider，专门用于模型管理。
    """
    LOCAL = "LOCAL"           # 本地模型 (LM Studio, Ollama)
    OPENAI = "OPENAI"         # OpenAI (GPT-4, GPT-3.5)
    CLAUDE = "CLAUDE"         # Anthropic Claude
    GEMINI = "GEMINI"         # Google Gemini
    QWEN = "QWEN"             # 阿里云千问
    WENXIN = "WENXIN"         # 百度文心
    GLM = "GLM"               # 智谱 GLM
    CUSTOM = "CUSTOM"         # 自定义端点

    @classmethod
    def from_string(cls, value: str) -> "ModelProvider":
        """从字符串创建 ModelProvider 实例"""
        mapping = {
            "local": cls.LOCAL,
            "lm_studio": cls.LOCAL,
            "lmstudio": cls.LOCAL,
            "ollama": cls.LOCAL,
            "openai": cls.OPENAI,
            "claude": cls.CLAUDE,
            "anthropic": cls.CLAUDE,
            "gemini": cls.GEMINI,
            "google": cls.GEMINI,
            "qwen": cls.QWEN,
            "tongyi": cls.QWEN,
            "wenxin": cls.WENXIN,
            "ernie": cls.WENXIN,
            "glm": cls.GLM,
            "zhipu": cls.GLM,
            "custom": cls.CUSTOM,
        }
        result = mapping.get(value.lower())
        if result is None:
            raise ValueError(f"无法识别的模型提供商: {value}")
        return result

    def display_name(self) -> str:
        """获取显示名称"""
        display_map = {
            ModelProvider.LOCAL: "本地模型",
            ModelProvider.OPENAI: "OpenAI",
            ModelProvider.CLAUDE: "Claude",
            ModelProvider.GEMINI: "Gemini",
            ModelProvider.QWEN: "千问",
            ModelProvider.WENXIN: "文心",
            ModelProvider.GLM: "GLM",
            ModelProvider.CUSTOM: "自定义",
        }
        return display_map.get(self, self.value)


@dataclass
class AIModelConfig:
    """AI 模型配置

    只包含模型相关参数，业务参数（如 batch_size）在工作流配置中。

    Attributes:
        model_id: 唯一标识符
        name: 显示名称
        provider: 提供商类型
        base_url: API 端点 URL
        api_key: API 密钥（加密存储）
        model: 模型名称
        timeout: 网络超时时间（秒）
        max_tokens: 模型最大 token 上限
        concurrency: 模型并发处理能力
        enabled: 是否启用
        created_at: 创建时间
        last_used: 最后使用时间
    """
    model_id: str
    name: str
    provider: ModelProvider
    base_url: str
    api_key: str = ""           # 加密存储
    model: str = ""
    timeout: int = 60
    max_tokens: int = 4096
    concurrency: int = 3
    enabled: bool = True
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    last_used: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典

        Returns:
            包含所有配置字段的字典
        """
        return {
            "model_id": self.model_id,
            "name": self.name,
            "provider": self.provider.value,
            "base_url": self.base_url,
            "api_key": self.api_key,  # 加密后的值
            "model": self.model,
            "timeout": self.timeout,
            "max_tokens": self.max_tokens,
            "concurrency": self.concurrency,
            "enabled": self.enabled,
            "created_at": self.created_at,
            "last_used": self.last_used,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AIModelConfig":
        """从字典创建实例

        Args:
            data: 配置字典

        Returns:
            AIModelConfig 实例
        """
        # 处理 provider 字段（字符串转枚举）
        provider_value = data.get("provider", "LOCAL")
        if isinstance(provider_value, str):
            provider = ModelProvider.from_string(provider_value)
        else:
            provider = provider_value

        return cls(
            model_id=data["model_id"],
            name=data["name"],
            provider=provider,
            base_url=data["base_url"],
            api_key=data.get("api_key", ""),
            model=data.get("model", ""),
            timeout=data.get("timeout", 60),
            max_tokens=data.get("max_tokens", 4096),
            concurrency=data.get("concurrency", 3),
            enabled=data.get("enabled", True),
            created_at=data.get("created_at", datetime.now().isoformat()),
            last_used=data.get("last_used", ""),
        )

    def validate(self) -> List[str]:
        """验证配置

        Returns:
            错误信息列表，空列表表示验证通过
        """
        errors = []

        # 验证必填字段
        if not self.model_id or not self.model_id.strip():
            errors.append("model_id 不能为空")
        if not self.name or not self.name.strip():
            errors.append("name 不能为空")
        if not self.base_url or not self.base_url.strip():
            errors.append("base_url 不能为空")

        # 验证 URL 格式
        if self.base_url and not self.base_url.startswith(("http://", "https://")):
            errors.append("base_url 必须以 http:// 或 https:// 开头")

        # 验证数值范围
        if self.timeout < 5 or self.timeout > 600:
            errors.append("timeout 必须在 5-600 秒之间")
        if self.max_tokens < 128 or self.max_tokens > 128000:
            errors.append("max_tokens 必须在 128-128000 之间")
        if self.concurrency < 1 or self.concurrency > 20:
            errors.append("concurrency 必须在 1-20 之间")

        return errors

    def is_local(self) -> bool:
        """判断是否为本地模型"""
        return self.provider == ModelProvider.LOCAL

    def needs_api_key(self) -> bool:
        """判断是否需要 API Key"""
        return not self.is_local()

    def get_connection_info(self) -> Dict[str, Any]:
        """获取连接信息（用于日志记录）

        Returns:
            连接信息字典（脱敏 API Key）
        """
        # 脱敏 API Key
        api_key_masked = ""
        if self.api_key:
            if len(self.api_key) <= 8:
                api_key_masked = "****"
            else:
                api_key_masked = f"{self.api_key[:4]}****{self.api_key[-4:]}"

        return {
            "model_id": self.model_id,
            "name": self.name,
            "provider": self.provider.display_name(),
            "base_url": self.base_url,
            "model": self.model,
            "timeout": self.timeout,
            "concurrency": self.concurrency,
            "api_key_masked": api_key_masked,
        }

    def update_last_used(self) -> None:
        """更新最后使用时间"""
        self.last_used = datetime.now().isoformat()


@dataclass
class AIModelCollection:
    """AI 模型配置集合

    管理多个 AIModelConfig 的集合，提供序列化/反序列化功能。
    """

    version: str = "1.0"
    models: List[AIModelConfig] = field(default_factory=list)
    active_model_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "version": self.version,
            "models": [m.to_dict() for m in self.models],
            "active_model_id": self.active_model_id,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AIModelCollection":
        """从字典创建实例"""
        models = [
            AIModelConfig.from_dict(m_data) for m_data in data.get("models", [])
        ]
        return cls(
            version=data.get("version", "1.0"),
            models=models,
            active_model_id=data.get("active_model_id"),
        )

    def get_active_model(self) -> Optional[AIModelConfig]:
        """获取当前激活的模型"""
        if not self.active_model_id:
            return None
        for model in self.models:
            if model.model_id == self.active_model_id:
                return model
        return None

    def add_model(self, model: AIModelConfig) -> None:
        """添加模型"""
        # 检查 model_id 是否已存在
        for existing in self.models:
            if existing.model_id == model.model_id:
                raise ValueError(f"model_id '{model.model_id}' 已存在")
        self.models.append(model)

    def remove_model(self, model_id: str) -> bool:
        """删除模型

        Returns:
            是否删除成功
        """
        original_length = len(self.models)
        self.models = [m for m in self.models if m.model_id != model_id]

        # 如果删除的是当前激活模型，清除激活状态
        if self.active_model_id == model_id:
            self.active_model_id = None

        return len(self.models) < original_length

    def get_model(self, model_id: str) -> Optional[AIModelConfig]:
        """获取指定模型"""
        for model in self.models:
            if model.model_id == model_id:
                return model
        return None

    def list_models(self) -> List[AIModelConfig]:
        """获取所有模型"""
        return self.models.copy()

    def set_active_model(self, model_id: str) -> bool:
        """设置当前激活模型

        Returns:
            是否设置成功
        """
        # 检查模型是否存在
        if not any(m.model_id == model_id for m in self.models):
            return False
        self.active_model_id = model_id
        return True
