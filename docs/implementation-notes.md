# 实现笔记：M0/M1 验收记录与偏离图纸清单

> 本文承接 [05-roadmap.md](05-roadmap.md) 的 M0/M1 工作包，记录实测验收结果与有意偏离设计图纸的决定。首次实测环境：WSL2 Ubuntu + RTX 4060 Ti，Genesis 1.2.1（pinned），Python 3.11（uv 管理），pi 0.80.3。

## 已通过的验收项

| 验收项 | 图纸依据 | 结果 |
|---|---|---|
| 手写脚本 `physpi-runtime exec` 出完整产物，manifest 过 schema 校验，trace 可被 DuckDB 查询，帧可抽取 | 02 §8.1 | ✅ |
| 同 seed 双跑 `states.parquet` pos 列最大差异 < 1e-6 | 02 §8.2 | ✅ 实测 = 0.0 |
| 恶意代码（import os / os.system / eval / open）被 static_check 结构化拦截 | 02 §8.3 | ✅ |
| 越界场景触发哨兵优雅终止：产物保留、manifest 标 `aborted` + abort_reason | 02 §8.4 | ✅ |
| 刚体/SPH/PBD 三示例 validate 干跑通过；刚体例全量渲染出片 | 05 WP-0.5 | ✅ 640×360@30fps 4s 约 15–40s 墙钟 |
| pi 扩展加载：4 工具 + /physpi 命令 + 账本/系统附录钩子 | 01 §8.3 | ✅ `scripts/test_extension_load.mjs` |
| 运行时单元测试（static_check × 9，traceq × 9，generated_types × 2，recorder contacts × 4，probe × 7，harness mark × 3，genesis_compat init × 4） | 05 落地总则 3 | ✅ 38 passed |
| Skill 内容 lint（frontmatter/预算/snippet 引用） | 06 §6.3 | ✅ 4 skills |
| schema 双端 codegen（ADR-006 回收计划第一项）：`scripts/codegen_schemas.py` 从 `packages/schemas/` 生成 TS 侧 TypeBox（4 工具 `parameters`）与 Python 侧 `generated_types.py`（`Job`/`RunManifest` TypedDict），`--check` 做 CI 漂移门禁；顺带修正了两处真实漂移（`sim_run.seed` 缺 `minimum`、`video_probe.at_seconds` 缺 `maxItems`） | 实现笔记原偏离项 1 | ✅ `python3 scripts/codegen_schemas.py --check` |
| 接触真值 spike（`docs/m2-build-plan.md` §3.2 S2，实现笔记原偏离项 3）：实测确认 pinned Genesis 1.2.1 的 `RigidEntity.get_contacts()` 对 rigid-rigid 接触可用，返回 `geom_a/b、force_a/b、penetration`；`genesis_compat.get_contact_pairs()` 接线为真实解析（此前写了但从未调用/验证），`recorder.sample_contacts` 对两侧都是 rigid 的实体对改用求解器真值填 `events.value`（冲量），`Diagnostics.max_penetration_depth` 不再恒为 `null`；SPH/PBD 等无 `get_contacts` 的实体对仍走 AABB 差分兜底（跨求解器混合对同理） | S2 spike 结论 | ✅ 刚体示例实测 `events.value`/`max_penetration_depth` 非空；SPH/PBD dryrun 回归通过；`packages/runtime/tests/test_recorder_contacts.py` 4 例 |
| `video_probe` 抽帧用 imageio+pyav（免系统 ffmpeg，实现笔记原偏离项 4）：此前"行为一致"是未经验证的断言，`probe.py` 也零测试覆盖；补了 7 例单测（uniform 均匀抽帧、at_seconds 越界钳制、keyevents 按事件密度聚簇 vs 无事件退化为 uniform、NO_MANIFEST/NO_VIDEO 错误路径、超尺寸帧收缩）+ 真实刚体渲染视频端到端抽帧人工看帧确认画面无损；本机确认无系统 `ffmpeg` 二进制，纯 Python 方案是唯一可行路径，非权宜之计 | 实现笔记原偏离项 4 | ✅ `packages/runtime/tests/test_probe.py` 7 例；真实 run 抽帧人工核验画面正确 |
| `pp.mark(label, t=None)` 参数序核实（实现笔记原偏离项 6）：核实 `genesis-authoring` skill 的 skeleton 示例（`pp.mark("release")`）与实际签名一致（图纸 `pp.mark(t, label)` 未被任何代码/skill 引用，纯历史记录，不改图纸文档，遵循本文件既有约定）；`mark()` 此前零测试覆盖，补 3 例单测（默认取当前 `_sim_t`、显式 `t` 覆盖、无 recorder 时安全空操作）+ 真实 run 内 `pp.on_step` 回调里调用 `pp.mark` 验证 `events.parquet` 正确写入 `kind=mark` 行 | 实现笔记原偏离项 6 | ✅ `packages/runtime/tests/test_harness_mark.py` 3 例；真实 run 核验 `events.parquet` mark 行正确 |
| libOpenGL vendoring 兜底方案实测通过（实现笔记原偏离项 7）：`scripts/setup_host_libs.sh` 此前从未在无 sudo 环境真正跑过，实测发现该脚本因 `core.autocrlf=true`（Windows 侧默认）+ 缺 `.gitattributes` 被签出成 CRLF 换行，`bash` 直接报 `set: pipefail: invalid option name` 无法执行——新增 `.gitattributes`（`*.sh text eol=lf`）修正；同时发现 pymeshlab 的 remesh 结果有宿主级缓存（`~/.cache/genesis/rm/`），此前 PBD 示例一直吃的是初始脚手架期间留下的缓存，从未真正触发过 pymeshlab 冷路径，掩盖了 `.local-libs/` 从未被验证过的事实；清缓存后实测复现 `AttributeError: ...meshing_isotropic_explicit_remeshing`（无 libOpenGL 时），跑通 `setup_host_libs.sh` 无 sudo 分支后清缓存重跑 PBD 示例（dryrun + 全量渲染出片）均成功，`LocalSandbox` 的 `LD_LIBRARY_PATH` 自动注入确认生效 | 实现笔记原偏离项 7 | ✅ 无 sudo 环境下 `.local-libs/libOpenGL.so.0` 成功 vendored；清空 `~/.cache/genesis/rm/` 后 PBD dryrun + 全量渲染均成功 |
| validate P50 复核（实现笔记原偏离项 8）：7 次连续 `validate` 实测 P50 ~12s（暖缓存下），已落在图纸 <15s 目标内；证实原诊断——10 步 dryrun 的仿真计算本身可忽略不计，耗时几乎全来自 python/torch/genesis 的 import + init，与 CPU/GPU 后端无关。原文档"~40s"很可能反映的是冷缓存场景（全新机器/CI/Docker，无 `~/.nv/ComputeCache` 持久化），并非典型开发会话下的真实体验；真正保证"任何条件下都 <15s"仍需 M4 warm 容器池，本项结论不变，继续排入 M4 | 实现笔记原偏离项 8 | ✅ 连续 7 次 `validate` 实测 P50 ~12s |
| GPU 被静默降级为 CPU（复核偏离项 8 时意外发现，**不在原 8 条偏离清单内**）：本机 torch 被 PyPI 默认解析到 2.12.1+cu130，但驱动只支持到 CUDA 12.8，`torch.cuda.is_available()==False`，导致此前所有仿真（含已验证过的 items 1/3/4/6/7）实际全程跑在 CPU；`genesis_compat.init()` 因 Genesis 对 GPU 不可用从不抛异常（只打印警告后静默退化）而一直错误汇报 `backend=gpu`。进一步定位到第二层问题：即便 torch 版本对齐驱动，WSL2 的 `libcuda.so` 位于 `/usr/lib/wsl/lib`，不在 dlopen 默认搜索路径上，Genesis 的 Quadrants 后端在沙箱子进程里依然找不到它、静默退化为 CPU。三处修复：① `packages/runtime/pyproject.toml` 把 torch 从 PyPI 默认（追新 CUDA）改为显式 pin `cu126` 索引（满足 genesis-world 1.2.1 自己要求的 `torch>=2.8`，同时匹配本机驱动上限）；② `LocalSandbox` 沙箱子进程的 `LD_LIBRARY_PATH` 补上 `/usr/lib/wsl/lib`（原生 Linux 该目录不存在，天然 no-op）；③ `genesis_compat.init()` 改为核对真正 resolve 出的 `gs.backend`（而非"没抛异常就算成功"——`gs.backend` 是 IntEnum，`str()` 在新版 Python 下只返回整数不含名字，之前若用字符串匹配也会漏检，必须用 `==` 比较），`backend=cpu-fallback` 时在 `manifest.warnings` 里显式告警。实测影响如实记录、不夸大：SPH（粒子密集）场景 113s→32s（约 3.5x）；3 刚体的小场景反而没提速（WSL2 GPU 直通对超小工作负载的内核发射开销可能盖过并行收益） | 意外发现，非原偏离项 | ✅ `packages/runtime/tests/test_genesis_compat_init.py` 4 例；真实 run 确认 `manifest.env.backend` 与 `torch.cuda.is_available()` 一致；SPH 场景实测提速 3.5x |

**待用户执行的验收**：M1 条款 1（冷启动"生成 5 秒多米诺视频"3 次 RUN 内成功）需要配置 pi 的模型 API key 后真人跑一次。

### 二次复审记录（2026-07-06）

合并前对上表回收项的修正代码做了一轮独立 review，全量复跑验证（38 单测 / codegen `--check` / `uv lock --check` / 扩展加载自检均通过），发现并修掉 3 个小问题：

1. **`Recorder.max_penetration` 只在 `contact_start` 帧采样**——持续接触期间穿透加深会被漏掉（接触后穿透通常继续变深，最大值恰恰多出现在后续帧），且同帧同对多接触点时后写覆盖也可能丢更深值；改为在解析每条 solver 接触时就更新最大值，新增回归测试 `test_max_penetration_tracks_deepening_of_persistent_contact`（recorder contacts 3 例 → 4 例）。
2. **`manifest.env.backend` 写入了但 schema 未声明**——初始脚手架起就存在（此前仅因 `env` 节点未设 `additionalProperties: false` 而侥幸过校验），但本次回收既然确立"schema 是单一事实来源 + codegen 漂移门禁"、验收证据又直接引用该字段，就该补上：`manifest.schema.json` 的 `env` 增加 `backend`，重新 codegen 后 `RunManifestEnv` 同步获得该字段。
3. **cpu-fallback 告警文案断言 `torch.cuda.is_available()` is False**——与环境坑位 4 记录的第二种退化路径矛盾（libcuda 不在 dlopen 路径时 torch 仍可能报 True），文案会把排查引向错误方向；改为并列列出两种常见成因。

## 偏离图纸清单

| 偏离 | 原因 / 回收计划 |
|---|---|
| trace_query 的跨文件 `$ref`（`tools/trace_query.schema.json` → `trace_query.schema.json`）未做解析，codegen/校验对该字段退化为 `Type.Unknown()` / `Any` | 是独立的已知限制，非"schema 双端 codegen"回收的一部分（该项已回收，见"已通过的验收项"）；`referencing.Registry` 接入随 M2 bench 校验器一起做（`docs/m2-build-plan.md` §3.1） |
| 本机默认 LocalSandbox；DockerSandbox 与 `docker/runtime.Dockerfile` 已写但未构建镜像 | 开发机便利性优先，且本机 Docker Desktop 未对当前 WSL 发行版开启集成，无法本地 build/run 验证（复核于 2026-07-05）；镜像能否构建、容器内 trace 是否与宿主一致，已明确排入 `docs/m2-build-plan.md` §3.2 三个 spike 之一，已知具体差距（pip 而非 uv.lock、python3.10 vs 宿主 3.11、未 COPY bench 包）见该文档 §1"缺口"节；本项**不在本次回收范围**，维持原状留给 M2 spike 一并处理，跑分/CI 前仍须构建镜像并设 `PHYSPI_SANDBOX=docker`（ADR-005 要求跑分强制容器） |
| 接触事件仍限于「渲染帧率采样」而非物理 dt（`harness.py` 采样节奏 = 渲染帧率 ~33ms@30fps）；且跨求解器（rigid vs SPH/PBD）接触仍无冲量/深度，只能 AABB 差分 | 已回收部分见"已通过的验收项"（rigid-rigid 已用求解器真值）；采样节奏是 M2 已知限制（`docs/m2-build-plan.md` §1"缺口"：velocity_spike/jitter 对 >15Hz 现象盲），跨求解器接触物理上无共享冲量概念（rigid solver 与 particle solver 是独立求解域），非 compat 层可修，`docs/m2-build-plan.md` §6 设计裁决第 4 条"无冲量接触对策"已有方案（用 min_distance 阈值/速度突变推导事件） |
| `eval_run` / `kb_search` / `lesson_commit` 工具未注册 | 范围明确排除（bench=M2/WP-2.5，RAG=WP-1.6，热通道=M3/WP-3.6，见 `docs/05-roadmap.md`）；复核（2026-07-05）：`prompts/system-appendix.md`（每次对话必载）完全不提这三个工具，无任何硬编码假设；`genesis-authoring`/`physics-debugging` 里对 kb_search 的引用都是条件式（"若…可用"），`self-evaluation` 明确写了"M1: no benchmark evaluator yet — you ARE the critic"作为 eval_run 的替代协议；三处引用逐一核实无误，本项不需要代码改动 |

## 环境坑位记录（新机器排查顺序）

1. **genesis-world 不声明 torch 依赖** — 已在 `packages/runtime/pyproject.toml` 显式加 `torch>=2.4`；`uv sync` 会拉 CUDA 版 torch（数 GB）。
2. **pymeshlab 静默丢滤镜** — 宿主缺 `libOpenGL.so.0` 时 pymeshlab 插件加载失败且不报错，症状是 PBD 实体创建时 `AttributeError: ...meshing_isotropic_explicit_remeshing`。跑 `scripts/setup_host_libs.sh`。该症状可能被 `~/.cache/genesis/rm/` 的宿主级 remesh 缓存掩盖——同一网格配置第二次跑不会重新触发 pymeshlab，误以为已解决；确认要清缓存后重跑。
3. **Genesis 1.x 粒子实体 API** — 粒子位置读取是 `get_particles_pos`（compat 层已兜 `get_particles` 旧名）。
4. **WSL2 GPU 直通检查** — `nvidia-smi` 在 WSL 内可用、`/usr/lib/wsl/lib/libcuda.so` 存在即可；无头渲染无需 X server。但**光存在不够**：该目录默认不在 dlopen 的搜索路径上，Genesis 的 Quadrants 后端会报 `libcuda.so lib not found` 并静默退化到 CPU（`torch.cuda.is_available()` 仍可能显示 True，因为 torch 自带的 CUDA 库走的是另一套查找机制，不受影响，容易误判"GPU 没问题"）；`LocalSandbox` 已自动把 `/usr/lib/wsl/lib` 注入子进程的 `LD_LIBRARY_PATH`，原生 Linux 环境该目录不存在，天然 no-op。
5. **torch 的 CUDA build 不要用 PyPI 默认** — PyPI 默认解析到的 torch 版本追的是最新 CUDA（当前 cu13.0），比本机驱动支持的版本新时会静默退化到 CPU 且不报错；`packages/runtime/pyproject.toml` 已通过 `[tool.uv.sources]` 显式 pin 到 `cu126`（兼顾 genesis-world 1.2.1 要求的 `torch>=2.8` 与常见驱动的兼容窗口）。换新驱动/新机器时用 `nvidia-smi` 顶部的 `CUDA Version` 字段核对，选不高于它的 torch CUDA build。
6. **`scripts/*.sh` 在 Windows 侧签出会变 CRLF** — 若全局 `core.autocrlf=true`（Windows git 常见默认），shell 脚本会被签出成 CRLF，`bash` 报 `set: pipefail: invalid option name` 直接无法跑；已加 `.gitattributes`（`*.sh text eol=lf`）从根上修正，老的本地 checkout 需要 `git add --renormalize` 或重新 clone 生效。
