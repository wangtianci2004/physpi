# PhysPi

<p align="center">
  <img src="assets/logo.svg" alt="PhysPi Logo" width="400">
</p>

<h2 align="center">PhysPi —— AI-Native Physics Simulation Agent</h2>


<p align="center">
  <img alt="Built by" src="https://img.shields.io/badge/built%20by-SCAI%20LAB-black">
  <img alt="Version" src="https://img.shields.io/badge/version-v0.1.0-brightgreen">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-blue">
  <img alt="Engine" src="https://img.shields.io/badge/engine-Genesis-orange">
  <img alt="Workflow" src="https://img.shields.io/badge/workflow-Prompt%20to%20Physics%20Video-purple">
</p>

> 把自然语言变仿真，把仿真变视频，把视频变可验证轨迹。
>
> 推荐使用方式：优先运行 `bash scripts/install-physpi.sh` 注册 `physpi` 命令，在终端直接输入 `physpi` 启动。

PhysPi 是一个基于 [pi](https://github.com/earendil-works/pi) agent 驱动 [Genesis](https://genesis-embodied-ai.github.io) 物理引擎的 AI-Native 仿真智能体与评测基础设施。用户只需描述想要的物理场景，agent 会规划场景、编写仿真代码、validate、仿真渲染、读取轨迹真值、抽帧检查并自我修正，最终交付可播放、可验证的 mp4。

与文生视频模型不同，PhysPi 拥有仿真世界的**完整真值状态**（每一步每个实体的位姿、速度、接触事件）。所有产物都是"视频 + 状态轨迹 + 清单"三元组——评测可以程序化、确定性地进行，agent 的自我修正基于数据而非猜测。

## 特性

- 🎬 **提示 → 视频**：自然语言描述场景，agent 自动编写 Genesis 代码、沙箱执行、渲染出片
- 🔬 **真值轨迹**：每次运行产出 parquet 状态轨迹，DuckDB 可查（final_pose / 接触事件 / 区域驻留…）
- 🛡️ **沙箱执行**：AST 白名单 + 资源限额 + 可选 Docker 隔离，LLM 生成的代码不可信也不怕
- 🔁 **可复现**：seed 全链路贯穿，同 seed 双跑轨迹逐位一致
- 🧠 **技能驱动**：求解器选型 / 运镜 / 失败诊断等领域知识以 pi skill 承载，按需加载、可热演进
- 💰 **预算硬约束**：全量仿真次数硬限额 + attempt 账本注入上下文，迭代不烧穿

## 架构

```
用户自然语言
     │
┌────▼─────────────────────────────┐
│ Agent Plane（TypeScript, pi）     │  packages/agent
│ 工具: sim_validate / sim_run /   │  规划 → 写代码 → 执行 → 读轨迹/看帧 → 反思
│       trace_query / video_probe  │  知识: skills/（authoring/camera/eval/debug）
└────┬───────────────▲─────────────┘
     │ Job(JSON)     │ RunArtifact
┌────▼───────────────┴─────────────┐
│ Simulation Plane（Python）        │  packages/runtime
│ physpi-runtime CLI + physpi_sdk  │  沙箱执行 → video.mp4 + trace.parquet
│ + Genesis(pinned) compat 层      │  + manifest.json（产物唯一入口）
└──────────────────────────────────┘
     （Evaluation Plane / Bench 与 RAG 知识库在路线图 M2+，见 docs/）
```

## 环境要求

| 组件 | 要求 |
|---|---|
| 操作系统 | Linux 或 WSL2 Ubuntu 22.04+（无头运行，无需显示器） |
| GPU | NVIDIA GPU + 驱动（WSL2 下 `nvidia-smi` 可用即可） |
| Python | ≥ 3.10，由 [uv](https://docs.astral.sh/uv/) 管理（会自动安装合适解释器） |
| Node.js | ≥ 20（建议 nvm 安装） |
| 磁盘 | ≥ 15 GB（CUDA 版 torch + Genesis 依赖） |

## 快速开始

### 1. 安装依赖工具

```bash
# uv（Python 包管理）
curl -LsSf https://astral.sh/uv/install.sh | sh

# pi（agent harness）
npm install -g @earendil-works/pi-coding-agent
```

### 2. 克隆并安装

```bash
git clone https://github.com/SCAILab-USTC/PhysPi && cd PhysPi

# 拉取全部 Python 依赖（含 pinned Genesis 1.2.1 + CUDA torch，首次数 GB、需数分钟）
uv sync

# 宿主图形库检查（pymeshlab 需要 libOpenGL；有 sudo 走 apt，无 sudo 自动 vendor）
bash scripts/setup_host_libs.sh

# 注册 physpi 命令（之后输入 physpi 等同于运行本仓库的 ./scripts/pi.sh）
bash scripts/install-physpi.sh
```

### 3. 自检（可选但推荐）

```bash
uv run physpi-runtime validate examples/rigid_ball_incline.py   # 静态检查+干跑，首次 ~1min
uv run --with pytest pytest packages/runtime/tests/ -q          # 单元测试
python3 scripts/lint_skills.py                                  # skill 内容 lint
node scripts/test_extension_load.mjs                            # pi 扩展加载自检
python3 scripts/codegen_schemas.py --check                      # schema codegen 漂移检查
```

### 4. 配置模型并运行

```bash
# 任选其一：环境变量，或在 pi 内用 /login 交互登录
export ANTHROPIC_API_KEY=sk-ant-...

physpi   # 从任意目录启动本仓库的 pi 环境（首次会询问是否信任项目）
```

 `pi` 会按其发现规则额外吸入全局资源（`~/.agents/skills/` 里的个人 skills、逐级父目录的 AGENTS.md——在嵌套 checkout/worktree 里会把父仓库的也带上）。要**只加载本项目**的 AGENTS.md 与 skills，使用 `physpi` 即可：

```bash
physpi                 # 已注册命令时推荐使用
./scripts/pi.sh          # [Context] 只有 ./AGENTS.md，[Skills] 只有 ./packages/agent/skills
./scripts/pi.sh -p "…"   # 其余参数原样透传
```

skills 走 pi 官方 CLI 开关（`-ns --skill`）；context 由 [scripts/pi-local.mjs](scripts/pi-local.mjs) 在启动前给 pi 的 context loader 打过滤补丁（pi 没有"只要当前目录"的开关，其发现逻辑会一路向上扫到文件系统根）。pi 升级若破坏该补丁，退路是 `pi -nc --append-system-prompt AGENTS.md`（等效但不显示在 [Context] 横幅里）。

对话即用：

```
> 生成一段 5 秒的多米诺骨牌视频，8 块骨牌依次倒下
```

产物落在 `runs/<run_id>/`，最终视频为 `runs/<run_id>/video/main.mp4`。

## 使用

### 产物结构

一个 `run_id` = 一个任务的全部内容：agent 写的任务工作区，加引擎产出的运行产物，同居一个目录。

```
runs/<run_id>/
├── TASK.md                  # 任务工作区：需求原文/成功标准/方案/交付小结（agent 维护）
├── attempt/
│   ├── log.md               # 尝试日志：每次 validate/run 一行，含状态与出错原因
│   └── attempt-1.py …       # 每次尝试的脚本（一次一个文件，不覆盖历史）
├── job/
│   └── job-1.json …         # 每次执行的输入作业快照（含 seed，按次编号累积，不覆盖历史）
├── manifest.json            # 产物清单（唯一入口，索引其余文件，引擎所有）
├── sim_script.py            # 实际执行的代码快照
├── video/main.mp4           # 渲染视频（核心产物）
├── trace/states.parquet     # 状态轨迹（每采样步 × 每实体一行）
├── trace/events.parquet     # 离散事件（接触/哨兵/自定义标记）
├── trace/physics_log.json   # 物理诊断摘要（能量趋势/最大速度/位移）
└── logs/{stdout,stderr}.log
```

`TASK.md`/`attempt/` 由 agent 按 [AGENTS.md](AGENTS.md) 的工作区协议维护，跨多次尝试累积；`job/` 由 runtime 维护但同样按次累积（每次执行追加一个编号快照，`manifest.json` 的 `job` 字段指向本次用的那个）；`manifest.json` 往下的文件由 runtime 生成，每次 `sim_run` 用同一个 `run_id` 重跑会原地覆盖（只保留最新一次的渲染/轨迹）。

### pi 内的特殊命令

| 命令 | 作用 |
|---|---|
| `/physpi` | 列出近期 run 与状态 |
| `/physpi budget` | 查看剩余 RUN 预算 |
| `/physpi open <run_id>` | 显示某 run 的视频/manifest 路径 |

### 独立使用运行时（不经 agent）

```bash
uv run physpi-runtime exec <job.json>        # 执行作业 → 完整产物
uv run physpi-runtime validate <script.py>   # 静态检查 + 10 步干跑
uv run physpi-runtime query <run_id> --query '{"kind":"final_pose","entity":"ball"}'
uv run physpi-runtime probe <run_id> --count 3   # 抽帧为 PNG
uv run physpi-runtime runs                   # 列出近期 run
uv run physpi-runtime gc --keep-days 14      # 清理旧产物
```

仿真脚本写法见 [examples/](examples)（刚体/SPH 流体/PBD 布料各一），SDK 契约见 [docs/02-sim-runtime.md](docs/02-sim-runtime.md)。

## 配置

全部通过环境变量（均有合理默认，零配置可跑）：

| 变量 | 默认 | 说明 |
|---|---|---|
| `PHYSPI_MAX_RUNS` | `5` | 每会话全量仿真预算（validate 不计） |
| `PHYSPI_SANDBOX` | `local` | `docker` 切换容器沙箱（跑分/CI 用，需先构建镜像） |
| `PHYSPI_SANDBOX_IMAGE` | `physpi-runtime:0.1` | Docker 沙箱镜像名 |
| `PHYSPI_RUNS_ROOT` | `<repo>/runs` | 产物根目录 |
| `PHYSPI_RUNTIME_CMD` | 自动探测 | 覆盖 runtime CLI 调用方式 |

Docker 沙箱镜像（正式评测用，日常开发不需要）：

```bash
docker build -f docker/runtime.Dockerfile -t physpi-runtime:0.1 .
PHYSPI_SANDBOX=docker physpi
```

## 项目结构

```
physpi/
├── packages/
│   ├── agent/        # pi 扩展（TS）：工具 + skills + 预算账本
│   ├── runtime/      # Python：physpi_sdk（沙箱内 SDK）+ physpi_runtime（执行器 CLI）
│   └── schemas/      # JSON Schema 跨层契约（单一事实源）
├── examples/         # 示范仿真脚本，兼冒烟测试集
├── docker/           # GPU 无头渲染沙箱镜像
├── scripts/          # 自检/lint/环境脚本
├── docs/             # 设计图纸（00-07）+ 实现笔记
└── runs/             # 运行产物（gitignore）
```

## 开发

```bash
uv run --with pytest pytest packages/runtime/tests/ -q   # 运行时单测
python3 scripts/lint_skills.py                           # skill 预算/引用 lint
node scripts/test_extension_load.mjs                     # 扩展注册自检
python3 scripts/codegen_schemas.py --check                # schema codegen 漂移检查
```

- Genesis 版本 **pin 死**在 `packages/runtime/pyproject.toml`；所有引擎 API 触点集中在 [genesis_compat.py](packages/runtime/physpi_sdk/genesis_compat.py)，升级引擎 = 改这一个文件 + 跑冒烟集
- 跨层数据结构改动必须先改 `packages/schemas/`（契约不可私改，见 [docs/04-interfaces.md](docs/04-interfaces.md)）
- 新增 skill 放 `packages/agent/skills/<name>/SKILL.md`，过 lint 即被 pi 自动发现

## 路线图

| 里程碑 | 内容 | 状态 |
|---|---|---|
| M0 | 运行时地基：SDK + 执行器 + 沙箱 + 示例 | ✅ 已完成 |
| M1 | Agent MVP：提示 → 视频闭环（工具 + skills + 预算） | ✅ 核心链路完成（RAG 冷通道 WP-1.6 未开工） |
| M2 | PhysPi-Bench v0：任务套件 + 程序化 checker + 评分报告 | ⬜ |
| M3 | 反思闭环 + VLM judge + lesson 热更新 | ⬜ |
| M4 | 服务化 / 多 GPU 并行 / SimSpec 双轨 | ⬜ |

详细工作包见 [docs/05-roadmap.md](docs/05-roadmap.md)，验收记录与偏离图纸清单见 [docs/implementation-notes.md](docs/implementation-notes.md)。

## 故障排查

| 症状 | 处理 |
|---|---|
| `ModuleNotFoundError: torch` | `uv sync` 未完成或中断，重跑 |
| PBD 场景报 `meshing_isotropic_explicit_remeshing` | 宿主缺 libOpenGL，跑 `bash scripts/setup_host_libs.sh` |
| `nvidia-smi` 在 WSL 内不可用 | 升级 Windows NVIDIA 驱动（WSL 支持内置于驱动，无需在 WSL 内装驱动） |
| 首次 validate 很慢（~1min） | Genesis 首次初始化 + 内核编译，属正常；后续会快 |
| agent 报 `RUNTIME_UNAVAILABLE` | 平台问题非物理问题：确认 `uv run physpi-runtime runs` 可跑 |

## 文档

设计图纸（实现以此为准）：[00 总览与 ADR](docs/00-overview.md) · [01 Agent 层](docs/01-agent-layer.md) · [02 仿真运行时](docs/02-sim-runtime.md) · [03 Benchmark](docs/03-benchmark.md) · [04 接口契约](docs/04-interfaces.md) · [05 路线图](docs/05-roadmap.md) · [06 Skill 体系](docs/06-skills.md) · [07 RAG](docs/07-rag.md)

## License

MIT
