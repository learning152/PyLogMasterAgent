# -*- coding: utf-8 -*-
"""规则数据仓库

负责检测规则的存储、加载和管理。
集成AppLogger记录数据库操作。
"""

import sqlite3
import json
import threading
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict, Any, Tuple

from ..models.rule import Rule, RuleGroup, Condition, Action, Severity
from ..agent.app_logger import get_logger


class RuleCache:
    """规则缓存

    使用线程锁保证缓存操作线程安全。
    """

    def __init__(self, ttl_seconds: int = 30):
        """初始化缓存

        Args:
            ttl_seconds: 缓存生存时间（秒）
        """
        self._cache: Optional[List[Rule]] = None
        self._cache_time: Optional[float] = None
        self._ttl = ttl_seconds
        self._lock = threading.Lock()

    def get(self) -> Optional[List[Rule]]:
        """获取缓存数据

        Returns:
            规则列表，缓存不存在或已过期返回 None
        """
        with self._lock:
            if self._cache is None:
                return None

            if self._cache_time is None:
                return None

            import time
            if time.time() - self._cache_time > self._ttl:
                # 缓存过期
                self._cache = None
                self._cache_time = None
                return None

            return self._cache.copy()  # 返回副本避免外部修改

    def set(self, rules: List[Rule]) -> None:
        """设置缓存

        Args:
            rules: 规则列表
        """
        with self._lock:
            import time
            self._cache = rules.copy()  # 存储副本
            self._cache_time = time.time()

    def invalidate(self) -> None:
        """使缓存失效"""
        with self._lock:
            self._cache = None
            self._cache_time = None


class RuleRepository:
    """规则数据仓库

    负责Rule的持久化存储和查询。
    使用SQLite数据库。
    支持规则缓存提升查询性能。
    """

    # 数据库表结构
    _TABLE_NAME = "rules"
    _CREATE_TABLE_SQL = """
        CREATE TABLE IF NOT EXISTS rules (
            name TEXT PRIMARY KEY,
            description TEXT,
            category TEXT,
            severity TEXT NOT NULL,
            enabled INTEGER DEFAULT 1,
            is_system INTEGER DEFAULT 0,
            conditions TEXT NOT NULL,
            actions TEXT NOT NULL,
            created_at TEXT,
            updated_at TEXT
        )
    """

    # 索引定义
    _INDEXES = [
        "CREATE INDEX IF NOT EXISTS idx_rule_enabled ON rules(enabled)",
        "CREATE INDEX IF NOT EXISTS idx_rule_category ON rules(category)",
        "CREATE INDEX IF NOT EXISTS idx_rule_is_system ON rules(is_system)",
    ]

    def __init__(self, db_path: Path, cache_ttl: int = 30):
        """初始化规则数据仓库

        Args:
            db_path: 数据库文件路径
            cache_ttl: 缓存生存时间（秒），0 表示禁用缓存
        """
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._logger = get_logger()
        self._cache = RuleCache(ttl_seconds=cache_ttl) if cache_ttl > 0 else None

        self._init_database()
        self._logger.info("RuleRepository初始化完成", "Repository")

    def _init_database(self) -> None:
        """初始化数据库表结构"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()

            # 检查是否需要迁移
            needs_migration = self._check_needs_migration(cursor)

            # 执行迁移或创建表
            if needs_migration:
                self._migrate_database(conn)
            else:
                conn.execute(self._CREATE_TABLE_SQL)

            # 创建索引
            for index_sql in self._INDEXES:
                conn.execute(index_sql)

            conn.commit()

    def _check_needs_migration(self, cursor: sqlite3.Cursor) -> bool:
        """检查数据库是否需要迁移

        Args:
            cursor: 数据库游标

        Returns:
            是否需要迁移
        """
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='rules'"
        )
        table_exists = cursor.fetchone() is not None

        if not table_exists:
            return False

        cursor.execute("PRAGMA table_info(rules)")
        columns = [row[1] for row in cursor.fetchall()]
        return "is_system" not in columns

    def _migrate_database(self, conn: sqlite3.Connection) -> None:
        """迁移数据库到新版本

        Args:
            conn: 数据库连接
        """
        self._logger.info("检测到旧版本数据库，添加 is_system 字段", "Repository")
        conn.execute("ALTER TABLE rules ADD COLUMN is_system INTEGER DEFAULT 0")

    def _serialize_rule(self, rule: Rule, timestamp: str) -> Tuple:
        """序列化规则为数据库元组

        Args:
            rule: 规则对象
            timestamp: 时间戳

        Returns:
            (name, description, category, severity, enabled, is_system,
             conditions_json, actions_json, created_at, updated_at)
        """
        return (
            rule.name,
            rule.description,
            rule.category,
            rule.severity.name,
            1 if rule.enabled else 0,
            1 if rule.is_system else 0,
            json.dumps([c.to_dict() for c in rule.conditions], ensure_ascii=False),
            json.dumps([a.to_dict() for a in rule.actions], ensure_ascii=False),
            rule.created_at or timestamp,
            timestamp
        )

    def load_rules(self, enabled_only: bool = False) -> List[Rule]:
        """加载规则

        Args:
            enabled_only: 是否只加载启用的规则

        Returns:
            规则列表
        """
        # 尝试从缓存获取（仅当 enabled_only=False 时）
        if not enabled_only and self._cache:
            cached_rules = self._cache.get()
            if cached_rules is not None:
                self._logger.debug(f"从缓存加载 {len(cached_rules)} 条规则", "Repository")
                return cached_rules

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()

                sql = "SELECT * FROM rules"
                if enabled_only:
                    sql += " WHERE enabled = 1"
                sql += " ORDER BY category, name"

                cursor.execute(sql)
                rows = cursor.fetchall()

                rules = [self._row_to_rule(row) for row in rows if self._row_to_rule(row) is not None]

                self._logger.info(f"加载 {len(rules)} 条规则", "Repository")

                # 更新缓存（仅当 enabled_only=False 时）
                if not enabled_only and self._cache:
                    self._cache.set(rules)

                return rules

        except Exception as e:
            self._logger.error(f"加载规则失败: {e}", "Repository", exc=e)
            return []

    def save_rule(self, rule: Rule) -> bool:
        """保存规则

        Args:
            rule: 规则对象

        Returns:
            是否保存成功
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                now = datetime.now().isoformat()
                data = self._serialize_rule(rule, now)

                cursor.execute("""
                    INSERT OR REPLACE INTO rules
                    (name, description, category, severity, enabled, is_system,
                     conditions, actions, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, data)

                conn.commit()
                self._logger.info(f"保存规则: {rule.name}", "Repository")

                # 使缓存失效
                if self._cache:
                    self._cache.invalidate()

                return True

        except Exception as e:
            self._logger.error(f"保存规则失败: {e}", "Repository", exc=e)
            return False

    def delete_rule(self, rule_name: str) -> bool:
        """删除规则

        Args:
            rule_name: 规则名称

        Returns:
            是否删除成功
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM rules WHERE name = ?", (rule_name,))
                conn.commit()

                if cursor.rowcount > 0:
                    self._logger.info(f"删除规则: {rule_name}", "Repository")

                    # 使缓存失效
                    if self._cache:
                        self._cache.invalidate()

                    return True
                return False

        except Exception as e:
            self._logger.error(f"删除规则失败: {e}", "Repository", exc=e)
            return False

    def get_rule(self, rule_name: str) -> Optional[Rule]:
        """获取单个规则

        Args:
            rule_name: 规则名称

        Returns:
            规则对象或None
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM rules WHERE name = ?", (rule_name,))
                row = cursor.fetchone()

                return self._row_to_rule(row) if row else None

        except Exception as e:
            self._logger.error(f"获取规则失败: {e}", "Repository", exc=e)
            return None

    def toggle_rule(self, rule_name: str, enabled: bool) -> bool:
        """切换规则启用状态

        Args:
            rule_name: 规则名称
            enabled: 是否启用

        Returns:
            是否更新成功
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE rules SET enabled = ? WHERE name = ?",
                    (1 if enabled else 0, rule_name)
                )
                conn.commit()

                if cursor.rowcount > 0:
                    self._logger.info(
                        f"规则状态变更: {rule_name} -> {enabled}",
                        "Repository"
                    )

                    # 使缓存失效
                    if self._cache:
                        self._cache.invalidate()

                    return True
                return False

        except Exception as e:
            self._logger.error(f"切换规则状态失败: {e}", "Repository", exc=e)
            return False

    def _row_to_rule(self, row: sqlite3.Row) -> Optional[Rule]:
        """将数据库行转换为Rule对象

        Args:
            row: 数据库行

        Returns:
            Rule对象或None
        """
        try:
            conditions_data = json.loads(row["conditions"])
            actions_data = json.loads(row["actions"])

            conditions = [Condition.from_dict(c) for c in conditions_data]
            actions = [Action.from_dict(a) for a in actions_data]

            # 兼容旧数据库：如果 is_system 字段不存在则默认为 False
            is_system = bool(row["is_system"]) if "is_system" in row.keys() else False

            return Rule(
                name=row["name"],
                description=row["description"] or "",
                conditions=conditions,
                severity=Severity[row["severity"]],
                actions=actions,
                enabled=bool(row["enabled"]),
                category=row["category"] or "自定义",
                is_system=is_system,
                created_at=row["created_at"],
                updated_at=row["updated_at"]
            )

        except Exception as e:
            self._logger.error(f"转换规则失败: {e}", "Repository")
            return None

    def get_rules_by_category(self, category: str) -> List[Rule]:
        """按分类获取规则

        Args:
            category: 分类名称

        Returns:
            规则列表
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT * FROM rules WHERE category = ? ORDER BY name",
                    (category,)
                )
                rows = cursor.fetchall()

                return [self._row_to_rule(row) for row in rows if self._row_to_rule(row) is not None]

        except Exception as e:
            self._logger.error(f"按分类获取规则失败: {e}", "Repository", exc=e)
            return []

    def get_all_categories(self) -> List[str]:
        """获取所有规则分类

        Returns:
            分类列表
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT DISTINCT category FROM rules
                    WHERE category IS NOT NULL AND category != ''
                    ORDER BY category
                """)
                return [row[0] for row in cursor.fetchall()]

        except Exception as e:
            self._logger.error(f"获取分类失败: {e}", "Repository", exc=e)
            return []

    def get_system_rules(self) -> List[str]:
        """获取所有系统规则的名称列表

        Returns:
            系统规则名称列表
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT name FROM rules WHERE is_system = 1")
                return [row[0] for row in cursor.fetchall()]

        except Exception as e:
            self._logger.error(f"获取系统规则失败: {e}", "Repository", exc=e)
            return []

    def restore_default_rules(self, default_rules: List[Rule]) -> int:
        """恢复默认的系统规则

        删除现有的系统规则，然后重新添加默认规则。

        Args:
            default_rules: 默认规则列表

        Returns:
            恢复的规则数量
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                # 删除所有系统规则
                cursor.execute("DELETE FROM rules WHERE is_system = 1")
                deleted_count = cursor.rowcount

                # 添加默认规则
                count = self._insert_rules(cursor, default_rules)

                conn.commit()
                self._logger.info(
                    f"恢复系统规则: 删除 {deleted_count} 条, 添加 {count} 条",
                    "Repository"
                )
                return count

        except Exception as e:
            self._logger.error(f"恢复默认规则失败: {e}", "Repository", exc=e)
            return 0

    def _insert_rules(self, cursor: sqlite3.Cursor, rules: List[Rule]) -> int:
        """批量插入规则到数据库

        Args:
            cursor: 数据库游标
            rules: 规则列表

        Returns:
            成功插入的规则数量
        """
        now = datetime.now().isoformat()
        count = 0

        for rule in rules:
            try:
                data = self._serialize_rule(rule, now)
                cursor.execute("""
                    INSERT OR REPLACE INTO rules
                    (name, description, category, severity, enabled, is_system,
                     conditions, actions, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, data)
                count += 1
            except Exception as e:
                self._logger.warning(f"保存默认规则 {rule.name} 失败: {e}", "Repository")

        return count

    def import_rules(self, rules: List[Rule], overwrite: bool = False) -> int:
        """批量导入规则

        Args:
            rules: 规则列表
            overwrite: 是否覆盖已存在的规则

        Returns:
            导入的规则数量
        """
        count = 0
        for rule in rules:
            existing = self.get_rule(rule.name)
            if existing is None or overwrite:
                if self.save_rule(rule):
                    count += 1

        self._logger.info(f"批量导入 {count}/{len(rules)} 条规则", "Repository")
        return count
