# -*- coding: utf-8 -*-
"""操作日志记录器

记录Agent运行日志，用于排错和审计。
支持按小时滚动、连续日志去重、自动清理、错误快照功能。

新日志目录结构:
logs/
├── operation/           # 操作日志（按小时分类）
│   ├── agent_20241226_12h.log
│   ├── agent_20241226_13h.log
│   └── ...
├── archive/             # 归档日志（按天分类，保留3天）
│   ├── agent_20241226.log
│   └── ...
└── error/               # 错误快照
    ├── error_20241226.log
    └── ...

日志类型:
- 启动/关闭日志
- 采集日志
- 规则引擎日志
- 异常检测日志
- AI分析日志
- 告警日志
- 数据库日志
- 配置变更日志
"""

import logging
import logging.handlers
import threading
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Callable, Dict, Any, List
import json
import traceback
import time


class DedupHandler(logging.Handler):
    """日志去重处理器

    当连续出现相似模式的日志时，自动压缩输出：
    - 输出前3条原始日志
    - 从第4条开始计数，不输出
    - 遇到不同日志时，输出压缩汇总（如：System -> record_id=898）

    支持模式识别，将动态变化的值（如record_id=1,2,3...）识别为同一模式。
    支持采样模式，对高频日志进行概率采样。
    """

    # 需要提取为参数的日志模式
    PATTERNS = [
        (r'更新采集位置:\s*(\w+)\s*->\s*record_id=(\d+)', 'channel', 'record_id'),
        (r'采集完成\s*\[(\w+)\]:\s*(\d+)条事件', 'source', 'count'),
        (r'规则触发\s*\[(\w+)\]:\s*事件ID=(\d+)', 'rule', 'event_id'),
        (r'数据库(\w+)\s*\[(\w+)\]', 'operation', 'table'),
    ]

    # 采样配置：日志模式关键词 -> 采样率 (0.0-1.0)
    # 采样率 0.1 表示只记录 10% 的此类日志
    SAMPLING_RATES = {
        '更新采集位置:': 0.05,      # 5% 采样，采集位置更新非常频繁
        '批次放入缓存池': 0.1,       # 10% 采样
        '从缓存池取出批次': 0.1,     # 10% 采样
    }

    def __init__(self, handler: logging.Handler, threshold: int = 3, enable_sampling: bool = True):
        """初始化去重处理器

        Args:
            handler: 底层日志处理器
            threshold: 去重阈值，连续多少条相似日志时开始压缩
            enable_sampling: 是否启用采样模式
        """
        super().__init__()
        self._handler = handler
        self._threshold = threshold
        self._enable_sampling = enable_sampling
        # 继承底层handler的级别，确保只有符合条件的日志才会被处理
        if hasattr(handler, 'level'):
            self.setLevel(handler.level)
        self._last_pattern: Optional[str] = None
        self._last_template: Optional[str] = None
        self._last_count = 0
        self._last_level = 0
        self._last_params: Dict[str, Any] = {}
        self._first_occurrence: Optional[logging.LogRecord] = None
        self._lock = threading.Lock()
        # 采样计数器：记录每种模式的实际记录次数
        self._sampling_counters: Dict[str, int] = {}

    def _should_sample(self, msg: str, level: int) -> bool:
        """检查日志是否应该被采样（跳过记录）

        Args:
            msg: 日志消息
            level: 日志级别

        Returns:
            True 表示应该跳过（被采样掉），False 表示应该记录
        """
        # 只对 DEBUG 和 INFO 级别进行采样，WARNING 及以上始终记录
        if level >= logging.WARNING:
            return False

        if not self._enable_sampling:
            return False

        # 检查消息是否匹配采样配置
        for keyword, rate in self.SAMPLING_RATES.items():
            if keyword in msg:
                # 使用简单的哈希采样，确保相同的消息有一致的结果
                msg_hash = hash(msg) % 100
                return msg_hash >= int(rate * 100)

        return False

    def emit(self, record: logging.LogRecord) -> None:
        """处理日志记录

        Args:
            record: 日志记录
        """
        # 级别过滤：只有符合级别条件的日志才会被处理
        if record.levelno < self.level:
            return

        msg = record.getMessage()

        # 采样检查：对高频日志进行概率采样
        if self._should_sample(msg, record.levelno):
            return  # 跳过这条日志

        with self._lock:
            current_level = record.levelno

            # 提取日志模式和模板
            pattern_info = self._extract_pattern(msg)
            current_pattern = pattern_info['pattern']
            current_template = pattern_info['template']
            current_params = pattern_info['params']

            # 检查是否与上一条属于同一模式
            is_same_pattern = (
                self._last_pattern is not None and
                current_pattern == self._last_pattern and
                current_level == self._last_level and
                current_template == self._last_template
            )

            if is_same_pattern:
                # 同一模式，增加计数
                self._last_count += 1
                self._last_params = current_params

                # 输出前threshold条原始日志
                if self._last_count <= self._threshold:
                    self._handler.emit(record)
            else:
                # 不同模式，先处理之前的累积
                self._flush_accumulated(record)

                # 输出当前消息
                self._handler.emit(record)

                # 重置状态（当前消息作为新模式的开始）
                self._last_count = 1
                self._last_pattern = current_pattern
                self._last_template = current_template
                self._last_params = current_params
                self._last_level = current_level
                self._first_occurrence = record

    def _flush_accumulated(self, current_record: logging.LogRecord) -> None:
        """刷新累积的日志

        当遇到不同日志时，输出压缩汇总。

        Args:
            current_record: 当前日志记录（用于时间戳）
        """
        if self._last_count > self._threshold and self._first_occurrence is not None:
            # 有累积的日志需要输出压缩汇总
            summary = self._generate_summary()
            if summary:
                # 使用当前记录的时间戳
                summary_record = logging.LogRecord(
                    name=self._first_occurrence.name,
                    level=self._last_level,
                    pathname=self._first_occurrence.pathname,
                    lineno=self._first_occurrence.lineno,
                    msg=summary,
                    args=(),
                    exc_info=None
                )
                summary_record.created = current_record.created
                summary_record.msecs = current_record.msecs
                self._handler.emit(summary_record)

    def _generate_summary(self) -> Optional[str]:
        """生成压缩汇总消息

        根据累积的日志类型生成汇总信息。

        Returns:
            汇总消息字符串
        """
        if not self._last_template or not self._last_params:
            return None

        # 根据不同模式生成不同的汇总格式
        if 'record_id' in self._last_params:
            channel = self._last_params.get('channel', 'Unknown')
            record_id = self._last_params.get('record_id', 0)
            return f"{channel} -> record_id={record_id}"

        elif 'count' in self._last_params and 'source' in self._last_params:
            # 采集完成类日志
            source = self._last_params.get('source', 'Unknown')
            count = self._last_params.get('count', 0)
            return f"{source} -> {count}条事件"

        elif 'event_id' in self._last_params and 'rule' in self._last_params:
            # 规则触发类日志
            rule = self._last_params.get('rule', 'Unknown')
            event_id = self._last_params.get('event_id', 0)
            return f"{rule} -> 事件ID={event_id}"

        # 默认汇总格式
        return f"... 省略 {self._last_count - self._threshold} 条重复日志"

    def _extract_pattern(self, msg: str) -> Dict[str, Any]:
        """提取日志模式和参数

        Args:
            msg: 日志消息

        Returns:
            包含 pattern, template, params 的字典

        注意:
            template用于识别是否为相同模式的日志。
            只有连续变化的参数（如record_id）会被替换为占位符，
            而标识性参数（如channel、source）会被保留在template中，
            以区分不同的日志源。
        """
        for pattern, *param_names in self.PATTERNS:
            match = re.search(pattern, msg)
            if match:
                groups = match.groups()
                params = {}
                for i, name in enumerate(param_names):
                    if i < len(groups):
                        params[name] = groups[i]

                # 生成模板（只替换动态变化的参数）
                # 标识性参数（第一个参数，如channel、source）保留
                # 动态参数（第二个参数，如record_id、count）替换为占位符
                template = msg
                if len(groups) >= 2 and len(param_names) >= 2:
                    # 只替换最后一个参数（通常是动态变化的）
                    dynamic_group = groups[-1]
                    dynamic_param = param_names[-1]
                    template = template.replace(dynamic_group, f'{{{dynamic_param}}}', 1)

                return {
                    'pattern': pattern,
                    'template': template,
                    'params': params
                }

        # 未匹配到已知模式，返回原消息
        return {
            'pattern': None,
            'template': msg,
            'params': {}
        }

    def flush(self) -> None:
        """刷新缓冲区"""
        # 刷新前先输出累积的日志
        with self._lock:
            if self._last_count > self._threshold:
                summary = self._generate_summary()
                if summary:
                    # 使用当前时间
                    import time
                    now = time.time()
                    summary_record = logging.LogRecord(
                        name=self._first_occurrence.name if self._first_occurrence else "agent",
                        level=self._last_level,
                        pathname="",
                        lineno=0,
                        msg=summary,
                        args=(),
                        exc_info=None
                    )
                    summary_record.created = now
                    summary_record.msecs = int((now % 1) * 1000)
                    self._handler.emit(summary_record)
        self._handler.flush()

    def close(self) -> None:
        """关闭处理器"""
        self.flush()
        self._handler.close()
        super().close()


class AppLogger:
    """操作日志记录器

    记录Agent运行期间的各类操作日志，支持多级别输出、
    文件按小时滚动、连续日志去重、自动清理和错误快照功能。
    """

    # 日志级别常量
    DEBUG = logging.DEBUG
    INFO = logging.INFO
    WARNING = logging.WARNING
    ERROR = logging.ERROR
    CRITICAL = logging.CRITICAL

    # 日志级别名称映射
    LEVEL_NAMES = {
        DEBUG: "DEBUG",
        INFO: "INFO",
        WARNING: "WARNING",
        ERROR: "ERROR",
        CRITICAL: "CRITICAL"
    }

    # 日志保留天数
    RETENTION_DAYS = 3

    # 默认日志级别（可在初始化时通过配置覆盖）
    DEFAULT_LOG_LEVEL = logging.INFO

    def __init__(self, log_dir: Path, app_name: str = "agent", initial_level: int = None, _skip_init_log: bool = False):
        """初始化日志记录器

        Args:
            log_dir: 日志文件根目录
            app_name: 应用名称，用于日志文件命名
            initial_level: 初始日志级别（None则使用DEFAULT_LOG_LEVEL）
            _skip_init_log: 是否跳过初始化日志（内部使用）
        """
        self.log_dir = Path(log_dir)
        self.app_name = app_name
        self._error_snapshot_callback: Optional[Callable] = None
        self._error_snapshots: list = []
        self._max_snapshots = 100  # 最多保留100个错误快照
        self._initial_level = initial_level or self.DEFAULT_LOG_LEVEL

        # 创建子目录
        self._operation_dir = self.log_dir / "operation"
        self._error_dir = self.log_dir / "error"

        for dir_path in [self._operation_dir, self._error_dir]:
            dir_path.mkdir(parents=True, exist_ok=True)

        # 初始化logger
        self.logger = self._setup_logger()

        # 应用初始日志级别
        if self._initial_level != logging.DEBUG:
            self.set_level(self._initial_level)

        # 启动时立即清理过期日志
        self._cleanup_old_logs()

        # 启动清理线程（每小时执行一次）
        self._start_cleanup_thread()

        # 记录启动日志（除非跳过）
        if not _skip_init_log:
            level_name = self.LEVEL_NAMES.get(self._initial_level, "INFO")
            self.info(f"AppLogger初始化完成，日志级别: {level_name}", "AppLogger")

    def _setup_logger(self) -> logging.Logger:
        """初始化日志记录器

        Returns:
            配置好的logging.Logger实例
        """
        logger = logging.getLogger(self.app_name)

        # 防止重复添加handler
        if logger.handlers:
            return logger

        logger.setLevel(logging.DEBUG)
        logger.propagate = False

        # 日志格式: 时间戳 | 级别 | 模块名 | 线程ID | 消息
        formatter = logging.Formatter(
            '%(asctime)s.%(msecs)03d | %(levelname)-8s | %(name)-25s | '
            'Thread-%(thread)d | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )

        # 生成当前小时的时间戳文件名
        current_hour_suffix = datetime.now().strftime("%y%m%d%H")

        # 1. 控制台处理器（开发调试）
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.DEBUG)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

        # 2. 操作日志处理器（按小时滚动）
        # 文件名格式: agent_25122613.log (YYMMDDHH) - 初始就使用按小时命名
        operation_log = self._operation_dir / f"{self.app_name}_{current_hour_suffix}.log"
        hour_handler = logging.handlers.TimedRotatingFileHandler(
            operation_log,
            when='H',           # 按小时滚动
            interval=1,         # 每1小时
            backupCount=24 * 3, # 保留72小时（3天）
            encoding='utf-8'
        )
        # 自定义文件名格式: agent_25122613.log
        hour_handler.namer = self._get_hour_log_name
        hour_handler.setLevel(logging.DEBUG)
        hour_handler.setFormatter(formatter)

        # 包装去重处理器
        dedup_handler = DedupHandler(hour_handler, threshold=3)
        logger.addHandler(dedup_handler)

        # 3. 错误日志处理器（单独记录，按小时滚动，带去重）
        # 文件名格式: agent_error_25122613.log - 初始就使用按小时命名
        error_log = self._error_dir / f"{self.app_name}_error_{current_hour_suffix}.log"
        base_error_handler = logging.handlers.TimedRotatingFileHandler(
            error_log,
            when='H',           # 按小时滚动
            interval=1,
            backupCount=24 * 3, # 保留72小时
            encoding='utf-8'
        )
        # 使用相同的命名规则
        base_error_handler.namer = lambda name: self._get_hour_log_name(name, prefix="error_")
        base_error_handler.setLevel(logging.ERROR)
        base_error_handler.setFormatter(formatter)

        # 错误日志也包装去重处理器
        error_dedup_handler = DedupHandler(base_error_handler, threshold=3)
        logger.addHandler(error_dedup_handler)

        return logger

    def _get_hour_log_name(self, default_name: str, prefix: str = "") -> str:
        """生成按小时分类的日志文件名

        Args:
            default_name: 默认文件名，格式: agent_25122613.log.2025-12-26_13
            prefix: 文件名前缀（如 error_）

        Returns:
            格式化后的文件名，如: agent_25122613.log 或 agent_error_25122613.log
        """
        # default_name 格式: agent_25122613.log.2025-12-26_13
        # 转换为: agent_25122614.log（下一小时）
        base = self.app_name
        if prefix:
            base = f"{base}_{prefix}"

        parts = default_name.split('.')

        if len(parts) >= 3:
            # 提取日期和时间
            date_time = parts[-2]  # 2025-12-26_13
            date_parts = date_time.split('_')
            if len(date_parts) == 2:
                # 2025-12-26 -> 251226
                date = date_parts[0].replace('-', '')  # 20251226
                date = date[2:]  # 251226 (去掉century)
                hour = date_parts[1].zfill(2)  # 13 -> 13
                return f"{base}_{date}{hour}.log"

        return default_name

    def _start_cleanup_thread(self) -> None:
        """启动日志清理线程"""
        def cleanup_worker():
            """清理工作线程"""
            while True:
                try:
                    self._cleanup_old_logs()
                    # 每小时检查一次
                    time.sleep(3600)
                except Exception:
                    # 静默处理错误，避免影响主程序
                    time.sleep(3600)

        cleanup_thread = threading.Thread(target=cleanup_worker, daemon=True)
        cleanup_thread.start()

    def _cleanup_old_logs(self) -> None:
        """清理过期日志文件

        删除 RETENTION_DAYS 天之前的日志文件。
        新文件名格式: agent_25122613.log (YYMMDDHH)
        """
        cutoff_date = datetime.now() - timedelta(days=self.RETENTION_DAYS)

        # 清理操作日志目录
        for log_file in self._operation_dir.glob("*.log"):
            try:
                # 从文件名提取日期: agent_25122613.log
                # 8位数字: YYMMDDHH，前6位是 YYMMDD
                match = re.search(r'(\d{6})\d{2}', log_file.name)
                if match:
                    # 将251226转换为2025-12-26
                    date_str = match.group(1)  # 251226
                    year = 2000 + int(date_str[:2])  # 2025
                    month = int(date_str[2:4])  # 12
                    day = int(date_str[4:6])  # 26
                    file_date = datetime(year, month, day)
                    if file_date < cutoff_date:
                        log_file.unlink()
            except Exception:
                pass

        # 清理错误日志目录
        for log_file in self._error_dir.glob("*.log*"):
            try:
                # 错误日志文件名格式: agent_error_25122613.log
                match = re.search(r'(\d{6})\d{2}', log_file.name)
                if match:
                    date_str = match.group(1)  # 251226
                    year = 2000 + int(date_str[:2])  # 2025
                    month = int(date_str[2:4])  # 12
                    day = int(date_str[4:6])  # 26
                    file_date = datetime(year, month, day)
                    if file_date < cutoff_date:
                        log_file.unlink()
            except Exception:
                pass

    def debug(self, msg: str, module: str = "") -> None:
        """记录DEBUG级别日志

        Args:
            msg: 日志消息
            module: 模块名称
        """
        self._log(logging.DEBUG, msg, module)

    def info(self, msg: str, module: str = "") -> None:
        """记录INFO级别日志

        Args:
            msg: 日志消息
            module: 模块名称
        """
        self._log(logging.INFO, msg, module)

    def warning(self, msg: str, module: str = "") -> None:
        """记录WARNING级别日志

        Args:
            msg: 日志消息
            module: 模块名称
        """
        self._log(logging.WARNING, msg, module)

    def error(self, msg: str, module: str = "", exc: Optional[Exception] = None) -> None:
        """记录ERROR级别日志

        Args:
            msg: 日志消息
            module: 模块名称
            exc: 异常对象
        """
        self._log(logging.ERROR, msg, module, exc)

    def critical(self, msg: str, module: str = "", exc: Optional[Exception] = None) -> None:
        """记录CRITICAL级别日志

        Args:
            msg: 日志消息
            module: 模块名称
            exc: 异常对象
        """
        self._log(logging.CRITICAL, msg, module, exc)

    def _log(
        self,
        level: int,
        msg: str,
        module: str = "",
        exc: Optional[Exception] = None
    ) -> None:
        """内部日志记录方法

        Args:
            level: 日志级别
            msg: 日志消息
            module: 模块名称
            exc: 异常对象
        """
        # 构造logger名称
        logger_name = f"{self.app_name}.{module}" if module else self.app_name
        logger = logging.getLogger(logger_name)

        # 记录日志
        if exc:
            logger.log(level, f"{msg} - {str(exc)}", exc_info=True)
        else:
            logger.log(level, msg)

        # ERROR及以上级别自动创建错误快照
        if level >= logging.ERROR:
            self._create_error_snapshot(level, module, msg, exc)

    def _create_error_snapshot(
        self,
        level: int,
        module: str,
        msg: str,
        exc: Optional[Exception]
    ) -> None:
        """创建错误快照

        ERROR及以上级别时自动触发，记录当前系统状态。

        Args:
            level: 日志级别
            module: 模块名称
            msg: 日志消息
            exc: 异常对象
        """
        snapshot = {
            "timestamp": datetime.now().isoformat(),
            "level": self.LEVEL_NAMES.get(level, "UNKNOWN"),
            "module": module,
            "message": msg,
            "exception_type": type(exc).__name__ if exc else None,
            "exception_message": str(exc) if exc else None,
            "traceback": traceback.format_exception(type(exc), exc, exc.__traceback__) if exc else None
        }

        # 保存到内存快照列表
        self._error_snapshots.append(snapshot)
        if len(self._error_snapshots) > self._max_snapshots:
            self._error_snapshots.pop(0)

        # 触发回调
        if self._error_snapshot_callback:
            try:
                self._error_snapshot_callback(snapshot)
            except Exception:
                pass  # 防止回调失败影响主流程

    def set_level(self, level: int) -> None:
        """热重载日志级别

        无需重启即可动态调整日志级别。

        Args:
            level: 日志级别（DEBUG/INFO/WARNING/ERROR/CRITICAL）
        """
        self.logger.setLevel(level)
        for handler in self.logger.handlers:
            if isinstance(handler, DedupHandler):
                handler._handler.setLevel(level)
            else:
                handler.setLevel(level)

        self.info(f"日志级别已更改为: {self.LEVEL_NAMES.get(level, str(level))}", "AppLogger")

    def set_error_snapshot_callback(self, callback: Callable[[Dict], None]) -> None:
        """设置错误快照回调

        当ERROR及以上级别日志产生时，会调用此回调。

        Args:
            callback: 回调函数，接收错误快照字典
        """
        self._error_snapshot_callback = callback

    def get_error_snapshots(self, limit: int = 10) -> list:
        """获取最近的错误快照

        Args:
            limit: 返回快照数量限制

        Returns:
            错误快照列表
        """
        return self._error_snapshots[-limit:]

    def clear_error_snapshots(self) -> None:
        """清空错误快照"""
        self._error_snapshots.clear()

    def get_operation_log_files(self) -> List[Path]:
        """获取所有操作日志文件列表

        Returns:
            操作日志文件路径列表
        """
        return list(self._operation_dir.glob("*.log"))

    def get_error_log_files(self) -> List[Path]:
        """获取所有错误日志文件列表

        Returns:
            错误日志文件路径列表
        """
        return list(self._error_dir.glob("*.log"))


# ============ 全局日志实例管理 ============

_app_logger: Optional[AppLogger] = None
_logger_lock = threading.Lock()


def get_logger(log_dir: Optional[Path] = None, app_name: str = "agent") -> AppLogger:
    """获取全局日志实例（单例模式）

    Args:
        log_dir: 日志目录，首次调用时必需
        app_name: 应用名称

    Returns:
        AppLogger实例
    """
    global _app_logger
    with _logger_lock:
        if _app_logger is None:
            if log_dir is None:
                log_dir = Path("./logs")
            _app_logger = AppLogger(log_dir, app_name)
        return _app_logger


def init_logger(log_dir: Path, app_name: str = "agent") -> AppLogger:
    """初始化全局日志记录器

    Args:
        log_dir: 日志目录
        app_name: 应用名称

    Returns:
        AppLogger实例
    """
    global _app_logger
    with _logger_lock:
        # 只有在尚未初始化或参数变化时才创建新实例
        if _app_logger is None:
            _app_logger = AppLogger(log_dir, app_name)
        elif _app_logger.log_dir != Path(log_dir) or _app_logger.app_name != app_name:
            # 参数变化，重新初始化（但不记录重复的初始化日志）
            _app_logger = AppLogger(log_dir, app_name, _skip_init_log=True)
        return _app_logger


def shutdown_logger() -> None:
    """关闭日志记录器

    优雅关闭所有日志处理器，确保日志写入完成。
    """
    global _app_logger
    with _logger_lock:
        if _app_logger is not None:
            for handler in _app_logger.logger.handlers[:]:
                handler.close()
                _app_logger.logger.removeHandler(handler)
            _app_logger.info("AppLogger已关闭", "AppLogger")
            _app_logger = None


# ============ 便捷函数 ============

def log_debug(msg: str, module: str = "") -> None:
    """记录DEBUG级别日志的便捷函数"""
    get_logger().debug(msg, module)


def log_info(msg: str, module: str = "") -> None:
    """记录INFO级别日志的便捷函数"""
    get_logger().info(msg, module)


def log_warning(msg: str, module: str = "") -> None:
    """记录WARNING级别日志的便捷函数"""
    get_logger().warning(msg, module)


def log_error(msg: str, module: str = "", exc: Optional[Exception] = None) -> None:
    """记录ERROR级别日志的便捷函数"""
    get_logger().error(msg, module, exc)


def log_critical(msg: str, module: str = "", exc: Optional[Exception] = None) -> None:
    """记录CRITICAL级别日志的便捷函数"""
    get_logger().critical(msg, module, exc)


def log_startup() -> None:
    """记录Agent启动日志"""
    get_logger().info("=" * 50, "Agent")
    get_logger().info("Agent启动", "Agent")
    get_logger().info(f"启动时间: {datetime.now().isoformat()}", "Agent")


def log_shutdown() -> None:
    """记录Agent关闭日志"""
    get_logger().info("Agent关闭", "Agent")
    get_logger().info(f"关闭时间: {datetime.now().isoformat()}", "Agent")
    get_logger().info("=" * 50, "Agent")


def log_collection(count: int, source: str, duration_ms: float = 0, error: str = "") -> None:
    """记录日志采集日志

    Args:
        count: 采集的事件数量
        source: 日志源名称
        duration_ms: 采集耗时（毫秒）
        error: 错误信息（如果有）
    """
    if error:
        get_logger().error(f"采集失败 [{source}]: {error}", "Collector")
    else:
        get_logger().info(f"采集完成 [{source}]: {count}条事件, 耗时{duration_ms:.1f}ms", "Collector")


def log_rule_trigger(rule_name: str, event_id: int, severity: str) -> None:
    """记录规则触发日志

    Args:
        rule_name: 规则名称
        event_id: 触发的事件ID
        severity: 严重级别
    """
    get_logger().warning(f"规则触发 [{rule_name}]: 事件ID={event_id}, 级别={severity}", "RuleEngine")


def log_anomaly_detection(score: int, reasons: list) -> None:
    """记录异常检测日志

    Args:
        score: 异常分数
        reasons: 异常原因列表
    """
    get_logger().warning(f"检测到异常: 分数={score}, 原因={reasons}", "AnomalyDetector")


def log_ai_analysis(count: int, duration_ms: float, success: bool, error: str = "") -> None:
    """记录AI分析日志

    Args:
        count: 分析的事件数量
        duration_ms: 分析耗时（毫秒）
        success: 是否成功
        error: 错误信息（如果有）
    """
    if success:
        get_logger().info(f"AI分析完成: {count}条事件, 耗时{duration_ms:.1f}ms", "AIAnalyzer")
    else:
        get_logger().error(f"AI分析失败: {error}", "AIAnalyzer")


def log_alert(rule_name: str, message: str, sent: bool, error: str = "") -> None:
    """记录告警日志

    Args:
        rule_name: 触发规则的名称
        message: 告警消息
        sent: 是否成功发送
        error: 错误信息（如果有）
    """
    if sent:
        get_logger().warning(f"告警发送成功 [{rule_name}]: {message}", "AlertManager")
    else:
        get_logger().error(f"告警发送失败 [{rule_name}]: {error}", "AlertManager")


def log_database(operation: str, table: str, duration_ms: float = 0, error: str = "") -> None:
    """记录数据库操作日志

    Args:
        operation: 操作类型（query/insert/update/delete）
        table: 表名
        duration_ms: 操作耗时（毫秒）
        error: 错误信息（如果有）
    """
    if error:
        get_logger().error(f"数据库{operation}失败 [{table}]: {error}", "Database")
    else:
        get_logger().debug(f"数据库{operation} [{table}], 耗时{duration_ms:.1f}ms", "Database")


def log_config_change(key: str, old_value: Any, new_value: Any) -> None:
    """记录配置变更日志

    Args:
        key: 配置键
        old_value: 旧值
        new_value: 新值
    """
    get_logger().info(f"配置变更: {key} = {old_value} -> {new_value}", "Config")


def log_ui_action(
    panel: str,
    action: str,
    data: Any = None,
    module: str = "UI",
    level: int = logging.INFO
) -> None:
    """记录UI操作的详细日志

    Args:
        panel: 面板名称（如：ConfigDialog、EventFilterPanel、EventsListWidget等）
        action: 操作类型（如：保存、加载、应用、取消、选中、切换等）
        data: 操作相关的数据结构（会被转换为JSON字符串）
        module: 模块名称
        level: 日志级别（默认INFO）

    Examples:
        >>> log_ui_action("ConfigDialog", "保存", {"interval": 60, "enabled": True})
        >>> log_ui_action("EventFilterPanel", "选中", {"source": "Application", "levels": ["Error", "Warning"]})
        >>> log_ui_action("EventsListWidget", "刷新", {"count": 150, "filtered": 10})
    """
    logger = get_logger()

    # 格式化数据结构
    if data is None:
        data_str = "{}"
    elif isinstance(data, (str, int, float, bool)):
        data_str = str(data)
    elif isinstance(data, dict):
        # 简化的字典显示，只显示键和值摘要
        formatted_items = []
        for k, v in data.items():
            if isinstance(v, list):
                formatted_items.append(f"{k}=[{len(v)}项]")
            elif isinstance(v, dict):
                formatted_items.append(f"{k}=<{len(v)}个键>")
            else:
                formatted_items.append(f"{k}={v}")
        data_str = "{" + ", ".join(formatted_items) + "}"
    elif isinstance(data, (list, tuple)):
        data_str = f"[{len(data)}项]"
    else:
        data_str = str(data)

    # 日志格式: [面板名称] 操作[类型] {数据结构}
    message = f"[{panel}] {action} {{{data_str}}}"
    logger._log(level, message, module)


def log_ui_state(
    panel: str,
    state: Dict[str, Any],
    module: str = "UI"
) -> None:
    """记录UI面板状态快照

    Args:
        panel: 面板名称
        state: 面板当前状态（所有关键字段）
        module: 模块名称

    Examples:
        >>> log_ui_state("ConfigDialog", {"interval": 60, "sources": ["Application", "System"]})
        >>> log_ui_state("EventFilterPanel", {"source": "Application", "levels": ["Error"], "days": 7})
    """
    logger = get_logger()

    # 格式化状态数据
    formatted_state = []
    for key, value in state.items():
        if isinstance(value, list):
            if len(value) <= 3:
                formatted_state.append(f"{key}={value}")
            else:
                formatted_state.append(f"{key}=[{', '.join(map(str, value[:3]))}, ...({len(value)}项)]")
        elif isinstance(value, dict):
            formatted_state.append(f"{key}=<dict>")
        elif isinstance(value, bool):
            formatted_state.append(f"{key}={'是' if value else '否'}")
        else:
            formatted_state.append(f"{key}={value}")

    state_str = ", ".join(formatted_state)
    message = f"[{panel}] 当前状态: {state_str}"
    logger._log(logging.DEBUG, message, module)


def log_ui_error(
    panel: str,
    action: str,
    error: str,
    exc: Optional[Exception] = None,
    module: str = "UI"
) -> None:
    """记录UI操作错误

    Args:
        panel: 面板名称
        action: 操作类型
        error: 错误描述
        exc: 异常对象（可选）
        module: 模块名称

    Examples:
        >>> log_ui_error("ConfigDialog", "保存配置", "验证失败: 集合间隔不能为负")
    """
    logger = get_logger()
    message = f"[{panel}] {action} 失败: {error}"
    logger._log(logging.ERROR, message, module, exc)
