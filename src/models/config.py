# -*- coding: utf-8 -*-
"""配置数据模型

定义Agent、采集器、数据库、AI、告警和日志的配置数据结构。
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from .ai import AIConfig


@dataclass
class CollectorConfig:
    """日志采集器配置

    Attributes:
        sources: 日志源列表（System, Security, Application等）
        collect_interval: 采集间隔（秒）
        batch_size: 批量大小
        enable_realtime: 是否启用实时采集
        startup_mode: 启动模式（full: 全量采集, incremental: 增量采集）
        max_events_per_batch: 单批次最大事件数
    """
    sources: List[str] = field(default_factory=lambda: ["Application", "System", "Security", "Setup"])
    collect_interval: int = 5
    batch_size: int = 100
    enable_realtime: bool = True
    startup_mode: str = "incremental"  # full or incremental
    max_events_per_batch: int = 1000

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "sources": self.sources,
            "collect_interval": self.collect_interval,
            "batch_size": self.batch_size,
            "enable_realtime": self.enable_realtime,
            "startup_mode": self.startup_mode,
            "max_events_per_batch": self.max_events_per_batch
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CollectorConfig":
        """从字典创建实例"""
        return cls(
            sources=data.get("sources", ["Application", "System", "Security", "Setup"]),
            collect_interval=data.get("collect_interval", 5),
            batch_size=data.get("batch_size", 100),
            enable_realtime=data.get("enable_realtime", True),
            startup_mode=data.get("startup_mode", "incremental"),
            max_events_per_batch=data.get("max_events_per_batch", 1000)
        )


@dataclass
class DatabaseConfig:
    """数据库配置

    Attributes:
        path: 数据库文件路径
        retention_days: 数据保留天数
        max_size_mb: 最大数据库大小（MB）
        backup_enabled: 是否启用自动备份
        backup_interval_hours: 备份间隔（小时）
        backup_dir: 备份目录
    """
    path: str = "data/agent.db"
    retention_days: int = 30
    max_size_mb: int = 500
    backup_enabled: bool = True
    backup_interval_hours: int = 24
    backup_dir: str = "data/backups"

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "path": self.path,
            "retention_days": self.retention_days,
            "max_size_mb": self.max_size_mb,
            "backup_enabled": self.backup_enabled,
            "backup_interval_hours": self.backup_interval_hours,
            "backup_dir": self.backup_dir
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DatabaseConfig":
        """从字典创建实例"""
        return cls(
            path=data.get("path", "data/agent.db"),
            retention_days=data.get("retention_days", 30),
            max_size_mb=data.get("max_size_mb", 500),
            backup_enabled=data.get("backup_enabled", True),
            backup_interval_hours=data.get("backup_interval_hours", 24),
            backup_dir=data.get("backup_dir", "data/backups")
        )


@dataclass
class AnomalyDetectionConfig:
    """异常检测配置

    Attributes:
        enabled: 是否启用异常检测
        learning_period_days: 学习周期（天）
        sensitivity: 检测灵敏度（0-100）
        auto_baseline: 是否自动学习基线
        min_samples: 最小样本数
    """
    enabled: bool = True
    learning_period_days: int = 7
    sensitivity: int = 70
    auto_baseline: bool = True
    min_samples: int = 100

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "enabled": self.enabled,
            "learning_period_days": self.learning_period_days,
            "sensitivity": self.sensitivity,
            "auto_baseline": self.auto_baseline,
            "min_samples": self.min_samples
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AnomalyDetectionConfig":
        """从字典创建实例"""
        return cls(
            enabled=data.get("enabled", True),
            learning_period_days=data.get("learning_period_days", 7),
            sensitivity=data.get("sensitivity", 70),
            auto_baseline=data.get("auto_baseline", True),
            min_samples=data.get("min_samples", 100)
        )


@dataclass
class AlertConfig:
    """告警配置

    Attributes:
        enabled: 是否启用告警
        channels: 启用的告警通道列表
        suppression_enabled: 是否启用告警抑制
        suppression_window: 抑制时间窗口（秒）
        email_recipients: 邮件收件人列表
        webhook_url: Webhook URL
    """
    enabled: bool = True
    channels: List[str] = field(default_factory=lambda: ["desktop", "tray_icon"])
    suppression_enabled: bool = True
    suppression_window: int = 300  # 5分钟
    email_recipients: List[str] = field(default_factory=list)
    webhook_url: str = ""

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "enabled": self.enabled,
            "channels": self.channels,
            "suppression_enabled": self.suppression_enabled,
            "suppression_window": self.suppression_window,
            "email_recipients": self.email_recipients,
            "webhook_url": self.webhook_url
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AlertConfig":
        """从字典创建实例"""
        return cls(
            enabled=data.get("enabled", True),
            channels=data.get("channels", ["desktop", "tray_icon"]),
            suppression_enabled=data.get("suppression_enabled", True),
            suppression_window=data.get("suppression_window", 300),
            email_recipients=data.get("email_recipients", []),
            webhook_url=data.get("webhook_url", "")
        )


@dataclass
class LoggerConfig:
    """日志配置

    Attributes:
        level: 日志级别
        log_dir: 日志目录
        retention_days: 日志保留天数
        max_file_size_mb: 单个日志文件最大大小（MB）
        console_enabled: 是否启用控制台输出
    """
    level: str = "INFO"
    log_dir: str = "logs"
    retention_days: int = 30
    max_file_size_mb: int = 10
    console_enabled: bool = True

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "level": self.level,
            "log_dir": self.log_dir,
            "retention_days": self.retention_days,
            "max_file_size_mb": self.max_file_size_mb,
            "console_enabled": self.console_enabled
        }

    @classmethod
    def from_dict(cls, data: dict) -> "LoggerConfig":
        """从字典创建实例"""
        return cls(
            level=data.get("level", "INFO"),
            log_dir=data.get("log_dir", "logs"),
            retention_days=data.get("retention_days", 30),
            max_file_size_mb=data.get("max_file_size_mb", 10),
            console_enabled=data.get("console_enabled", True)
        )


@dataclass
class UIConfig:
    """用户界面配置

    Attributes:
        theme: 主题（light/dark/auto）
        language: 语言（zh_CN/en_US）
        refresh_interval: 刷新间隔（秒）
        show_tray_icon: 是否显示托盘图标
        minimize_to_tray: 最小化到托盘
        start_minimized: 启动时最小化
        auto_start: 开机自启动
    """
    theme: str = "auto"
    language: str = "zh_CN"
    refresh_interval: int = 5
    show_tray_icon: bool = True
    minimize_to_tray: bool = True
    start_minimized: bool = False
    auto_start: bool = False

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "theme": self.theme,
            "language": self.language,
            "refresh_interval": self.refresh_interval,
            "show_tray_icon": self.show_tray_icon,
            "minimize_to_tray": self.minimize_to_tray,
            "start_minimized": self.start_minimized,
            "auto_start": self.auto_start
        }

    @classmethod
    def from_dict(cls, data: dict) -> "UIConfig":
        """从字典创建实例"""
        return cls(
            theme=data.get("theme", "auto"),
            language=data.get("language", "zh_CN"),
            refresh_interval=data.get("refresh_interval", 5),
            show_tray_icon=data.get("show_tray_icon", True),
            minimize_to_tray=data.get("minimize_to_tray", True),
            start_minimized=data.get("start_minimized", False),
            auto_start=data.get("auto_start", False)
        )


@dataclass
class AgentConfig:
    """Agent主配置

    整合所有子配置。

    Attributes:
        version: 配置版本
        collector: 采集器配置
        database: 数据库配置
        ai: AI配置
        anomaly_detection: 异常检测配置
        alert: 告警配置
        logger: 日志配置
        ui: UI配置
    """
    version: str = "1.0"
    collector: CollectorConfig = field(default_factory=CollectorConfig)
    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    ai: AIConfig = field(default_factory=AIConfig)
    anomaly_detection: AnomalyDetectionConfig = field(default_factory=AnomalyDetectionConfig)
    alert: AlertConfig = field(default_factory=AlertConfig)
    logger: LoggerConfig = field(default_factory=LoggerConfig)
    ui: UIConfig = field(default_factory=UIConfig)

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "version": self.version,
            "collector": self.collector.to_dict(),
            "database": self.database.to_dict(),
            "ai": self.ai.to_dict(),
            "anomaly_detection": self.anomaly_detection.to_dict(),
            "alert": self.alert.to_dict(),
            "logger": self.logger.to_dict(),
            "ui": self.ui.to_dict()
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AgentConfig":
        """从字典创建实例"""
        return cls(
            version=data.get("version", "1.0"),
            collector=CollectorConfig.from_dict(data.get("collector", {})),
            database=DatabaseConfig.from_dict(data.get("database", {})),
            ai=AIConfig.from_dict(data.get("ai", {})),
            anomaly_detection=AnomalyDetectionConfig.from_dict(data.get("anomaly_detection", {})),
            alert=AlertConfig.from_dict(data.get("alert", {})),
            logger=LoggerConfig.from_dict(data.get("logger", {})),
            ui=UIConfig.from_dict(data.get("ui", {}))
        )

    def validate(self) -> List[str]:
        """验证配置有效性

        Returns:
            错误消息列表，空列表表示验证通过
        """
        errors = []

        # 验证采集器配置
        if self.collector.collect_interval < 1:
            errors.append("采集间隔必须 >= 1秒")

        # 验证AI配置
        errors.extend(self.ai.validate())

        # 验证数据库配置
        if self.database.retention_days < 1:
            errors.append("数据保留天数必须 >= 1")

        # 验证告警配置
        if self.alert.suppression_window < 0:
            errors.append("告警抑制窗口不能为负数")

        # 验证日志配置
        valid_levels = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
        if self.logger.level.upper() not in valid_levels:
            errors.append(f"日志级别必须是: {', '.join(valid_levels)}")

        return errors

    @classmethod
    def get_default(cls) -> "AgentConfig":
        """获取默认配置"""
        return cls()
