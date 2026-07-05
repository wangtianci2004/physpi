# M2（PhysPi-Bench v0）构建路线

> 生成于 2026-07-05，基于对 M0/M1 实际代码的全面侦察（runtime / schemas / agent / docs / 产物五路扫描）。
> 图纸依据：03（bench 设计）、05（WP-2.1~2.6）、04（契约）。本文是执行顺序与落地细节，与图纸冲突处在 §8 显式标注"偏离图纸"。

## 0. 结论摘要

M2 的六个工作包（WP-2.1~2.6）内容不变，但**执行顺序必须重排**。侦察发现真正的关键路径不在 bench 包本身，而在于：

1. **有一批 runtime 侧的契约改动是 M2 的隐藏前置**（manifest 缺相机分辨率/内参、traceq 缺 entity_interior/angvel、ROW_CAP=50 会截断多米诺接触流）。任何 golden run / 参考解在契约冻结前录制都会作废重录 → **这些改动必须第 1 周落地**。
2. **三个技术不确定点必须用 spike 先验证**（相机投影约定、`get_contact_pairs` 是否可用、Docker 镜像能否构建且容器内 trace 与宿主一致），它们的结论直接决定三个指标的实现方式。
3. **WP-2.5（eval_run 接入）最薄，放最后**；WP-2.4（任务编写）与 WP-2.6（golden）交织进行，T2×5 作为进度缓冲垫。

推荐节奏：第 1 周 = 契约与脚手架；第 2 周 = checker + 指标 + 聚合；第 3 周 = 任务扩容 + 报告 + eval_run 接入 + DoD 验收。

## 1. 现状盘点

### 可直接复用（不要重写）

| 资产 | 位置 | M2 用途 |
|---|---|---|
| TraceQuery DSL（9 个 kind + sql 逃生口） | `packages/runtime/physpi_runtime/traceq.py`（docstring :3-5 明言"bench checker 后续共用同一实现"） | checker 原语的底座，**以 Python import 方式复用，不走 CLI 子进程** |
| states.parquet 列 schema（含 `aabb_min/max_*`、`linvel/angvel_*` 逐样本） | `physpi_sdk/recorder.py:20-31` | velocity_spike / jitter / penetration 重算的原料 |
| events.parquet（contact_start/end、sentinel、mark） | `recorder.py:33-40` | event_occurred / sequence / sentinel_penalty |
| physics_log.json（kinetic_energy_proxy 序列、max_speed、total_displacement、sentinel） | `physpi_sdk/diagnostics.py:88-103` | energy_sanity、D2 汇总 |
| manifest（scene.entities/cameras、timing、status/abort_reason、crashed 兜底） | `physpi_sdk/harness.py:269-304`、`executor.py:126-181` | D1 可执行性全部原料 + entity_exists |
| 依赖栈：pyarrow / duckdb / jsonschema / imageio / av / pillow 已在 workspace | `packages/runtime/pyproject.toml` | bench 只需新增 pyyaml |
| 工具注册与 CLI 封装模式 | `packages/agent/src/index.ts:36-38`、`src/tools/traceQuery.ts`、`runtimeClient.ts` | eval_run 照抄模式 |
| 合成 trace 测试 fixture 模式 | `packages/runtime/tests/test_traceq.py` | golden/单测的 run_dir 构造范本 |

### 缺口（M2 必须新建/修改）

- `packages/bench` 不存在；根 `pyproject.toml` workspace members 只有 runtime。
- **`eval_report.schema.json` 与 `tools/eval_run.schema.json` 不存在**（形状见 docs/04-interfaces.md:86-119，WP-0.2 名义上含它但实际没写）。
- `tasks/`、`assets/` 目录不存在（docker/runtime.Dockerfile 里假设的 assets ro-mount 无对应物）。
- Docker 镜像从未构建；镜像用 pip 而非 uv.lock、python3.10 vs 宿主 3.11、未 COPY bench 包。ADR-005 要求正式跑分必须容器。
- `physics_log.max_penetration_depth` **恒为 null**（diagnostics.py:96-97 显式留空）；接触事件是"tracked 实体 AABB 重叠差分 + 5mm margin"，**无冲量、无深度、只在 tracked 实体之间**。
- trace 采样节奏 = 渲染帧率（~33ms @30fps），**不是物理 dt**（harness.py:192,208）——velocity_spike/jitter 对 >15Hz 现象盲。
- manifest 顶层与 artifacts 块都是 `additionalProperties:false`——新增顶层字段会破坏校验；但 `scene.cameras[]` 的 items 没有该约束（合法加字段点）。相机分辨率/fps 目前只在 job.json，manifest 里没有。
- Python 校验器是裸 `Draft202012Validator`，**不带 referencing.Registry，跨文件 $ref 不解析**（tools/trace_query.schema.json:13 已有一个悬空 $ref）。
- 仓库没有任何 CI（无 .github/）；runs/ 整体 gitignore（无已提交 golden 产物）。
- 失败 taxonomy 三方不一致：docs/03（19 个 tag）vs physics-debugging skill 现有小节头（9 个，含 docs 没有的 OUT_OF_BOUNDS/SLOW_SIM/CRASH）vs schema enum（不存在）。
- agent 侧：`tool_result` 钩子只处理 sim_run（index.ts:60）；AttemptRecord 无 score/eval_id/tags 字段（docs/01:178 要求账本行含 `score=0.61 tags=[...]`）；`test_extension_load.mjs:62` 硬编码 4 工具清单。

## 2. 关键路径原则

**先冻结生产者契约，再录制任何消费它的产物。**

runtime/manifest/traceq 的每次改动都会使之前生成的 run 目录与新契约不符。参考解 run（WP-2.4）和 golden fixtures（WP-2.6）都是"录制的产物"，必须排在全部 runtime 侧改动之后。反过来，eval_run（WP-2.5）只是薄封装，什么都不生产，放最后零风险。

## 3. 第 1 周 — 契约与脚手架（对应 WP-2.1 前半 + 补 WP-0.2 欠账）

### 3.1 Day 1：机械性脚手架（无决策，直接干）

- 新建 `packages/bench`：pyproject 照抄 runtime 的 hatch wheel + `[project.scripts]` 模式，入口 `physpi-bench = physpi_bench.cli:main`；根 pyproject 加 workspace member + `tool.uv.sources`；新增 pyyaml 依赖。
- 包骨架按 docs/03 §0 目录：`cli.py / task.py / checkers/ / metrics/{physics,visual,efficiency}.py / aggregate.py / report/`（judge/、driver.py 留空目录+README，M3 填）。
- 新建 schema 三件：`eval_report.schema.json`（严格按 docs/04:86-119）、`task.schema.json`（YAML 任务定义）、`tools/eval_run.schema.json`。**tags enum 用文件内 $defs 内联，不做跨文件 $ref**（除非同 PR 给 executor.py 校验器加 referencing.Registry 并修复既有悬空 $ref——推荐做，一次性偿清）。

### 3.2 三个 spike（并行，各 ≤1 天，产出是结论不是代码）

| Spike | 问题 | 决定 |
|---|---|---|
| S1 相机投影标定 | Genesis 1.2.1 的 fov_deg 是垂直还是水平？up 向量约定？（genesis_compat.py:82 只是透传）| 在已知世界坐标放标记物渲染一帧，反推投影约定 → D4 在框率的数学；结论写进 manifest 相机字段注释 |
| S2 接触真值 | `genesis_compat.get_contact_pairs`（:205-234，已写但未用未验证）在 rigid 求解器下是否返回有效接触/深度/冲量？ | 可用 → recorder 挂钩填 events.value（深度/冲量），penetration_score 用求解器真值；不可用 → penetration 用 states 的 AABB 带符号重叠事后重算，文档标注"几何粗粒度"（旋转盒 AABB 膨胀 → 假穿透） |
| S3 Docker 镜像 | 镜像能否构建、容器内 Genesis/EGL 能否出图、同 seed 容器 trace 与宿主是否一致？ | 一致 → golden 直接容器内生成；不一致 → golden 改为"产物级"回归（固定 run 目录评分回归），仿真级复现性单列为环境内检查 |

### 3.3 Runtime 侧契约改动（S1-S3 结论出来后立即落地，一个 PR 序列）

1. manifest `scene.cameras[]` 条目加 `res:[w,h]`、`fps`、以及 S1 确定的投影约定字段（加在 cameras items 内是合法 minor 变更；**不加顶层字段**）。
2. traceq 增补：`entity_interior` 区域类型（凸包/AABB 近似，docs/04:76-84 承诺过、球入杯任务必需）、pose 输出加 angvel、`contact_events` 支持 label 过滤 + ROW_CAP 参数化（14 骨牌 ≥26 条接触事件会被 50 上限截断的场景要能兜住）。
3. 采样节奏决策：**v0 保持渲染帧率采样，指标文档标注"cadence-bounded"**（解耦采样率是又一次契约变更 + parquet 膨胀，不值得在 M2 做）；manifest timing 里补记 `trace_sample_dt`。
4. （若 S2 成功）recorder 填 events.value。
5. 修 Docker 镜像：对齐 python 3.11、改用 uv.lock 导出安装、COPY packages/bench、建 `assets/` 占位目录。

**此后宣布"生产者契约 M2 内冻结"，才允许录制参考解与 golden。**

### 3.4 四个设计裁决（第 1 周内定稿，都有推荐值，见 §6）

taxonomy 归一、critic 模式聚合语义、空场景基线定义、`run --suite t1` 的验收语义。

## 4. 第 2 周 — Checker、指标与聚合（WP-2.1 后半 + WP-2.2 + WP-2.3）

### 4.1 Checker 原语 12 个（WP-2.1）

实现方式：bench 里每个原语是薄 Python 函数，**import `physpi_runtime.traceq.run_query`**（同进程，不 shell CLI）；DSL 缺的能力在 checker 内部用 traceq 的 `sql` kind 组合，**绝不把 SQL 字符串暴露到任务 YAML**。返回统一 `{passed, score?, evidence}`，evidence 带帧时刻引用。

| 原语 | 底座 | 备注 |
|---|---|---|
| entity_exists | manifest scene.entities + states 出现 | hard 候选 |
| final_pose_near | final_pose | |
| inside_region | inside_region_span at=final + 新 entity_interior | |
| above_below | sql（pos_z 比较） | |
| event_occurred | contact_events / mark | 时间容差 ≥2 个采样周期（~70ms），见 §6.4 |
| sequence | 同上，按 t 排序比较 | |
| duration_between_events | 同上 | |
| count_moved | displacement 阈值 | |
| stays_static | displacement + 末段 linvel（sql） | |
| velocity_at | pose_at 的 linvel（+新 angvel） | |
| toppled | sql 取 quat，倾角计算在 checker 内 | |
| trajectory_passes | inside_region_span spans 非空 | |

任务加载校验（task.py）：**checker 引用的每个实体必须存在于 manifest scene.entities 且被 track**——把"未 track 的地面撞了没事件"这类静默失配拦在任务入库时，而不是评分时。

### 4.2 D2 六项 + D1/D4 程序化（WP-2.2）

- penetration_score：按 S2 结论二选一实现。
- energy_sanity：基于 `kinetic_energy_proxy` 序列（无质量，诚实命名为 proxy 写进 report details）+ 数值耗散允差。
- velocity_spike / jitter_score：直接扫 states.parquet 逐样本 linvel/pos（physics_log 只有标量汇总，不够用）。
- settle_plausibility：终态 quat + AABB 支撑域近似。
- sentinel_penalty：events sentinel 行 + manifest abort_reason 计数。
- D1：manifest status/exit_code/timing + ffprobe（av 已有）视频健康检查。
- D4 程序化：分辨率/曝光直方图/拉普拉斯清晰度（pillow+numpy）+ 在框率（S1 的投影数学，读 manifest 新相机字段）。
- D5：timing.wall_time_s 等，单列不进总分叙事。

### 4.3 聚合器 + taxonomy + feedback（WP-2.3）

- **确定性设计**（DoD 条 1 的工程保障）：评测是 run 目录的纯函数（绝不重仿真）；所有事件/行流按 `(t, kind, entity_a, entity_b)` 排序；所有输出分数经单一 helper 四舍五入到 4 位小数；eval_report 序列化 `sort_keys=True`。做到这三点，"10 次重评逐位一致"零成本达成。
- taxonomy 单一数据文件：`packages/schemas/failure_taxonomy.json`（tag、severity 默认值、suggestion 模板含 evidence 插值槽）。bench 直接读取；physics-debugging skill 保持手写散文，但 `scripts/lint_skills.py` 增加检查"taxonomy 每个 tag 在 skill 里有对应小节头"——**lint 强制同步，不做生成渲染**（v0 不值得建 mini build system）。
- hard-fail 集合与封顶 ≤0.2 按 docs/03 §5；critic 模式聚合语义按 §6.2 裁决执行。

## 5. 第 3 周 — 任务、报告、接入与验收（WP-2.4 + WP-2.6 + WP-2.5）

### 5.1 任务编写（WP-2.4，与 golden 交织）

- **从已有实证场景起步**：斜面滚球、多米诺链（examples/ 与既有 run 已证明可仿真）先做成 T1 任务 + 参考解，最早打通"出题→参考解→入库门槛"流水线，再铺剩余 6 个 T1。
- 参考解守则：必须过 static_check（import 白名单 genesis/physpi_sdk/numpy/math/typing；pp.track 用字面量名）；track 每一个被 checker 引用的实体（含地面/桌面）；checker 容差 ≥33ms 采样量子且 ≥5mm 接触 margin。
- 入库门槛执行：参考解 ≥0.85；基线 ≤0.2 按 §6.3 的修正定义；每任务配一个"坏对"（参考解把关键动作参数置零）作为 D2 分差 ≥0.3（DoD 条 3）的物理意义配对。
- **T2×5 是进度缓冲垫**：若第 3 周吃紧，T2 减量交付并记录，T1×8 + 流水线完整性优先。

### 5.2 Golden 回归 + HTML 报告（WP-2.6）

- golden fixtures = 剪除 video 的 run 目录（manifest + trace 三件 + physics_log），**在 Docker 容器内生成**（评分环境 = golden 环境，ADR-005/007 一次满足），提交到 `packages/bench/tests/golden/` + .gitignore 例外；附 regenerate 脚本记录环境。指标回归测试因此 CPU-only、可进未来 CI，不拖 GPU。
- HTML 报告：静态单文件渲染（任务×维度矩阵热图、evidence 帧可点开、视频内嵌），从逐任务 report.json + summary.json 生成；suite/metrics 版本号强制打进页面。
- 建议顺手立最小 CI（GitHub Actions，CPU-only：bench 单测 + golden 回归 + lint_skills + extension load）——仓库目前零 CI，golden 回归没有 CI 就只是本地习惯。

### 5.3 eval_run 接入（WP-2.5，最后做，一个 PR 全打包）

CLI 先行：`physpi-bench eval <run_id> [--task <yaml>] [--mode critic|full]`，stdout 最后一行输出 EvalReport JSON 信封（满足 runtimeClient 的 lastJsonLine 解析）；报告落盘 `runs/<run_id>/eval/<eval_id>/report.json`（manifest 顶层不能加字段，通过 run 目录约定定位）。critic 模式 <30s 目标：纯读 parquet + numpy，无仿真无网络，天然达标。

TS 侧一次 PR 打包（防半途而废）：

1. `runtimeClient.ts` 增加 benchClient（binary 参数化：`PHYSPI_BENCH_CMD` → `.venv/bin/physpi-bench` → `uv run physpi-bench` 兜底）。
2. `evalRun.ts` 照抄 simValidate 的"仅基础设施错误置 isError"约定——**低分不是错误**。
3. `index.ts` 注册工具 + 放宽 tool_result 钩子的 sim_run 过滤（:60），让 eval 结果进账本。
4. AttemptRecord 增加 score/eval_id/tags，账本行对齐 docs/01:178 格式。
5. `test_extension_load.mjs:62` 期望清单加 eval_run。
6. `self-evaluation/SKILL.md` 重写：CRITIC 步改为调 eval_run(mode=critic)，手动检查表降级为 fallback；REFLECT 步把 report.feedback 的 tag 映射到 physics-debugging；守住 1500 token lint 预算。
7. `prompts/system-appendix.md` 工具决策树插入 eval_run。
8. physics-debugging skill 成稿：按 taxonomy 文件逐 tag 写证据/修法/验证；若 19 tag 撑爆 2000 token 预算，**上调 BUDGETS 而不是砍高频物理 tag**。

### 5.4 验收周尾：DoD 对照跑

| DoD（docs/03 §8） | 验证方式 |
|---|---|
| 1. 同 run 重评 10 次程序化分逐位一致 | pytest：golden run 评 10 次断言字节级相等（§4.3 设计使其必然） |
| 2. golden 回归 | `packages/bench/tests/golden/` + 分数快照断言 |
| 3. 好/坏对 D2 分差 ≥0.3 | 每任务的"参数置零坏对"跑分对比 |
| 4. `physpi-bench run --suite t1` 出 HTML | 容器内端到端：执行参考解 → full 评测 → HTML |
| （条 5 calibrate 属 M3） | 不在 M2 范围 |

## 6. 设计裁决记录（推荐值，可推翻）

1. **taxonomy 归一**：schema enum（failure_taxonomy.json）为准；skill 现有 CRASH→CODE_ERROR、SLOW_SIM 并入 TIMEOUT；**OUT_OF_BOUNDS 升为正式 tag**（与现有哨兵机制 1:1 对应，比 docs/03 的枚举更贴实现）；BAD_EXPOSURE/CAMERA_MISS/CLIP_TOO_SHORT 进 enum 但 v0 skill 可无小节（lint 白名单标注）。
2. **critic 模式聚合**：无 task_id 时 D3 checker 部分与 judge 全部缺席 → 权重在 D1/D2/D4 上重归一化；eval_report 的 judge 块字段存在、值为 null（schema 里就位，M3 填内容）；`dims[]` 输入参数支持维度过滤。
3. **空场景基线重定义**：基线 = "有效最小场景"（地面 + 一个 tracked 静止盒，过 static_check、正常完成）。字面空场景会因 MISSING_TRACK→CODE_ERROR 硬失败被恒封顶 0.2，门槛沦为空话；改后 ≤0.2 才真正检验 checker 区分度。
4. **无冲量接触对策**：v0 不阻塞在冲量上。event 类 checker 建立在 contact_start 时间戳 + ≥2 采样周期容差上；AABB 邻近误报敏感的任务（near-miss 类）改用 min_distance 阈值穿越或速度突变推导事件——都在共享 traceq 上可算。
5. **golden 一律容器内生成**（S3 通过的前提下）；S3 失败的 fallback：golden 降级为产物级回归 + 记录 LocalSandbox 偏离，**该门第 2 周末必须关闭，不拖到第 3 周**。

## 7. M2 专属风险登记

| # | 风险 | 对策 |
|---|---|---|
| M2-R1 | 契约churn × golden 重录死循环 | §2 原则：runtime 改动全部第 1 周落地后冻结 |
| M2-R2 | schema 1.0 冻结 + codegen 挤爆 3 周 | §8 偏离建议：最小化到"生成 Pydantic 模型 + CI drift 检查"，完整冻结移 M3 首周 |
| M2-R3 | Docker 悬崖（镜像从未构建） | S3 提前到第 1 周；第 2 周末决策门 |
| M2-R4 | AABB 接触语义 → 假阳/漏报 → D2 分差 DoD 失守 | §6.4 容差与替代信号；任务加载期实体 track 校验 |
| M2-R5 | 确定性 DoD 因排序/浮点/序列化flake | §4.3 三板斧（排序键/舍入/sort_keys）|
| M2-R6 | eval_run 接入散落半成品 | §5.3 一个 PR 全打包，8 项 checklist |
| M2-R7 | 跨文件 $ref 静默不校验 | 内联 $defs 或同 PR 补 referencing.Registry（推荐后者）|

## 8. 偏离图纸建议（需项目 owner 拍板）

| 偏离 | 理由 |
|---|---|
| `physpi-bench run --suite t1` 验收语义 = **执行参考解并评分**，不含 AgentDriver 驱动真 agent | AgentDriver 本就是 M3 WP-3.3；把 pi RPC 协议拖进 M2 会实质性扩容。M2 交付"任何符合契约的 run 都能被评"，agent 批跑留 M3 |
| schema 1.0 冻结推迟到 M3 首周，M2 只交付"最小 codegen（Pydantic 模型生成）+ drift 检查" | eval_report/task/taxonomy 都是 M2 当周新生 schema，零使用反馈就冻结比推迟一周更伤；按 05 §风险 R8 的 0.x 变更流程走 |
| VLM judge 完全不进 M2（schema 占位，输出 null） | 图纸本就排 M3（WP-3.1）；此处只是把"critic 模式含 judge 提示忠实度"（03 §1）显式砍掉 |
| trace 采样保持渲染帧率，指标标注 cadence-bounded | 解耦采样率是契约变更+存储膨胀，收益排不进 M2 |

## 9. WP 映射与依赖图

```
Day1 脚手架(bench包+schema三件) ──┐
S1/S2/S3 spikes ──────────────────┤
                                  ▼
              runtime 契约改动 + 冻结   ←—— 第 1 周结束的硬门
                                  │
        ┌─────────────────────────┼──────────────────┐
        ▼                         ▼                  ▼
  WP-2.1 checkers×12       WP-2.2 指标(D1/D2/D4/D5)  WP-2.3 聚合+taxonomy
        └────────────┬────────────┘                  │(taxonomy 文件是
                     ▼                               │ skill 成稿的前置)
        WP-2.4 任务+参考解 ⇄ WP-2.6 golden+报告        │
                     │                               │
                     ▼                               ▼
              WP-2.5 eval_run 接入（TS+skill 一个 PR）
                     │
                     ▼
              DoD 验收跑（容器内）
```
