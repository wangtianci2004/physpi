# 05 — 实施路线图与工作包

> 里程碑按依赖排序而非严格日历；每个工作包（WP）写成可直接派发给编码模型的卡片：目标、输入（读哪些图纸章节）、产出、验收。周数按"一名全职工程师+LLM 辅助"估。

## 0. 关键路径总览

```
M0 地基(契约+运行时最小闭环)
 └─→ M1 Agent MVP(提示→视频)          ←—— 最早可演示点
      └─→ M2 Bench v0(程序化评测+任务套件)
           └─→ M3 反思闭环 + VLM judge   ←—— 项目核心价值成立点
                └─→ M4 规模化与双轨(并行/SimSpec/排行榜)
                     └─→ M5 生态扩展(选做)
```

**排序原理**：契约先行（M0 冻结 schema v0，后续各层可并行）；评测先于反思（没有可信 EvalReport，反思循环是空转）；程序化指标先于 VLM judge（judge 需要 checker 校准）。

### 目标仓库布局（M2+ 完成后）

当前仓库只实现到 M1（`packages/agent` + `packages/runtime` + `packages/schemas`）。
以下是里程碑全部落地后的完整布局，标注每个新目录归属哪个里程碑：

```
physpi/
├── packages/
│   ├── agent/          # TS：pi extension + skills（@physpi/agent）              [M1]
│   ├── runtime/        # Py：physpi-runtime（Genesis 执行服务 + physpi_sdk）       [M0]
│   ├── bench/          # Py：physpi-bench（任务/指标/judge/报告）                  [M2]
│   ├── knowledge/      # Py：physpi-kb（RAG 冷通道：语料抽取/索引构建/检索 CLI）    [WP-1.6]
│   └── schemas/        # JSON Schema 单一事实源（TS/Py 双端代码生成）              [M0]
├── knowledge/          # 知识数据：lessons/（Skill 热更新附录）+ kb/（RAG 索引，gitignore）
├── tasks/              # benchmark 任务定义（YAML，声明式）                        [M2]
├── assets/             # 网格/URDF/MJCF/纹理 资产库                               [M2/M4]
├── docker/             # GPU 无头渲染镜像 + 沙箱镜像                               [M0]
├── scripts/            # 开发/CI 脚本
└── docs/               # 本图纸
```

---

## M0 — 地基（约 2 周）：跑通"手写脚本 → 完整产物"

**里程碑验收**：人手写的球落斜面脚本经 `physpi-runtime exec` 在 Docker 容器内产出通过 schema 校验的完整 run 目录；同 seed 双跑 trace 一致。

| WP | 内容 | 图纸依据 | 验收 |
|---|---|---|---|
| WP-0.1 | monorepo 脚手架：目录、uv/npm workspace、lint、CI 骨架、`docker/runtime.Dockerfile`（CUDA+Genesis pinned+无头渲染，**这是最大环境风险，最先做**） | 00 §4-5 | 容器内 Genesis 官方最小示例无头出图 |
| WP-0.2 | `packages/schemas` v0：job/manifest/eval_report/tools schema + 双端代码生成管线 | 04 全文 | CI 校验生成物同步 |
| WP-0.3 | `physpi_sdk` 核心：run()/track()/camera()/recorder/diagnostics/哨兵/genesis_compat | 02 §1 | 02 §8 条 1-2 |
| WP-0.4 | `physpi_runtime` executor + DockerSandbox/LocalSandbox + static_check + validate 快径 | 02 §2-4 | 02 §8 条 3-5 |
| WP-0.5 | 示范脚本 3 例（刚体/SPH/PBD 各一）入 `examples/`，兼作冒烟测试集 | 02 §1 骨架 | CI GPU runner 冒烟通过 |

## M1 — Agent MVP（约 2 周）：提示 → 视频

**里程碑验收**：01 §8 条 1-2（冷启动多米诺 3 次 RUN 内成功；注入失败可自修）。此时尚无 bench，`eval_run` 暂缺——INSPECT 靠 trace_query+video_probe。

| WP | 内容 | 图纸依据 |
|---|---|---|
| WP-1.1 | pi extension 骨架 + RuntimeClient(Subprocess) + sim_validate/sim_run 工具 | 01 §1,3.1-3.2 |
| WP-1.2 | trace_query（DuckDB 只读 + DSL）与 video_probe（ffmpeg 抽帧→图像块） | 01 §3.3-3.4, 04 §3 |
| WP-1.3 | Skills 初稿（L1/L2 四个）+ 内容 lint 脚本 + snippets 机制 | 01 §2, 06 §2-3 |
| WP-1.4 | attemptLedger 钩子 + 预算控制 + /physpi 命令 | 01 §3.9,6 |
| WP-1.5 | **试跑冲刺**：10 个自由提示实测，沉淀常见误用清单 v0 + 首批 2 个 scene-recipe；同时记录真实检索需求形成 golden query set v0 | 06 §2,7, 07 §5 |
| WP-1.6 | **RAG 冷通道 v0**：四类语料 extract 管线（含 API introspection 与示例 AST 反查）+ LanceDB 混合索引 + `physpi-kb build/search/eval` + agent 侧 kb_search 工具与必检规则 | 07 §2-3,5-6, 04 §6.2 |

## M2 — Bench v0（约 3 周）：程序化评测立起来

**里程碑验收**：03 §8 条 2-4；`physpi-bench run --suite t1` 出 HTML 报告。

| WP | 内容 | 图纸依据 |
|---|---|---|
| WP-2.1 | 任务 YAML 加载器 + checker 原语 12 个（与 TraceQuery 共实现） | 03 §3, 04 §3 |
| WP-2.2 | D2 物理指标 6 项 + D1/D4 程序化部分（含在框率投影计算） | 03 §2 |
| WP-2.3 | 聚合器 + taxonomy + feedback 生成（与 physics-debugging skill 的映射表**同一份数据文件**） | 03 §5 |
| WP-2.4 | T1×8 + T2×5 任务与参考解（每个任务：出题→写参考解→过入库门槛） | 03 §6 |
| WP-2.5 | eval_run 工具接入 agent（critic 模式）+ physics-debugging skill 成稿 | 01 §3.5,4 |
| WP-2.6 | golden runs 指标回归测试集 + HTML 报告渲染 | 03 §7-8 |

## M3 — 反思闭环 + Judge（约 2 周）：核心价值成立

**里程碑验收**：**闭环消融实验**——同一模型在 T1+T2 上，"无反思(1 次 RUN)" vs "反思(≤5 次)"两组各跑 3 遍，报告分数提升曲线。这是项目对外的第一张成绩单。

| WP | 内容 | 图纸依据 |
|---|---|---|
| WP-3.1 | VLM judge：抽帧策略/结构化输出/3 次取中/不稳定标记 | 03 §4 |
| WP-3.2 | calibrate 子命令 + judge-checker 一致率报告 | 03 §4 |
| WP-3.3 | AgentDriver（pi RPC 批跑）+ PHYSPI_RESULT 交付规约落入 skill | 01 §7, 03 §7 |
| WP-3.4 | 消融实验脚本 + 首份 leaderboard.md + 基线数据（≥2 个不同模型） | 03 §7 |
| WP-3.5 | 反思质量调优：基于消融失败案例迭代 self-evaluation/physics-debugging skill | 01 §4 |
| WP-3.6 | **Skill 热通道**：lesson_commit 工具 + 防污染门禁四连（证据核验/去重/配额/只追加）+ lessons include 机制 + LEARN 步接入循环 + 消融 harness（--disable-skill）；验收对齐 01 §8 条 5 与 06 §8（反思闭环成型后热更新才有可靠的"修复被确认"信号，故排在 M3） | 06 §4,6, 01 §2,3.8, 04 §6.1 |

## M4 — 规模化与双轨（约 3 周）

| WP | 内容 |
|---|---|
| WP-4.1 | FastAPI 服务化 + 作业队列 + 多 GPU 并行（RuntimeClient 换 HttpTransport，接口不变） |
| WP-4.2 | SimSpec 编译器（Track B）+ 参考解迁移到 SimSpec 表达（可表达者） |
| WP-4.3 | 任务扩容至 T1×12/T2×10/T3×6/T4×5；资产库 assets/index.yaml 建设 |
| WP-4.4 | warm 容器池（validate P50<15s 达标）、runs GC、产物配额 |
| WP-4.5 | CI 完整化：GPU runner 每夜跑 T1 回归，分数漂移告警 |
| WP-4.6 | **知识运维闭环**：冷更新 checklist 脚本化（六步流程，07 §4）+ 蒸馏 job（合并/晋升/版本复核/报告，06 §5）+ golden query set 扩容并入 CI 门禁（07 §5）+ scene-recipes 扩至四类全覆盖（06 §2） |

## M5 — 生态扩展（选做，按需）

RL 任务接口（policy rollout 作为产物类型）、多 agent 对比赛道、人工评分收集 UI 校准 judge、对外发布 bench（数据集+论文格）、接入其他物理引擎（MuJoCo/Isaac）验证契约的引擎无关性。

---

## 风险登记册

| # | 风险 | 概率/影响 | 对策 |
|---|---|---|---|
| R1 | Genesis 无头渲染/驱动环境难搞（EGL、WSL2 GPU 直通） | 高/高 | WP-0.1 最先做；镜像固化后所有人只用镜像；WSL2 不行则备退云 GPU 盒 |
| R2 | Genesis API 快速漂移或有 bug | 高/中 | 版本 pin + compat 层（02 §7）；bug 记 workaround 清单入 skill |
| R3 | VLM judge 不可信导致 agent 对着假指标优化 | 中/高 | ADR-004 权重上限 + M3 校准协议；judge 只做辅维 |
| R4 | LLM 生成代码逃逸沙箱 | 低/高 | AST 白名单+无网容器+资源限额三层（02 §3）；跑分强制容器 |
| R5 | trace 体积失控（粒子类任务） | 中/中 | 质心+抽样策略（02 §1）；产物配额+GC |
| R6 | 任务集被 agent 过拟合（记住参考解模式） | 中/中 | 任务参数随机化留接口（YAML 支持参数分布，评测时采样实例）；holdout 子集不入公开文档 |
| R7 | 迭代循环不收敛/预算烧穿 | 中/中 | 硬预算+账本注入（01 §6）；"连续同标签失败须换方案"写入 skill |
| R8 | schema 早期返工 | 高/低 | 0.x 阶段允许破坏性变更但必须走 04 §8 流程；M2 末冻结 1.0 |
| R9 | 热通道知识污染：agent 把错误经验写成 lesson，后续被当真 | 中/高 | 写入门槛=评测确认（06 §4.2）+ 工具端门禁四连 + 蒸馏人审 + 可回滚（06 §4.3-4.4） |
| R10 | 冷通道检索质量差：kb_search 命中率低反而误导 agent | 中/中 | introspection 保证 API 语料权威；golden query set 入 CI 门禁（07 §5）；空结果协议不返回低分噪声（07 §3）；索引-运行时版本绑定报警 |

## 给编码模型的落地总则

1. **读图顺序**：00 → 04 →（按分工）01/02/03 → 本文件对应 WP 卡片。任何与图纸冲突的实现决定，在 PR 描述中显式标注"偏离图纸：原因"。
2. **契约不可私改**：schema 变更必须独立 PR，走 04 §7 门禁。
3. **每个 WP 交付必须含**：实现 + 测试（对齐各层 DoD 条目）+ 一段 docs/ 下的使用说明更新。
4. **先让最薄的纵切面跑通**（M0→M1 的多米诺 demo），再横向铺任务与指标——任何时候仓库主分支都应存在一条可演示的端到端路径。
