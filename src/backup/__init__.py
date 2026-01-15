# -*- coding: utf-8 -*-
"""Backup Manager Module

提供备份和恢复功能：
- BackupInfo: 备份信息数据类
- BackupManager: 备份管理器
"""

from .manager import BackupManager, BackupInfo

__all__ = ["BackupManager", "BackupInfo"]
