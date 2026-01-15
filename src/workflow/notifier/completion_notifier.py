# -*- coding: utf-8 -*-
"""工作流完成通知器

提供工作流完成时的对话框通知功能。
"""

from typing import Callable, Optional, Dict, Any
from PyQt5.QtWidgets import QMessageBox, QWidget
from PyQt5.QtCore import QObject, pyqtSignal


class CompletionNotifier(QObject):
    """工作流完成通知器

    当工作流（采集、发送、分析）完成时，显示完成通知对话框。
    用户点击确定后，调用回调函数（通常是 stop_monitoring）。

    典型用法:
        notifier = CompletionNotifier(parent=main_window)
        notifier.show_completion_dialog(
            total_batches=5,
            successful_batches=5,
            on_ok=main_window.stop_monitoring
        )
    """

    # 信号：用户点击了确定按钮
    ok_clicked = pyqtSignal()
    # 信号：对话框已关闭
    dialog_closed = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None):
        """初始化完成通知器

        Args:
            parent: 父窗口，通常为 MainWindow
        """
        super().__init__(parent)
        self._parent = parent
        self._last_result: Optional[Dict[str, Any]] = None

    def show_completion_dialog(
        self,
        total_batches: int,
        successful_batches: int,
        failed_batches: int = 0,
        on_ok: Optional[Callable[[], None]] = None,
        title: str = "分析完成",
    ) -> None:
        """显示完成通知对话框

        Args:
            total_batches: 总批次数
            successful_batches: 成功批次数
            failed_batches: 失败批次数（默认 0）
            on_ok: 点击确定时的回调函数
            title: 对话框标题
        """
        # 保存结果
        self._last_result = {
            "total_batches": total_batches,
            "successful_batches": successful_batches,
            "failed_batches": failed_batches,
        }

        # 构建消息内容
        message = self._build_message(
            total_batches, successful_batches, failed_batches
        )

        # 创建并显示对话框
        msg_box = QMessageBox(self._parent)
        msg_box.setWindowTitle(title)
        msg_box.setText(message)
        msg_box.setIcon(QMessageBox.Information)

        # 设置确定按钮
        ok_button = msg_box.addButton(QMessageBox.Ok)
        ok_button.setText("确定")

        # 连接按钮点击事件
        if on_ok:
            # 使用 lambda 捕获回调
            msg_box.buttonClicked.connect(
                lambda button: self._handle_button_click(button, on_ok)
            )
        else:
            msg_box.buttonClicked.connect(self._handle_button_click_no_callback)

        # 显示对话框
        msg_box.exec_()

        # 发射关闭信号
        self.dialog_closed.emit()

    def _build_message(
        self,
        total_batches: int,
        successful_batches: int,
        failed_batches: int,
    ) -> str:
        """构建对话框消息内容

        Args:
            total_batches: 总批次数
            successful_batches: 成功批次数
            failed_batches: 失败批次数

        Returns:
            格式化的消息字符串
        """
        message_parts = [
            "日志分析已完成！\n",
            f"总批次数: {total_batches}\n",
            f"成功批次: {successful_batches}",
        ]

        if failed_batches > 0:
            message_parts.append(f"  失败批次: {failed_batches}")

        # 计算成功率
        if total_batches > 0:
            success_rate = (successful_batches / total_batches) * 100
            message_parts.append(f"\n成功率: {success_rate:.1f}%")

        return "".join(message_parts)

    def _handle_button_click(
        self,
        button: object,
        callback: Callable[[], None],
    ) -> None:
        """处理按钮点击事件

        Args:
            button: 被点击的按钮
            callback: 回调函数
        """
        if button.text() == "确定":
            # 发射信号
            self.ok_clicked.emit()
            # 执行回调
            try:
                callback()
            except Exception as e:
                # 回调执行失败，记录错误但不中断
                self._show_error_dialog(f"执行停止操作失败: {e}")

    def _handle_button_click_no_callback(self, button: object) -> None:
        """处理按钮点击事件（无回调）

        Args:
            button: 被点击的按钮
        """
        if button.text() == "确定":
            self.ok_clicked.emit()

    def _show_error_dialog(self, message: str, title: str = "错误") -> None:
        """显示错误对话框

        Args:
            message: 错误消息
            title: 对话框标题
        """
        msg_box = QMessageBox(self._parent)
        msg_box.setWindowTitle(title)
        msg_box.setText(message)
        msg_box.setIcon(QMessageBox.Warning)
        msg_box.exec_()

    def get_last_result(self) -> Optional[Dict[str, Any]]:
        """获取上次完成通知的结果

        Returns:
            包含 total_batches, successful_batches, failed_batches 的字典，
            如果从未显示过通知则返回 None
        """
        return self._last_result

    def has_pending_notification(self) -> bool:
        """是否有待显示的通知

        Returns:
            True 如果有待显示的通知
        """
        return self._last_result is not None

    def clear_last_result(self) -> None:
        """清除上次的结果记录"""
        self._last_result = None
