"""
操作日志增强框架

记录所有用户操作，包含窗口配置快照，支持AI解析和操作复现。
对应 design.md 11.1-11.2节
"""

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional
import threading

from PyQt5.QtCore import QObject
from PyQt5.QtWidgets import QWidget, QMainWindow, QDialog, QTabWidget, QSplitter


class OperationType(str, Enum):
    """操作类型枚举"""

    WINDOW_OPEN = "WINDOW_OPEN"
    WINDOW_CLOSE = "WINDOW_CLOSE"
    WINDOW_RESIZE = "WINDOW_RESIZE"
    TAB_CHANGE = "TAB_CHANGE"
    FILTER_CHANGE = "FILTER_CHANGE"
    BUTTON_CLICK = "BUTTON_CLICK"
    MENU_ACTION = "MENU_ACTION"
    CONFIG_CHANGE = "CONFIG_CHANGE"
    ERROR_OCCURRED = "ERROR_OCCURRED"


@dataclass
class OperationLogEntry:
    """操作日志条目数据类"""

    timestamp: str
    level: str
    window: str
    action: str
    details: Dict[str, Any] = field(default_factory=dict)
    ui_state: Dict[str, Any] = field(default_factory=dict)
    result: str = "success"
    duration_ms: int = 0

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "OperationLogEntry":
        """从字典创建实例"""
        return cls(**data)

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return asdict(self)


class OperationLogger(QObject):
    """
    操作日志记录器

    记录所有用户操作，包含窗口配置快照。

    使用 JSONL 格式（每行一个 JSON 对象），性能优异且便于 AI 解析。
    日志文件位置: logs/operation/YYYY-MM-DD.jsonl
    """

    def __init__(self, log_dir: Optional[Path] = None):
        """
        初始化操作日志记录器

        Args:
            log_dir: 日志存储目录，默认为 logs/operation/
        """
        super().__init__()
        self._log_dir = log_dir or Path("logs/operation")

        # 确保日志目录存在
        try:
            self._log_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            # 如果创建失败，回退到当前目录下的logs
            self._log_dir = Path("logs/operation")
            self._log_dir.mkdir(parents=True, exist_ok=True)

        self._lock = threading.Lock()
        self._operation_count = 0

    def _get_log_file(self) -> Path:
        """获取今日日志文件路径（JSONL格式）"""
        today = datetime.now().strftime("%Y-%m-%d")
        return self._log_dir / f"{today}.jsonl"

    def _append_entry(self, entry: OperationLogEntry) -> None:
        """追加日志条目到JSONL文件（每行一个JSON对象）"""
        log_file = self._get_log_file()
        entry_dict = entry.to_dict()
        try:
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry_dict, ensure_ascii=False) + "\n")
        except (IOError, OSError):
            pass  # 写入失败时静默处理，避免影响主程序

    def log(self, entry: OperationLogEntry) -> None:
        """
        记录操作日志

        Args:
            entry: 操作日志条目
        """
        with self._lock:
            self._append_entry(entry)
            self._operation_count += 1

    def log_window_open(
        self,
        window_name: str,
        ui_state: Dict[str, Any],
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        """
        记录窗口打开

        Args:
            window_name: 窗口名称
            ui_state: 窗口配置快照
            details: 额外详情
        """
        entry = OperationLogEntry(
            timestamp=datetime.now().isoformat(),
            level="info",
            window=window_name,
            action=OperationType.WINDOW_OPEN,
            details=details or {},
            ui_state=ui_state,
            result="success",
        )
        self.log(entry)

    def log_window_close(
        self,
        window_name: str,
        ui_state: Dict[str, Any],
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        """
        记录窗口关闭

        Args:
            window_name: 窗口名称
            ui_state: 窗口配置快照
            details: 额外详情
        """
        entry = OperationLogEntry(
            timestamp=datetime.now().isoformat(),
            level="info",
            window=window_name,
            action=OperationType.WINDOW_CLOSE,
            details=details or {},
            ui_state=ui_state,
            result="success",
        )
        self.log(entry)

    def log_action(
        self,
        window_name: str,
        action: OperationType,
        details: Dict[str, Any],
        ui_state: Dict[str, Any],
        result: str = "success",
        duration_ms: int = 0,
    ) -> None:
        """
        记录用户操作

        Args:
            window_name: 窗口名称
            action: 操作类型
            details: 操作详情
            ui_state: 窗口配置快照
            result: 操作结果
            duration_ms: 操作耗时
        """
        level = "error" if result == "error" else "info"
        entry = OperationLogEntry(
            timestamp=datetime.now().isoformat(),
            level=level,
            window=window_name,
            action=action,
            details=details,
            ui_state=ui_state,
            result=result,
            duration_ms=duration_ms,
        )
        self.log(entry)

    def log_error(
        self,
        window_name: str,
        error: str,
        context: Dict[str, Any],
    ) -> None:
        """
        记录错误

        Args:
            window_name: 窗口名称
            error: 错误信息
            context: 错误上下文
        """
        entry = OperationLogEntry(
            timestamp=datetime.now().isoformat(),
            level="error",
            window=window_name,
            action=OperationType.ERROR_OCCURRED,
            details={"error": error, "context": context},
            result="error",
        )
        self.log(entry)

    def get_ui_snapshot(self, widget: QWidget) -> Dict[str, Any]:
        """
        获取窗口配置快照

        Args:
            widget: Qt窗口组件

        Returns:
            窗口配置快照字典
        """
        snapshot: Dict[str, Any] = {}

        # 窗口名称
        snapshot["object_name"] = widget.objectName() or widget.__class__.__name__

        # 窗口几何信息
        geometry = widget.geometry()
        snapshot["geometry"] = {
            "x": geometry.x(),
            "y": geometry.y(),
            "width": geometry.width(),
            "height": geometry.height(),
        }

        # 窗口可见性
        snapshot["visible"] = widget.isVisible()

        # 窗口状态
        if isinstance(widget, QMainWindow):
            snapshot["window_state"] = {
                "is_maximized": widget.isMaximized(),
                "is_fullscreen": widget.isFullScreen(),
                "is_minimized": widget.isMinimized(),
            }

        # 主窗口特有状态
        if isinstance(widget, QMainWindow):
            snapshot["dock_widgets"] = {}
            for dock_name in ["DEBUG_DOCK", "ALERT_DOCK"]:
                dock = widget.findChild(QWidget, dock_name)
                if dock:
                    snapshot["dock_widgets"][dock_name] = dock.isVisible()

        # TabWidget状态
        tab_widgets = widget.findChildren(QTabWidget)
        if tab_widgets:
            snapshot["tabs"] = {}
            for tab in tab_widgets:
                tab_name = tab.objectName() or f"tab_{id(tab)}"
                snapshot["tabs"][tab_name] = {
                    "current_index": tab.currentIndex(),
                    "count": tab.count(),
                }

        # Splitter状态
        splitters = widget.findChildren(QSplitter)
        if splitters:
            snapshot["splitters"] = {}
            for splitter in splitters:
                splitter_name = splitter.objectName() or f"splitter_{id(splitter)}"
                snapshot["splitters"][splitter_name] = splitter.sizes()

        return snapshot

    @property
    def operation_count(self) -> int:
        """返回已记录的操作数量"""
        return self._operation_count

    def get_today_logs(self) -> List[OperationLogEntry]:
        """
        获取今日所有操作日志

        Returns:
            操作日志列表
        """
        log_file = self._get_log_file()
        if not log_file.exists():
            return []

        entries = []
        try:
            with open(log_file, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            data = json.loads(line)
                            entries.append(OperationLogEntry.from_dict(data))
                        except (json.JSONDecodeError, TypeError):
                            continue  # 跳过无效行
        except (IOError, OSError):
            pass
        return entries
