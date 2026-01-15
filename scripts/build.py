# -*- coding: utf-8 -*-
"""
PyLogMaster Agent 打包脚本

用于将应用程序打包为独立的 Windows 可执行文件。
"""

import os
import sys
import shutil
import subprocess
from pathlib import Path


def clean_build_dirs():
    """清理构建目录"""
    project_root = Path(__file__).parent.parent
    build_dirs = [
        project_root / 'build',
        project_root / 'dist',
        project_root / '__pycache__',
    ]

    def handle_remove_readonly(func, path, exc):
        """处理只读文件和Windows保留名"""
        import stat
        try:
            os.chmod(path, stat.S_IWRITE)
            func(path)
        except Exception:
            # Windows保留设备名（如nul, con, prn等）无法删除
            # 跳过这些文件
            pass

    for dir_path in build_dirs:
        if dir_path.exists():
            try:
                # 先尝试删除目录内所有可删除的文件
                for item in dir_path.rglob('*'):
                    try:
                        if item.is_file():
                            item.unlink()
                        elif item.is_dir():
                            shutil.rmtree(item, onerror=handle_remove_readonly)
                    except Exception:
                        pass  # 跳过无法删除的项目
                # 最后删除目录本身
                dir_path.rmdir() if dir_path.exists() else None
                print(f"[INFO] 已清理: {dir_path}")
            except Exception as e:
                print(f"[WARNING] 无法完全清理 {dir_path}: {e}")
                # 如果是dist目录且包含nul等保留名，尝试使用subprocess清理
                if dir_path.name == 'dist':
                    try:
                        subprocess.run(['cmd', '/c', 'rd', '/s', '/q', str(dir_path)],
                                     shell=True, capture_output=True)
                        print(f"[INFO] 已使用cmd清理: {dir_path}")
                    except Exception:
                        print(f"[WARNING] cmd清理也失败，跳过")


def install_pyinstaller():
    """安装 PyInstaller"""
    print("[INFO] 检查 PyInstaller...")
    try:
        import PyInstaller
        print(f"[OK] PyInstaller 已安装: {PyInstaller.__version__}")
        return True
    except ImportError:
        print("[INFO] 正在安装 PyInstaller...")
        subprocess.check_call([
            sys.executable, '-m', 'pip', 'install', 'pyinstaller', '-q'
        ])
        print("[OK] PyInstaller 安装完成")
        return True


def build_executable():
    """构建可执行文件"""
    project_root = Path(__file__).parent.parent
    spec_file = project_root / 'pylog_master_agent.spec'

    if not spec_file.exists():
        print(f"[ERROR] 找不到 spec 文件: {spec_file}")
        return False

    print("[INFO] 开始构建可执行文件...")
    print(f"[INFO] 使用 spec 文件: {spec_file}")

    cmd = [
        sys.executable, '-m', 'PyInstaller',
        '--clean',
        str(spec_file)
    ]

    try:
        subprocess.check_call(cmd, cwd=str(project_root))
        print("[OK] 构建完成")
        print(f"[INFO] 可执行文件位于: {project_root / 'dist' / 'PyLogMasterAgent.exe'}")
        return True
    except subprocess.CalledProcessError as e:
        print(f"[ERROR] 构建失败: {e}")
        return False


def create_portable_package():
    """创建便携版包"""
    project_root = Path(__file__).parent.parent
    dist_dir = project_root / 'dist'
    portable_dir = dist_dir / 'PyLogMasterAgent_Portable'

    print("[INFO] 创建便携版包...")

    # 创建目录结构
    portable_dir.mkdir(parents=True, exist_ok=True)
    (portable_dir / 'config').mkdir(exist_ok=True)
    (portable_dir / 'data').mkdir(exist_ok=True)
    (portable_dir / 'logs').mkdir(exist_ok=True)

    # 复制可执行文件
    exe_src = dist_dir / 'PyLogMasterAgent.exe'
    if exe_src.exists():
        shutil.copy2(exe_src, portable_dir / 'PyLogMasterAgent.exe')
        print(f"[OK] 已复制可执行文件")

    # 复制默认配置
    config_src = project_root / 'config'
    if config_src.exists():
        for cfg_file in config_src.glob('*.yaml'):
            shutil.copy2(cfg_file, portable_dir / 'config' / cfg_file.name)
        print(f"[OK] 已复制配置文件")

    # 创建 README
    readme_content = """PyLogMaster Agent - 便携版

==================

安装说明：
1. 将此文件夹解压到任意位置
2. 双击 PyLogMasterAgent.exe 启动程序
3. 首次运行会自动创建配置文件

目录结构：
- PyLogMasterAgent.exe  主程序
- config/               配置文件目录
- data/                 数据存储目录
- logs/                 日志文件目录

更多信息请访问项目主页。
"""
    (portable_dir / 'README.txt').write_text(readme_content, encoding='utf-8')
    print(f"[OK] 已创建 README.txt")

    print(f"[OK] 便携版包创建完成: {portable_dir}")


def main():
    """主函数"""
    print("=" * 60)
    print("PyLogMaster Agent - 打包脚本")
    print("=" * 60)
    print()

    # 清理旧构建
    clean_build_dirs()

    # 安装依赖
    if not install_pyinstaller():
        print("[ERROR] PyInstaller 安装失败")
        return 1

    # 构建可执行文件
    if not build_executable():
        print("[ERROR] 构建失败")
        return 1

    # 创建便携版包
    create_portable_package()

    print()
    print("=" * 60)
    print("[OK] 打包完成！")
    print("=" * 60)
    return 0


if __name__ == '__main__':
    sys.exit(main())
