# PyLogMaster Agent

> 基于 Windows 事件日志的本地智能监控与告警系统

[![Python](https://img.shields.io/badge/Python-3.9+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

---

## 概述

PyLogMaster Agent 是一个 Windows 平台的日志采集、分析和告警系统。通过异步工作流引擎实时采集 Windows 事件日志，支持规则引擎、异常检测和 AI 智能分析。

### 核心特性

- **多源采集**：Windows 事件日志（Security/System/Application）、JSON/XML 日志文件
- **工作流引擎**：双线程（采集+发送）+ 批量缓存池，响应式停止机制
- **AI 分析**：支持本地模型（LM Studio/Ollama）及云端服务（千问/文心/智谱/OpenAI）
- **规则引擎**：灵活的规则匹配和告警触发
- **数据可视化**：时间序列图表、事件分布饼图、热力图
- **告警管理**：桌面通知、托盘图标、告警历史

---

## 系统架构

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              展示层 (UI)                                     │
│  MainWindow | ConfigDialog | EventTableView | MonitoringPanel | Charts     │
├─────────────────────────────────────────────────────────────────────────────┤
│                              服务层 (Services)                               │
│  EventQueryService | ConfigManager | AlertManager | BackupManager          │
├─────────────────────────────────────────────────────────────────────────────┤
│                           业务逻辑层 (Business Logic)                        │
│  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────────────────┐ │
│  │  WorkflowEngine │  │   RuleEngine    │  │        AI Module            │ │
│  │  CollectorThread │  │                 │  │  ModelManager | Analyzer   │ │
│  │  BatchCache     │  │  Detector       │  │  SecureStorage             │ │
│  │  SenderThread   │  │                 │  │                            │ │
│  └─────────────────┘  └─────────────────┘  └─────────────────────────────┘ │
├─────────────────────────────────────────────────────────────────────────────┤
│                           数据访问层 (Repository)                           │
│  EventRepository | AlertRepository | AnalysisRepository | RuleRepository   │
├─────────────────────────────────────────────────────────────────────────────┤
│                           存储层 (Storage)                                  │
│  SQLite Database | YAML Config | JSONL Operation Logs                      │
└─────────────────────────────────────────────────────────────────────────────┘
```

**工作流数据流**: Event Log → CollectorThread → BatchCache → SenderThread → AIAnalyzer → SQLite

---

## 目录结构

```
src/
├── agent/          # 应用核心（main.py, config_manager, app_logger）
├── ui/             # PyQt5 界面
├── models/         # 数据模型（LogEvent, Analysis, AIModelConfig, etc.）
├── repository/     # 数据访问层（Repository 模式）
├── collector/      # 日志采集器（Windows Event, JSON, XML）
├── engine/         # 规则引擎
├── detector/       # 异常检测器
├── ai/             # AI 分析模块
├── alert/          # 告警管理
├── workflow/       # 工作流引擎
│   ├── engine.py          # 工作流引擎主类
│   ├── cache/             # 批量缓存池
│   ├── threads/           # 采集/发送线程
│   ├── nodes/             # 工作流节点
│   ├── control/           # 停止控制器
│   └── storage/           # 批量存储
├── services/       # 业务服务
├── backup/         # 备份管理
└── report/         # 报告生成
```

---

## 安装

### 环境要求

| 项目 | 要求 |
|------|------|
| 操作系统 | Windows 10/11 |
| Python | 3.9+ |
| 内存 | 最低 2GB RAM |

### 安装步骤

```bash
# 1. 创建 conda 环境
conda create -n PyLogMasterAgent python=3.9
conda activate PyLogMasterAgent

# 2. 安装依赖
pip install -r requirements.txt

# 3. 可选：系统监控功能
conda install psutil

# 4. 运行程序
python -m src.agent.main
```

---

## 配置说明

### AI 模型配置

| 服务商 | API 端点 | 模型示例 |
|--------|----------|----------|
| 阿里云千问 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | qwen-plus |
| 百度文心 | `https://aip.baidubce.com/rpc/2.0/ai_custom/v1/wenxinworkshop/chat` | ERNIE-Bot |
| 智谱 GLM | `https://open.bigmodel.cn/api/paas/v4/chat/completions` | glm-4 |
| OpenAI | `https://api.openai.com/v1` | gpt-4 |
| 本地模型 | `http://localhost:1234/v1` | 任意模型 |

### 工作流配置

| 配置项 | 说明 | 默认值 |
|--------|------|--------|
| `ai_batch_size` | AI 分析批次大小 | 10 |
| `storage_batch_size` | 存储批次大小 | 10 |
| `local_concurrency` | 本地模型并发数 | 1 |
| `cloud_concurrency` | 云端模型并发数 | 3 |
| `cache_max_size` | 缓存池最大容量 | 1000 |

---

## 测试

```bash
pytest tests/ -v                              # 基础测试
pytest tests/ --cov=src --cov-report=html    # 覆盖率
pytest tests/ --lf                            # 仅失败
pytest tests/ -k "keyword"                   # 关键字筛选
```

---

## 开发规范

| 规范 | 说明 |
|------|------|
| 架构 | 四层架构，UI 层不得直接访问数据层 |
| 路径 | 必须使用 `pathlib.Path`，禁止硬编码 |
| 日志 | 双日志体系：应用日志 + 操作日志（JSONL） |
| 并发 | 后台任务使用 QThread，通过信号/槽通信 |
| 资源 | 创建/释放配对设计，停止机制带超时保护 |

---

## 许可证

MIT License

---

*PyLogMaster Agent v1.2*
