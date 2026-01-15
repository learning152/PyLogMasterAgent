# -*- coding: utf-8 -*-
"""AI 模型管理 UI 组件

提供 AI 模型的可视化管理功能，包括：
- AIModelListWidget: 模型列表显示
- AIModelDetailWidget: 模型详情编辑
- AIModelManagerWidget: 完整的管理界面
"""

from typing import Optional, List, Dict, Any
from pathlib import Path

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QLabel, QLineEdit, QComboBox, QSpinBox,
    QPushButton, QCheckBox, QGroupBox,
    QMessageBox, QAbstractItemView, QToolBar,
    QAction, QStyle, QMenu, QTextEdit, QDialog,
    QSplitter, QFrame, QProgressBar,
)
from PyQt5.QtCore import Qt, pyqtSignal, QThread, QTimer
from PyQt5.QtGui import QIcon, QColor

from ..models.ai_model import AIModelConfig, ModelProvider
from ..ai.model_manager import (
    AIModelManager,
    get_model_manager,
    ConnectionStatus,
    ConnectionTestResult,
    ModelValidationError,
    ModelNotFoundError,
)
from ..agent.app_logger import get_logger
from .stateful_dialog import StatefulDialog
from .unified_state_manager import UnifiedStateManager


class ConnectionTestThread(QThread):
    """连接测试线程

    在后台线程中执行连接测试，避免阻塞 UI。
    支持外部停止请求，防止资源泄漏。
    """

    # 信号定义
    test_completed = pyqtSignal(object)  # ConnectionTestResult
    test_failed = pyqtSignal(str)  # error message

    def __init__(self, model: AIModelConfig, parent=None):
        """初始化测试线程

        Args:
            model: 要测试的模型配置
            parent: 父对象
        """
        super().__init__(parent)
        self._model = model
        self._manager = get_model_manager()
        self._is_running = True  # 停止标志

    def run(self):
        """执行连接测试"""
        try:
            result = self._manager.test_connection(self._model)
            # 检查是否被停止，避免在线程停止后发送信号
            if self._is_running:
                self.test_completed.emit(result)
        except Exception as e:
            if self._is_running:
                self.test_failed.emit(str(e))

    def stop(self):
        """停止测试线程

        设置停止标志并等待线程结束。
        """
        self._is_running = False
        self.wait()


class AIModelListWidget(QWidget):
    """AI 模型列表组件

    显示所有已配置的 AI 模型，支持选择、删除、激活等操作。
    """

    # 信号定义
    model_selected = pyqtSignal(str)  # model_id
    model_activated = pyqtSignal(str)  # model_id
    model_deleted = pyqtSignal(str)  # model_id
    add_model_requested = pyqtSignal()
    refresh_requested = pyqtSignal()

    # 列索引
    COL_NAME = 0
    COL_PROVIDER = 1
    COL_MODEL = 2
    COL_STATUS = 3
    COL_ACTIVE = 4
    COL_COL_COUNT = 5

    def __init__(self, parent=None, manager: Optional[AIModelManager] = None):
        """初始化模型列表组件

        Args:
            parent: 父组件
            manager: 可选的模型管理器，用于测试
        """
        super().__init__(parent)
        self._logger = get_logger()
        self._manager = manager if manager is not None else get_model_manager()
        self._models: List[AIModelConfig] = []

        self._setup_ui()
        self._load_models()

    def _setup_ui(self):
        """设置 UI"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # 工具栏
        toolbar = QToolBar()
        toolbar.setMovable(False)

        # 添加模型按钮
        add_action = QAction("添加模型", self)
        add_action.triggered.connect(self.add_model_requested.emit)
        toolbar.addAction(add_action)

        # 刷新按钮
        refresh_action = QAction("刷新", self)
        refresh_action.triggered.connect(self._load_models)
        toolbar.addAction(refresh_action)

        # 激活模型按钮
        self._activate_action = QAction("设为激活", self)
        self._activate_action.setEnabled(False)
        self._activate_action.triggered.connect(self._activate_selected_model)
        toolbar.addAction(self._activate_action)

        # 删除模型按钮
        self._delete_action = QAction("删除", self)
        self._delete_action.setEnabled(False)
        self._delete_action.triggered.connect(self._delete_selected_model)
        toolbar.addAction(self._delete_action)

        toolbar.addSeparator()

        # 测试连接按钮
        self._test_action = QAction("测试连接", self)
        self._test_action.setEnabled(False)
        self._test_action.triggered.connect(self._test_selected_model)
        toolbar.addAction(self._test_action)

        layout.addWidget(toolbar)

        # 模型表格
        self._table = QTableWidget()
        self._table.setColumnCount(self.COL_COL_COUNT)
        self._table.setHorizontalHeaderLabels([
            "名称", "提供商", "模型", "状态", "激活"
        ])

        # 设置表格属性
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.setAlternatingRowColors(True)

        # 设置列宽
        header = self._table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(self.COL_NAME, QHeaderView.Stretch)
        header.setSectionResizeMode(self.COL_PROVIDER, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(self.COL_MODEL, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(self.COL_STATUS, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(self.COL_ACTIVE, QHeaderView.ResizeToContents)

        # 连接选择变化信号
        self._table.itemSelectionChanged.connect(self._on_selection_changed)
        self._table.itemDoubleClicked.connect(self._on_item_double_clicked)

        layout.addWidget(self._table)

        # 状态栏
        status_layout = QHBoxLayout()
        self._status_label = QLabel("就绪")
        status_layout.addWidget(self._status_label)
        status_layout.addStretch()
        layout.addLayout(status_layout)

    def _load_models(self):
        """加载模型列表"""
        self._models = self._manager.list_models()
        self._update_table()

        # 更新状态标签
        active = self._manager.get_active_model()
        if active:
            self._status_label.setText(
                f"共 {len(self._models)} 个模型，当前激活: {active.name}"
            )
        else:
            self._status_label.setText(f"共 {len(self._models)} 个模型，无激活模型")

    def _update_table(self):
        """更新表格显示"""
        self._table.setRowCount(len(self._models))
        active_model = self._manager.get_active_model()
        active_id = active_model.model_id if active_model else None

        for row, model in enumerate(self._models):
            # 名称
            name_item = QTableWidgetItem(model.name)
            name_item.setData(Qt.UserRole, model.model_id)
            self._table.setItem(row, self.COL_NAME, name_item)

            # 提供商
            provider_item = QTableWidgetItem(model.provider.display_name())
            self._table.setItem(row, self.COL_PROVIDER, provider_item)

            # 模型
            model_item = QTableWidgetItem(model.model or "-")
            self._table.setItem(row, self.COL_MODEL, model_item)

            # 状态
            enabled_text = "启用" if model.enabled else "禁用"
            status_item = QTableWidgetItem(enabled_text)
            if not model.enabled:
                status_item.setForeground(QColor("#999"))
            self._table.setItem(row, self.COL_STATUS, status_item)

            # 激活标记
            is_active = active_id is not None and model.model_id == active_id
            active_item = QTableWidgetItem("★" if is_active else "")
            active_item.setForeground(QColor("#4CAF50"))
            font = active_item.font()
            font.setBold(True)
            active_item.setFont(font)
            self._table.setItem(row, self.COL_ACTIVE, active_item)

    def _on_selection_changed(self):
        """选择变化处理"""
        has_selection = len(self._table.selectedItems()) > 0
        self._activate_action.setEnabled(has_selection)
        self._delete_action.setEnabled(has_selection)
        self._test_action.setEnabled(has_selection)

        if has_selection:
            row = self._table.currentRow()
            model_id = self._table.item(row, self.COL_NAME).data(Qt.UserRole)
            self.model_selected.emit(model_id)

    def _on_item_double_clicked(self, item: QTableWidgetItem):
        """双击处理"""
        row = item.row()
        model_id = self._table.item(row, self.COL_NAME).data(Qt.UserRole)
        self.model_selected.emit(model_id)

    def _activate_selected_model(self):
        """激活选中的模型"""
        row = self._table.currentRow()
        if row < 0:
            return

        model_id = self._table.item(row, self.COL_NAME).data(Qt.UserRole)
        try:
            self._manager.set_active_model(model_id)
            self._manager.save()
            self._update_table()
            self.model_activated.emit(model_id)
            self._status_label.setText(f"已激活模型: {model_id}")
        except ModelNotFoundError as e:
            QMessageBox.warning(self, "错误", str(e))

    def _delete_selected_model(self):
        """删除选中的模型"""
        row = self._table.currentRow()
        if row < 0:
            return

        model_id = self._table.item(row, self.COL_NAME).data(Qt.UserRole)
        model_name = self._table.item(row, self.COL_NAME).text()

        reply = QMessageBox.question(
            self,
            "确认删除",
            f"确定要删除模型「{model_name}」吗？\n\n此操作不可撤销。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            try:
                self._manager.remove_model(model_id)
                self._manager.save()
                self._load_models()
                self.model_deleted.emit(model_id)
                self._status_label.setText(f"已删除模型: {model_name}")
            except ModelNotFoundError as e:
                QMessageBox.warning(self, "错误", str(e))

    def _test_selected_model(self):
        """测试选中的模型连接"""
        row = self._table.currentRow()
        if row < 0:
            return

        model_id = self._table.item(row, self.COL_NAME).data(Qt.UserRole)
        model = self._manager.get_model(model_id)

        if model:
            self._test_connection(model)

    def _test_connection(self, model: AIModelConfig):
        """测试模型连接（弹出进度对话框）

        Args:
            model: 模型配置
        """
        # 停止现有测试线程，防止创建多个线程
        if hasattr(self, '_test_thread') and self._test_thread and self._test_thread.isRunning():
            self._test_thread.stop()

        self._test_thread = ConnectionTestThread(model, self)
        self._test_thread.test_completed.connect(self._on_test_completed)
        self._test_thread.test_failed.connect(self._on_test_failed)
        self._test_thread.finished.connect(self._on_test_finished)
        self._test_thread.start()

        self._status_label.setText(f"正在测试连接: {model.name}...")

    def _on_test_completed(self, result: ConnectionTestResult):
        """测试完成处理

        Args:
            result: 测试结果
        """
        status_text = "成功" if result.success else "失败"
        self._status_label.setText(
            f"连接测试 {status_text} | 耗时 {result.duration_ms:.0f}ms"
        )

        # 如果测试的是激活模型，更新统一状态管理器
        model_id = result.model_info.get('model_id', '')
        active_model_id = self._manager.get_active_model_id()
        if model_id == active_model_id:
            try:
                us = UnifiedStateManager()
                us.set_ai_connected(result.success)
                if result.success:
                    self._logger.info("AI连接状态已通过UnifiedStateManager更新", "AIModelManagerWidget")
                else:
                    self._logger.debug("AI未连接状态已通过UnifiedStateManager更新", "AIModelManagerWidget")
            except Exception as e:
                self._logger.warning(f"更新AI连接状态失败: {e}", "AIModelManagerWidget")

        if result.success:
            QMessageBox.information(
                self,
                "连接测试成功",
                f"连接测试成功！\n\n"
                f"模型: {result.model_info.get('name', 'N/A')}\n"
                f"提供商: {result.model_info.get('provider', 'N/A')}\n"
                f"耗时: {result.duration_ms:.0f}ms"
            )
        else:
            QMessageBox.warning(
                self,
                "连接测试失败",
                f"连接测试失败：{result.message}\n\n"
                f"详情: {result.error_details}"
            )

    def _on_test_failed(self, error: str):
        """测试失败处理

        Args:
            error: 错误信息
        """
        self._status_label.setText(f"连接测试失败: {error}")
        QMessageBox.critical(self, "测试失败", f"连接测试失败：\n{error}")

    def _on_test_finished(self):
        """测试完成清理

        当测试线程结束时调用，清理线程资源。
        """
        if self._test_thread:
            self._test_thread.deleteLater()
            self._test_thread = None

    def refresh(self):
        """刷新模型列表"""
        self._load_models()

    def get_selected_model_id(self) -> Optional[str]:
        """获取当前选中的模型 ID

        Returns:
            模型 ID，无选中时返回 None
        """
        row = self._table.currentRow()
        if row < 0:
            return None
        return self._table.item(row, self.COL_NAME).data(Qt.UserRole)

    def cleanup(self):
        """清理资源

        停止可能正在运行的测试线程。
        在组件销毁前调用此方法。
        """
        if hasattr(self, '_test_thread') and self._test_thread and self._test_thread.isRunning():
            self._test_thread.stop()
            self._test_thread.deleteLater()
            self._test_thread = None


class AIModelDetailWidget(QWidget):
    """AI 模型详情编辑组件

    显示和编辑单个 AI 模型的详细信息。
    """

    # 信号定义
    model_changed = pyqtSignal(str)  # model_id
    save_requested = pyqtSignal()
    test_requested = pyqtSignal()

    def __init__(self, parent=None, manager: Optional[AIModelManager] = None):
        """初始化模型详情组件

        Args:
            parent: 父组件
            manager: 可选的模型管理器，用于测试
        """
        super().__init__(parent)
        self._logger = get_logger()
        self._manager = manager if manager is not None else get_model_manager()
        self._current_model: Optional[AIModelConfig] = None
        self._is_dirty = False

        self._setup_ui()

    def _setup_ui(self):
        """设置 UI"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # 表单区域
        form_group = QGroupBox("模型配置")
        form_layout = QFormLayout()

        # 模型 ID
        self._model_id_edit = QLineEdit()
        self._model_id_edit.setPlaceholderText("唯一标识，如: qwen-cloud")
        self._model_id_edit.textChanged.connect(self._on_field_changed)
        form_layout.addRow("模型ID *:", self._model_id_edit)

        # 名称
        self._name_edit = QLineEdit()
        self._name_edit.setPlaceholderText("显示名称，如: 千问 Plus")
        self._name_edit.textChanged.connect(self._on_field_changed)
        form_layout.addRow("名称 *:", self._name_edit)

        # 提供商
        self._provider_combo = QComboBox()
        self._provider_combo.addItems([
            "本地模型", "OpenAI", "Claude", "Gemini",
            "千问", "文心", "GLM", "自定义"
        ])
        self._provider_combo.currentIndexChanged.connect(self._on_field_changed)
        form_layout.addRow("提供商 *:", self._provider_combo)

        # API 端点
        self._base_url_edit = QLineEdit()
        self._base_url_edit.setPlaceholderText("https://api.openai.com/v1")
        self._base_url_edit.textChanged.connect(self._on_field_changed)
        form_layout.addRow("API 端点 *:", self._base_url_edit)

        # 模型名称
        self._model_edit = QLineEdit()
        self._model_edit.setPlaceholderText("gpt-4, qwen-plus, glm-4 等")
        self._model_edit.textChanged.connect(self._on_field_changed)
        form_layout.addRow("模型 *:", self._model_edit)

        # API Key
        api_key_layout = QHBoxLayout()
        self._api_key_edit = QLineEdit()
        self._api_key_edit.setEchoMode(QLineEdit.Password)
        self._api_key_edit.setPlaceholderText("sk-xxxx (本地模型可留空)")
        self._api_key_edit.textChanged.connect(self._on_field_changed)

        self._toggle_key_btn = QPushButton("显示")
        self._toggle_key_btn.setCheckable(True)
        self._toggle_key_btn.setMaximumWidth(60)
        self._toggle_key_btn.toggled.connect(self._toggle_api_key_visibility)

        api_key_layout.addWidget(self._api_key_edit)
        api_key_layout.addWidget(self._toggle_key_btn)
        form_layout.addRow("API Key:", api_key_layout)

        # 超时时间
        self._timeout_spin = QSpinBox()
        self._timeout_spin.setRange(5, 600)
        self._timeout_spin.setValue(60)
        self._timeout_spin.setSuffix(" 秒")
        self._timeout_spin.valueChanged.connect(self._on_field_changed)
        form_layout.addRow("超时:", self._timeout_spin)

        # 最大 Token
        self._max_tokens_spin = QSpinBox()
        self._max_tokens_spin.setRange(128, 128000)
        self._max_tokens_spin.setValue(4096)
        self._max_tokens_spin.setSingleStep(1024)
        self._max_tokens_spin.valueChanged.connect(self._on_field_changed)
        form_layout.addRow("最大 Token:", self._max_tokens_spin)

        # 并发数
        self._concurrency_spin = QSpinBox()
        self._concurrency_spin.setRange(1, 20)
        self._concurrency_spin.setValue(3)
        self._concurrency_spin.valueChanged.connect(self._on_field_changed)
        form_layout.addRow("并发数:", self._concurrency_spin)

        # 启用状态
        self._enabled_check = QCheckBox("启用此模型")
        self._enabled_check.setChecked(True)
        self._enabled_check.stateChanged.connect(self._on_field_changed)
        form_layout.addRow("", self._enabled_check)

        form_group.setLayout(form_layout)
        layout.addWidget(form_group)

        # 按钮区域
        button_layout = QHBoxLayout()
        button_layout.addStretch()

        self._save_button = QPushButton("保存")
        self._save_button.clicked.connect(self._save_model)
        self._save_button.setEnabled(False)
        button_layout.addWidget(self._save_button)

        self._test_button = QPushButton("测试连接")
        self._test_button.clicked.connect(self.test_requested.emit)
        button_layout.addWidget(self._test_button)

        self._clear_button = QPushButton("清空")
        self._clear_button.clicked.connect(self._clear_form)
        button_layout.addWidget(self._clear_button)

        layout.addLayout(button_layout)

        # 状态标签
        self._status_label = QLabel("准备就绪")
        layout.addWidget(self._status_label)

    def _on_field_changed(self):
        """字段变化处理"""
        self._is_dirty = True
        self._save_button.setEnabled(self._validate_form())

    def _validate_form(self) -> bool:
        """验证表单

        Returns:
            是否有效
        """
        return bool(
            self._model_id_edit.text().strip() and
            self._name_edit.text().strip() and
            self._base_url_edit.text().strip() and
            self._model_edit.text().strip()
        )

    def _toggle_api_key_visibility(self, checked: bool):
        """切换 API Key 显示状态

        Args:
            checked: 是否显示
        """
        if checked:
            self._api_key_edit.setEchoMode(QLineEdit.Normal)
            self._toggle_key_btn.setText("隐藏")
        else:
            self._api_key_edit.setEchoMode(QLineEdit.Password)
            self._toggle_key_btn.setText("显示")

    def load_model(self, model_id: str) -> None:
        """加载模型数据

        Args:
            model_id: 模型 ID
        """
        model = self._manager.get_model_with_decrypted_key(model_id)
        if model is None:
            self._status_label.setText(f"未找到模型: {model_id}")
            return

        self._current_model = model
        self._is_dirty = False

        # 提供商枚举到下拉框索引的映射
        provider_to_index = {
            ModelProvider.LOCAL: 0,
            ModelProvider.OPENAI: 1,
            ModelProvider.CLAUDE: 2,
            ModelProvider.GEMINI: 3,
            ModelProvider.QWEN: 4,
            ModelProvider.WENXIN: 5,
            ModelProvider.GLM: 6,
            ModelProvider.CUSTOM: 7,
        }

        # 填充表单
        self._model_id_edit.setText(model.model_id)
        self._name_edit.setText(model.name)
        self._provider_combo.setCurrentIndex(provider_to_index.get(model.provider, 0))
        self._base_url_edit.setText(model.base_url)
        self._model_edit.setText(model.model)
        self._api_key_edit.setText(model.api_key)
        self._timeout_spin.setValue(model.timeout)
        self._max_tokens_spin.setValue(model.max_tokens)
        self._concurrency_spin.setValue(model.concurrency)
        self._enabled_check.setChecked(model.enabled)

        self._save_button.setEnabled(False)
        self._status_label.setText(f"已加载: {model.name}")

    def _save_model(self):
        """保存模型"""
        if not self._validate_form():
            QMessageBox.warning(self, "验证失败", "请填写所有必填字段")
            return

        try:
            # 获取提供商枚举
            provider_idx = self._provider_combo.currentIndex()
            provider_map = {
                0: ModelProvider.LOCAL,
                1: ModelProvider.OPENAI,
                2: ModelProvider.CLAUDE,
                3: ModelProvider.GEMINI,
                4: ModelProvider.QWEN,
                5: ModelProvider.WENXIN,
                6: ModelProvider.GLM,
                7: ModelProvider.CUSTOM,
            }
            provider = provider_map.get(provider_idx, ModelProvider.LOCAL)

            # 创建配置对象
            model = AIModelConfig(
                model_id=self._model_id_edit.text().strip(),
                name=self._name_edit.text().strip(),
                provider=provider,
                base_url=self._base_url_edit.text().strip(),
                api_key=self._api_key_edit.text(),
                model=self._model_edit.text().strip(),
                timeout=self._timeout_spin.value(),
                max_tokens=self._max_tokens_spin.value(),
                concurrency=self._concurrency_spin.value(),
                enabled=self._enabled_check.isChecked(),
            )

            # 验证
            errors = model.validate()
            if errors:
                QMessageBox.warning(self, "验证失败", "\n".join(errors))
                return

            # 判断是新增还是更新
            is_new = self._current_model is None or \
                     self._current_model.model_id != model.model_id

            if is_new:
                try:
                    self._manager.add_model(model)
                except DuplicateModelIdError:
                    reply = QMessageBox.question(
                        self,
                        "模型已存在",
                        "模型 ID 已存在，是否更新？",
                        QMessageBox.Yes | QMessageBox.No
                    )
                    if reply == QMessageBox.Yes:
                        self._manager.update_model(model.model_id, model.to_dict())
                    else:
                        return
            else:
                self._manager.update_model(self._current_model.model_id, model.to_dict())

            self._manager.save()
            self._current_model = model
            self._is_dirty = False
            self._save_button.setEnabled(False)

            self.model_changed.emit(model.model_id)
            self._status_label.setText(f"已保存: {model.name}")

        except ModelValidationError as e:
            QMessageBox.warning(self, "验证错误", str(e))
        except Exception as e:
            QMessageBox.critical(self, "保存失败", f"保存模型失败：\n{e}")

    def _clear_form(self):
        """清空表单"""
        self._current_model = None

        # 阻塞信号以避免触发 dirty 标志
        self._model_id_edit.blockSignals(True)
        self._name_edit.blockSignals(True)
        self._provider_combo.blockSignals(True)
        self._base_url_edit.blockSignals(True)
        self._model_edit.blockSignals(True)
        self._api_key_edit.blockSignals(True)
        self._timeout_spin.blockSignals(True)
        self._max_tokens_spin.blockSignals(True)
        self._concurrency_spin.blockSignals(True)
        self._enabled_check.blockSignals(True)

        self._model_id_edit.clear()
        self._name_edit.clear()
        self._provider_combo.setCurrentIndex(0)
        self._base_url_edit.clear()
        self._model_edit.clear()
        self._api_key_edit.clear()
        self._timeout_spin.setValue(60)
        self._max_tokens_spin.setValue(4096)
        self._concurrency_spin.setValue(3)
        self._enabled_check.setChecked(True)

        # 恢复信号
        self._model_id_edit.blockSignals(False)
        self._name_edit.blockSignals(False)
        self._provider_combo.blockSignals(False)
        self._base_url_edit.blockSignals(False)
        self._model_edit.blockSignals(False)
        self._api_key_edit.blockSignals(False)
        self._timeout_spin.blockSignals(False)
        self._max_tokens_spin.blockSignals(False)
        self._concurrency_spin.blockSignals(False)
        self._enabled_check.blockSignals(False)

        self._is_dirty = False
        self._save_button.setEnabled(False)
        self._status_label.setText("表单已清空")

    def get_current_model_id(self) -> Optional[str]:
        """获取当前模型的 ID

        Returns:
            模型 ID，无模型时返回 None
        """
        if self._current_model:
            return self._current_model.model_id
        return None

    def is_dirty(self) -> bool:
        """判断是否有未保存的修改

        Returns:
            是否有未保存的修改
        """
        return self._is_dirty


class AIModelManagerWidget(QWidget):
    """AI 模型管理器主界面

    集成模型列表和详情编辑功能。
    """

    # 信号定义
    model_added = pyqtSignal(str)  # model_id
    model_updated = pyqtSignal(str)  # model_id
    model_deleted = pyqtSignal(str)  # model_id
    model_activated = pyqtSignal(str)  # model_id
    config_changed = pyqtSignal()

    def __init__(self, parent=None, manager: Optional[AIModelManager] = None):
        """初始化模型管理器界面

        Args:
            parent: 父组件
            manager: 可选的模型管理器，用于测试
        """
        super().__init__(parent)
        self._logger = get_logger()
        self._manager = manager if manager is not None else get_model_manager()

        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self):
        """设置 UI"""
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # 创建分割器
        splitter = QSplitter(Qt.Horizontal)

        # 左侧：模型列表
        self._list_widget = AIModelListWidget(manager=self._manager)
        splitter.addWidget(self._list_widget)

        # 右侧：详情编辑
        self._detail_widget = AIModelDetailWidget(manager=self._manager)
        splitter.addWidget(self._detail_widget)

        # 设置分割比例
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 1)

        layout.addWidget(splitter)

    def _connect_signals(self):
        """连接信号"""
        self._list_widget.model_selected.connect(self._on_model_selected)
        self._list_widget.model_activated.connect(self._on_model_activated)
        self._list_widget.model_deleted.connect(self._on_model_deleted)
        self._list_widget.add_model_requested.connect(self._on_add_model)
        self._detail_widget.model_changed.connect(self._on_model_changed)

    def _on_model_selected(self, model_id: str):
        """模型选择处理

        Args:
            model_id: 模型 ID
        """
        self._detail_widget.load_model(model_id)

    def _on_model_activated(self, model_id: str):
        """模型激活处理

        Args:
            model_id: 模型 ID
        """
        self.model_activated.emit(model_id)
        self._list_widget.refresh()
        self.config_changed.emit()

    def _on_model_deleted(self, model_id: str):
        """模型删除处理

        Args:
            model_id: 模型 ID
        """
        # 如果删除的是当前编辑的模型，清空详情
        if self._detail_widget.get_current_model_id() == model_id:
            self._detail_widget._clear_form()

        self.model_deleted.emit(model_id)
        self.config_changed.emit()

    def _on_add_model(self):
        """添加模型处理"""
        self._detail_widget._clear_form()
        # 聚焦到模型 ID 输入框
        self._detail_widget._model_id_edit.setFocus()

    def _on_model_changed(self, model_id: str):
        """模型变更处理

        Args:
            model_id: 模型 ID
        """
        self._list_widget.refresh()

        # 判断是新增还是更新
        if self._manager.get_model(model_id):
            self.model_updated.emit(model_id)
        else:
            self.model_added.emit(model_id)

        self.config_changed.emit()

    def refresh(self):
        """刷新整个界面"""
        self._list_widget.refresh()

    def get_active_model_id(self) -> Optional[str]:
        """获取当前激活的模型 ID

        Returns:
            模型 ID，无激活模型时返回 None
        """
        active = self._manager.get_active_model()
        return active.model_id if active else None

    def save_config(self) -> bool:
        """保存配置

        Returns:
            是否保存成功
        """
        try:
            self._manager.save()
            self._logger.info(
                f"AI 模型配置已保存 | models_count={self._manager.count()}",
                "AIModelManagerWidget"
            )
            return True
        except Exception as e:
            self._logger.error(
                f"保存 AI 模型配置失败: {e}",
                "AIModelManagerWidget",
                exc=e
            )
            return False

    def cleanup(self):
        """清理资源

        停止可能正在运行的测试线程。
        在组件销毁前调用此方法。
        """
        if hasattr(self, '_list_widget'):
            self._list_widget.cleanup()


class AIModelEditDialog(StatefulDialog):
    """AI 模型编辑对话框

    用于快速添加或编辑单个 AI 模型。
    """

    # 信号定义
    model_saved = pyqtSignal(str)  # model_id

    def __init__(self, model_id: Optional[str] = None, parent=None, manager: Optional[AIModelManager] = None):
        """初始化对话框

        Args:
            model_id: 要编辑的模型 ID，None 表示新增
            parent: 父组件
            manager: 可选的模型管理器，用于测试
        """
        super().__init__("ai_model_edit_dialog", parent)
        self._model_id = model_id
        self._manager = manager if manager is not None else get_model_manager()
        self._logger = get_logger()

        self._setup_ui()

        if model_id:
            self._load_model(model_id)
            self.setWindowTitle("编辑 AI 模型")
        else:
            self.setWindowTitle("添加 AI 模型")

    def _setup_ui(self):
        """设置 UI"""
        self.setMinimumSize(500, 400)

        layout = QVBoxLayout(self)

        # 使用详情组件
        self._detail_widget = AIModelDetailWidget(manager=self._manager)
        layout.addWidget(self._detail_widget)

        # 底部按钮
        button_layout = QHBoxLayout()
        button_layout.addStretch()

        self._ok_button = QPushButton("确定")
        self._ok_button.clicked.connect(self._ok_clicked)
        button_layout.addWidget(self._ok_button)

        cancel_button = QPushButton("取消")
        cancel_button.clicked.connect(self.reject)
        button_layout.addWidget(cancel_button)

        layout.addLayout(button_layout)

    def _load_model(self, model_id: str):
        """加载模型数据

        Args:
            model_id: 模型 ID
        """
        self._detail_widget.load_model(model_id)

    def _ok_clicked(self):
        """确定按钮点击处理"""
        if self._detail_widget.is_dirty():
            self._detail_widget._save_model()

        if self._detail_widget.get_current_model_id():
            self.model_saved.emit(self._detail_widget.get_current_model_id())

        self.accept()

    def get_model_id(self) -> Optional[str]:
        """获取保存的模型 ID

        Returns:
            模型 ID，未保存时返回 None
        """
        return self._detail_widget.get_current_model_id()

    def _save_custom_state(self) -> None:
        """保存自定义状态"""
        self.set_custom_state("last_model_id", self._detail_widget.get_current_model_id())

    def _apply_custom_state(self, custom_state: Dict[str, Any]) -> None:
        """应用自定义状态

        Args:
            custom_state: 自定义状态字典
        """
        last_model_id = custom_state.get("last_model_id")
        if last_model_id and self._manager.get_model(last_model_id):
            self._load_model(last_model_id)
