# -*- coding: utf-8 -*-
"""配置管理器

负责Agent配置的加载、保存、验证和管理。
集成AppLogger记录配置变更。
"""

import json
from pathlib import Path

# YAML支持是可选的
try:
    import yaml
    YAML_AVAILABLE = True
except ImportError:
    YAML_AVAILABLE = False
from typing import Optional, Dict, Any, List
import copy

from .app_logger import get_logger
from ..models.config import AgentConfig


class ConfigManager:
    """配置管理器

    负责配置文件的加载、保存和验证。
    支持JSON和YAML格式。
    """

    def __init__(self, config_dir: Path):
        """初始化配置管理器

        Args:
            config_dir: 配置文件目录
        """
        self.config_dir = Path(config_dir)
        self.config_dir.mkdir(parents=True, exist_ok=True)

        self.config_file = self.config_dir / "agent_config.json"
        self._config: Optional[AgentConfig] = None
        self._logger = get_logger()

        self._logger.info("ConfigManager初始化完成", "ConfigManager")

    def get_default_config(self) -> AgentConfig:
        """获取默认配置

        Returns:
            默认的AgentConfig实例
        """
        return AgentConfig()

    def load_config(self, config_path: Optional[Path] = None) -> AgentConfig:
        """加载配置文件

        Args:
            config_path: 配置文件路径，None表示使用默认路径

        Returns:
            加载的AgentConfig实例

        Raises:
            FileNotFoundError: 配置文件不存在
            ValueError: 配置文件格式错误
        """
        path = config_path or self.config_file

        if not path.exists():
            self._logger.warning(f"配置文件不存在: {path}，使用默认配置", "ConfigManager")
            return self.get_default_config()

        # 根据文件扩展名选择加载方式
        suffix = path.suffix.lower()

        try:
            with open(path, 'r', encoding='utf-8') as f:
                if suffix == '.json':
                    data = json.load(f)
                elif suffix in ['.yaml', '.yml']:
                    if not YAML_AVAILABLE:
                        raise ValueError("YAML支持不可用，请安装pyyaml或使用JSON格式")
                    data = yaml.safe_load(f)
                else:
                    raise ValueError(f"不支持的配置文件格式: {suffix}")

            self._log_config_change("load", "加载配置", path)
            config = AgentConfig.from_dict(data)
            self._config = config

            self._logger.info(f"配置加载成功: {path}", "ConfigManager")
            return config

        except json.JSONDecodeError as e:
            self._logger.error(f"JSON解析失败: {e}", "ConfigManager")
            raise ValueError(f"配置文件格式错误: {e}")
        except Exception as e:
            if YAML_AVAILABLE and "yaml" in str(type(e).__module__):
                self._logger.error(f"YAML解析失败: {e}", "ConfigManager")
                raise ValueError(f"配置文件格式错误: {e}")
            self._logger.error(f"加载配置失败: {e}", "ConfigManager", exc=e)
            raise

    def save_config(self, config: AgentConfig, config_path: Optional[Path] = None) -> None:
        """保存配置文件

        Args:
            config: 要保存的配置
            config_path: 配置文件路径，None表示使用默认路径

        Raises:
            ValueError: 配置验证失败
        """
        # 先验证配置
        errors = config.validate()
        if errors:
            self._logger.error(f"配置验证失败: {errors}", "ConfigManager")
            raise ValueError(f"配置验证失败: {errors}")

        path = config_path or self.config_file
        path.parent.mkdir(parents=True, exist_ok=True)

        # 根据文件扩展名选择保存方式
        suffix = path.suffix.lower()

        try:
            with open(path, 'w', encoding='utf-8') as f:
                data = config.to_dict()
                if suffix == '.json':
                    json.dump(data, f, ensure_ascii=False, indent=2)
                elif suffix in ['.yaml', '.yml']:
                    if not YAML_AVAILABLE:
                        raise ValueError("YAML支持不可用，请安装pyyaml或使用JSON格式")
                    yaml.dump(data, f, allow_unicode=True, default_flow_style=False)
                else:
                    # 默认使用JSON
                    json.dump(data, f, ensure_ascii=False, indent=2)

            self._config = config
            self._log_config_change("save", "保存配置", path)
            self._logger.info(f"配置保存成功: {path}", "ConfigManager")

        except Exception as e:
            self._logger.error(f"保存配置失败: {e}", "ConfigManager", exc=e)
            raise

    def validate_config(self, config: Optional[AgentConfig] = None) -> List[str]:
        """验证配置有效性

        Args:
            config: 要验证的配置，None表示使用当前配置

        Returns:
            错误消息列表，空列表表示验证通过
        """
        cfg = config or self._config

        if cfg is None:
            cfg = self.get_default_config()

        errors = cfg.validate()

        if errors:
            self._logger.warning(f"配置验证发现 {len(errors)} 个问题", "ConfigManager")
        else:
            self._logger.info("配置验证通过", "ConfigManager")

        return errors

    def get_config(self) -> AgentConfig:
        """获取当前配置

        Returns:
            当前配置实例，如果未加载则返回默认配置
        """
        if self._config is None:
            self._config = self.load_config()
        return self._config

    def reload_config(self) -> AgentConfig:
        """重新加载配置文件

        Returns:
            重新加载的配置实例
        """
        self._logger.info("重新加载配置", "ConfigManager")
        self._config = None
        return self.load_config()

    def update_config(self, **kwargs) -> None:
        """更新配置并保存

        Args:
            **kwargs: 要更新的配置项
                支持嵌套访问，如: collector__collect_interval=10
        """
        config = self.get_config()

        # 处理嵌套配置更新
        for key, value in kwargs.items():
            if '__' in key:
                # 支持嵌套访问，如 collector__collect_interval
                parts = key.split('__')
                obj = config
                for part in parts[:-1]:
                    obj = getattr(obj, part)
                setattr(obj, parts[-1], value)
            else:
                if hasattr(config, key):
                    setattr(config, key, value)

        self.save_config(config)
        self._log_config_changes(kwargs)

    def export_config(self, export_path: Path, format: str = 'json') -> None:
        """导出配置到指定路径

        Args:
            export_path: 导出路径
            format: 导出格式（json或yaml）
        """
        config = self.get_config()

        # 根据格式设置文件扩展名
        if format == 'yaml':
            if not export_path.suffix:
                export_path = export_path.with_suffix('.yaml')
        else:
            if not export_path.suffix:
                export_path = export_path.with_suffix('.json')

        self.save_config(config, export_path)

    def backup_config(self) -> Path:
        """备份当前配置

        Returns:
            备份文件路径
        """
        config = self.get_config()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = self.config_dir / f"agent_config_backup_{timestamp}.json"
        self.save_config(config, backup_path)
        return backup_path

    def _log_config_change(self, action: str, description: str, path: Path) -> None:
        """记录配置变更

        Args:
            action: 操作类型（load, save, update）
            description: 描述
            path: 配置文件路径
        """
        self._logger.info(f"配置{action}: {path}", "Config")

    def _log_config_changes(self, changes: Dict[str, Any]) -> None:
        """记录配置变更详情

        Args:
            changes: 变更的配置项字典
        """
        for key, value in changes.items():
            display_key = key.replace('__', '.')
            self._logger.info(f"配置变更: {display_key} = {value}", "Config")

    @property
    def config_exists(self) -> bool:
        """检查配置文件是否存在"""
        return self.config_file.exists()

    def reset_to_default(self) -> None:
        """重置为默认配置"""
        self._logger.warning("重置配置为默认值", "ConfigManager")
        self._config = self.get_default_config()
        self.save_config(self._config)

    def load_window_state(self) -> Optional[Dict[str, Any]]:
        """加载窗口状态

        Returns:
            窗口状态字典，包含geometry、window_state、tray_enabled等
        """
        state_file = self.config_dir / "window_state.json"

        if not state_file.exists():
            return None

        try:
            with open(state_file, 'r', encoding='utf-8') as f:
                state = json.load(f)

            self._logger.debug("窗口状态已加载", "ConfigManager")
            return state

        except Exception as e:
            self._logger.warning(f"加载窗口状态失败: {e}", "ConfigManager")
            return None

    def save_window_state(self, geometry: bytes, window_state: bytes,
                          tray_enabled: bool = True, start_minimized: bool = False) -> None:
        """保存窗口状态

        Args:
            geometry: 窗口几何信息（QByteArray转bytes）
            window_state: 窗口状态（QByteArray转bytes）
            tray_enabled: 托盘是否启用
            start_minimized: 是否启动时最小化到托盘
        """
        state_file = self.config_dir / "window_state.json"

        state = {
            "geometry": geometry.hex() if geometry else "",
            "window_state": window_state.hex() if window_state else "",
            "tray_enabled": tray_enabled,
            "start_minimized": start_minimized
        }

        try:
            with open(state_file, 'w', encoding='utf-8') as f:
                json.dump(state, f, ensure_ascii=False, indent=2)

            self._logger.debug("窗口状态已保存", "ConfigManager")

        except Exception as e:
            self._logger.warning(f"保存窗口状态失败: {e}", "ConfigManager")


# 导入datetime用于备份时间戳
from datetime import datetime
