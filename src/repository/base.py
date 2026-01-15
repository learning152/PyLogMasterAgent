# -*- coding: utf-8 -*-
"""数据访问层基类

提供统一的数据库连接管理和性能优化配置。
"""

import sqlite3
import threading
from pathlib import Path
from typing import Optional, Dict
from abc import ABC, abstractmethod
from weakref import WeakValueDictionary

from ..agent.app_logger import get_logger


class ConnectionPool:
    """简单数据库连接池

    使用线程本地存储实现线程安全的连接池。
    每个线程维护自己的连接，自动复用和清理。
    """

    _instance: Optional['ConnectionPool'] = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._local = threading.local()
                    cls._instance._connections: Dict[int, sqlite3.Connection] = {}
                    cls._instance._ref_counts: Dict[int, int] = {}
        return cls._instance

    def get_connection(
        self,
        db_path: Path,
        timeout: int = 30
    ) -> sqlite3.Connection:
        """获取数据库连接

        Args:
            db_path: 数据库文件路径
            timeout: 连接超时时间

        Returns:
            数据库连接对象
        """
        thread_id = threading.get_ident()
        path_str = str(db_path)
        key = (thread_id, path_str)

        if key in self._connections:
            # 检查连接是否仍然有效
            try:
                self._connections[key].execute("SELECT 1")
                self._ref_counts[key] += 1
                return self._connections[key]
            except sqlite3.Error:
                # 连接已失效，移除并重新创建
                self._remove_connection(key)

        # 创建新连接
        conn = sqlite3.connect(
            db_path,
            timeout=timeout,
            check_same_thread=False
        )
        conn.row_factory = sqlite3.Row
        DatabaseConfig.apply_pragmas(conn)

        self._connections[key] = conn
        self._ref_counts[key] = 1

        return conn

    def release_connection(self, db_path: Path) -> None:
        """释放数据库连接引用

        Args:
            db_path: 数据库文件路径
        """
        thread_id = threading.get_ident()
        path_str = str(db_path)
        key = (thread_id, path_str)

        if key in self._ref_counts:
            self._ref_counts[key] -= 1
            if self._ref_counts[key] <= 0:
                self._remove_connection(key)

    def _remove_connection(self, key: tuple) -> None:
        """移除连接

        Args:
            key: 连接键
        """
        if key in self._connections:
            try:
                self._connections[key].close()
            except Exception:
                pass
            del self._connections[key]
        if key in self._ref_counts:
            del self._ref_counts[key]

    def close_all(self) -> None:
        """关闭所有连接"""
        for key in list(self._connections.keys()):
            self._remove_connection(key)


# 全局连接池实例
_connection_pool = ConnectionPool()


class DatabaseConfig:
    """数据库配置

    统一管理所有数据库连接的配置参数。
    """

    # WAL 模式：提升并发性能
    ENABLE_WAL = True

    # 同步模式：NORMAL 在性能和安全之间平衡
    SYNCHRONOUS = "NORMAL"

    # 缓存大小：负值表示 KB
    CACHE_SIZE = -16000  # 16MB

    # 临时存储：内存
    TEMP_STORE = "MEMORY"

    # 页面大小：4KB
    PAGE_SIZE = 4096

    # 连接超时（秒）
    CONNECTION_TIMEOUT = 30

    @classmethod
    def apply_pragmas(cls, conn: sqlite3.Connection) -> None:
        """应用性能优化配置

        Args:
            conn: 数据库连接
        """
        # 启用 WAL 模式 (Write-Ahead Logging)
        # 允许读写并发，提升性能
        if cls.ENABLE_WAL:
            conn.execute(f"PRAGMA journal_mode=WAL")

        # 设置同步模式
        conn.execute(f"PRAGMA synchronous={cls.SYNCHRONOUS}")

        # 设置缓存大小
        conn.execute(f"PRAGMA cache_size={cls.CACHE_SIZE}")

        # 设置临时存储位置
        conn.execute(f"PRAGMA temp_store={cls.TEMP_STORE}")

        # 设置页面大小
        conn.execute(f"PRAGMA page_size={cls.PAGE_SIZE}")

        # 忙碌超时
        conn.execute("PRAGMA busy_timeout=5000")

        # 外键约束（当前未使用，预留）
        conn.execute("PRAGMA foreign_keys=OFF")


class BaseRepository(ABC):
    """数据访问层基类

    所有 Repository 类应继承此基类，获得统一的数据库管理功能。
    """

    def __init__(self, db_path: Path):
        """初始化 Repository

        Args:
            db_path: 数据库文件路径
        """
        self.db_path = db_path
        self._logger = get_logger()
        self._init_database()

    @abstractmethod
    def _get_create_sql(self) -> str:
        """获取创建表的 SQL 语句

        Returns:
            CREATE TABLE SQL 语句
        """
        pass

    @abstractmethod
    def _get_index_sql(self) -> list:
        """获取创建索引的 SQL 语句列表

        Returns:
            CREATE INDEX SQL 语句列表
        """
        pass

    def _get_connection(self) -> sqlite3.Connection:
        """获取数据库连接

        应用性能优化配置并返回连接。

        Returns:
            数据库连接对象
        """
        conn = sqlite3.connect(
            self.db_path,
            timeout=DatabaseConfig.CONNECTION_TIMEOUT,
            check_same_thread=False
        )
        conn.row_factory = sqlite3.Row
        DatabaseConfig.apply_pragmas(conn)
        return conn

    def _init_database(self) -> None:
        """初始化数据库表和索引"""
        try:
            # 确保目录存在
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

            with self._get_connection() as conn:
                # 创建表
                conn.execute(self._get_create_sql())

                # 创建索引
                for index_sql in self._get_index_sql():
                    conn.execute(index_sql)

                self._logger.debug(
                    f"{self.__class__.__name__} 数据库初始化完成",
                    self.__class__.__name__
                )

        except Exception as e:
            self._logger.error(
                f"数据库初始化失败: {e}",
                self.__class__.__name__,
                exc=e
            )
            raise


# 导出
__all__ = [
    "BaseRepository",
    "DatabaseConfig",
    "ConnectionPool",
    "_connection_pool",
]
