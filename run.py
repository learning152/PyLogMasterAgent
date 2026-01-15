# -*- coding: utf-8 -*-
"""PyLogMaster Agent 启动脚本"""

import sys
import os

# 添加项目根目录到路径
sys.path.insert(0, os.path.dirname(__file__))

# 导入并运行主程序
from src.agent.main import main

if __name__ == "__main__":
    main()
