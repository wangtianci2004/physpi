# 00 — 总体架构与设计决策

## 1. 目标与非目标

### 目标（按优先级）

1. **G1 提示到视频**：用户给一句自然语言（"三个不同弹性的球从 1 米高落到斜面上弹跳"），agent 端到端产出一段物理正确的仿真渲染视频，无需人工写 Genesis 代码。
2. **G2 自动评测**：对任意一次生成，产出结构化多维评分（EvalReport），其中物理与任务指标**确定性可复现**。
3. **G3 反思闭环**：EvalReport 以机器可读形式回灌 agent，agent 据此自我修正并重跑，在预算内逼近达标；闭环全程无人工介入。
4. **G4 基准化**：沉淀一套分层任务套件（PhysPi-Bench），能横向比较不同模型/不同 agent 策略的能力，输出排行榜与回归曲线。

### 非目标（明确不做，防止范围蔓延）

- ❌ 不做 RL 训练管线（Genesis 支持，但那是下游；本项目只做"生成+评测"，M5 后再考虑）。
- ❌ 不做交互式 3D 编辑器/GUI；唯一交互面是 pi 的 TUI/CLI 与生成的报告 HTML。
- ❌ 不做新物理求解器；Genesis 是被驱动的黑盒，出现引擎 bug 记录并绕行。
- ❌ 不做通用视频生成评测（不评 Sora 类模型）；评测对象限定为"带 state trace 的仿真产物"，VLM 视觉指标只是辅助维度。
- ❌ v1 不做多租户/云服务化；目标形态是单用户单机（或单机多 GPU）可跑通的研究基础设施。

## 2. 架构决策记录（ADR）

实现者在动摇时回来读这一节。每条决策给出结论、理由、被否方案。

### ADR-001 三平面分离，语言各归其位

**结论**：Agent（TypeScript/pi）、Runtime（Python/Genesis）、Bench（Python）三个独立可部署单元，仅通过 JSON 契约（见 04 文档）通信。

**理由**：
- pi 生态是 TS，Genesis 是 Py，语言边界天然存在，硬融合（如 agent 里直接 spawn python -c）会把两边的依赖地狱耦合在一起。
- Genesis/GPU 进程会崩（OOM、求解器发散、驱动问题），必须与 agent 进程隔离，崩了只失败一个 job。
- Bench 独立后可以离线批跑历史产物（重算指标不需重跑仿真），也可评测非本 agent 生成的产物。

**被否**：单体 Python 项目 + 自写 agent loop（放弃 pi 生态与其上下文工程能力）；agent 内嵌 pyodide/子进程直调（崩溃与依赖耦合）。

### ADR-002 Agent 产出物是"代码"而非"参数"，但必须经由 PhysPi SDK

**结论**：双轨制。**Track A（主轨，M1 起）**：agent 直接编写 Genesis Python 脚本——但脚本必须使用 `physpi_sdk` 包装库的入口（`physpi_sdk.run(build_fn, config)`），由 SDK 统一负责 init/相机/录制/随机种子/状态记录/产物落盘。**Track B（副轨，M4）**：声明式 SimSpec（JSON）由编译器生成代码，用于基准任务的严格复现与低成本消融。

**理由**：
- 自由代码是表达力上限——Genesis 的能力面（六种求解器、IK、力控）用任何参数 schema 都罩不住；LLM 恰好最擅长写代码。
- 但裸代码不可评测：评测依赖统一的产物契约（state trace 的字段、采样率、清单格式）。SDK 包装层就是"自由与契约的边界"：`build_fn` 内自由，出入口标准化。
- SimSpec 晚做的原因：先用 Track A 跑出真实需求再固化 schema，避免过早设计。

**被否**：纯 SimSpec（表达力天花板太低，agent 会被 schema 卡死）；纯裸代码（产物不齐、不可评、不可复现）。

### ADR-003 Runtime 的 v0 接口是"子进程 CLI + 文件"，v1 才升级 HTTP 服务

**结论**：M0–M2 期间，agent 工具通过 `physpi-runtime exec <job.json>` 子进程调用执行仿真，产物写入 `runs/<run_id>/` 目录；返回码+manifest 即结果。M3 起如需并行队列/远程 GPU，再套一层 FastAPI（接口语义不变，agent 侧仅替换 `RuntimeClient` 传输实现）。

**理由**：文件即 API 最易调试、零运维、天然可复现（run 目录整体归档即实验记录）；HTTP/队列是伸缩性问题，不是正确性问题，不应阻塞前期。agent 侧从第一天就通过 `RuntimeClient` 接口抽象隔离传输方式，升级无痛。

### ADR-004 评测三支柱：程序化 checker > trace 物理指标 > VLM judge

**结论**：指标可信度排序固定为：① 基于 state trace 的任务 checker（确定性布尔/标量）② 基于 trace/求解器诊断的通用物理合理性指标 ③ VLM-as-judge 的语义/视觉评分。③ 必须用 ① 定期校准（见 03 文档 §6），聚合总分中 ③ 的权重设上限。

**理由**：VLM judge 有偏差且不稳定，若作主指标，agent 的反思循环会学会"骗过 judge"而非"物理正确"。仿真的真值状态是本项目相对视频生成评测的护城河，必须作为地基。

### ADR-005 沙箱：容器为界，而非进程为界

**结论**：agent 生成的仿真代码在专用 Docker 容器内执行（无网络、只读资产挂载、可写 run 目录、GPU 直通、CPU/内存/时长限额）。本地开发可降级为"裸子进程 + 资源限额"模式（配置开关），CI 与 benchmark 正式跑分强制容器。

**理由**：执行的是 LLM 生成的任意 Python，等价于执行不可信代码；pi 本身无权限层（其设计哲学如此），安全边界必须由我们在 Runtime 层补上。

### ADR-006 Schema 单一事实源 + 双端代码生成

**结论**：所有跨层数据结构以 JSON Schema 定义在 `packages/schemas/`，通过代码生成产出 TS 类型（agent 用）与 Pydantic 模型（runtime/bench 用）。禁止任何一端手写"影子类型"。Schema 带 `schema_version` 字段，破坏性变更必须升 major 并保留旧版读取器。

### ADR-007 一切可复现：seed 全链路贯穿

**结论**：每个 Job 必有 seed；SDK 强制以 seed 初始化 Genesis、numpy、python random；manifest 记录 genesis 版本、physpi_sdk 版本、代码哈希、GPU 型号。同 seed 同代码在同环境重跑，trace 数值允差内一致（渲染像素不要求逐位一致）。这是 benchmark 可信度的底线。

### ADR-008 知识双通道：Skill 热更新 × RAG 冷更新

**结论**：agent 对引擎知识与场景生成技能的获取，原生分两条供给通道，更新节奏截然不同：

- **Skill 通道（热，程序性知识）**：蒸馏后的操作性知识——求解器怎么选、场景怎么搭、失败怎么修（`genesis-authoring` / `physics-debugging` 等 skill）。随**反思闭环即时热更新**：某次修复被 eval 确认生效后，agent 调用 `lesson_commit` 工具把"症状 → 根因 → 修法"沉淀为结构化 lesson（附证据 run_id），追加进 skill 的 lessons 附录，下次 skill 加载即生效——当前会话内亦可重载。
- **RAG 通道（冷，陈述性知识）**：Genesis 全量文档、API 签名（对 pinned 版本 introspection 自动抽取）、示例库、changelog 建混合索引，agent 经 `kb_search` 工具按需检索原文。只在**引擎版本升级等低时效事件**发生时离线冷重建，索引清单与 Genesis 版本号绑定。

**理由**：两类知识的规模、时效与可信度要求完全不同。操作性经验少而精、必须即时生效、且要防污染（强制附证据、限额、去重）；API 事实量大、变更慢、逐字准确性只能靠检索原文保证而不能靠模型记忆或 skill 转述。两通道相辅相成：检索结果中反复被引用的条目经"蒸馏"晋升为 skill 正文（热知识固化）；skill 反过来规定何时必须检索（如出现 `API_MISUSE` 后禁止凭记忆猜 API，必须先 `kb_search`）。两通道各自独立成篇深度设计：热通道 [06-skills.md](06-skills.md)，冷通道 [07-rag.md](07-rag.md)。

**被否**：全靠长系统提示塞文档（上下文爆炸、版本漂移无解）；lesson 直接改写 skill 正文（无审计、易污染——lesson 以附录追加，定期蒸馏合入正文）；引擎知识靠微调（迭代太慢，且换模型即失效）。

## 3. 端到端主流程（一次用户请求的生命周期）

```mermaid
sequenceDiagram
    participant U as 用户
    participant A as Agent (pi)
    participant R as Runtime (Genesis)
    participant B as Bench (评测)

    U->>A: "生成：水倒入玻璃杯溢出的仿真视频"
    A->>A: 规划（选求解器/实体/相机方案）
    A->>A: 编写 sim_script.py（基于 physpi_sdk）
    A->>R: sim_validate(code)  — 静态检查+10步干跑
    R-->>A: ok / 错误清单
    A->>R: sim_run(job.json)   — 全时长仿真+渲染
    R-->>A: run_id + manifest（video, trace, logs）
    A->>B: eval_run(run_id, mode="critic")
    B-->>A: EvalReport（分维评分+失败标签+可执行建议）
    alt 未达标 且 迭代预算未耗尽
        A->>A: 反思：读 report.feedback + trace 证据 → patch 代码
        A->>R: sim_run(...)（回到循环）
    else 达标 / 预算耗尽
        A-->>U: 视频 + 最终报告 + 迭代历史摘要
    end
```

## 4. 技术选型清单

| 层 | 选型 | 说明 |
|---|---|---|
| Agent harness | pi（`@earendil-works/pi-agent-core` 等） | Extension 注册工具；Skill 承载领域知识；RPC/SDK 模式供 bench 批跑时程序化驱动 agent |
| Agent 语言 | TypeScript, Node ≥ 20 | 跟随 pi |
| 仿真引擎 | Genesis（版本 **pin 死**在 lockfile，适配层隔离 API 漂移，见 02 §7） | |
| Runtime/Bench 语言 | Python ≥ 3.10 + `uv` + Pydantic v2 | |
| 服务框架（v1） | FastAPI（仅 M3+ 需要时） | |
| 状态轨迹存储 | Parquet（pyarrow） | 列式，trace 动辄百万行；DuckDB 直查 |
| 视频 | mp4/h264，ffmpeg 后处理与抽帧 | |
| 视觉指标 | OpenCV（光流/清晰度）、CLIP（图文对齐）、VLM API（judge） | judge 模型可配置，默认 claude 系 |
| 知识索引（RAG） | LanceDB 或 sqlite-vec（本地、零运维）+ BM25 混合检索；embedding 模型可配置 | 构建器在 `packages/knowledge`；索引清单绑定 Genesis 版本（ADR-008） |
| 沙箱 | Docker + NVIDIA Container Toolkit | 基础镜像见 `docker/` |
| CI | GitHub Actions（无 GPU 部分）+ 自托管 GPU runner（冒烟仿真） | |
| Schema→代码 | json-schema-to-typescript / datamodel-code-generator | |

## 5. 数据流与目录契约

所有运行产物落在 `runs/`（可配置根路径）：

```
runs/<run_id>/                  # run_id = <utc时间戳>-<8位随机>（引擎自铸）；agent 按 AGENTS.md 可指定 <时间戳>-<slug>
├── manifest.json               # 产物清单（Schema 见 04 文档）——唯一入口，其余文件都由它索引
├── job/job-<n>.json            # 输入 Job 的原样快照——每次执行追加一个编号文件，不覆盖历史
├── sim_script.py               # 实际执行的代码快照
├── video/main.mp4              # 主相机视频
├── video/frames/               # 按评测需要抽出的关键帧 png
├── trace/states.parquet        # 状态轨迹（每采样步×每实体一行）
├── trace/events.parquet        # 离散事件（接触开始/结束、越界、NaN）
├── trace/physics_log.json      # 聚合物理诊断（能量曲线摘要、最大穿透等）
├── logs/{stdout,stderr}.log
└── eval/<eval_id>/report.json  # 评测报告（可多次评测同一 run）
```

**契约要点**：manifest 是唯一入口；任何消费方（agent 工具、bench、报告生成器）只允许通过 manifest 定位文件，不得硬编码相对路径假设。

## 6. 与后续文档的关系

- 工具怎么长、agent 怎么想 → [01-agent-layer.md](01-agent-layer.md)
- SDK 包装什么、沙箱怎么围 → [02-sim-runtime.md](02-sim-runtime.md)
- 指标怎么算、任务怎么出 → [03-benchmark.md](03-benchmark.md)
- 字段级契约 → [04-interfaces.md](04-interfaces.md)
- 谁先做什么 → [05-roadmap.md](05-roadmap.md)
