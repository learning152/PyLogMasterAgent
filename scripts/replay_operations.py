"""
操作回放命令行工具

用于回放和分析操作日志文件

用法:
    python -m scripts.replay_operations --log-file logs/operation/2025-12-26.jsonl --mode dry-run
    python -m scripts.replay_operations --log-file logs/operation/2025-12-26.jsonl --analyze
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

# 添加项目根目录到路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import QTimer

from src.agent.operation_replayer import (
    ReplayMode,
    OperationReplayer,
    analyze_log_file,
)


def print_statistics(stats: dict) -> None:
    """打印统计信息"""
    print("\n" + "=" * 60)
    print("操作日志统计")
    print("=" * 60)

    print(f"\n总操作数: {stats['total']}")

    print("\n按窗口统计:")
    for window, count in sorted(stats['by_window'].items(), key=lambda x: x[1], reverse=True):
        print(f"  {window}: {count}")

    print("\n按动作类型统计:")
    for action, count in sorted(stats['by_action'].items(), key=lambda x: x[1], reverse=True):
        print(f"  {action}: {count}")

    print("\n按日志级别统计:")
    for level, count in sorted(stats['by_level'].items()):
        print(f"  {level}: {count}")

    if stats['errors'] > 0:
        print(f"\n错误操作数: {stats['errors']}")

    print("=" * 60 + "\n")


def print_result(result) -> None:
    """打印回放结果"""
    print("\n" + "=" * 60)
    print("回放结果")
    print("=" * 60)

    print(f"\n总操作数: {result.total_operations}")
    print(f"成功: {result.succeeded}")
    print(f"失败: {result.failed}")
    print(f"跳过: {result.skipped}")

    if result.errors:
        print(f"\n错误详情:")
        for error in result.errors[:10]:  # 只显示前10个错误
            print(f"  - {error}")
        if len(result.errors) > 10:
            print(f"  ... 还有 {len(result.errors) - 10} 个错误")

    print(f"\n开始时间: {result.start_time}")
    print(f"结束时间: {result.end_time}")
    print(f"耗时: {result.duration_ms} ms")

    print("=" * 60 + "\n")


def find_log_files(log_dir: Path) -> list[Path]:
    """查找日志目录中的所有日志文件"""
    if not log_dir.exists():
        return []

    jsonl_files = list(log_dir.glob("*.jsonl"))
    return sorted(jsonl_files, reverse=True)


def list_logs(log_dir: Path) -> None:
    """列出可用的日志文件"""
    print("\n" + "=" * 60)
    print(f"日志文件目录: {log_dir}")
    print("=" * 60)

    log_files = find_log_files(log_dir)

    if not log_files:
        print("\n没有找到日志文件\n")
        return

    print(f"\n找到 {len(log_files)} 个日志文件:\n")

    for i, log_file in enumerate(log_files, 1):
        stats = analyze_log_file(log_file)
        size_kb = log_file.stat().st_size / 1024 if log_file.exists() else 0

        print(f"{i}. {log_file.name}")
        print(f"   大小: {size_kb:.1f} KB")
        print(f"   操作数: {stats['total']}")
        print(f"   窗口数: {len(stats['by_window'])}")
        if stats['errors'] > 0:
            print(f"   错误数: {stats['errors']}")
        print()

    print("=" * 60 + "\n")


def replay_logs(
    log_file: Path,
    mode: ReplayMode,
    verbose: bool = False,
) -> None:
    """回放操作日志"""
    if not log_file.exists():
        print(f"错误: 日志文件不存在: {log_file}")
        return

    print(f"\n正在加载日志文件: {log_file}")
    print(f"回放模式: {mode.value}")

    # 创建 QApplication（PyQt5 需要）
    app = QApplication.instance() or QApplication([])

    # 创建回放器
    replayer = OperationReplayer(log_file)

    # 设置进度回调
    if verbose:
        replayer.progress_updated.connect(lambda cur, total: print(f"\r进度: {cur}/{total}", end=""))
        replayer.operation_completed.connect(lambda desc, ok: print(f"\n{desc}: {'成功' if ok else '失败'}"))

    # 执行回放
    result = replayer.replay(mode)

    if verbose:
        print()  # 换行

    print_result(result)

    # 返回退出码
    if result.failed > 0:
        sys.exit(1)


def analyze_logs(log_file: Path, output_file: Optional[Path] = None) -> None:
    """分析操作日志"""
    if not log_file.exists():
        print(f"错误: 日志文件不存在: {log_file}")
        return

    print(f"\n正在分析日志文件: {log_file}")

    stats = analyze_log_file(log_file)
    print_statistics(stats)

    # 输出到文件
    if output_file:
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(stats, f, ensure_ascii=False, indent=2)
        print(f"分析结果已保存到: {output_file}")


def export_logs(log_file: Path, output_file: Path, format_type: str = "json") -> None:
    """导出操作日志"""
    if not log_file.exists():
        print(f"错误: 日志文件不存在: {log_file}")
        return

    print(f"\n正在导出日志文件: {log_file}")

    # 读取日志
    operations = []
    with open(log_file, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    operations.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

    if format_type == "json":
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(operations, f, ensure_ascii=False, indent=2)
    elif format_type == "jsonl":
        # 直接复制文件
        import shutil
        shutil.copy(log_file, output_file)
    elif format_type == "txt":
        with open(output_file, "w", encoding="utf-8") as f:
            for op in operations:
                timestamp = op.get("timestamp", "")
                level = op.get("level", "")
                window = op.get("window", "")
                action = op.get("action", "")
                f.write(f"[{timestamp}] {level} {window}:{action}\n")
                if op.get("details"):
                    f.write(f"  Details: {json.dumps(op['details'], ensure_ascii=False)}\n")

    print(f"日志已导出到: {output_file} ({len(operations)} 条记录)")


def main():
    """主函数"""
    parser = argparse.ArgumentParser(
        description="操作日志回放工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 列出所有日志文件
  python -m scripts.replay_operations --list

  # 分析日志文件
  python -m scripts.replay_operations --log-file logs/operation/2025-12-26.jsonl --analyze

  # Dry-run 模式回放
  python -m scripts.replay_operations --log-file logs/operation/2025-12-26.jsonl --mode dry-run

  # 导出为 JSON
  python -m scripts.replay_operations --log-file logs/operation/2025-12-26.jsonl --export operations.json

  # 导出为文本
  python -m scripts.replay_operations --log-file logs/operation/2025-12-26.jsonl --export operations.txt --format txt
        """
    )

    parser.add_argument(
        "--log-file", "-f",
        type=Path,
        help="操作日志文件路径 (.jsonl)",
    )

    parser.add_argument(
        "--log-dir",
        type=Path,
        default=Path("logs/operation"),
        help="日志目录路径 (默认: logs/operation)",
    )

    parser.add_argument(
        "--mode", "-m",
        type=str,
        choices=["dry-run", "replay", "validate"],
        default="dry-run",
        help="回放模式 (默认: dry-run)",
    )

    parser.add_argument(
        "--analyze", "-a",
        action="store_true",
        help="分析日志文件",
    )

    parser.add_argument(
        "--list", "-l",
        action="store_true",
        help="列出可用的日志文件",
    )

    parser.add_argument(
        "--export", "-e",
        type=Path,
        help="导出日志到指定文件",
    )

    parser.add_argument(
        "--format",
        type=str,
        choices=["json", "jsonl", "txt"],
        default="json",
        help="导出格式 (默认: json)",
    )

    parser.add_argument(
        "--output", "-o",
        type=Path,
        help="分析结果输出文件",
    )

    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="详细输出",
    )

    args = parser.parse_args()

    # 列出日志文件
    if args.list:
        list_logs(args.log_dir)
        return

    # 需要日志文件参数
    if not args.log_file:
        parser.error("--log-file 是必需的参数（使用 --list 查看可用日志）")

    # 分析模式
    if args.analyze:
        analyze_logs(args.log_file, args.output)
        return

    # 导出模式
    if args.export:
        export_logs(args.log_file, args.export, args.format)
        return

    # 回放模式
    mode = ReplayMode(args.mode)
    replay_logs(args.log_file, mode, args.verbose)


if __name__ == "__main__":
    main()
