# 04 — 跨层接口契约（Schema 级）

> 单一事实源：`packages/schemas/*.schema.json`（JSON Schema draft 2020-12）。本文档是其人类可读版；**实现时以 schema 文件为准，两者由 CI 校验一致**（schema→本文档表格的抽取脚本）。所有顶层对象含 `schema_version: "0.x"`。字段名一律 snake_case。

## 1. Job（agent → runtime 的作业单）`job.schema.json`

```jsonc
{
  "schema_version": "0.1",
  "job_id": "uuid",
  "kind": "code",                     // "code" | "simspec"(M4)
  "code": "…python source…",          // kind=code 时必填
  "simspec": {},                      // kind=simspec 时必填
  "duration_s": 5.0,                  // 0.5 – 60
  "seed": 42,                         // 缺省由 executor 生成并回写快照
  "render": {
    "width": 1280, "height": 720, "fps": 30,
    "quality": "final"                // "draft" | "final"
  },
  "sim_overrides": {                  // 可空；覆盖 SDK 默认
    "dt": 0.01, "substeps": 10, "gravity": [0, 0, -9.81]
  },
  "limits": { "wall_time_s": 600, "mem_gb": 16 },
  "label": "attempt-2-fix-camera",    // 供账本/报告显示
  "meta": { "agent_session": "…", "task_id": "t1.ball_into_cup" }  // 透传，runtime 不解释
}
```

## 2. RunManifest（runtime 产物清单）`manifest.schema.json`

```jsonc
{
  "schema_version": "0.1",
  "run_id": "20260704T1530Z-a1b2c3d4",
  "status": "completed",              // "completed" | "aborted" | "crashed"
  "abort_reason": null,               // status=aborted 时：{"sentinel":"nan_state","t":2.31,"entity":"ball"}
  "exit_code": 0,
  "job": "job/job-3.json",            // 本次执行的 job 快照；快照按次编号累积在 job/ 下（schema 强制 job/job-<n>.json）。以下均为 run 目录内相对路径
  "code_snapshot": "sim_script.py",
  "code_sha256": "…",
  "artifacts": {
    "video_main": "video/main.mp4",
    "videos_extra": [],               // 多相机
    "states": "trace/states.parquet",
    "events": "trace/events.parquet",
    "physics_log": "trace/physics_log.json",
    "stdout": "logs/stdout.log", "stderr": "logs/stderr.log"
  },
  "scene": {                          // 干跑/全跑都填，供 agent 与 checker 对齐实体
    "entities": [{ "name": "ball", "type": "rigid", "solver": "rigid",
                   "tags": ["target"], "morph": "sphere" }],
    "cameras": [{ "name": "main", "pos": [2,2,1.5], "lookat": [0,0,0.5],
                  "fov_deg": 40, "intrinsics": [[…]] }]   // intrinsics 供在框率投影计算
  },
  "timing": { "wall_time_s": 62.4, "sim_steps": 15000, "render_frames": 150 },
  "env": { "genesis_version": "0.2.x", "physpi_sdk_version": "0.1.0",
           "gpu": "NVIDIA RTX 4090", "image_digest": "sha256:…" }
}
```

## 3. StateTrace 列契约（parquet，非 JSON Schema，用 pandera 校验）

**states.parquet**：
| 列 | 类型 | 说明 |
|---|---|---|
| step / t | int64 / float64 | 采样步与仿真时间（秒） |
| entity | string (dict-encoded) | pp.track 注册名 |
| pos_x/y/z | float32 | 质心位置（米） |
| quat_w/x/y/z | float32 | 姿态（刚体；粒子类置 null） |
| linvel_x/y/z, angvel_x/y/z | float32 | 速度 |
| aabb_min_x…aabb_max_z | float32 | 世界系包围盒 |
| particle_count | int32, nullable | 粒子类实体 |

**events.parquet**：`t, kind("contact_start"|"contact_end"|"sentinel"|"mark"), entity_a, entity_b(nullable), value(float, 如冲量), label(nullable)`。

**TraceQuery DSL**（`trace_query` 工具与 checker 原语共用同一实现）：
```jsonc
{ "kind": "final_pose" | "pose_at" | "min_distance" | "max_distance" |
          "contact_events" | "aggregate" | "displacement" | "inside_region_span",
  "entity": "ball", "entity_b": "cup",        // 按 kind 取用；支持 glob 如 "domino_*"
  "t": 2.0,                                   // pose_at
  "metric": "max_penetration_depth",          // aggregate: 枚举见 physics_log 键集
  "region": { "type": "aabb"|"sphere"|"entity_interior", … } }
```

## 4. EvalReport（bench → agent）`eval_report.schema.json`

```jsonc
{
  "schema_version": "0.1",
  "eval_id": "…", "run_id": "…",
  "mode": "critic",                   // "critic" | "full"
  "task_id": null,                    // full 模式必填
  "suite_version": null, "metrics_version": "0.1",
  "score_total": 0.63,
  "hard_fail": false,
  "dims": {
    "executability": { "score": 1.0, "details": {…} },
    "physics":       { "score": 0.55, "details": { "penetration_score": 0.3, "energy_sanity": 0.9, … } },
    "fidelity":      { "score": 0.6,  "checkers": [ { "id": "inside_region#1", "passed": false,
                          "score": 0, "evidence": { "kind": "trace", "query": {…}, "value": 0.42,
                          "frame_refs": [3.2, 4.8] } } ] },
    "visual":        { "score": 0.7, "details": { "target_in_frame_ratio": 0.81, … } },
    "efficiency":    { "score": 0.9, "details": {…} }
  },
  "judge": { "model": "…", "prompt_version": "0.1", "runs": 3,
             "median_scores": {…}, "unstable": false },
  "tags": ["PENETRATION", "EVENT_NOT_OCCURRED"],
  "feedback": [                       // agent 反思的直接输入，按 severity 降序
    { "tag": "PENETRATION", "severity": "high",
      "evidence": "ball 与 table 最大穿透 3.1cm（球半径 31%），峰值 t=1.2s",
      "frame_refs": [1.2],
      "suggestion": "减小 dt 至 5e-3 或将 substeps 提到 20；确认两实体初始无重叠" },
    { "tag": "EVENT_NOT_OCCURRED", "severity": "high",
      "evidence": "checker sequence#1：未检测到 enter(ball, cup_interior)",
      "suggestion": "球最终停在 (0.42, 0, 0.05)，距杯口 0.3m——调整初速方向或加大桌面摩擦" }
  ]
}
```

## 5. Agent 工具 I/O

工具签名的权威定义在 `packages/schemas/tools/*.schema.json`（每工具 input/output 一对），语义见 [01-agent-layer.md](01-agent-layer.md) §3。生成 TS 时同时生成 pi 工具注册所需的参数 schema，**保证模型看到的工具 schema 与运行时校验用的是同一份**。

## 6. 知识子系统契约（ADR-008；热通道详设见 06，冷通道详设见 07）

### 6.1 LessonRecord（热通道）`lesson.schema.json`

`lesson_commit` 工具的落盘单元；以结构化 frontmatter + 正文形式追加进 `knowledge/lessons/<TAG>.md`：

```jsonc
{
  "schema_version": "0.1",
  "lesson_id": "L-20260704-a1b2",
  "tag": "PENETRATION",               // taxonomy 枚举（03 §5），决定归属附录
  "symptom": "薄壁杯与球接触后球陷入杯壁",
  "root_cause": "杯网格壁厚 < 求解器接触容差，且 dt=0.01 过大",
  "fix": "壁厚建模 ≥ 5mm 或 substeps ≥ 20；薄壁物优先用 sdf 碰撞",
  "evidence_run_ids": ["<失败run>", "<修复run>"],  // 工具校验存在且后者对应 tag 消失
  "genesis_version_range": ">=0.2,<0.3",           // 可空；冷更新时复核依据
  "status": "active",                 // "active" | "merged"(蒸馏合入正文) | "archived"(失效)
  "created_by": { "agent_session": "…", "model": "…" }
}
```

### 6.2 KBManifest（冷通道索引清单）`kb_manifest.schema.json`

`physpi-kb build` 的产物元数据，`kb_search` 每次返回体携带其 `genesis_version` 供版本一致性报警：

```jsonc
{
  "schema_version": "0.1",
  "kb_version": "2026.07.04-1",
  "genesis_version": "0.2.x",         // 与 runtime pin 必须一致，否则 agent 工具层报警
  "embedding_model": "…",
  "corpora": [
    { "kind": "api",       "source": "introspection:genesis==0.2.x", "chunks": 4210, "sha256": "…" },
    { "kind": "doc",       "source": "genesis-docs@<commit>",        "chunks": 1834, "sha256": "…" },
    { "kind": "example",   "source": "examples/+tasks/reference",    "chunks": 356,  "sha256": "…" },
    { "kind": "changelog", "source": "…",                            "chunks": 88,   "sha256": "…" }
  ],
  "built_at": "2026-07-04T15:30:00Z"
}
```

### 6.3 工具 I/O

`kb_search` / `lesson_commit` 的 input/output schema 同其他工具置于 `packages/schemas/tools/`（§5 同一机制），语义见 01 §3.7–3.8。

## 7. SimSpec（M4，Track B）`simspec.schema.json` — 骨架预留

```jsonc
{ "schema_version": "0.1",
  "world": { "gravity": [0,0,-9.81], "dt": 0.01, "substeps": 10 },
  "entities": [ { "name": "ball", "solver": "rigid",
                  "morph": { "type": "sphere", "radius": 0.1 },
                  "material": { "preset": "rubber", "overrides": {…} },
                  "pose": { "pos": [0,0,1], "euler_deg": [0,0,0] },
                  "tags": ["target"] } ],
  "cameras": [ … ], "duration_s": 5.0,
  "actions": [ { "t": 0.5, "kind": "apply_impulse", "entity": "ball", "value": […] } ] }
```
M0–M3 期间此 schema 冻结为 draft 状态，不投入实现，仅保证 Job.kind 枚举预留位。

## 8. 版本化与兼容纪律

- `schema_version` 采用 `major.minor`；minor 只增可选字段；major 变更需提供迁移读取器并在 CHANGELOG 记录。
- Bench 对历史 run 目录评测时按 manifest 内版本选择读取器——**历史产物永远可评**（回归对比的前提）。
- CI 门禁：schema 变更 PR 必须同时更新双端生成代码与本文档（脚本自动 diff 校验），三者不同步则 CI 失败。
