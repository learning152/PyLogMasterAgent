# -*- coding: utf-8 -*-
"""备份管理器

提供数据备份和恢复功能：
- 创建完整备份（数据库、配置文件、规则文件）
- 从备份恢复
- 列出、删除、清理备份
- 定时备份
"""

import json
import shutil
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional

from ..agent.app_logger import get_logger
from ..models.config import DatabaseConfig


@dataclass
class BackupInfo:
    """备份信息

    Attributes:
        backup_id: 备份唯一标识
        created_at: 创建时间
        backup_path: 备份文件路径
        size_bytes: 备份大小（字节）
        type: 备份类型（full/incremental）
        files_count: 文件数量
        includes_db: 是否包含数据库
        includes_config: 是否包含配置文件
        includes_rules: 是否包含规则文件
        description: 备份描述
        version: 备份格式版本
    """
    backup_id: str
    created_at: datetime
    backup_path: Path
    size_bytes: int
    type: str  # "full" or "incremental"
    files_count: int
    includes_db: bool
    includes_config: bool
    includes_rules: bool
    description: str = ""
    version: str = "1.0"

    def to_dict(self) -> dict:
        """转换为字典

        Returns:
            备份信息字典
        """
        return {
            "backup_id": self.backup_id,
            "created_at": self.created_at.isoformat(),
            "backup_path": str(self.backup_path),
            "size_bytes": self.size_bytes,
            "type": self.type,
            "files_count": self.files_count,
            "includes_db": self.includes_db,
            "includes_config": self.includes_config,
            "includes_rules": self.includes_rules,
            "description": self.description,
            "version": self.version
        }

    @classmethod
    def from_dict(cls, data: dict) -> "BackupInfo":
        """从字典创建实例

        Args:
            data: 备份信息字典

        Returns:
            BackupInfo 实例
        """
        return cls(
            backup_id=data["backup_id"],
            created_at=datetime.fromisoformat(data["created_at"]),
            backup_path=Path(data["backup_path"]),
            size_bytes=data["size_bytes"],
            type=data["type"],
            files_count=data["files_count"],
            includes_db=data["includes_db"],
            includes_config=data["includes_config"],
            includes_rules=data["includes_rules"],
            description=data.get("description", ""),
            version=data.get("version", "1.0")
        )

    @property
    def size_mb(self) -> float:
        """获取备份大小（MB）"""
        return self.size_bytes / (1024 * 1024)

    @property
    def size_display(self) -> str:
        """获取人类可读的大小显示"""
        if self.size_bytes < 1024:
            return f"{self.size_bytes} B"
        elif self.size_bytes < 1024 * 1024:
            return f"{self.size_bytes / 1024:.1f} KB"
        elif self.size_bytes < 1024 * 1024 * 1024:
            return f"{self.size_mb:.2f} MB"
        else:
            return f"{self.size_mb / 1024:.2f} GB"


class BackupManager:
    """备份管理器

    管理 Agent 数据的备份和恢复操作。

    支持备份的内容：
    - SQLite 数据库
    - 配置文件（agent_config.json, agent_config.yaml）
    - 规则文件（rules.yaml）
    """

    # 备份元数据文件名
    METADATA_FILE = "metadata.json"

    # 备份中的目录结构
    DATA_DIR = "data"
    CONFIG_DIR = "config"

    def __init__(
        self,
        config: DatabaseConfig,
        config_dir: Path,
        data_dir: Path
    ):
        """初始化备份管理器

        Args:
            config: 数据库配置（包含备份设置）
            config_dir: 配置文件目录
            data_dir: 数据文件目录
        """
        self._config = config
        self._config_dir = Path(config_dir)
        self._data_dir = Path(data_dir)
        self._backup_dir = Path(config.backup_dir)
        self._logger = get_logger()

        # 创建备份目录
        self._backup_dir.mkdir(parents=True, exist_ok=True)

        self._logger.info(
            f"备份管理器初始化完成，备份目录: {self._backup_dir}",
            "BackupManager"
        )

    def create_backup(
        self,
        description: str = "",
        backup_type: str = "full"
    ) -> BackupInfo:
        """创建备份

        Args:
            description: 备份描述
            backup_type: 备份类型（full/incremental）

        Returns:
            备份信息对象

        Raises:
            IOError: 文件操作失败
        """
        start_time = datetime.now()
        backup_id = f"backup_{start_time.strftime('%Y%m%d_%H%M%S_%f')}"
        backup_path = self._backup_dir / f"{backup_id}.zip"

        files_count = 0
        includes_db = False
        includes_config = False
        includes_rules = False

        try:
            with zipfile.ZipFile(
                backup_path,
                'w',
                zipfile.ZIP_DEFLATED,
                allowZip64=True
            ) as zipf:
                # 备份数据库
                db_path = self._data_dir / "agent.db"
                if db_path.exists():
                    zipf.write(db_path, f"{self.DATA_DIR}/agent.db")
                    files_count += 1
                    includes_db = True
                    self._logger.debug(f"已备份数据库: {db_path}", "BackupManager")

                # 备份配置文件
                config_files = [
                    "agent_config.json",
                    "agent_config.yaml"
                ]
                for cfg_file in config_files:
                    cfg_path = self._config_dir / cfg_file
                    if cfg_path.exists():
                        zipf.write(cfg_path, f"{self.CONFIG_DIR}/{cfg_file}")
                        files_count += 1
                        includes_config = True
                        self._logger.debug(f"已备份配置: {cfg_path}", "BackupManager")

                # 备份规则文件
                rules_path = self._config_dir / "rules.yaml"
                if rules_path.exists():
                    zipf.write(rules_path, f"{self.CONFIG_DIR}/rules.yaml")
                    files_count += 1
                    includes_rules = True
                    self._logger.debug(f"已备份规则: {rules_path}", "BackupManager")

                # 创建元数据
                size_bytes = backup_path.stat().st_size
                metadata = {
                    "backup_id": backup_id,
                    "created_at": start_time.isoformat(),
                    "type": backup_type,
                    "description": description,
                    "files_count": files_count,
                    "size_bytes": size_bytes,
                    "includes_db": includes_db,
                    "includes_config": includes_config,
                    "includes_rules": includes_rules,
                    "version": "1.0"
                }

                # 写入元数据文件
                metadata_content = json.dumps(metadata, ensure_ascii=False, indent=2)
                zipf.writestr(self.METADATA_FILE, metadata_content)

            # 创建 BackupInfo 对象
            duration = (datetime.now() - start_time).total_seconds()
            info = BackupInfo(
                backup_id=backup_id,
                created_at=start_time,
                backup_path=backup_path,
                size_bytes=size_bytes,
                type=backup_type,
                files_count=files_count,
                includes_db=includes_db,
                includes_config=includes_config,
                includes_rules=includes_rules,
                description=description
            )

            self._logger.info(
                f"备份已创建: {backup_id}, 大小: {info.size_display}, "
                f"文件数: {files_count}, 耗时: {duration:.2f}s",
                "BackupManager"
            )

            return info

        except Exception as e:
            # 清理失败的备份文件
            if backup_path.exists():
                backup_path.unlink()

            self._logger.error(
                f"创建备份失败: {e}",
                "BackupManager",
                exc=e
            )
            raise IOError(f"创建备份失败: {e}") from e

    def restore_backup(self, backup_id: str) -> bool:
        """从备份恢复

        Args:
            backup_id: 备份ID

        Returns:
            是否成功恢复
        """
        backup_path = self._backup_dir / f"{backup_id}.zip"

        if not backup_path.exists():
            self._logger.warning(f"备份文件不存在: {backup_path}", "BackupManager")
            return False

        try:
            # 读取元数据
            metadata = self._read_backup_metadata(backup_path)
            if not metadata:
                self._logger.error(f"无法读取备份元数据: {backup_path}", "BackupManager")
                return False

            restored_count = 0

            with zipfile.ZipFile(backup_path, 'r') as zipf:
                # 恢复数据库
                if metadata.get("includes_db"):
                    db_entry = f"{self.DATA_DIR}/agent.db"
                    if db_entry in zipf.namelist():
                        db_path = self._data_dir / "agent.db"
                        # 如果数据库已存在，先备份
                        if db_path.exists():
                            backup_db_path = db_path.with_suffix(f".db.backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}")
                            shutil.copy2(db_path, backup_db_path)

                        zipf.extract(db_entry, str(self._data_dir.parent))
                        restored_count += 1
                        self._logger.debug(f"已恢复数据库: {db_path}", "BackupManager")

                # 恢复配置文件
                config_entries = [
                    f"{self.CONFIG_DIR}/agent_config.json",
                    f"{self.CONFIG_DIR}/agent_config.yaml",
                    f"{self.CONFIG_DIR}/rules.yaml"
                ]
                for entry in config_entries:
                    if entry in zipf.namelist():
                        filename = Path(entry).name
                        target_path = self._config_dir / filename
                        zipf.extract(entry, str(self._config_dir.parent))
                        restored_count += 1
                        self._logger.debug(f"已恢复配置: {target_path}", "BackupManager")

            self._logger.info(
                f"备份已恢复: {backup_id}, 恢复文件: {restored_count}",
                "BackupManager"
            )

            return True

        except Exception as e:
            self._logger.error(
                f"恢复备份失败: {e}",
                "BackupManager",
                exc=e
            )
            return False

    def list_backups(self) -> List[BackupInfo]:
        """列出所有备份

        Returns:
            备份信息列表，按创建时间降序排列
        """
        backups = []

        for zip_path in self._backup_dir.glob("backup_*.zip"):
            metadata = self._read_backup_metadata(zip_path)
            if metadata:
                info = BackupInfo(
                    backup_id=metadata["backup_id"],
                    created_at=datetime.fromisoformat(metadata["created_at"]),
                    backup_path=zip_path,
                    size_bytes=metadata["size_bytes"],
                    type=metadata["type"],
                    files_count=metadata["files_count"],
                    includes_db=metadata["includes_db"],
                    includes_config=metadata["includes_config"],
                    includes_rules=metadata["includes_rules"],
                    description=metadata.get("description", ""),
                    version=metadata.get("version", "1.0")
                )
                backups.append(info)

        # 按创建时间降序排列
        backups.sort(key=lambda x: x.created_at, reverse=True)
        return backups

    def get_backup_info(self, backup_id: str) -> Optional[BackupInfo]:
        """获取备份信息

        Args:
            backup_id: 备份ID

        Returns:
            备份信息对象，不存在则返回None
        """
        backup_path = self._backup_dir / f"{backup_id}.zip"

        if not backup_path.exists():
            return None

        metadata = self._read_backup_metadata(backup_path)
        if not metadata:
            return None

        return BackupInfo(
            backup_id=metadata["backup_id"],
            created_at=datetime.fromisoformat(metadata["created_at"]),
            backup_path=backup_path,
            size_bytes=metadata["size_bytes"],
            type=metadata["type"],
            files_count=metadata["files_count"],
            includes_db=metadata["includes_db"],
            includes_config=metadata["includes_config"],
            includes_rules=metadata["includes_rules"],
            description=metadata.get("description", ""),
            version=metadata.get("version", "1.0")
        )

    def delete_backup(self, backup_id: str) -> bool:
        """删除备份

        Args:
            backup_id: 备份ID

        Returns:
            是否成功删除
        """
        backup_path = self._backup_dir / f"{backup_id}.zip"

        if not backup_path.exists():
            self._logger.warning(f"备份文件不存在: {backup_id}", "BackupManager")
            return False

        try:
            backup_path.unlink()
            self._logger.info(f"备份已删除: {backup_id}", "BackupManager")
            return True
        except Exception as e:
            self._logger.error(
                f"删除备份失败: {e}",
                "BackupManager",
                exc=e
            )
            return False

    def cleanup_old_backups(self, keep_count: int = 10) -> int:
        """清理旧备份，保留最近的N个

        Args:
            keep_count: 保留的备份数量

        Returns:
            删除的备份数量
        """
        backups = self.list_backups()

        if len(backups) <= keep_count:
            return 0

        # 删除超过保留数量的旧备份
        to_delete = backups[keep_count:]
        deleted_count = 0

        for backup in to_delete:
            if self.delete_backup(backup.backup_id):
                deleted_count += 1

        if deleted_count > 0:
            self._logger.info(
                f"已清理 {deleted_count} 个旧备份，保留最近 {keep_count} 个",
                "BackupManager"
            )

        return deleted_count

    def get_total_size(self) -> int:
        """获取所有备份的总大小

        Returns:
            总大小（字节）
        """
        total = 0
        for zip_path in self._backup_dir.glob("backup_*.zip"):
            total += zip_path.stat().st_size
        return total

    def schedule_backup(
        self,
        interval_hours: int,
        callback: Optional[Callable[[BackupInfo], None]] = None
    ) -> None:
        """设置定时备份

        注意：此方法仅设置配置，实际定时执行需要在集成时使用 QTimer。

        Args:
            interval_hours: 备份间隔（小时）
            callback: 备份完成后的回调函数
        """
        self._config.backup_interval_hours = interval_hours
        self._config.backup_enabled = True

        self._logger.info(
            f"定时备份已设置，间隔: {interval_hours} 小时",
            "BackupManager"
        )

    def _read_backup_metadata(self, backup_path: Path) -> Optional[dict]:
        """读取备份元数据

        Args:
            backup_path: 备份文件路径

        Returns:
            元数据字典，读取失败返回None
        """
        try:
            with zipfile.ZipFile(backup_path, 'r') as zipf:
                if self.METADATA_FILE in zipf.namelist():
                    metadata_content = zipf.read(self.METADATA_FILE).decode('utf-8')
                    return json.loads(metadata_content)
        except Exception as e:
            self._logger.error(
                f"读取备份元数据失败: {e}",
                "BackupManager",
                exc=e
            )
        return None
