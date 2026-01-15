# -*- coding: utf-8 -*-
"""备份恢复对话框模块

实现PyQt5备份恢复对话框，支持数据备份和恢复操作。
"""

from pathlib import Path
from datetime import datetime

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout,
    QWidget, QLabel, QPushButton, QListWidget,
    QMessageBox, QProgressDialog, QFileDialog
)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont

from ..backup.manager import BackupManager
from ..agent.app_logger import get_logger
from .stateful_dialog import StatefulDialog


class BackupRestoreDialog(StatefulDialog):
    """备份恢复对话框

    管理数据备份和恢复操作。
    """

    def __init__(self, backup_manager: BackupManager, parent=None):
        """初始化备份恢复对话框

        Args:
            backup_manager: 备份管理器
            parent: 父组件
        """
        super().__init__("backup_restore_dialog", parent)

        self._backup_manager = backup_manager
        self._logger = get_logger()

        self._setup_ui()
        self._load_backups()

        self._logger.debug("备份恢复对话框已初始化", "BackupRestoreDialog")

    def _setup_ui(self):
        """设置UI"""
        self.setWindowTitle("备份与恢复")
        self.setMinimumSize(600, 400)

        layout = QVBoxLayout(self)

        # 操作区域
        action_layout = QHBoxLayout()

        create_button = QPushButton("创建备份")
        create_button.clicked.connect(self._create_backup)
        action_layout.addWidget(create_button)

        action_layout.addStretch()

        refresh_button = QPushButton("刷新列表")
        refresh_button.clicked.connect(self._load_backups)
        action_layout.addWidget(refresh_button)

        layout.addLayout(action_layout)

        # 备份列表
        list_label = QLabel("现有备份:")
        layout.addWidget(list_label)

        self._backup_list = QListWidget()
        self._backup_list.setSelectionMode(QListWidget.SingleSelection)
        layout.addWidget(self._backup_list)

        # 恢复操作
        restore_layout = QHBoxLayout()

        restore_button = QPushButton("恢复选中备份")
        restore_button.clicked.connect(self._restore_backup)
        restore_layout.addWidget(restore_button)

        delete_button = QPushButton("删除选中备份")
        delete_button.clicked.connect(self._delete_backup)
        restore_layout.addWidget(delete_button)

        restore_layout.addStretch()

        open_button = QPushButton("打开备份目录")
        open_button.clicked.connect(self._open_backup_dir)
        restore_layout.addWidget(open_button)

        layout.addLayout(restore_layout)

        # 状态栏
        status_layout = QHBoxLayout()
        self._status_label = QLabel("请选择操作")
        status_layout.addStretch()
        status_layout.addWidget(self._status_label)
        layout.addLayout(status_layout)

        # 关闭按钮
        close_layout = QHBoxLayout()
        close_layout.addStretch()

        close_button = QPushButton("关闭")
        close_button.clicked.connect(self.accept)
        close_layout.addWidget(close_button)

        layout.addLayout(close_layout)

    def _load_backups(self):
        """加载备份列表"""
        self._backup_list.clear()

        backup_dir = self._backup_manager.backup_dir
        if not backup_dir.exists():
            self._status_label.setText("备份目录不存在")
            return

        # 获取所有备份目录
        backups = []
        for item in backup_dir.iterdir():
            if item.is_dir() and not item.name.startswith('.'):
                backups.append((item.stat().st_mtime, item))

        # 按时间排序（最新的在前）
        backups.sort(reverse=True)

        for mtime, backup_path in backups:
            time_str = datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")
            size = self._get_dir_size(backup_path)
            self._backup_list.addItem(f"{time_str} - {backup_path.name} ({size})")

        if backups:
            self._status_label.setText(f"找到 {len(backups)} 个备份")
        else:
            self._status_label.setText("没有找到备份")

    def _get_dir_size(self, path: Path) -> str:
        """获取目录大小

        Args:
            path: 目录路径

        Returns:
            格式化的大小字符串
        """
        try:
            total = sum(f.stat().st_size for f in path.glob('**/*') if f.is_file())
            for unit in ['B', 'KB', 'MB', 'GB']:
                if total < 1024:
                    return f"{total:.1f} {unit}"
                total /= 1024
            return f"{total:.1f} TB"
        except Exception:
            return "未知"

    def _create_backup(self):
        """创建备份"""
        self._status_label.setText("正在创建备份...")

        try:
            backup_path = self._backup_manager.create_backup()
            self._status_label.setText(f"备份创建成功: {backup_path.name}")
            self._load_backups()
            self._logger.info(f"已创建备份: {backup_path}", "BackupRestoreDialog")

            QMessageBox.information(
                self, "成功",
                f"备份已创建:\n{backup_path}"
            )

        except Exception as e:
            self._logger.error(f"创建备份失败: {e}", "BackupRestoreDialog", exc=e)
            self._status_label.setText(f"备份失败: {e}")
            QMessageBox.critical(self, "错误", f"创建备份失败:\n{e}")

    def _restore_backup(self):
        """恢复选中的备份"""
        row = self._backup_list.currentRow()
        if row < 0:
            QMessageBox.warning(self, "提示", "请选择要恢复的备份")
            return

        # 从列表项中提取备份名称
        item_text = self._backup_list.currentItem().text()
        backup_name = item_text.split(" - ")[1].split(" (")[0]

        reply = QMessageBox.question(
            self, "确认恢复",
            f"确定要恢复备份 '{backup_name}' 吗？\n\n"
            f"这将覆盖当前数据，建议先创建当前数据的备份。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            self._status_label.setText("正在恢复备份...")

            try:
                backup_path = self._backup_manager.backup_dir / backup_name
                self._backup_manager.restore_backup(backup_path)

                self._status_label.setText(f"恢复成功: {backup_name}")
                self._logger.info(f"已恢复备份: {backup_path}", "BackupRestoreDialog")

                QMessageBox.information(
                    self, "成功",
                    f"备份已恢复，建议重启程序以应用更改。\n\n"
                    f"恢复的备份: {backup_name}"
                )

            except Exception as e:
                self._logger.error(f"恢复备份失败: {e}", "BackupRestoreDialog", exc=e)
                self._status_label.setText(f"恢复失败: {e}")
                QMessageBox.critical(self, "错误", f"恢复备份失败:\n{e}")

    def _delete_backup(self):
        """删除选中的备份"""
        row = self._backup_list.currentRow()
        if row < 0:
            QMessageBox.warning(self, "提示", "请选择要删除的备份")
            return

        # 从列表项中提取备份名称
        item_text = self._backup_list.currentItem().text()
        backup_name = item_text.split(" - ")[1].split(" (")[0]

        reply = QMessageBox.question(
            self, "确认删除",
            f"确定要删除备份 '{backup_name}' 吗？\n\n"
            f"此操作不可撤销！",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            try:
                backup_path = self._backup_manager.backup_dir / backup_name

                # 删除备份目录
                import shutil
                shutil.rmtree(backup_path)

                self._load_backups()
                self._status_label.setText(f"已删除: {backup_name}")
                self._logger.info(f"已删除备份: {backup_path}", "BackupRestoreDialog")

            except Exception as e:
                self._logger.error(f"删除备份失败: {e}", "BackupRestoreDialog", exc=e)
                self._status_label.setText(f"删除失败: {e}")
                QMessageBox.critical(self, "错误", f"删除备份失败:\n{e}")

    def _open_backup_dir(self):
        """打开备份目录"""
        backup_dir = self._backup_manager.backup_dir
        if backup_dir.exists():
            import os
            import subprocess
            try:
                # Windows使用explorer打开
                if os.name == 'nt':
                    subprocess.run(['explorer', str(backup_dir)])
                else:
                    # 其他平台使用默认文件管理器
                    import webbrowser
                    webbrowser.open(str(backup_dir))
            except Exception as e:
                self._logger.error(f"打开备份目录失败: {e}", "BackupRestoreDialog", exc=e)
                QMessageBox.information(
                    self, "备份目录",
                    f"备份目录位置:\n{backup_dir}\n\n请手动打开"
                )
        else:
            QMessageBox.information(
                self, "备份目录",
                f"备份目录不存在:\n{backup_dir}"
            )

    def _save_custom_state(self) -> None:
        """保存自定义状态（对话框大小）"""
        # 对话框几何信息由WindowStateManager自动保存
        pass

    def _apply_custom_state(self, custom_state: dict) -> None:
        """应用自定义状态（对话框大小）"""
        # 对话框几何信息由WindowStateManager自动恢复
        pass
