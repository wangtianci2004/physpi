# 07 — RAG 子系统深度设计（冷通道：陈述性知识，`packages/knowledge`）

> 定位：为 agent 提供**与运行版本逐字一致**的引擎事实（API 签名、文档、示例、changelog），经 `kb_search` 工具按需检索。只在引擎版本升级等冷事件时离线重建（ADR-008）。本包同时是**知识运维工具箱**：CLI `physpi-kb` 统一收口冷通道构建检索与热通道 lessons 运维（06 §5）。

```
packages/knowledge/
├── physpi_kb/
│   ├── cli.py               # build / search / eval / lessons {distill,review,gc} / status
│   ├── extract/
│   │   ├── api_introspect.py    # 对 pinned genesis 包做符号抽取（§2.1）
│   │   ├── docs_ingest.py       # 文档抓取与分块（§2.2）
│   │   ├── examples_ingest.py   # 示例代码双粒度分块 + AST 元数据（§2.3）
│   │   └── changelog_ingest.py
│   ├── index.py             # LanceDB 混合索引（向量+FTS）构建
│   ├── search.py            # 检索、融合排序、结果格式化
│   ├── evalset.py           # golden query 集运行器（§5）
│   └── lessons.py           # 热通道运维（实现规格在 06 §4-5，代码放这里）
└── tests/
knowledge/                   # 数据目录（运行产物）
├── kb/<genesis_version>/    # 每引擎版本一套索引 + kb_manifest.json（04 §6.2）
├── kb/ACTIVE                # 指向当前生效版本的指针文件
└── lessons/                 # 热通道附录（06 §4.1）
```

## 1. 技术基座与原则

- **存储/检索**：LanceDB（本地、零运维、原生支持向量+全文混合检索）。embedding 模型可配置（默认取项目配置的 API embedding；离线场景可换本地模型），模型标识记入 KBManifest——**换 embedding 模型 = 必须重建索引**，manifest 不符时 search 拒绝启动。
- **chunk 是一等公民**：每个 chunk 带结构化元数据（kind、source_path、symbol/breadcrumb、genesis_version），检索命中返回的是"可溯源的原文片段"，不做生成式改写——改写引入幻觉，违背冷通道存在的意义。
- **一切构建可复现**：`physpi-kb build` 输入语料快照哈希入 manifest；同语料同配置重建结果一致。

## 2. 语料管线（本子系统设计纵深所在，逐语料设计）

### 2.1 API 参考（kind=api）——权威源，治幻觉的核心

不抓官网 API 页（更新滞后、与 pin 版本可能不符），而是**对环境里 pinned 的 genesis 包直接 introspection**：

- 遍历 `genesis` 包的公开模块树（跳过 `_` 前缀），对每个类/函数/方法抽取：完整符号路径、`inspect.signature`（含类型注解与默认值）、docstring、源码文件:行号、所属求解器域（按模块路径映射）。
- **一个符号一个 chunk**。chunk 文本模板：`{symbol_path}\n{signature}\n{docstring}`；元数据含 `symbol_kind`(class/function/method)、`param_names`（供 FTS 精确匹配参数名类查询）。
- docstring 缺失的符号照样入库（签名本身就有价值），标 `no_docstring` 供检索降权。
- 产出 JSONL 中间格式（`extract/` 与 `index.py` 解耦，便于单测语料质量）。

### 2.2 官方文档（kind=doc)

- 源：Genesis 文档仓库的 markdown/rst（git pin 到 commit，不做在线抓取——可复现性）。
- 分块：标题层级感知，目标 250–400 token/块，块首注入面包屑（`用户指南 > 相机 > 视频录制`）——面包屑既助检索又助 agent 理解上下文归属。
- 代码块与其紧邻说明文字保持在同一 chunk（拆开则示例失效）。

### 2.3 示例库（kind=example）——"场景怎么搭"的冷存储

源：Genesis 官方 examples + 本项目 `examples/` + bench 任务参考解（tasks/*/reference/）。**双粒度分块**：

- 文件级 chunk：整脚本 + 头部摘要（做什么场景、用了哪些求解器）；
- 函数级 chunk：场景搭建核心段落。

**AST 元数据抽取**（本语料的关键设计）：解析每个示例，提取其调用的 `gs.*` API 清单、涉及求解器、morph 类型，存入元数据。由此支持两类高价值查询：语义查询（"倒水场景怎么搭"）与**反查**（"哪个示例用过 `gs.morphs.MJCF`"——agent 修 API_MISUSE 时最需要的就是真实用法参照）。

### 2.4 changelog 与 workaround（kind=changelog）

版本间 breaking change、已知 bug 及绕行方案（后者人工维护 `knowledge/workarounds.md`，随 R2 风险对策沉淀）。按条目分块，元数据带影响版本区间。

## 3. 检索设计（search.py）

- **混合检索**：向量（语义）+ FTS/BM25（符号名、参数名、报错文本这类精确 token 场景）双路召回，RRF 融合。API 类查询天然偏 FTS，场景类查询偏向量——不做显式路由，融合排序自适应，`kind` 过滤器交给调用方（agent 的 `kb_search` 参数）。
- **默认参数**：双路各取 top-20，融合后返回 top-5；`no_docstring` 降权 0.8；同源相邻 chunk 去重合并。
- **结果格式化**（面向 LLM）：每 hit 输出 `[kind] title/symbol · breadcrumb · snippet(≤200 token) · source_path:line`，总量硬上限 2000 token——超限截断尾部 hit 而非截断单条 snippet（残句比少一条更有害）。
- **空结果协议**：无命中时返回结构化引导（`hint`: 换 kind、拆问题、或"该 API 可能不存在——用反查确认"），不返回勉强的低分结果（低分结果比没有更危险，会被 agent 当真）。
- **v1 不做**：LLM rerank、query 改写。先用 golden set（§5）证明有必要再加——检索栈每加一层，可复现性和调试难度都恶化。

## 4. 版本绑定与冷更新运维

- 索引按 `knowledge/kb/<genesis_version>/` 隔离，`ACTIVE` 指针指向生效版本；升级期间新旧共存，回滚 = 改指针。
- `kb_search` 每次返回体带 `genesis_version`；agent 工具层比对 runtime 实际版本，不符即在结果前置报警（01 §3.7）。
- **冷更新 checklist**（脚本 `scripts/genesis_upgrade.sh`，M4 固化）：
  1. 升级 pin + 重建 docker 镜像 → 2. compat 冒烟集（02 §7）→ 3. `physpi-kb build --genesis-version <new>` → 4. `physpi-kb eval`（§5 门禁）→ 5. lessons 版本复核（06 §5 步骤 4）→ 6. 切 ACTIVE 指针。
  任一步失败即中止，不切指针。

## 5. 检索质量评测（golden query set，`physpi-kb eval`）

- 评测集 `packages/knowledge/tests/golden_queries.yaml`：条目 = `{query, kind, expect: [chunk_id 模式或 symbol 路径], source: "真实来源标注"}`。**来源必须是真实需求**：M1 试跑冲刺（WP-1.5）记录 agent 实际问过/该问的问题，起步 20 条，M4 扩到 100 条。
- 指标：hit@5（主门禁，≥ 0.8）、MRR（趋势观测）。分 kind 出分——api 类要求更高（≥ 0.9，它是反幻觉底线）。
- **CI 门禁**：凡改动 extract/分块/embedding 配置/检索参数的 PR 必须跑 eval 且不低于基线；换 embedding 模型必须全量重跑并更新基线。
- 失败案例归档制度：每次 eval 的 miss 样本落 `_misses/`，是下一轮分块/检索调优的输入（检索调优必须由失败案例驱动，不做无病呻吟的重构）。

## 6. 与 Agent 的协作契约

工具签名见 01 §3.7；行为约定（写入 genesis-authoring / self-evaluation skill）：

- **必检场景**：AUTHOR 用到近 3 次会话未用过的 API/求解器组合；REFLECT 遇 `API_MISUSE`（禁止凭记忆改）；PLAN 遇不熟悉场景类型（先 `kind:"example"` 找同类示例）。
- **检索→行动纪律**：拿到 hit 先看 signature/source 再写代码；对检索结果与自身记忆冲突时**以检索为准**（检索是 pinned 版本的事实）。
- **引用留痕**：agent 在 lesson 中引用 KB 条目时记 chunk_id——这是冷促热晋升（06 §5 步骤 3）的计数依据。

## 7. 与 Skill 的边界（防两通道互相腐蚀）

| 内容 | 归属 | 理由 |
|---|---|---|
| API 逐字签名/参数语义 | 只进 KB | 随版本变，skill 里必腐烂 |
| "该用哪个 API"的选型决策 | 只进 skill | 决策是蒸馏物，检索给不出 |
| 场景示例源码 | KB（example 语料） | 量大、可检索即可 |
| 场景搭建套路（recipe） | skill（L4） | 高频+需常驻的模式知识 |
| 经验教训（症状→修法） | lessons（热通道） | 需证据链与即时生效 |
| 已知 bug 绕行 | KB（changelog 语料）+ 高频者晋升 skill | 时效性知识，版本绑定管理 |

## 8. 实施拆解与验收

| 阶段 | 交付 | 对应 WP |
|---|---|---|
| M1 | extract 四管线 + LanceDB 混合索引 + search CLI + kb_search 工具接入 + golden set v0（20 条） | WP-1.6 |
| M3 | 引用留痕计数（配合 lesson 机制） | WP-3.6 附带 |
| M4 | 冷更新 checklist 脚本 + 多版本共存/ACTIVE 切换 + golden set 扩容 + eval 入 CI 门禁 | WP-4.6 |

**DoD**：
1. `physpi-kb build` 在 pinned Genesis 上产出通过 schema 校验的 KBManifest；重建可复现（同快照同哈希）。
2. golden set：总 hit@5 ≥ 0.8，api 类 ≥ 0.9。
3. AST 反查可用：给定 API 名返回用到它的示例 chunk。
4. 版本不符报警端到端可见（造一个假版本索引验证）。
5. `kb_search` 输出总量 ≤ 2000 token 且空结果返回结构化引导。
