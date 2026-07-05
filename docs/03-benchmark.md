# 03 — PhysPi-Bench 评测基础设施设计

> 实现语言：Python。产物：包 `physpi_bench`（`packages/bench/`），CLI `physpi-bench`。评测对象是符合产物契约的 run 目录——**不限于本项目 agent 生成**，任何产出该契约的系统都可被评。

```
packages/bench/
├── physpi_bench/
│   ├── cli.py                 # run / eval / report / leaderboard / calibrate 子命令
│   ├── task.py                # 任务定义加载与校验（tasks/*.yaml）
│   ├── checkers/              # 程序化 checker 原语库（§3）
│   ├── metrics/
│   │   ├── physics.py         # trace 物理合理性指标（§2 D2）
│   │   ├── visual.py          # 视频视觉指标（§2 D4）
│   │   └── efficiency.py      # 成本效率（§2 D5）
│   ├── judge/                 # VLM judge（§4）
│   ├── aggregate.py           # 分数聚合与 hard-fail 规则
│   ├── driver.py              # AgentDriver：pi RPC 驱动 agent 批跑（见 01 §7）
│   └── report/                # report.json → HTML/榜单渲染
└── tests/  (含 golden runs 固定产物，指标回归测试用)
```

## 1. 评测的两种模式

- **critic 模式**（agent 迭代内使用）：无任务真值，只跑 D1+D2+D4 通用指标与 judge 的提示忠实度评分。要求快（< 30s，不含 judge 网络延迟），feedback 面向"如何修"。
- **full 模式**（benchmark 跑分）：任务定义存在，全维度+任务专属 checker。要求严谨可复现，feedback 面向"为何扣分"。

## 2. 五维指标体系

总分 `S = Σ w_i·D_i`，但**任何 hard-fail 直接封顶**（见 §5）。权重默认 `[.15, .30, .30, .15, .10]`，任务 YAML 可覆盖。

### D1 可执行性 Executability（.15）
validate 一次通过率、run 无 crash/abort 完成、时长符合要求、视频文件健康（ffprobe 可解、帧数≈fps×时长）。全程序化。

### D2 物理合理性 Physical Plausibility（.30）— 本项目的护城河维度
全部由 trace/diagnostics 确定性计算，每项归一化到 [0,1]：
| 指标 | 来源 | 直觉 |
|---|---|---|
| penetration_score | max/mean 穿透深度 vs 实体尺寸 | 刚体互穿是最刺眼的假 |
| energy_sanity | 无外部输入时总能量不上升（允差+数值耗散白名单） | 永动机检测 |
| velocity_spike | 相邻采样步速度跳变分布的尾部 | 爆炸/抖动检测 |
| jitter_score | "应静止"实体（末段 linvel≈0 后）的位置高频振荡功率 | 接触抖动 |
| settle_plausibility | 终态姿态是否物理可停（重心投影在支撑域内，刚体类） | 斜立不倒的箱子 |
| sentinel_penalty | NaN/越界哨兵事件计数 | 直接重罚 |

### D3 任务/语义忠实度 Task Fidelity（.30）
- full 模式：任务 YAML 中的程序化 checker（§3）为主，judge 语义评分为辅（子权重 ≤ 0.3）。
- critic 模式：无 checker，judge 对照用户原始提示逐要素核对（对象齐不齐、事件发生没发生、数量/顺序对不对）。

### D4 视觉质量 Visual Quality（.15）
程序化：分辨率/曝光直方图/清晰度(拉普拉斯方差)/**目标在框率**（利用 trace 位姿+相机参数投影计算 tracked-`target` 实体在画框内的时长占比——又一个真值优势，无需检测模型）。judge：构图与观感 1–5 分。

### D5 效率 Efficiency（.10）
仿真墙钟/GPU 时长、（agent 评测时）迭代次数与 token 成本。跑分排行时单列，不与质量分混淆叙事。

## 3. 程序化 Checker 原语库（checkers/）

任务作者在 YAML 里组合原语，不写 Python。原语基于 trace 查询实现，每个返回 `{passed, score?, evidence}`（evidence 含帧时刻引用，报告里可点开对应画面）：

```yaml
# tasks/t1/ball_into_cup.yaml 示例
id: t1.ball_into_cup
tier: 1
prompt: "一个小球从桌面上方落下，弹跳后滚入桌上的杯子里，5 秒视频"
requires: { solvers: [rigid], entities_hint: [ball, cup, table] }
checkers:
  - kind: entity_exists            # 实体存在且被 track
    entity: ball
    hard: true                     # 失败即 hard-fail
  - kind: inside_region            # 终态包含关系
    entity: ball
    region: { type: entity_interior, entity: cup }
    at: final
    weight: 0.5
  - kind: event_occurred           # 至少 1 次球-桌接触（弹跳）
    event: contact
    between: [ball, table]
    min_count: 1
    weight: 0.2
  - kind: sequence                 # 事件顺序：接触桌面 早于 进入杯子
    order: [contact(ball,table), enter(ball,cup_interior)]
    weight: 0.3
judge_rubric: "画面中能清楚看到球的弹跳过程与入杯瞬间；杯子外观像杯子。"
```

**v0 原语集**（12 个，覆盖 T1/T2 需要）：`entity_exists / final_pose_near / inside_region / above_below / event_occurred / sequence / count_moved / stays_static / velocity_at / toppled / trajectory_passes / duration_between_events`。区域支持 aabb/球域/`entity_interior`（凸包近似）。

## 4. VLM Judge（judge/）

- 输入：均匀+关键事件混合抽帧（默认 8 帧，带时间戳标注）+ 用户提示 + rubric；**不给 judge 看 trace 数据**（保持视觉维度独立，避免与 D2/D3 程序化部分信息重合）。
- 输出：结构化 JSON（逐 rubric 条目 1–5 分 + 一句证据引用帧号），温度 0，模型与提示版本记入 report（judge 可复现性）。
- 每次评测跑 3 次取中位数；三次极差 > 1 分标记 `judge_unstable`，该项降权。
- **校准协议（calibrate 子命令，M3）**：在有程序化真值的任务上跑 judge，报告 judge 与 checker 的一致率/相关性；一致率 < 阈值时禁止提高 judge 权重。防 ADR-004 所述的"agent 学会骗 judge"。

## 5. 失败 Taxonomy（与 agent 的 physics-debugging skill 一一对应）

EvalReport 的 `tags` 字段取值枚举（跨层共享，定义在 schemas）：

```
CODE_ERROR / API_MISUSE          执行失败类
TIMEOUT / RESOURCE_EXCEEDED
SOLVER_DIVERGENCE / NAN_STATE    物理失败类（hard-fail 候选）
PENETRATION / JITTER / ENERGY_GAIN / IMPLAUSIBLE_SETTLE
MISSING_ENTITY / WRONG_COUNT     语义失败类
EVENT_NOT_OCCURRED / WRONG_ORDER / SEMANTIC_MISMATCH
OBJECT_OOF / BAD_EXPOSURE / CAMERA_MISS   视觉失败类
CLIP_TOO_SHORT / EVENT_OFFSCREEN_TIME
```

hard-fail 集合（任一命中，总分 ≤ 0.2 并置 `hard_fail: true`）：`CODE_ERROR, NAN_STATE, SOLVER_DIVERGENCE, MISSING_ENTITY(hard checker), 视频不可解码`。

**feedback 生成规则**：每个命中 tag 产出一条 `{tag, severity, evidence(帧/trace 数据引用), suggestion}`，suggestion 文案从与 skill 共享的映射表生成——保证 agent 读到的建议和它的修复手册说同一种语言。

## 6. 任务套件分层（tasks/）

| Tier | 定位 | 例子 | 数量目标(M2/M4) |
|---|---|---|---|
| T1 | 单求解器基元，物理常识 | 多米诺、抛体、单摆、斜面滑块、球入杯 | 8 / 12 |
| T2 | 多实体/多求解器耦合 | 倒水入杯（SPH+rigid）、布料落椅（PBD）、软球挤缝（MPM/FEM） | 5 / 10 |
| T3 | 铰接与控制 | 机械臂推箱、抓放（IK）、无人机穿门 | 2 / 6 |
| T4 | 开放创意提示（无 checker，judge+D2 主导） | "一场保龄球全中" | 0 / 5 |

每任务：YAML 定义 + 人工验证过的**参考解脚本**（reference/solution.py，证明任务可解并给出分数上界锚点）。任务入库门槛：参考解 ≥ 0.85，空场景基线 ≤ 0.2（区分度检查）。

## 7. 跑分与报告

- `physpi-bench run --suite t1 --agent-cmd "pi --rpc ..." --repeats 3`：AgentDriver 逐任务驱动 agent（独立会话），收 run_id → full 评测 → 汇总。
- 产出：`benchruns/<bench_id>/`：逐任务 report.json、`summary.json`（分维均值±std、迭代次数分布、成本）、静态 HTML 报告（任务×维度矩阵热图、可内嵌播放视频、点开 evidence 帧）、`leaderboard.md` 追加行（模型、suite 版本、分数、日期、commit）。
- 版本纪律：suite 与指标实现均带版本号；不同 suite/metric 版本的分数**不可同表比较**，报告强制标注。

## 8. 验收标准（Bench 层 DoD）

1. 对同一 run 目录重复 eval 10 次，程序化部分分数逐位一致；judge 部分中位数波动 ≤ 0.05。
2. golden runs 回归测试：指标实现任何改动跑过固定产物集且分数变化被显式确认。
3. 人工构造的"好/坏对"（如同场景正常 vs 穿透版本），D2 分差 ≥ 0.3。
4. `physpi-bench run` 在 T1 套件上端到端跑通并出 HTML 报告。
5. calibrate 报告产出 judge-checker 一致率，且流程文档化。
