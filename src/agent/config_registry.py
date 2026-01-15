# -*- coding: utf-8 -*-
"""配置注册表

提供统一的配置访问入口，支持配置热更新和观察者模式。
"""

from typing import Any, Optional, Callable, Dict, List, Set
from pathlib import Path
from threading import Lock

from PyQt5.QtCore import QObject, pyqtSignal

from .app_logger import get_logger


class ConfigRegistry(QObject):
    """配置注册表

    提供统一的配置访问入口，支持：
    1. 单例模式访问
    2. 观察者模式（配置变更通知）
    3. 配置热更新
    4. 线程安全访问

    使用示例:
        registry = ConfigRegistry.instance()
        registry.set("collector.batch_size", 100)
        batch_size = registry.get("collector.batch_size", 50)
        registry.add_observer(lambda k, v: print(f"{k} = {v}"))
    """

    # 配置变更信号
    config_changed = pyqtSignal(str, object)  # (key, value)

    # 单例实例
    _instance: Optional['ConfigRegistry'] = None
    _lock = Lock()

    def __new__(cls) -> 'ConfigRegistry':
        """单例模式实现"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        """初始化配置注册表"""
        if self._initialized:
            return
        super().__init__()
        self._logger = get_logger()
        self._config: Dict[str, Any] = {}
        self._observers: List[Callable[[str, Any], None]] = []
        self._observer_lock = Lock()
        self._config_manager = None
        self._config_dir: Optional[Path] = None
        self._initialized = True
        self._logger.info("ConfigRegistry 初始化完成", "ConfigRegistry")

    @classmethod
    def instance(cls) -> 'ConfigRegistry':
        """获取单例实例"""
        return cls()

    def set_config_manager(self, config_manager, config_dir: Path, config=None) -> None:
        """设置配置管理器

        Args:
            config_manager: ConfigManager 实例
            config_dir: 配置目录
            config: 已加载的配置（可选，避免重复加载）
        """
        self._config_manager = config_manager
        self._config_dir = config_dir
        if config is not None:
            # 使用已加载的配置
            self._config = config.to_dict() if hasattr(config, 'to_dict') else config
        else:
            self._reload_config()
        self._logger.debug("ConfigManager 已设置", "ConfigRegistry")

    def _reload_config(self) -> None:
        """重新加载配置"""
        if self._config_manager:
            config = self._config_manager.load_config()
            self._config = config.to_dict() if hasattr(config, 'to_dict') else config

    def get(self, key: str, default: Any = None) -> Any:
        """获取配置值

        支持嵌套访问，使用点号分隔:
            get("collector.batch_size", 50)

        Args:
            key: 配置键（支持嵌套，如 "collector.batch_size"）
            default: 默认值

        Returns:
            配置值，不存在时返回默认值
        """
        with self._lock:
            parts = key.split('.')
            value = self._config

            for part in parts:
                if isinstance(value, dict):
                    value = value.get(part)
                    if value is None:
                        return default
                else:
                    return default

            return value if value is not None else default

    def set(self, key: str, value: Any, persist: bool = True) -> bool:
        """设置配置值

        支持嵌套设置，使用点号分隔:
            set("collector.batch_size", 100)

        Args:
            key: 配置键（支持嵌套）
            value: 配置值
            persist: 是否持久化到文件

        Returns:
            是否设置成功
        """
        try:
            with self._lock:
                parts = key.split('.')
                config = self._config

                # 导航到父节点
                for part in parts[:-1]:
                    if part not in config:
                        config[part] = {}
                    config = config[part]

                # 设置值
                config[parts[-1]] = value

            # 通知观察者
            self._notify_observers(key, value)
            self.config_changed.emit(key, value)

            # 持久化
            if persist and self._config_manager:
                self._persist_config()

            self._logger.debug(f"配置已更新: {key} = {value}", "ConfigRegistry")
            return True

        except Exception as e:
            self._logger.error(f"设置配置失败: {key} = {value}: {e}", "ConfigRegistry")
            return False

    def update(self, updates: Dict[str, Any], persist: bool = True) -> bool:
        """批量更新配置

        Args:
            updates: 配置更新字典
            persist: 是否持久化

        Returns:
            是否全部更新成功
        """
        success = True
        for key, value in updates.items():
            if not self.set(key, value, persist=False):
                success = False

        if persist and self._config_manager:
            self._persist_config()

        return success

    def get_all(self) -> Dict[str, Any]:
        """获取所有配置

        Returns:
            完整配置字典的副本
        """
        with self._lock:
            return self._config.copy()

    def reload(self) -> bool:
        """从文件重新加载配置

        Returns:
            是否加载成功
        """
        try:
            old_config = self._config.copy()
            self._reload_config()

            # 检测变更并通知
            for key, value in self._flatten_config(self._config).items():
                old_value = self._get_from_flat(old_config, key)
                if old_value != value:
                    self._notify_observers(key, value)
                    self.config_changed.emit(key, value)

            self._logger.info("配置已重新加载", "ConfigRegistry")
            return True

        except Exception as e:
            self._logger.error(f"重新加载配置失败: {e}", "ConfigRegistry")
            return False

    def save(self) -> bool:
        """保存当前配置到文件

        Returns:
            是否保存成功
        """
        return self._persist_config()

    def _persist_config(self) -> bool:
        """持久化配置到文件"""
        if not self._config_manager:
            return False

        try:
            # 将字典转换为配置对象
            from ..models.config import AgentConfig
            config_obj = AgentConfig.from_dict(self._config)
            self._config_manager.save_config(config_obj)
            self._logger.debug("配置已持久化", "ConfigRegistry")
            return True

        except Exception as e:
            self._logger.error(f"持久化配置失败: {e}", "ConfigRegistry")
            return False

    def add_observer(self, callback: Callable[[str, Any], None]) -> None:
        """添加配置变更观察者

        Args:
            callback: 回调函数，签名为 (key, value) -> None
        """
        with self._observer_lock:
            if callback not in self._observers:
                self._observers.append(callback)
                self._logger.debug(f"添加配置观察者: {callback}", "ConfigRegistry")

    def remove_observer(self, callback: Callable[[str, Any], None]) -> None:
        """移除配置变更观察者

        Args:
            callback: 要移除的回调函数
        """
        with self._observer_lock:
            if callback in self._observers:
                self._observers.remove(callback)
                self._logger.debug(f"移除配置观察者: {callback}", "ConfigRegistry")

    def _notify_observers(self, key: str, value: Any) -> None:
        """通知所有观察者"""
        with self._observer_lock:
            for callback in self._observers:
                try:
                    callback(key, value)
                except Exception as e:
                    self._logger.warning(f"观察者回调失败: {e}", "ConfigRegistry")

    def _flatten_config(self, config: Dict, prefix: str = '') -> Dict[str, Any]:
        """展平嵌套配置字典"""
        result = {}
        for key, value in config.items():
            full_key = f"{prefix}.{key}" if prefix else key
            if isinstance(value, dict):
                result.update(self._flatten_config(value, full_key))
            else:
                result[full_key] = value
        return result

    def _get_from_flat(self, config: Dict, key: str) -> Any:
        """从配置中获取值（使用展平的键）"""
        parts = key.split('.')
        value = config
        for part in parts:
            if isinstance(value, dict):
                value = value.get(part)
            else:
                return None
        return value

    # 快捷访问方法

    def get_collector_config(self) -> Dict[str, Any]:
        """获取采集器配置"""
        return self.get("collector", {})

    def get_ai_config(self) -> Dict[str, Any]:
        """获取AI配置"""
        return self.get("ai", {})

    def get_database_config(self) -> Dict[str, Any]:
        """获取数据库配置"""
        return self.get("database", {})

    def get_alert_config(self) -> Dict[str, Any]:
        """获取告警配置"""
        return self.get("alert", {})

    def get_anomaly_detection_config(self) -> Dict[str, Any]:
        """获取异常检测配置"""
        return self.get("anomaly_detection", {})

    def is_ai_enabled(self) -> bool:
        """检查AI是否启用"""
        return self.get("ai.enabled", False)

    def is_alert_enabled(self) -> bool:
        """检查告警是否启用"""
        return self.get("alert.enabled", True)

    def get_collect_interval(self) -> int:
        """获取采集间隔"""
        return self.get("collector.collect_interval", 60)

    def get_batch_size(self) -> int:
        """获取批处理大小"""
        return self.get("collector.batch_size", 100)

    def get_db_path(self) -> str:
        """获取数据库路径"""
        return self.get("database.path", "data/events.db")

    # 工作流配置快捷访问方法

    def get_workflow_config(self) -> Dict[str, Any]:
        """获取工作流配置"""
        return self.get("workflow", {})

    def is_workflow_enabled(self) -> bool:
        """检查工作流是否启用"""
        return self.get("workflow.enabled", True)

    def get_workflow_batch_size(self) -> int:
        """获取工作流批次大小"""
        return self.get("workflow.batch_size", 10)

    def get_workflow_sources(self) -> List[Any]:
        """获取工作流日志源"""
        return self.get("workflow.sources", ["Application", "System", "Security"])

    def get_workflow_nodes(self) -> Dict[str, Any]:
        """获取工作流节点配置"""
        return self.get("workflow.nodes", {})

    def is_workflow_node_enabled(self, node_name: str) -> bool:
        """检查工作流节点是否启用"""
        nodes = self.get_workflow_nodes()
        node = nodes.get(node_name, {})
        return node.get("enabled", True)


# 全局便捷函数
_registry_instance: Optional[ConfigRegistry] = None


def get_registry() -> ConfigRegistry:
    """获取配置注册表实例

    Returns:
        ConfigRegistry 单例实例
    """
    global _registry_instance
    if _registry_instance is None:
        _registry_instance = ConfigRegistry.instance()
    return _registry_instance


def get_config(key: str, default: Any = None) -> Any:
    """获取配置值（便捷函数）

    Args:
        key: 配置键
        default: 默认值

    Returns:
        配置值
    """
    return get_registry().get(key, default)


def set_config(key: str, value: Any, persist: bool = True) -> bool:
    """设置配置值（便捷函数）

    Args:
        key: 配置键
        value: 配置值
        persist: 是否持久化

    Returns:
        是否成功
    """
    return get_registry().set(key, value, persist)


def add_config_observer(callback: Callable[[str, Any], None]) -> None:
    """添加配置观察者（便捷函数）

    Args:
        callback: 回调函数
    """
    get_registry().add_observer(callback)
