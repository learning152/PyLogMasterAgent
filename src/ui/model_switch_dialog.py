# -*- coding: utf-8 -*-
"""模型切换对话框

提供快速切换 AI 模型的对话框界面。
"""

from typing import Optional, List
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QWidget, QLabel,
    QPushButton, QListWidget, QListWidgetItem, QGroupBox,
    QTextEdit, QProgressBar, QMessageBox, QCheckBox, QSplitter
)
from PyQt5.QtCore import Qt, pyqtSignal, QThread, QTimer, QSize
from PyQt5.QtGui import QFont, QIcon

from ..agent.app_logger import get_logger
from ..models.ai_model import AIModelConfig, ModelProvider
from ..ai.model_manager import get_model_manager, ConnectionTestResult
from .stateful_dialog import StatefulDialog
from .unified_state_manager import UnifiedStateManager


class ConnectionTestThread(QThread):
    """连接测试线程"""

    # 信号定义
    test_started = pyqtSignal(str)  # model_id
    test_finished = pyqtSignal(str, object)  # model_id, result
    test_progress = pyqtSignal(str, str)  # model_id, message

    def __init__(self, models: List[AIModelConfig], parent=None):
        """初始化测试线程

        Args:
            models: 要测试的模型列表
            parent: 父对象
        """
        super().__init__(parent)
        self._models = models
        self._manager = get_model_manager()
        self._is_running = True

    def run(self):
        """运行测试"""
        for model in self._models:
            if not self._is_running:
                break

            self.test_started.emit(model.model_id)
            self.test_progress.emit(model.model_id, "测试连接中...")

            try:
                result = self._manager.test_connection(
                    model=model,
                    timeout=min(model.timeout, 30)  # 限制最大测试时间为 30 秒
                )
                self.test_finished.emit(model.model_id, result)
            except Exception as e:
                self.test_progress.emit(model.model_id, f"测试失败: {e}")

    def stop(self):
        """停止测试"""
        self._is_running = False
        self.wait()


class ModelListWidget(QListWidget):
    """模型列表控件

    显示可用模型列表，支持状态图标。
    """

    # 信号定义
    model_selected = pyqtSignal(str)  # model_id

    def __init__(self, parent=None):
        """初始化模型列表

        Args:
            parent: 父对象
        """
        super().__init__(parent)
        self._logger = get_logger()
        self._model_items: dict[str, QListWidgetItem] = {}
        self._status_icons: dict[str, QIcon] = {}

        # 设置列表属性
        icon_height = self.fontMetrics().boundingRect("X").height()
        self.setIconSize(QSize(icon_height * 3, 20))
        self.setSpacing(2)

        # 连接信号
        self.itemClicked.connect(self._on_item_clicked)

    def load_models(self, models: List[AIModelConfig], active_model_id: Optional[str] = None):
        """加载模型列表

        Args:
            models: 模型配置列表
            active_model_id: 当前激活的模型 ID
        """
        self.clear()
        self._model_items.clear()

        for model in models:
            item = self._create_model_item(model, model.model_id == active_model_id)
            self.addItem(item)
            self._model_items[model.model_id] = item

        self._logger.debug(
            f"加载模型列表 | count={len(models)} | active={active_model_id}",
            "ModelListWidget"
        )

    def _create_model_item(self, model: AIModelConfig, is_active: bool) -> QListWidgetItem:
        """创建模型列表项

        Args:
            model: 模型配置
            is_active: 是否为激活模型

        Returns:
            列表项
        """
        provider_display = model.provider.display_name()
        status_text = " [当前]" if is_active else ""
        text = f"{model.name} ({provider_display}){status_text}"

        item = QListWidgetItem(text)
        item.setData(Qt.UserRole, model.model_id)

        # 设置字体
        if is_active:
            font = item.font()
            font.setBold(True)
            item.setFont(font)

        return item

    def set_model_status(self, model_id: str, status: str, message: str = ""):
        """设置模型状态

        Args:
            model_id: 模型 ID
            status: 状态 (success/failed/testing/timeout)
            message: 状态消息
        """
        item = self._model_items.get(model_id)
        if item is None:
            return

        # 更新文本
        text = item.text()
        # 移除旧的状态标记
        for prefix in [" [测试中]", " [已连接]", " [连接失败]", " [超时]"]:
            text = text.replace(prefix, "")

        status_map = {
            "testing": " [测试中]",
            "success": " [已连接]",
            "failed": " [连接失败]",
            "timeout": " [超时]",
        }
        text += status_map.get(status, "")
        item.setText(text)

    def get_selected_model_id(self) -> Optional[str]:
        """获取选中的模型 ID

        Returns:
            模型 ID，无选中时返回 None
        """
        item = self.currentItem()
        if item is None:
            return None
        return item.data(Qt.UserRole)

    def set_active_model(self, model_id: str):
        """设置激活模型

        Args:
            model_id: 模型 ID
        """
        # 清除旧的激活标记
        for item in self._model_items.values():
            text = item.text()
            if " [当前]" in text:
                text = text.replace(" [当前]", "")
                item.setText(text)
                font = item.font()
                font.setBold(False)
                item.setFont(font)

        # 设置新的激活标记
        item = self._model_items.get(model_id)
        if item:
            text = item.text() + " [当前]"
            item.setText(text)
            font = item.font()
            font.setBold(True)
            item.setFont(font)

    def _on_item_clicked(self, item: QListWidgetItem):
        """项目点击事件

        Args:
            item: 被点击的项目
        """
        model_id = item.data(Qt.UserRole)
        if model_id:
            self.model_selected.emit(model_id)


class ModelSwitchDialog(StatefulDialog):
    """模型切换对话框

    提供以下功能：
    - 显示所有可用模型列表
    - 选择并切换模型
    - 测试模型连接
    - 显示模型详情
    """

    # 信号定义
    model_changed = pyqtSignal(str)  # 新激活的 model_id

    def __init__(self, parent=None):
        """初始化模型切换对话框

        Args:
            parent: 父窗口
        """
        super().__init__("model_switch_dialog", parent)

        self._logger = get_logger()
        self._manager = get_model_manager()
        self._models: List[AIModelConfig] = []
        self._active_model_id: Optional[str] = None
        self._test_thread: Optional[ConnectionTestThread] = None

        self._setup_ui()
        self._load_models()

        self._logger.debug("模型切换对话框已初始化", "ModelSwitchDialog")

    def _setup_ui(self):
        """设置 UI"""
        self.setWindowTitle("切换 AI 模型")
        self.setMinimumSize(650, 500)

        layout = QVBoxLayout(self)

        # 顶部说明
        header = QLabel("选择要使用的 AI 模型")
        header_font = header.font()
        header_font.setPointSize(12)
        header_font.setBold(True)
        header.setFont(header_font)
        layout.addWidget(header)

        # 主内容区域（左右分割）
        content_layout = QHBoxLayout()

        # 左侧：模型列表
        left_panel = self._create_list_panel()
        content_layout.addWidget(left_panel, 1)

        # 右侧：模型详情和操作
        right_panel = self._create_detail_panel()
        content_layout.addWidget(right_panel, 1)

        layout.addLayout(content_layout)

        # 底部按钮
        button_layout = QHBoxLayout()
        button_layout.addStretch()

        self._test_all_button = QPushButton("测试所有连接")
        self._test_all_button.clicked.connect(self._on_test_all)
        button_layout.addWidget(self._test_all_button)

        self._refresh_button = QPushButton("刷新")
        self._refresh_button.clicked.connect(self._on_refresh)
        button_layout.addWidget(self._refresh_button)

        self._close_button = QPushButton("关闭")
        self._close_button.clicked.connect(self.accept)
        button_layout.addWidget(self._close_button)

        layout.addLayout(button_layout)

    def _create_list_panel(self) -> QGroupBox:
        """创建列表面板

        Returns:
            分组框
        """
        group = QGroupBox("可用模型")
        layout = QVBoxLayout()

        # 模型列表
        self._model_list = ModelListWidget()
        self._model_list.model_selected.connect(self._on_model_selected)
        layout.addWidget(self._model_list)

        # 列表底部提示
        self._list_hint = QLabel()
        self._list_hint.setStyleSheet("color: gray; font-size: 11px;")
        layout.addWidget(self._list_hint)

        group.setLayout(layout)
        return group

    def _create_detail_panel(self) -> QGroupBox:
        """创建详情面板

        Returns:
            分组框
        """
        group = QGroupBox("模型详情")
        layout = QVBoxLayout()

        # 使用分割器实现 1:1 比例
        splitter = QSplitter(Qt.Vertical)

        # 上半部分：详情文本
        self._detail_text = QTextEdit()
        self._detail_text.setReadOnly(True)
        splitter.addWidget(self._detail_text)

        # 下半部分：连接测试区域
        test_widget = QWidget()
        test_layout = QVBoxLayout(test_widget)

        # 进度条
        self._test_progress = QProgressBar()
        self._test_progress.setTextVisible(False)
        self._test_progress.setMaximumHeight(4)
        test_layout.addWidget(self._test_progress)

        # 测试结果
        self._test_result_label = QLabel("点击下方按钮测试连接")
        test_layout.addWidget(self._test_result_label)

        # 测试按钮
        test_button_layout = QHBoxLayout()

        self._test_single_button = QPushButton("测试连接")
        self._test_single_button.setEnabled(False)
        self._test_single_button.clicked.connect(self._on_test_single)
        test_button_layout.addWidget(self._test_single_button)

        test_layout.addLayout(test_button_layout)
        splitter.addWidget(test_widget)

        # 设置分割比例为 1:1
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)

        layout.addWidget(splitter)

        # 切换按钮
        switch_layout = QHBoxLayout()
        switch_layout.addStretch()

        self._auto_test_checkbox = QCheckBox("切换后测试连接")
        self._auto_test_checkbox.setChecked(True)
        switch_layout.addWidget(self._auto_test_checkbox)

        self._switch_button = QPushButton("切换到此模型")
        self._switch_button.setEnabled(False)
        self._switch_button.clicked.connect(self._on_switch_model)
        switch_layout.addWidget(self._switch_button)

        layout.addLayout(switch_layout)

        group.setLayout(layout)
        return group

    def _load_models(self):
        """加载模型列表"""
        self._models = self._manager.list_models_with_decrypted_keys()
        self._active_model_id = (
            self._manager.get_active_model() or {}
        ).model_id if self._manager.get_active_model() else None

        self._model_list.load_models(self._models, self._active_model_id)

        # 更新提示
        count = len(self._models)
        self._list_hint.setText(f"共 {count} 个模型配置")

        # 更新详情
        if self._active_model_id:
            self._show_model_detail(self._active_model_id)

        self._logger.debug(
            f"加载模型列表 | count={count} | active={self._active_model_id}",
            "ModelSwitchDialog"
        )

    def _show_model_detail(self, model_id: str):
        """显示模型详情

        Args:
            model_id: 模型 ID
        """
        model = self._manager.get_model(model_id)
        if model is None:
            self._detail_text.setText("模型不存在")
            return

        # 获取脱敏的连接信息
        conn_info = model.get_connection_info()

        # 每个参数占一行，参数名称加粗
        detail = f"""<table cellspacing="0" cellpadding="2">
<tr><td><b>模型名称:</b></td><td>{model.name}</td></tr>
<tr><td><b>提供商:</b></td><td>{conn_info['provider']}</td></tr>
<tr><td><b>模型 ID:</b></td><td>{model.model_id}</td></tr>
<tr><td><b>API 模型:</b></td><td>{conn_info['model']}</td></tr>
<tr><td><b>端点 URL:</b></td><td>{conn_info['base_url']}</td></tr>
<tr><td><b>超时时间:</b></td><td>{model.timeout} 秒</td></tr>
<tr><td><b>最大 Token:</b></td><td>{model.max_tokens}</td></tr>
<tr><td><b>并发数:</b></td><td>{model.concurrency}</td></tr>
<tr><td><b>状态:</b></td><td>{'启用' if model.enabled else '禁用'}</td></tr>
<tr><td><b>API Key:</b></td><td>{conn_info['api_key_masked']}</td></tr>
</table>"""

        self._detail_text.setHtml(detail)

        # 启用切换按钮（如果不是当前模型）
        self._switch_button.setEnabled(model_id != self._active_model_id)
        self._test_single_button.setEnabled(True)

    def _on_model_selected(self, model_id: str):
        """模型选择事件

        Args:
            model_id: 模型 ID
        """
        self._show_model_detail(model_id)
        self._test_result_label.setText("点击「测试连接」按钮测试")
        self._test_result_label.setStyleSheet("")

    def _on_test_single(self):
        """测试单个模型连接"""
        model_id = self._model_list.get_selected_model_id()
        if model_id is None:
            return

        model = self._manager.get_model_with_decrypted_key(model_id)
        if model is None:
            self._test_result_label.setText("模型不存在")
            self._test_result_label.setStyleSheet("color: red;")
            return

        self._start_single_test(model)

    def _start_single_test(self, model: AIModelConfig):
        """开始单个模型测试

        Args:
            model: 要测试的模型
        """
        self._test_single_button.setEnabled(False)
        self._test_progress.setRange(0, 0)  # 不确定进度
        self._test_result_label.setText("正在测试连接...")
        self._test_result_label.setStyleSheet("color: blue;")

        # 更新列表状态
        self._model_list.set_model_status(model.model_id, "testing")

        # 使用定时器异步执行测试
        QTimer.singleShot(100, lambda: self._execute_test(model))

    def _execute_test(self, model: AIModelConfig):
        """执行测试

        Args:
            model: 要测试的模型
        """
        try:
            result = self._manager.test_connection(model=model)
            self._on_test_completed(model.model_id, result)
        except Exception as e:
            self._test_result_label.setText(f"测试失败: {e}")
            self._test_result_label.setStyleSheet("color: red;")
            self._model_list.set_model_status(model.model_id, "failed")
        finally:
            self._test_single_button.setEnabled(True)
            self._test_progress.setRange(0, 1)

    def _on_test_completed(self, model_id: str, result: ConnectionTestResult):
        """测试完成处理

        Args:
            model_id: 模型 ID
            result: 测试结果
        """
        if result.success:
            status = "success"
            color = "green"
            message = f"连接成功 (耗时 {result.duration_ms:.0f}ms)"
            self._logger.info(
                f"模型连接测试成功 | model_id={model_id} | "
                f"duration={result.duration_ms:.0f}ms",
                "ModelSwitchDialog"
            )

            # 如果测试的是激活模型，更新统一状态管理器
            if model_id == self._active_model_id:
                try:
                    us = UnifiedStateManager()
                    us.set_ai_connected(True)
                    self._logger.info("AI连接状态已通过UnifiedStateManager更新", "ModelSwitchDialog")
                except Exception as e:
                    self._logger.warning(f"更新AI连接状态失败: {e}", "ModelSwitchDialog")
        else:
            status = "failed" if result.status.value != "timeout" else "timeout"
            color = "red"
            message = f"连接失败: {result.message}"
            self._logger.warning(
                f"模型连接测试失败 | model_id={model_id} | "
                f"error={result.message}",
                "ModelSwitchDialog"
            )

            # 如果测试的是激活模型且失败，更新统一状态管理器
            if model_id == self._active_model_id:
                try:
                    us = UnifiedStateManager()
                    us.set_ai_connected(False)
                    self._logger.debug("AI未连接状态已通过UnifiedStateManager更新", "ModelSwitchDialog")
                except Exception as e:
                    self._logger.warning(f"更新AI连接状态失败: {e}", "ModelSwitchDialog")

        self._test_result_label.setText(message)
        self._test_result_label.setStyleSheet(f"color: {color};")
        self._model_list.set_model_status(model_id, status)

    def _on_test_all(self):
        """测试所有模型连接"""
        if not self._models:
            QMessageBox.warning(self, "提示", "没有可用的模型")
            return

        # 禁用按钮
        self._test_all_button.setEnabled(False)
        self._test_single_button.setEnabled(False)
        self._switch_button.setEnabled(False)

        # 启动测试线程
        self._test_thread = ConnectionTestThread(
            [self._manager.get_model_with_decrypted_key(m.model_id)
             for m in self._models if m.enabled],
            self
        )

        self._test_thread.test_started.connect(self._on_batch_test_started)
        self._test_thread.test_finished.connect(self._on_batch_test_finished)
        self._test_thread.test_progress.connect(self._on_batch_test_progress)
        self._test_thread.finished.connect(self._on_batch_test_all_finished)

        self._test_progress.setRange(0, 0)
        self._test_result_label.setText(f"正在测试 {len(self._models)} 个模型...")

        # 设置所有为测试中
        for model in self._models:
            self._model_list.set_model_status(model.model_id, "testing")

        self._test_thread.start()

        self._logger.info(
            f"开始批量测试模型连接 | count={len(self._models)}",
            "ModelSwitchDialog"
        )

    def _on_batch_test_started(self, model_id: str):
        """批量测试开始

        Args:
            model_id: 模型 ID
        """
        self._model_list.set_model_status(model_id, "testing")

    def _on_batch_test_finished(self, model_id: str, result: ConnectionTestResult):
        """批量测试完成

        Args:
            model_id: 模型 ID
            result: 测试结果
        """
        status = "success" if result.success else "failed"
        self._model_list.set_model_status(model_id, status)

        # 如果测试的是激活模型，更新统一状态管理器
        if model_id == self._active_model_id:
            try:
                us = UnifiedStateManager()
                us.set_ai_connected(result.success)
                if result.success:
                    self._logger.info("AI连接状态已通过UnifiedStateManager更新（批量测试）", "ModelSwitchDialog")
                else:
                    self._logger.debug("AI未连接状态已通过UnifiedStateManager更新（批量测试）", "ModelSwitchDialog")
            except Exception as e:
                self._logger.warning(f"更新AI连接状态失败: {e}", "ModelSwitchDialog")

    def _on_batch_test_progress(self, model_id: str, message: str):
        """批量测试进度

        Args:
            model_id: 模型 ID
            message: 进度消息
        """
        # 可以更新进度显示
        pass

    def _on_batch_test_all_finished(self):
        """批量测试全部完成"""
        self._test_all_button.setEnabled(True)
        self._test_single_button.setEnabled(True)
        self._switch_button.setEnabled(
            self._model_list.get_selected_model_id() != self._active_model_id
        )
        self._test_progress.setRange(0, 1)

        # 统计结果
        success_count = sum(
            1 for m in self._models
            if " [已连接]" in self._model_list._model_items.get(m.model_id).text()
            if m.model_id in self._model_list._model_items
        )

        self._test_result_label.setText(
            f"测试完成: {success_count}/{len(self._models)} 个连接成功"
        )

        self._logger.info(
            f"批量测试完成 | success={success_count}/{len(self._models)}",
            "ModelSwitchDialog"
        )

        # 清理线程
        if self._test_thread:
            self._test_thread.deleteLater()
            self._test_thread = None

    def _on_switch_model(self):
        """切换模型"""
        model_id = self._model_list.get_selected_model_id()
        if model_id is None:
            return

        if model_id == self._active_model_id:
            QMessageBox.information(self, "提示", "该模型已经是当前激活模型")
            return

        # 确认切换
        model = self._manager.get_model(model_id)
        if model is None:
            QMessageBox.warning(self, "错误", "模型不存在")
            return

        reply = QMessageBox.question(
            self,
            "确认切换",
            f"确定要切换到「{model.name}」吗？\n\n"
            f"提供商: {model.provider.display_name()}\n"
            f"模型: {model.model}",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply != QMessageBox.Yes:
            return

        try:
            # 设置为激活模型
            self._manager.set_active_model(model_id)
            self._manager.save()

            # 更新显示
            old_active = self._active_model_id
            self._active_model_id = model_id

            # 更新列表显示
            if old_active:
                self._model_list.load_models(self._models, model_id)
            else:
                self._model_list.set_active_model(model_id)

            # 如果需要，测试连接
            if self._auto_test_checkbox.isChecked():
                self._start_single_test(
                    self._manager.get_model_with_decrypted_key(model_id)
                )

            # 发射信号
            self.model_changed.emit(model_id)

            self._logger.info(
                f"切换模型 | old={old_active} | new={model_id}",
                "ModelSwitchDialog"
            )

            QMessageBox.information(
                self,
                "切换成功",
                f"已切换到「{model.name}」"
            )

            # 更新按钮状态
            self._switch_button.setEnabled(False)

        except Exception as e:
            QMessageBox.critical(
                self,
                "切换失败",
                f"切换模型失败: {e}"
            )
            self._logger.error(
                f"切换模型失败 | model_id={model_id} | error={e}",
                "ModelSwitchDialog",
                exc=e
            )

    def _on_refresh(self):
        """刷新模型列表"""
        self._load_models()
        self._test_result_label.setText("已刷新")
        self._test_result_label.setStyleSheet("")

    def closeEvent(self, event):
        """关闭事件处理

        Args:
            event: 关闭事件
        """
        # 停止测试线程
        if self._test_thread and self._test_thread.isRunning():
            self._test_thread.stop()

        super().closeEvent(event)

    def _save_custom_state(self) -> None:
        """保存自定义状态"""
        self.set_custom_state("auto_test", self._auto_test_checkbox.isChecked())

    def _apply_custom_state(self, custom_state: dict) -> None:
        """应用自定义状态

        Args:
            custom_state: 自定义状态字典
        """
        auto_test = custom_state.get("auto_test", True)
        self._auto_test_checkbox.setChecked(auto_test)
