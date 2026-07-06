# 02 — Simulation Runtime 层设计（Genesis 执行平面）

> 实现语言：Python ≥ 3.10。产物：两个可安装包——`physpi_sdk`（仿真脚本内使用的包装库）与 `physpi_runtime`（作业执行器 CLI/服务），同仓 `packages/runtime/` 下两个子包。

```
packages/runtime/
├── physpi_sdk/               # 在沙箱内、被 agent 生成代码 import 的库
│   ├── __init__.py           # 导出 run(), SceneBuilder, config 类型
│   ├── harness.py            # run() 主入口：init/seed/录制/trace/落盘 全托管
│   ├── recorder.py           # 状态轨迹采样 → parquet
│   ├── diagnostics.py        # 物理诊断（能量/穿透/NaN 哨兵）
│   ├── cameras.py            # 相机辅助（auto_frame 包围盒取景等）
│   └── genesis_compat.py     # Genesis 版本适配层（ADR：API 漂移隔离在此一个文件）
├── physpi_runtime/           # 在宿主机运行的执行器
│   ├── cli.py                # physpi-runtime exec/validate/gc 子命令
│   ├── executor.py           # 作业生命周期：准备 run 目录→起沙箱→收产物→写 manifest
│   ├── sandbox.py            # DockerSandbox / LocalSandbox 两实现，同接口
│   ├── static_check.py       # AST 白名单校验（validate 的 static 阶段）
│   └── server.py             # (M3+) FastAPI 薄壳，复用 executor
└── tests/
```

## 1. physpi_sdk — 自由与契约的边界（本层最重要的设计）

Agent 写的脚本必须长这样（此骨架同时写入 `genesis-authoring` skill 作为模板）：

```python
import physpi_sdk as pp

def build(scene):
    """在这里自由使用 Genesis 原生 API 搭建场景。scene 是 gs.Scene。
    约束只有一条：所有希望被评测跟踪的实体，用 pp.track() 注册语义名。"""
    plane = scene.add_entity(gs.morphs.Plane())
    ball = scene.add_entity(gs.morphs.Sphere(radius=0.1, pos=(0, 0, 1.0)))
    pp.track("ground", plane)
    pp.track("ball", ball, tags=["target"])          # tags 供 checker/相机取景引用
    pp.camera("main", pos=(2, 2, 1.5), lookat=(0, 0, 0.5))
    # 可选：逐步控制回调（机器人力控/IK 等）
    pp.on_step(lambda t, s: None)

pp.run(build, duration_s=5.0)   # 其余一切（init/seed/录制/trace/落盘）由 harness 接管
```

### `pp.run()` 托管职责（harness.py）

1. **确定性初始化**：读环境变量 `PHYSPI_JOB`（本次 job 快照 `job/job-<n>.json` 的路径）取 seed/渲染参数；以 seed 设定 `gs.init`、numpy、random。
2. **场景构建**：创建 `gs.Scene`（合并 job 中的 sim 覆盖项：dt、substeps、重力），调用用户 `build(scene)`。
3. **相机与录制**：为每个 `pp.camera()` 建 Genesis 相机并 `start_recording`；若用户没定义相机，用 `cameras.auto_frame()` 依据 tracked 实体包围盒自动取景（保底不糊屏）。
4. **主循环**：按 fps 与 dt 的关系决定渲染步与物理步比率；每个采样步调 `recorder.sample()` 与 `diagnostics.probe()`。
5. **哨兵**：任一实体状态出现 NaN/Inf、位置超出场景半径 10 倍 → 记录事件并**优雅终止**（保留已有产物，manifest 标 `status:"aborted"`, `abort_reason`），绝不裸崩。
6. **落盘**：`stop_recording` 出 mp4；trace 写 parquet；写 `physics_log.json`；最后原子写 `manifest.json`（manifest 存在即产物完整，执行器以此判成败）。

### recorder 采样内容（states.parquet 列契约，详见 04 §3）

- 每采样步 × 每 tracked 实体一行：`step, t, entity, pos_xyz, quat_wxyz, linvel_xyz, angvel_xyz, aabb_min/max`
- 粒子类实体（MPM/SPH）记质心+包围盒+粒子数，不记全体粒子（体积失控）；可选 `pp.track(..., particles="sample:512")` 抽样。
- 默认采样率 = 渲染 fps（与视频帧对齐，评测可帧-态互查）；可 job 覆盖。
- `events.parquet`：接触开始/结束（实体对、冲量）、哨兵事件、用户 `pp.mark(t, label)` 自定义事件。

### diagnostics 采集（physics_log.json）

动能/势能曲线摘要、最大穿透深度序列、最大速度、求解器迭代/警告计数、逐实体位移总量（用于"该动的动没动、不该动的抖没抖"类指标）。

## 2. 作业生命周期（physpi_runtime.executor）

```
exec(job.json):
  1. 校验 job против schema；生成 run_id，创建 runs/<run_id>/；快照输入：job 追加为
     job/job-<n>.json（每次执行一个编号文件，不覆盖——与 agent 的 attempt/ 同约定），code 写 sim_script.py
  2. static_check(code)  → 失败即返回，不起沙箱
  3. sandbox.run(image, cmd="python sim_script.py", mounts={run_dir:rw, assets:ro},
                 env={PHYSPI_JOB=...}, limits={wall_time, mem, gpu})
  4. 收尾：无论成败收集 stdout/stderr；有 manifest → status 按 manifest；
     无 manifest → 写兜底 manifest{status:"crashed", exit_code, tail_of_stderr}
  5. stdout 输出单行 JSON 结果（manifest 路径+status），退出码 0=产物可用（含 aborted），非0=基础设施错误
```

**关键区分**：`crashed/aborted` 是"agent 的代码有问题"——正常业务结果，agent 应读日志自修；非零退出码是"平台有问题"（镜像缺失、GPU 不可用）——工具层应重试或报警，不该让 agent 去修。

## 3. 沙箱（sandbox.py）

| | DockerSandbox（默认，跑分强制） | LocalSandbox（开发降级） |
|---|---|---|
| 网络 | `--network none` | 不隔离（仅本地开发） |
| 文件 | 只挂 run 目录(rw) + assets(ro) + sdk(ro) | subprocess + cwd 限定 |
| 资源 | `--memory` `--cpus` `--gpus` + 墙钟 timeout kill | resource.setrlimit + timeout |
| 镜像 | `docker/runtime.Dockerfile`：CUDA base + Genesis(pinned) + physpi_sdk + 无头渲染依赖(EGL/OSMesa) | 宿主 venv |

静态检查白名单（static_check.py）：只允许 import `genesis, physpi_sdk, numpy, math, typing`；禁 `os.system/subprocess/socket/requests/open(写模式)/eval/exec/__import__`；AST 层面拒绝而非运行时拦截（简单可解释，配合容器纵深防御）。

## 4. validate 快径

`physpi-runtime validate <code>`：static_check → 干跑（duration=10 步、64×64 无视频渲染、trace 内存不落盘）→ 返回 scene_summary。目标 P50 < 15s（含容器启动；用常驻 warm 容器池优化，M4）。

## 5. Track B：SimSpec 声明式副轨（M4）

`physpi_runtime.compiler`：SimSpec JSON（schema 见 04 §7）→ 生成标准 physpi_sdk 脚本 → 走完全相同的 exec 流程。价值：benchmark 参考解的严格复现、参数扫描消融、给弱模型的低门槛模式。**编译器输出的是人可读代码**，agent 可拿去继续改（两轨打通）。

## 6. 性能与容量预算（设计目标，M2 验收）

- 5s@30fps、720p、≤10 刚体的 T1 任务：全量 run 墙钟 ≤ 90s（RTX 4090 级）。
- draft 模式（360p/15fps）≤ 30s。trace 开销 < 仿真时间 5%。单 run 产物 < 200MB（超限自动降帧存储）。
- `physpi-runtime gc`：按保留策略清理 runs/（保留 manifest+report，可清视频与 trace 的可再生部分）。

## 7. Genesis 适配层纪律（genesis_compat.py）

Genesis 迭代快、API 会漂移。规则：**physpi_sdk 其余模块与 agent skills 不得直接依赖易变 API 细节**，凡"取实体位姿/建相机/读接触"这类操作全部经 compat 层函数；升级 Genesis 版本 = 改 compat 一个文件 + 跑冒烟集。compat 层入口处断言 genesis 版本号在支持区间，否则拒绝启动。

## 8. 验收标准（Runtime 层 DoD）

1. 给定手写示范脚本（球落斜面），`physpi-runtime exec` 在容器内产出完整产物目录，manifest 通过 schema 校验，视频可播放，trace 可被 DuckDB 查询。
2. 同 seed 重跑两次，`states.parquet` 中 pos 列最大差异 < 1e-6（同机同镜像）。
3. 恶意代码测试集（写文件/开 socket/无限循环/fork 炸弹）全部被 static_check 或沙箱限额拦截，且返回结构化错误。
4. 注入 NaN 场景（零质量实体）触发哨兵优雅终止，产物保留、manifest 标注 aborted。
5. validate 快径 P50 < 15s；T1 全量 run < 90s。
