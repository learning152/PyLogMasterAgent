# -*- coding: utf-8 -*-
"""AI配置管理

管理AI分析器的配置，包括API端点、模型参数等。
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Dict, Any, List
from enum import Enum

from ..agent.app_logger import get_logger


class AIProvider(Enum):
    """AI提供商枚举"""
    OPENAI = "openai"
    CLAUDE = "claude"
    GEMINI = "gemini"
    TONGYI = "tongyi"  # 通义千问
    WENXIN = "wenxin"  # 文心一言
    LOCAL = "local"    # 本地模型 (LM Studio, Ollama等)


@dataclass
class AIConfig:
    """AI配置数据模型

    Attributes:
        provider: AI提供商
        api_key: API密钥
        base_url: API基础URL
        model: 模型名称
        max_tokens: 最大token数
        temperature: 温度参数（JSON输出建议使用较低值如0.1-0.3）
        timeout: 请求超时时间（秒）
        batch_size: 批处理大小
        max_concurrent: 最大并发数
        enabled: 是否启用
    """
    provider: AIProvider = AIProvider.LOCAL
    api_key: str = ""
    base_url: str = "http://localhost:1234/v1"
    model: str = "local-model"
    max_tokens: int = 4096
    temperature: float = 0.2  # 降低温度以获得更稳定的JSON输出
    timeout: int = 60  # 增加超时时间，避免复杂分析时超时
    batch_size: int = 10
    max_concurrent: int = 3
    enabled: bool = True
    extra_params: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "provider": self.provider.value,
            "api_key": self.api_key,
            "base_url": self.base_url,
            "model": self.model,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "timeout": self.timeout,
            "batch_size": self.batch_size,
            "max_concurrent": self.max_concurrent,
            "enabled": self.enabled,
            "extra_params": self.extra_params
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AIConfig":
        """从字典创建实例"""
        provider_str = data.get("provider", "local")
        try:
            provider = AIProvider(provider_str)
        except ValueError:
            provider = AIProvider.LOCAL

        return cls(
            provider=provider,
            api_key=data.get("api_key", ""),
            base_url=data.get("base_url", "http://localhost:1234/v1"),
            model=data.get("model", "local-model"),
            max_tokens=data.get("max_tokens", 4096),
            temperature=data.get("temperature", 0.2),  # 降低默认温度
            timeout=data.get("timeout", 60),  # 增加默认超时
            batch_size=data.get("batch_size", 10),
            max_concurrent=data.get("max_concurrent", 3),
            enabled=data.get("enabled", True),
            extra_params=data.get("extra_params", {})
        )

    def get_request_params(self) -> Dict[str, Any]:
        """获取API请求参数

        根据不同提供商使用正确的参数名：
        - 文心 (wenxin): 使用 max_completion_tokens，范围 [1, 2048]
        - 其他提供商: 使用 max_tokens
        """
        # 文心模型使用 max_completion_tokens 而不是 max_tokens
        if self.provider == AIProvider.WENXIN:
            max_completion_tokens = min(self.max_tokens, 2048)
            params = {
                "model": self.model,
                "max_completion_tokens": max_completion_tokens,
                "temperature": self.temperature
            }
        else:
            params = {
                "model": self.model,
                "max_tokens": self.max_tokens,
                "temperature": self.temperature
            }
        params.update(self.extra_params)
        return params


class AIConfigManager:
    """AI配置管理器

    负责加载、保存和管理AI配置。
    """

    DEFAULT_CONFIG_PATH = Path("data/ai_config.json")

    def __init__(self, config_path: Optional[Path] = None):
        """初始化配置管理器

        Args:
            config_path: 配置文件路径
        """
        self.config_path = config_path or self.DEFAULT_CONFIG_PATH
        self.config = AIConfig()
        self._logger = get_logger()

    def load(self) -> bool:
        """加载配置

        Returns:
            是否加载成功
        """
        if not self.config_path.exists():
            self._logger.info(f"配置文件不存在，使用默认配置: {self.config_path}", "AIConfigManager")
            return False

        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            self.config = AIConfig.from_dict(data)
            self._logger.info(f"AI配置已加载: {self.config.provider.value}", "AIConfigManager")
            return True

        except Exception as e:
            self._logger.error(f"加载AI配置失败: {e}", "AIConfigManager", exc=e)
            return False

    def save(self) -> bool:
        """保存配置

        Returns:
            是否保存成功
        """
        try:
            # 确保目录存在
            self.config_path.parent.mkdir(parents=True, exist_ok=True)

            with open(self.config_path, 'w', encoding='utf-8') as f:
                json.dump(self.config.to_dict(), f, ensure_ascii=False, indent=2)

            self._logger.info(f"AI配置已保存: {self.config_path}", "AIConfigManager")
            return True

        except Exception as e:
            self._logger.error(f"保存AI配置失败: {e}", "AIConfigManager", exc=e)
            return False

    def get_config(self) -> AIConfig:
        """获取当前配置

        Returns:
            AI配置
        """
        return self.config

    def update_config(self, **kwargs) -> bool:
        """更新配置

        Args:
            **kwargs: 要更新的配置项

        Returns:
            是否更新成功
        """
        try:
            for key, value in kwargs.items():
                if hasattr(self.config, key):
                    setattr(self.config, key, value)
                elif key in self.config.extra_params or key.startswith("extra_"):
                    extra_key = key.replace("extra_", "")
                    self.config.extra_params[extra_key] = value

            return self.save()

        except Exception as e:
            self._logger.error(f"更新AI配置失败: {e}", "AIConfigManager", exc=e)
            return False

    def set_provider(self, provider: str) -> bool:
        """设置AI提供商

        Args:
            provider: 提供商名称

        Returns:
            是否设置成功
        """
        try:
            self.config.provider = AIProvider(provider)

            # 设置默认端点
            if provider == "local":
                self.config.base_url = "http://localhost:1234/v1"
            elif provider == "openai":
                self.config.base_url = "https://api.openai.com/v1"
            elif provider == "claude":
                self.config.base_url = "https://api.anthropic.com"
            elif provider == "gemini":
                self.config.base_url = "https://generativelanguage.googleapis.com"

            return self.save()

        except ValueError:
            self._logger.error(f"不支持的提供商: {provider}", "AIConfigManager")
            return False

    def set_api_key(self, api_key: str) -> bool:
        """设置API密钥

        Args:
            api_key: API密钥

        Returns:
            是否设置成功
        """
        self.config.api_key = api_key
        return self.save()

    def set_model(self, model: str) -> bool:
        """设置模型名称

        Args:
            model: 模型名称

        Returns:
            是否设置成功
        """
        self.config.model = model
        return self.save()

    def set_concurrent_limits(self, batch_size: int, max_concurrent: int) -> bool:
        """设置并发限制

        Args:
            batch_size: 批处理大小
            max_concurrent: 最大并发数

        Returns:
            是否设置成功
        """
        if batch_size <= 0 or max_concurrent <= 0:
            self._logger.error("批大小和并发数必须大于0", "AIConfigManager")
            return False

        self.config.batch_size = batch_size
        self.config.max_concurrent = max_concurrent
        return self.save()

    def is_enabled(self) -> bool:
        """检查AI功能是否启用"""
        return self.config.enabled

    def enable(self) -> bool:
        """启用AI功能"""
        self.config.enabled = True
        return self.save()

    def disable(self) -> bool:
        """禁用AI功能"""
        self.config.enabled = False
        return self.save()

    def get_model_info(self) -> Dict[str, Any]:
        """获取模型信息

        Returns:
            模型信息字典
        """
        return {
            "provider": self.config.provider.value,
            "model": self.config.model,
            "base_url": self.config.base_url,
            "enabled": self.config.enabled,
            "max_tokens": self.config.max_tokens,
            "temperature": self.config.temperature
        }


# 预定义的模型配置
PREDEFINED_MODELS = {
    "lm-studio": {
        "provider": "local",
        "base_url": "http://localhost:1234/v1",
        "model": "local-model"
    },
    "ollama": {
        "provider": "local",
        "base_url": "http://localhost:11434/v1",
        "model": "ollama-model"
    },
    "openai-gpt4": {
        "provider": "openai",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4"
    },
    "openai-gpt35": {
        "provider": "openai",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-3.5-turbo"
    },
    "claude-3": {
        "provider": "claude",
        "base_url": "https://api.anthropic.com",
        "model": "claude-3-sonnet"
    }
}


def apply_preset(config_manager: AIConfigManager, preset_name: str) -> bool:
    """应用预定义配置

    Args:
        config_manager: 配置管理器
        preset_name: 预定义配置名称

    Returns:
        是否应用成功
    """
    if preset_name not in PREDEFINED_MODELS:
        return False

    preset = PREDEFINED_MODELS[preset_name]
    config_manager.config.provider = AIProvider(preset["provider"])
    config_manager.config.base_url = preset["base_url"]
    config_manager.config.model = preset["model"]
    return config_manager.save()
