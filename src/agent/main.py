# -*- coding: utf-8 -*-
"""PyLogMaster Agent - 主程序入口

这是PyLogMaster Agent的应用程序入口点。
负责初始化QApplication、创建主窗口和系统托盘图标。
"""

import sys
from pathlib import Path

from PyQt5.QtWidgets import QApplication, QMessageBox
from PyQt5.QtCore import Qt

from ..ui.main_window import AgentMainWindow
from ..ui.tray_icon import SystemTrayIcon
from ..agent.app_logger import init_logger, get_logger
from ..agent.config_manager import ConfigManager


def _install_exception_hook(logger) -> None:
    """安装全局异常钩子

    捕获 Qt 事件循环中的未处理异常（如鼠标事件处理中的异常），
    并记录到日志文件。

    Args:
        logger: 日志记录器
    """
    # 保存原始的异常钩子
    original_hook = sys.excepthook

    def exception_hook(exctype, value, traceback):
        """全局异常处理钩子

        捕获所有未处理的异常，包括 Qt 事件循环中的异常。
        """
        # 记录异常到日志
        logger.error(
            f"未处理异常: {exctype.__name__}: {value}",
            "GlobalHook",
            exc=value
        )

        # 调用原始钩子（保持默认行为）
        original_hook(exctype, value, traceback)

    # 安装异常钩子
    sys.excepthook = exception_hook


def main():
    """主程序入口"""
    # 初始化日志
    log_dir = Path("logs")
    log_dir.mkdir(parents=True, exist_ok=True)
    init_logger(log_dir)
    logger = get_logger()

    # 安装全局异常钩子（捕获 Qt 事件循环中的异常）
    _install_exception_hook(logger)

    # 创建QApplication
    app = QApplication(sys.argv)
    app.setApplicationName("PyLogMaster Agent")
    app.setApplicationVersion("1.0.0")
    app.setOrganizationName("PyLogMaster")

    # 设置高DPI支持
    app.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    app.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    # 设置退出时最后一个窗口关闭时不退出应用（因为有托盘图标）
    app.setQuitOnLastWindowClosed(False)

    logger.info("应用程序启动中...", "Main")

    try:
        # 确定配置路径
        config_path = Path("config/agent_config.yaml")

        # 创建配置目录（如果不存在）
        config_path.parent.mkdir(parents=True, exist_ok=True)

        # 初始化配置管理器
        config_manager = ConfigManager(config_dir=config_path.parent)

        # 加载配置
        try:
            config = config_manager.load_config()
        except Exception as e:
            logger.warning(f"配置加载失败，使用默认配置: {e}", "Main")
            config = config_manager.get_default_config()
            # 保存默认配置
            config_manager.save_config(config)

        # 创建主窗口
        main_window = AgentMainWindow(config_path=config_path)
        main_window.show()

        logger.info("主窗口已创建", "Main")

        # 创建系统托盘图标
        tray_icon = SystemTrayIcon()
        tray_icon.show()

        logger.info("系统托盘已创建", "Main")

        # 连接托盘图标信号到主窗口
        tray_icon.show_window_requested.connect(main_window.show)
        tray_icon.hide_window_requested.connect(main_window.hide)
        tray_icon.start_monitoring_requested.connect(main_window.start_monitoring)
        tray_icon.stop_monitoring_requested.connect(main_window.stop_monitoring)
        tray_icon.quit_requested.connect(main_window.close)

        # 连接主窗口信号到托盘图标
        # 告警状态通过AlertManager更新托盘
        # 监控状态通过主窗口更新托盘

        # 将托盘图标设置到告警管理器，用于显示桌面通知
        if hasattr(main_window, 'alert_manager'):
            main_window.alert_manager.set_tray_icon(tray_icon)
            logger.debug("托盘图标已连接到告警管理器", "Main")

        # 恢复上次状态
        _restore_state(main_window, tray_icon, config_manager)

        logger.info("应用程序初始化完成", "Main")

        # 运行事件循环
        exit_code = app.exec_()

        # 清理资源
        _cleanup_resources(main_window, tray_icon)

        logger.info(f"应用程序退出，退出码: {exit_code}", "Main")
        sys.exit(exit_code)

    except Exception as e:
        logger.error(f"应用程序启动失败: {e}", "Main", exc=e)

        # 显示错误对话框
        QMessageBox.critical(
            None,
            "启动失败",
            f"应用程序启动失败:\n{e}\n\n请检查日志文件获取详细信息。"
        )
        sys.exit(1)


def _restore_state(main_window: AgentMainWindow, tray_icon: SystemTrayIcon,
                   config_manager: ConfigManager) -> None:
    """恢复上次状态

    Args:
        main_window: 主窗口
        tray_icon: 托盘图标
        config_manager: 配置管理器
    """
    from PyQt5.QtCore import QByteArray

    logger = get_logger()

    try:
        # 加载窗口状态
        state = config_manager.load_window_state()

        if state:
            # 恢复窗口位置和大小（从hex字符串转换）
            if "geometry" in state and state["geometry"]:
                geometry_bytes = bytes.fromhex(state["geometry"])
                main_window.restoreGeometry(QByteArray(geometry_bytes))

            # 恢复窗口状态（工具栏、Dock等）
            if "window_state" in state and state["window_state"]:
                state_bytes = bytes.fromhex(state["window_state"])
                main_window.restoreState(QByteArray(state_bytes))

            # 恢复托盘状态
            if "tray_enabled" in state and state["tray_enabled"]:
                # 如果配置为启动时最小化到托盘
                if state.get("start_minimized", False):
                    main_window.hide()

        # 初始托盘状态
        tray_icon.set_monitoring_state(False)

        logger.debug("上次状态已恢复", "Main")

    except Exception as e:
        logger.warning(f"恢复状态失败: {e}", "Main")


def _cleanup_resources(main_window: AgentMainWindow, tray_icon: SystemTrayIcon) -> None:
    """清理应用程序资源

    在应用程序退出时清理所有资源，包括：
    - 停止所有后台线程（采集器线程）
    - 停止所有定时器
    - 关闭数据库连接
    - 隐藏托盘图标
    - 刷新日志缓冲区

    Args:
        main_window: 主窗口
        tray_icon: 托盘图标
    """
    logger = get_logger()
    logger.info("开始清理应用程序资源...", "Main")

    try:
        # 1. 调用主窗口的资源清理方法
        # 这会停止监控、定时器、Dashboard刷新和关闭数据库连接
        if hasattr(main_window, '_cleanup_resources'):
            logger.debug("调用主窗口资源清理", "Main")
            main_window._cleanup_resources()

        # 2. 额外处理：确保采集器线程已停止
        # （虽然main_window._cleanup_resources已经处理，这里做双重确认）
        if hasattr(main_window, '_collector') and main_window._collector:
            collector = main_window._collector
            if hasattr(collector, 'isRunning') and collector.isRunning():
                logger.debug("确认采集器线程已停止", "Main")
                if hasattr(collector, 'wait'):
                    collector.wait(3000)  # 再等待3秒
                if collector.isRunning():
                    logger.warning("采集器线程未能正常结束", "Main")

        # 3. 隐藏并释放托盘图标
        if tray_icon:
            logger.debug("隐藏托盘图标", "Main")
            try:
                tray_icon.hide()
            except Exception as e:
                logger.warning(f"隐藏托盘图标失败: {e}", "Main")

        # 4. 确保所有日志刷新到磁盘
        try:
            if hasattr(logger, 'handler') and hasattr(logger.handler, 'flush'):
                logger.handler.flush()
        except Exception:
            pass  # 静默失败

        logger.info("应用程序资源清理完成", "Main")

    except Exception as e:
        logger.error(f"清理应用程序资源时出错: {e}", "Main", exc=e)


if __name__ == "__main__":
    main()
