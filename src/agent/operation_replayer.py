"""
操作复现功能

从操作日志复现用户操作，支持模拟执行和实际回放。
对应 design.md 12.1-12.2节
"""

import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Callable

from PyQt5.QtCore import QObject, pyqtSignal
from PyQt5.QtWidgets import QApplication, QWidget, QMainWindow, QDialog


class ReplayMode(str, Enum):
    """回放模式枚举"""

    DRY_RUN = "dry_run"  # 仅模拟，不实际执行
    REPLAY = "replay"    # 实际执行操作
    VALIDATE = "validate"  # 仅验证可行性


@dataclass
class ReplayResult:
    """回放结果数据类"""

    total_operations: int = 0
    succeeded: int = 0
    failed: int = 0
    skipped: int = 0
    errors: List[str] = field(default_factory=list)
    start_time: str = ""
    end_time: str = ""
    duration_ms: int = 0

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "total_operations": self.total_operations,
            "succeeded": self.succeeded,
            "failed": self.failed,
            "skipped": self.skipped,
            "errors": self.errors,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration_ms": self.duration_ms,
        }


@dataclass
class ReplayOperation:
    """回放操作数据类"""

    timestamp: str
    level: str
    window: str
    action: str
    details: Dict[str, Any] = field(default_factory=dict)
    ui_state: Dict[str, Any] = field(default_factory=dict)
    result: str = "success"
    duration_ms: int = 0
    line_number: int = 0  # 日志文件行号，用于错误报告

    @classmethod
    def from_dict(cls, data: Dict[str, Any], line_number: int = 0) -> "ReplayOperation":
        """从字典创建实例"""
        return cls(
            timestamp=data.get("timestamp", ""),
            level=data.get("level", "info"),
            window=data.get("window", ""),
            action=data.get("action", ""),
            details=data.get("details", {}),
            ui_state=data.get("ui_state", {}),
            result=data.get("result", "success"),
            duration_ms=data.get("duration_ms", 0),
            line_number=line_number,
        )


class OperationReplayer(QObject):
    """
    操作回放器

    从操作日志文件加载操作记录，支持模拟执行和实际回放。
    提供 dry-run 模式用于验证操作可行性。
    """

    # 信号
    progress_updated = pyqtSignal(int, int)  # (current, total)
    operation_started = pyqtSignal(str)  # operation description
    operation_completed = pyqtSignal(str, bool)  # operation description, success
    replay_finished = pyqtSignal(object)  # ReplayResult

    def __init__(self, log_file: Path, parent: Optional[QObject] = None):
        """
        初始化操作回放器

        Args:
            log_file: 操作日志文件路径 (.jsonl)
            parent: 父对象
        """
        super().__init__(parent)
        self._log_file = Path(log_file)
        self._operations: List[ReplayOperation] = []
        self._widget_finder: Optional[Callable[[str], Optional[QWidget]]] = None
        self._action_handlers: Dict[str, Callable] = {}

        # 注册默认动作处理器
        self._register_default_handlers()

    def _register_default_handlers(self) -> None:
        """注册默认的动作处理器"""
        self._action_handlers = {
            "WINDOW_OPEN": self._handle_window_open,
            "WINDOW_CLOSE": self._handle_window_close,
            "WINDOW_RESIZE": self._handle_window_resize,
            "TAB_CHANGE": self._handle_tab_change,
            "FILTER_CHANGE": self._handle_filter_change,
            "BUTTON_CLICK": self._handle_button_click,
            "MENU_ACTION": self._handle_menu_action,
            "CONFIG_CHANGE": self._handle_config_change,
            "ERROR_OCCURRED": self._handle_error,
        }

    def set_widget_finder(self, finder: Callable[[str], Optional[QWidget]]) -> None:
        """
        设置控件查找器

        Args:
            finder: 根据窗口名称查找控件的可调用对象
        """
        self._widget_finder = finder

    def register_handler(self, action: str, handler: Callable) -> None:
        """
        注册自定义动作处理器

        Args:
            action: 动作类型
            handler: 处理器函数
        """
        self._action_handlers[action] = handler

    def _load_operations(self) -> None:
        """加载操作日志文件"""
        self._operations.clear()

        if not self._log_file.exists():
            raise FileNotFoundError(f"日志文件不存在: {self._log_file}")

        try:
            with open(self._log_file, "r", encoding="utf-8") as f:
                for line_num, line in enumerate(f, 1):
                    line = line.strip()
                    if line:
                        try:
                            data = json.loads(line)
                            op = ReplayOperation.from_dict(data, line_num)
                            self._operations.append(op)
                        except (json.JSONDecodeError, TypeError, KeyError) as e:
                            # 跳过无效行，但记录错误
                            self._operations.append(
                                ReplayOperation(
                                    timestamp=datetime.now().isoformat(),
                                    level="error",
                                    window="SYSTEM",
                                    action="PARSE_ERROR",
                                    details={"error": str(e), "line": line},
                                    line_number=line_num,
                                )
                            )
        except (IOError, OSError) as e:
            raise IOError(f"读取日志文件失败: {e}")

    def validate_operation(self, operation: ReplayOperation) -> bool:
        """
        验证单个操作是否可行

        Args:
            operation: 要验证的操作

        Returns:
            是否可以执行
        """
        # 基本验证
        if not operation.window:
            return False

        if not operation.action:
            return False

        # 检查是否有对应的处理器
        if operation.action not in self._action_handlers:
            return False

        # 对于需要实际控件的操作，在模拟模式下不需要 widget_finder
        # 只需要验证操作格式是否正确（有窗口名和动作类型）
        if operation.action in ["TAB_CHANGE", "FILTER_CHANGE", "BUTTON_CLICK"]:
            # 在 dry_run 模式下，只要有处理器就认为可行
            # 不需要检查 widget_finder（可能用于模拟分析）
            return True

        return True

    def _execute_operation(
        self, operation: ReplayOperation, mode: ReplayMode
    ) -> bool:
        """
        执行单个操作

        Args:
            operation: 要执行的操作
            mode: 回放模式

        Returns:
            是否执行成功
        """
        # DRY_RUN 模式：仅验证，不实际执行
        if mode == ReplayMode.DRY_RUN:
            return self.validate_operation(operation)

        # VALIDATE 模式：详细验证
        if mode == ReplayMode.VALIDATE:
            is_valid = self.validate_operation(operation)
            # 可以添加更多验证逻辑
            return is_valid

        # REPLAY 模式：实际执行
        handler = self._action_handlers.get(operation.action)
        if handler is None:
            return False

        try:
            handler(operation, mode)
            return True
        except Exception:
            return False

    def replay(self, mode: ReplayMode = ReplayMode.DRY_RUN) -> ReplayResult:
        """
        执行回放

        Args:
            mode: 回放模式

        Returns:
            回放结果
        """
        # 加载操作
        self._load_operations()

        start_time = datetime.now()
        result = ReplayResult(
            total_operations=len(self._operations),
            start_time=start_time.isoformat(),
        )

        for idx, op in enumerate(self._operations):
            self.progress_updated.emit(idx + 1, len(self._operations))

            # 跳过解析错误
            if op.action == "PARSE_ERROR":
                result.skipped += 1
                result.errors.append(
                    f"第 {op.line_number} 行: 解析错误 - {op.details.get('error', 'Unknown')}"
                )
                continue

            desc = f"{op.window}:{op.action}"
            self.operation_started.emit(desc)

            try:
                success = self._execute_operation(op, mode)
                if success:
                    result.succeeded += 1
                else:
                    result.failed += 1
                    result.errors.append(
                        f"第 {op.line_number} 行: 执行失败 - {desc}"
                    )

                self.operation_completed.emit(desc, success)
            except Exception as e:
                result.failed += 1
                result.errors.append(
                    f"第 {op.line_number} 行: 执行异常 - {desc} - {str(e)}"
                )
                self.operation_completed.emit(desc, False)

        end_time = datetime.now()
        result.end_time = end_time.isoformat()
        result.duration_ms = int((end_time - start_time).total_seconds() * 1000)

        self.replay_finished.emit(result)
        return result

    def get_statistics(self) -> Dict[str, Any]:
        """
        获取操作统计信息

        Returns:
            统计信息字典
        """
        if not self._operations:
            self._load_operations()

        stats = {
            "total": len(self._operations),
            "by_window": {},
            "by_action": {},
            "by_level": {},
            "errors": 0,
        }

        for op in self._operations:
            # 按窗口统计
            if op.window not in stats["by_window"]:
                stats["by_window"][op.window] = 0
            stats["by_window"][op.window] += 1

            # 按动作统计
            if op.action not in stats["by_action"]:
                stats["by_action"][op.action] = 0
            stats["by_action"][op.action] += 1

            # 按级别统计
            if op.level not in stats["by_level"]:
                stats["by_level"][op.level] = 0
            stats["by_level"][op.level] += 1

            # 错误统计
            if op.result == "error" or op.level == "error":
                stats["errors"] += 1

        return stats

    # ==================== 默认动作处理器 ====================

    def _handle_window_open(
        self, operation: ReplayOperation, mode: ReplayMode
    ) -> None:
        """处理窗口打开操作"""
        if mode == ReplayMode.DRY_RUN:
            return
        # 实际实现需要根据具体窗口类型处理
        # 这里提供框架，具体实现由应用程序提供

    def _handle_window_close(
        self, operation: ReplayOperation, mode: ReplayMode
    ) -> None:
        """处理窗口关闭操作"""
        if mode == ReplayMode.DRY_RUN:
            return

    def _handle_window_resize(
        self, operation: ReplayOperation, mode: ReplayMode
    ) -> None:
        """处理窗口调整大小操作"""
        if mode == ReplayMode.DRY_RUN:
            return
        # 从 ui_state 获取几何信息
        geometry = operation.ui_state.get("geometry", {})
        if geometry and self._widget_finder:
            widget = self._widget_finder(operation.window)
            if widget:
                x, y, w, h = geometry.get("x", 0), geometry.get("y", 0), \
                             geometry.get("width", 800), geometry.get("height", 600)
                widget.setGeometry(x, y, w, h)

    def _handle_tab_change(
        self, operation: ReplayOperation, mode: ReplayMode
    ) -> None:
        """处理标签页切换操作"""
        if mode == ReplayMode.DRY_RUN:
            return
        # 从 details 获取目标标签页索引
        tab_index = operation.details.get("tab_index")
        if tab_index is not None and self._widget_finder:
            widget = self._widget_finder(operation.window)
            if widget:
                tab_widgets = widget.findChildren(QWidget)
                # 查找并切换标签页

    def _handle_filter_change(
        self, operation: ReplayOperation, mode: ReplayMode
    ) -> None:
        """处理筛选条件变更操作"""
        if mode == ReplayMode.DRY_RUN:
            return
        # 从 details 获取筛选条件

    def _handle_button_click(
        self, operation: ReplayOperation, mode: ReplayMode
    ) -> None:
        """处理按钮点击操作"""
        if mode == ReplayMode.DRY_RUN:
            return
        # 从 details 获取按钮信息

    def _handle_menu_action(
        self, operation: ReplayOperation, mode: ReplayMode
    ) -> None:
        """处理菜单操作"""
        if mode == ReplayMode.DRY_RUN:
            return
        # 从 details 获取菜单动作

    def _handle_config_change(
        self, operation: ReplayOperation, mode: ReplayMode
    ) -> None:
        """处理配置变更操作"""
        if mode == ReplayMode.DRY_RUN:
            return
        # 从 details 获取配置变更

    def _handle_error(
        self, operation: ReplayOperation, mode: ReplayMode
    ) -> None:
        """处理错误操作（仅记录）"""
        # 错误操作不需要执行，仅用于记录
        pass


def create_replayer_from_log(
    log_file: Path, widget_finder: Optional[Callable] = None
) -> OperationReplayer:
    """
    从日志文件创建回放器的便捷函数

    Args:
        log_file: 日志文件路径
        widget_finder: 控件查找器函数

    Returns:
        OperationReplayer 实例
    """
    replayer = OperationReplayer(log_file)
    if widget_finder:
        replayer.set_widget_finder(widget_finder)
    return replayer


def analyze_log_file(log_file: Path) -> Dict[str, Any]:
    """
    分析操作日志文件，返回统计信息

    Args:
        log_file: 日志文件路径

    Returns:
        统计信息字典
    """
    replayer = OperationReplayer(log_file)
    return replayer.get_statistics()
