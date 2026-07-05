# 06 — Skill 体系深度设计（热通道：程序性知识）

> 定位声明：pi 是拿来即用的开源 harness，模型是不可控的外部输入——**本项目对 agent 能力上限的全部可支配杠杆，就是知识供给（本文档的 Skill + 07 的 RAG）与评测反馈（03 的 Bench）三者**。Skill 体系是其中的"程序性知识"载体：怎么选、怎么搭、怎么修、怎么自查。编码量小，内容设计与治理是主要工作量。

## 1. 设计哲学

1. **Skill 承载"决策"，RAG 承载"事实"**。skill 里写决策树、参数合理区间、修复策略；API 逐字签名一律不进 skill（会随版本腐烂），交给冷通道检索。边界纪律见 07 §7。
2. **Skill 是活的**：正文由人（与蒸馏 job）维护，lessons 附录由 agent 在反思闭环中即时写入——这是"agent 自进化"的落点，但自进化必须以评测确认为写入门槛（ADR-008 / R9）。
3. **按需加载，预算硬约束**。pi 的 skill 机制按需加载；每个 skill 都有 token 预算（§3），超预算 = lint 失败。知识体系膨胀的代价是上下文污染，宁可下沉 RAG。
4. **一切可评测**：skill 的价值必须能用 bench 消融实验量化（§6），否则就是自嗨文档。

## 2. Skill 清单与四层分类

```
L1 基础授权层（always 相关，写作最克制）
   genesis-authoring        物理代码写作总纲
   camera-direction         运镜与构图
L2 过程规约层（定义 agent 行为协议）
   self-evaluation          迭代循环规约 + EvalReport 阅读法 + 交付规约(PHYSPI_RESULT)
L3 诊断修复层（按需触发，taxonomy 驱动）
   physics-debugging        失败标签→修复策略 + lessons 热更新附录
L4 场景配方层（可无限生长的技能库，本体系的"开放世界"）
   scene-recipes/rigid-dynamics     多米诺/抛体/碰撞堆叠类
   scene-recipes/fluids             SPH 倒水/流体交互类
   scene-recipes/cloth-softbody     PBD 布料/MPM·FEM 软体类
   scene-recipes/articulated        机械臂/无人机/铰接控制类
```

**L4 是双通道协同的主要生长点**：每个 recipe = "提示模式 → 模板代码骨架 → 参数合理区间 → 已知坑"。新 recipe 的来源有三：人工编写（M1 试跑冲刺）、lesson 蒸馏晋升（§5）、参考解反哺（bench 任务的 reference solution 提炼）。

## 3. 单个 Skill 的内容规格

### 3.1 文件格式

```
skills/<name>/
├── SKILL.md            # frontmatter + 正文
└── snippets/*.py       # 可选：正文引用的代码模板（保持正文精炼）
```

```markdown
---
name: physics-debugging
description: 当 EvalReport 出现物理类失败标签(PENETRATION/JITTER/...)时加载；给出标签到修复策略的映射
include:                      # 热更新附录（加载时拼接，见 §4）
  - ../../knowledge/lessons/PENETRATION.md
  - ../../knowledge/lessons/JITTER.md
budget_tokens: 2000           # lint 检查项：正文（不含 include）超此值 CI 失败
---
（正文）
```

`description` 是触发器——按 pi 的按需加载语义，写清"何时该加载我"，与 taxonomy/循环阶段对齐。

### 3.2 写作规范（面向 LLM 的文档工程）

- **决策树优于散文**：「若 X 则 A；若 Y 则 B」的条件结构，模型可执行；背景叙述砍掉。
- **反例优于正例**：真实报错案例（"这样写会报 XXX"）比正确示范的边际价值高——正确路径模型多半会，坑才是知识。
- **数字给区间不给孤值**：材料参数、dt/substeps 给合理区间+选择依据，孤值会被盲目复制。
- **每条建议可验证**：修复策略必须说明"如何确认生效"（对应哪个 trace 指标/标签消失）——这同时是 LEARN 步判定 lesson 可写入的依据。
- **代码入 snippets 不入正文**：正文引用文件名，保持 token 预算。
- **不复述工具 schema**：工具说明是 extension 注册时自带的，skill 只写"何时用哪个"的策略。

### 3.3 各 Skill 内容大纲（编写 checklist）

| Skill | 必须覆盖（验收时逐项检查） | 预算 |
|---|---|---|
| genesis-authoring | physpi_sdk 骨架模板（引 snippet）；六求解器选型决策树；单位/坐标/命名约定；材料参数速查表；dt/substeps 稳定性经验；**何时必须 kb_search 的规则**（07 §6）；常见误用清单（蒸馏维护） | 2500 |
| camera-direction | auto_frame 何时够用/何时手工；lookat/pos 由实体包围盒推算的公式化方法；固定 vs 跟踪选择；时长与关键事件对齐；曝光与光照默认 | 1200 |
| self-evaluation | §循环规约（01 §2）；EvalReport 阅读顺序（hard_fail → severity 降序 → 一次修一类）；换方案触发条件（连续两次同标签失败）；预算意识；PHYSPI_RESULT 交付格式；**LEARN 步写入条件**（§4.2） | 1500 |
| physics-debugging | taxonomy 全标签 × {根因假设清单、修复策略、验证方法}；与 bench feedback 映射表**同源生成**（03 §5，同一份数据文件渲染两端） | 2000+lessons |
| scene-recipes/* | 每 recipe：触发提示模式、模板骨架（snippet）、参数区间、已知坑、参考 bench 任务 id | 各 800 |

## 4. Lesson 热更新机制（详设）

### 4.1 存储与生效

- 每个 taxonomy 标签一个附录文件 `knowledge/lessons/<TAG>.md`；每条 lesson 是一段结构化条目（frontmatter 字段即 04 §6.1 LessonRecord，正文 ≤ 80 token）。
- `physics-debugging` 与相关 scene-recipe 通过 frontmatter `include` 拼接对应附录——**生效即"下次 skill 加载"**，无需任何部署动作；当前会话内 pi 重新加载 skill 即可见。
- 附录容量上限：每 tag ≤ 20 条 active。到达上限时 `lesson_commit` 拒绝并提示"待蒸馏"（宁可丢新经验也不冲垮上下文预算——蒸馏 job 会腾出空间）。

### 4.2 写入门槛（LEARN 步的判定协议，写入 self-evaluation skill）

同时满足才允许 `lesson_commit`：
1. 前一轮 EvalReport 含标签 T，本轮 T 消失且 `score_total` 上升 ≥ 0.05（**评测确认，不是 agent 自觉**）；
2. 本轮改动是最小化 patch（一次只改一类问题的循环纪律使归因可信）；
3. 该经验不是 kb_search 检索结果的简单复述（那属于冷通道，最多做引用计数供晋升判断）。

### 4.3 工具端门禁（lesson_commit 实现，防 R9）

按序执行，任一不过即拒绝并返回结构化原因：
```
schema 校验 → evidence run 存在性与标签消失核验（读两个 run 的 report.json）
→ 同 tag 内相似度去重（embedding cosine > 0.85 → 拒绝，返回既有 lesson_id）
→ 会话配额检查（≤3）→ 追加写入（永不修改既有条目）→ 记 audit log
```
人工控制面：`/physpi:lessons` 列出近期写入、支持按 lesson_id 回滚（置 archived）。

### 4.4 状态机

`active`（生效中）→ `merged`（蒸馏合入 skill 正文，附录中移除但归档留痕）／`archived`（失效：版本复核不过、人工回滚、被更好条目取代）。归档目录 `knowledge/lessons/_archive/`，不参与 include。

## 5. 蒸馏 job（周期性，人在环，CLI：`physpi-kb lessons distill`）

知识运维统一收口在 `packages/knowledge` 的 CLI（冷热两通道共用一个运维工具箱，见 07 §1）。

**触发**：每里程碑末 / 某 tag 附录达容量上限 / 引擎冷更新后。
**流程**：
1. 聚类同 tag 内相似 lesson（多个案例指向同一根因 → 合并候选）；
2. LLM 起草合并改写（决策树化、去案例细节留可迁移规则），**人工审核 diff 后**合入对应 skill 正文；
3. 冷促热晋升：统计 lessons 中 KB 条目引用计数，≥3 次的条目要点固化进 genesis-authoring / recipe（07 §7 的数据流）；
4. 版本复核：`genesis_version_range` 与当前 pin 不符的 lesson 逐条判定（仍适用则放宽区间，否则 archived）；
5. 产出蒸馏报告（合并了什么、晋升了什么、淘汰了什么）入 `knowledge/lessons/_reports/`。

## 6. Skill 的评测与回归（skill 也是被测对象）

1. **消融实验**：bench driver 支持 `--disable-skill <name>`（agent 侧 env 开关），量化每个 skill 的分数贡献——这是"该 skill 值不值得占上下文"的唯一裁判。M3 起每次大改 skill 跑 mini-suite（T1 子集×2 重复）。
2. **回归门禁**：skill 正文变更的 PR 必须附 mini-suite 前后分数对比；下降 > 0.03 需 explicit 确认。
3. **内容 lint**（CI，脚本化）：token 预算、include 目标存在、taxonomy 标签覆盖完整性（physics-debugging 必须覆盖全部标签）、snippets 可通过 sim_validate、与 bench 映射表同源性检查。
4. **lessons 质量抽检**：蒸馏时抽样复跑 evidence run 对，验证"修复"仍然成立（防环境漂移把假经验固化）。

## 7. 实施拆解（对应 roadmap 的 WP）

| 阶段 | 交付 | 对应 WP |
|---|---|---|
| M1 | L1/L2 四个 skill 初稿 + lint 脚本 + snippets 机制 | WP-1.3 |
| M1 | 试跑冲刺沉淀：常见误用清单 v0 + 首批 2 个 scene-recipe（rigid、fluids） | WP-1.5 |
| M3 | lesson 全机制（4.1–4.4）+ LEARN 步接入 + `/physpi:lessons` | WP-3.6 |
| M3 | 消融 harness（--disable-skill）与首次贡献度报告 | WP-3.4 附带 |
| M4 | 蒸馏 job + 冷促热晋升 + recipe 扩容至 4 类全覆盖 | WP-4.6 |

## 8. 验收标准（Skill 体系 DoD）

1. 全部 skill 过内容 lint；physics-debugging 的标签覆盖率 100% 且与 bench feedback 同源生成。
2. 热更新端到端：构造修复→lesson 写入→新会话加载可见→回滚可用；门禁四类拒绝路径（无证据/标签未消失/重复/超配额）各有测试。
3. 消融数据：至少 genesis-authoring 与 physics-debugging 两个 skill 的 mini-suite 贡献度 > 0.05（否则重写内容而不是接受现状）。
4. 蒸馏 job 完整跑通一轮并产出报告；merged/archived 状态流转正确。
