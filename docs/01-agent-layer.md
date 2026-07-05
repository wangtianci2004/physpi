# 01 — Agent 层设计（pi Extension + Skills）

> 实现语言：TypeScript。产物：npm 包 `@physpi/agent`，通过 `pi install` 安装为 pi 的 bundle（extension + skills + prompt 模板）。

## 1. 在 pi 中的形态

pi 的哲学是"最小 harness + 一切皆扩展"。本项目交付一个 pi bundle：

```
packages/agent/
├── src/
│   ├── extension.ts          # 入口：注册所有工具、命令、事件钩子
│   ├── tools/                # 每个工具一个文件（下 §3 清单）
│   │   ├── simValidate.ts
│   │   ├── simRun.ts
│   │   ├── traceQuery.ts
│   │   ├── videoProbe.ts
│   │   ├── evalRun.ts
│   │   ├── assetSearch.ts
│   │   ├── kbSearch.ts       # RAG 冷通道检索（§3.8）
│   │   └── lessonCommit.ts   # Skill 热通道写入（§3.9）
│   ├── runtimeClient.ts      # RuntimeClient 接口 + SubprocessTransport（v0）/ HttpTransport（v1）
│   ├── knowledgeClient.ts    # 调 physpi-kb CLI 的薄封装（与 RuntimeClient 同模式）
│   ├── loop/                 # 迭代循环的状态跟踪（不是 agent loop 本身——那是 pi 的；
│   │   └── attemptLedger.ts  #   这里只是记录 attempt 历史、预算计数，供工具与提示注入用）
│   └── schemas/              # 由 packages/schemas 代码生成的 TS 类型（勿手改）
├── skills/
│   ├── genesis-authoring/SKILL.md      # 如何写 Genesis 代码（核心领域知识）
│   ├── camera-direction/SKILL.md       # 运镜与构图
│   ├── physics-debugging/SKILL.md      # 按失败标签修物理问题的手册（include lessons 附录，§5）
│   └── self-evaluation/SKILL.md        # 如何读 EvalReport 并制定 patch 策略
├── prompts/system-appendix.md          # 注入系统提示的领域附录
├── package.json
└── AGENTS.md                           # 面向 pi 的项目级指令
```

**设计原则**：不要重写 agent loop。pi 已提供推理循环、工具调度、上下文压缩；本扩展只提供 **工具（能力）+ 技能（知识）+ 少量事件钩子（预算与账本）**。这样任何接入 pi 的模型都自动获得本能力，且 bench 可用 pi 的 RPC/SDK 模式程序化驱动 agent 批量跑分。

## 2. Agent 工作循环（行为规约，写入 Skill 而非硬编码）

期望行为是一个有预算约束的"生成-评-改"循环。它**不实现为代码状态机**，而是由 `self-evaluation` skill 中的指令 + 工具返回值共同引导（这是 pi-native 的做法）；`attemptLedger` 事件钩子负责在上下文中注入"当前第几次尝试/剩余预算"，防止模型迷失。

```
PLAN     解析用户意图 → 选求解器组合、实体清单、相机方案、成功判据草案
AUTHOR   编写 sim_script.py（physpi_sdk 骨架，见 02 §3）
         ↳ 涉及不熟悉的 API/场景类型时，先 kb_search 检索签名与示例（07 §6）
VALIDATE sim_validate：静态检查 + 10 步干跑（秒级，捕获 80% 低级错）
RUN      sim_run：全量仿真+渲染（分钟级）
INSPECT  video_probe 抽 3–5 帧亲眼看 + trace_query 查关键状态
CRITIC   eval_run(mode="critic")：无任务真值时用通用物理指标+VLM初评
REFLECT  若未达标：把 report.feedback 中的失败标签映射到 physics-debugging
         skill（含 lessons 热更新附录）的修复策略 → 最小化 patch → 回到 VALIDATE
         ↳ 标签为 API_MISUSE 时禁止凭记忆猜 API，必须先 kb_search 核对原文
LEARN    某次修复被下一轮 eval 确认生效（对应 tag 消失且分数上升）→
         lesson_commit 把"症状→根因→修法"沉淀为 lesson（热更新，06 §4）
DELIVER  达标或预算耗尽：交付视频+报告+迭代摘要（预算耗尽必须如实说明差距）
```

预算默认值（AGENTS.md 可覆盖）：最多 **5 次全量 RUN**、单次仿真墙钟 ≤ 10 min、总 GPU 时长 ≤ 40 min。VALIDATE 不计入预算（廉价，鼓励多用）。

## 3. 工具清单与签名

工具 I/O 的完整 JSON Schema 在 [04-interfaces.md](04-interfaces.md) §5；此处给语义定义。所有工具返回体都含 `ok: boolean` 与失败时的 `error: {code, message, hint}`——`hint` 面向 LLM 写（"网格未找到，先用 asset_search 确认路径"）。

### 3.1 `sim_validate` — 廉价预检（必须先于 sim_run）

```ts
input:  { code: string }
output: { ok, stage: "static"|"dryrun",
          errors: [{ line?, code, message, hint }],
          scene_summary?: {            // 干跑成功时返回，供 agent 自查场景搭对没有
            entities: [{ name, type, solver, initial_pos }],
            cameras: [{ name, pos, lookat, fov }],
            dt, substeps, gravity } }
```
- static 阶段：AST 检查（必须调用 `physpi_sdk.run`；禁 import 网络/子进程/文件系统写；实体须命名）。
- dryrun 阶段：容器内低分辨率跑 10 步，不渲染视频，返回场景摘要。

### 3.2 `sim_run` — 全量仿真+渲染

```ts
input:  { code: string, duration_s: number, seed?: number,
          render?: { width?, height?, fps?, quality?: "draft"|"final" },
          label?: string }             // 供 attempt 账本显示，如 "attempt-3-fix-penetration"
output: { ok, run_id, manifest_path,
          summary: { wall_time_s, sim_steps, video_path, video_duration_s,
                     warnings: string[] } }   // warnings 含求解器诊断摘要（NaN/大穿透会在此预警）
```
- 阻塞式（v0）。`quality:"draft"` 用低分辨率+低采样加速中间迭代，最终交付必须 `final`。

### 3.3 `trace_query` — 查询状态轨迹（agent 的"真值之眼"）

```ts
input:  { run_id, query: TraceQuery }   // 结构化 DSL，见 04 §3；另支持受限 SQL(DuckDB, 只读)
output: { ok, result: any, row_count }
```
典型用法：`{kind:"final_pose", entity:"ball"}`、`{kind:"min_distance", a:"ball", b:"cup_interior"}`、`{kind:"contact_events", between:["domino_*"]}`、`{kind:"aggregate", metric:"max_penetration_depth"}`。

### 3.4 `video_probe` — 抽帧给 agent 亲眼看

```ts
input:  { run_id, at_seconds?: number[], strategy?: "uniform"|"keyevents", count?: number }
output: { ok, frames: [{ t, image }] }   // image 以 pi 支持的图像内容块返回
```
`keyevents` 策略从 events.parquet 选事件密集时刻抽帧。**Skill 中强制要求**：每次 RUN 后必须 probe 至少 3 帧，防止 agent 只信数字不看画面（构图/曝光问题 trace 看不见）。

### 3.5 `eval_run` — 触发评测

```ts
input:  { run_id, task_id?: string,      // 有 task_id 走 benchmark 全量评测；无则 critic 通用模式
          mode?: "critic"|"full", dims?: string[] }   // 可只跑指定维度省时间
output: { ok, eval_id, report: EvalReport }           // EvalReport 见 04 §4
```

### 3.6 `asset_search` — 资产库检索

```ts
input:  { query: string, type?: "mesh"|"urdf"|"mjcf"|"texture" }
output: { ok, assets: [{ id, path, type, description, scale_hint, license }] }
```
资产库为 `assets/` 下带 `index.yaml` 元数据的本地库（M2 建立）；防止 agent 幻觉编造网格路径。

### 3.7 `kb_search` — RAG 冷通道检索（深度设计见 [07-rag.md](07-rag.md)）

```ts
input:  { query: string, kind?: "api"|"doc"|"example"|"changelog"|"any", top_k?: number }
output: { ok, genesis_version,            // 索引对应的引擎版本，与运行时版本不符时工具报警
          hits: [{ id, kind, title, snippet, source_path, score }] }
```
混合检索（BM25 + 向量），经 `knowledgeClient` 子进程调用 `physpi-kb search --json`。`kind:"api"` 命中的是从 pinned Genesis 包 introspection 抽取的**真实签名与 docstring**——这是治 API 幻觉的唯一权威源。

### 3.8 `lesson_commit` — Skill 热通道写入（深度设计见 [06-skills.md](06-skills.md) §4）

```ts
input:  { tag: string,                    // taxonomy 标签（03 §5），决定落入哪个 lessons 附录
          symptom: string, root_cause: string, fix: string,
          evidence_run_ids: [string, string],   // [修复前, 修复后]，必填，工具校验两 run 存在
          genesis_version_range?: string }
output: { ok, lesson_id, deduped_against?: string }  // 与既有 lesson 高相似时拒绝并返回其 id
```
防污染门禁在工具实现内强制：证据必填且可验证、相似去重、每会话写入配额（≤3 条）、只追加不改写。

### 3.9 辅助命令（pi command，人用非模型用）

- `/physpi:runs` 列出近期 run 与评分；`/physpi:open <run_id>` 打开视频与报告；`/physpi:budget` 查看剩余预算；`/physpi:lessons` 查看/回滚最近沉淀的 lesson。

## 4. Skills（知识层，决定 agent 上限 → 深度设计独立成篇：[06-skills.md](06-skills.md)）

Skill 是 markdown 能力包，按需加载。**这是本项目 prompt 工程的主战场**——pi harness 与模型均不可改，知识供给是 agent 能力的全部可支配杠杆。完整设计（四层分类、内容规格与写作规范、lesson 热更新详设、蒸馏 job、消融评测）见 06 文档；此处仅列清单：

| 层 | Skill | 一句话职责 |
|---|---|---|
| L1 基础 | `genesis-authoring` / `camera-direction` | 物理代码写作总纲 / 运镜构图 |
| L2 过程 | `self-evaluation` | 迭代循环规约、EvalReport 阅读法、交付规约 |
| L3 诊断 | `physics-debugging` | 失败标签→修复策略（include lessons 热更新附录） |
| L4 配方 | `scene-recipes/*`（rigid/fluids/cloth-softbody/articulated） | 场景类型化搭建套路，可持续生长 |

## 5. 知识子系统：Skill 热通道 × RAG 冷通道（落实 ADR-008）

Agent 原生同时接入两条知识通道；**两者的深度设计各自独立成篇**——热通道见 [06-skills.md](06-skills.md)，冷通道见 [07-rag.md](07-rag.md)。此处只保留全局对照与协同规则：

| | Skill 通道（热）→ 详设 06 | RAG 通道（冷）→ 详设 07 |
|---|---|---|
| 知识类型 | 程序性：怎么选求解器、怎么搭场景、怎么修失败 | 陈述性：API 签名与参数语义、完整文档、示例源码、changelog |
| 载体 | `skills/*/SKILL.md` + `knowledge/lessons/` 附录 | `packages/knowledge` 构建的混合索引（FTS+向量） |
| 更新时机 | **反思闭环内即时**（agent 经 `lesson_commit` 写入，评测确认为门槛） | **引擎版本升级等冷事件**（`physpi-kb build` 离线重建，版本绑定） |
| 生效延迟 | 下次 skill 加载（当前会话可重载） | 索引重建完成后 |
| 消费方式 | 随 skill 注入上下文 | `kb_search` 工具按需检索 |

**协同规则（相辅相成的三条，写入 skills 成为 agent 行为）**：
- **热管冷**：skill 规定何时必须检索——AUTHOR 遇不熟 API/场景先 `kb_search`；REFLECT 遇 `API_MISUSE` 禁止凭记忆改代码（07 §6）。
- **冷促热**：lesson 引用同一 KB 条目 ≥3 次，蒸馏 job 将其要点固化进 skill 正文（06 §5）。
- **边界纪律**：skill 不存 API 逐字事实（会腐烂），KB 不存经验教训（无证据链）——完整分界表见 07 §7。

## 6. 上下文工程要点

- **系统附录**（`prompts/system-appendix.md`）：≤ 300 词，只放恒真信息：三平面模型、工具决策树（先 validate 再 run；先 trace_query 后 video_probe）、预算规则。领域细节一律下沉 Skill，按需加载，避免撑爆上下文。
- **attempt 账本**：`attemptLedger` 钩子在每次 sim_run 后向上下文注入一行摘要 `attempt#3 label=fix-penetration score=0.61(↑0.14) tags=[OBJECT_OOF]`，使压缩后模型仍知道自己试过什么、什么有效。完整历史落盘 `runs/_ledger.jsonl`。
- **大对象隔离**：trace 查询结果超过 50 行时工具自动截断并提示细化查询；视频帧走图像块不走 base64 文本。

## 7. 程序化驱动（供 Bench 批跑）

Bench 跑分时以 **pi 的 RPC 模式**（JSON over stdio）驱动 agent：每个 benchmark 任务起一个干净 pi 会话，注入任务提示，收集最终 run_id 与迭代次数。需要实现 `packages/bench` 里的 `AgentDriver`（Python，起 pi 子进程说 RPC 协议）。约定：agent 完成时必须输出一行 `PHYSPI_RESULT: {"run_id": ..., "attempts": N}`（写入 self-evaluation skill 的交付规约），供 driver 解析。

## 8. 验收标准（Agent 层 Definition of Done）

1. `pi install` 本 bundle 后，冷启动输入"生成一段 5 秒的多米诺骨牌视频"，在 3 次 RUN 内产出多米诺依次倒下的 mp4（T1 冒烟任务）。
2. 人为注入一个必失败场景（如穿透严重），观察 agent 能依据 EvalReport 标签选择正确修复策略且第二次通过。
3. 所有工具的错误路径返回带 `hint` 的结构化错误，不抛裸异常文本。
4. RPC 驱动模式下连续跑 10 个任务无会话状态泄漏（每任务独立会话）。
5. **热通道闭环**：构造一次成功修复，验证 lesson 被 commit 且新会话中 physics-debugging 加载时携带该 lesson；无证据/超配额的 commit 被拒绝。
6. **冷通道有效性**：抽 20 个真实 Genesis API 问题（签名、参数含义），`kb_search` top-5 命中率 ≥ 80%；索引版本与 runtime 版本不符时报警可见。
