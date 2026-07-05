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
| 运行时单元测试（static_check × 9，traceq × 9） | 05 落地总则 3 | ✅ 18 passed |
| Skill 内容 lint（frontmatter/预算/snippet 引用） | 06 §6.3 | ✅ 4 skills |

**待用户执行的验收**：M1 条款 1（冷启动"生成 5 秒多米诺视频"3 次 RUN 内成功）需要配置 pi 的模型 API key 后真人跑一次。

## 偏离图纸清单

| 偏离 | 原因 / 回收计划 |
|---|---|
| schema 双端 codegen 未做：Python 端直接用 jsonschema 校验 schema 文件，TS 端工具参数用 TypeBox 手写 | v0 减少管线复杂度；schema 文件仍是唯一事实源（运行时校验直接加载它）。M2 冻结 1.0 前补 codegen + CI 同步门禁（ADR-006） |
| 本机默认 LocalSandbox；DockerSandbox 与 `docker/runtime.Dockerfile` 已写但未构建镜像 | 开发机便利性优先；跑分/CI 前必须构建镜像并设 `PHYSPI_SANDBOX=docker`（ADR-005 要求跑分强制容器） |
| 接触事件由 tracked 实体 AABB 重叠差分导出，非求解器接触点（无冲量值） | pinned Genesis 的 `get_contacts` 跨求解器行为未验证；对 M1 的语义（谁碰了谁、何时）够用。M2 需要冲量时回 compat 层实现 |
| `video_probe` 抽帧用 imageio+pyav（Python 内），非系统 ffmpeg | 免 sudo 依赖；行为一致 |
| `eval_run` / `kb_search` / `lesson_commit` 工具未注册 | 范围明确排除（bench=M2，RAG=WP-1.6，热通道=M3）；skills 中对应行为写成条件式（"若 kb_search 可用…"） |
| `pp.mark(label, t=None)` 与图纸 `pp.mark(t, label)` 参数序不同 | label 必填、t 缺省取当前仿真时刻更贴合实际用法 |
| 宿主缺 `libOpenGL.so.0` 时 vendored 到 `.local-libs/` 并经 LD_LIBRARY_PATH 注入沙箱 | pymeshlab（PBD 网格重划分）需要它；无 sudo 环境的兜底方案，见 `scripts/setup_host_libs.sh` |
| validate 快径 P50 目前 ~40s（genesis 首次 init 为主） | 图纸目标 <15s 本就排在 M4（warm 容器池） |

## 环境坑位记录（新机器排查顺序）

1. **genesis-world 不声明 torch 依赖** — 已在 `packages/runtime/pyproject.toml` 显式加 `torch>=2.4`；`uv sync` 会拉 CUDA 版 torch（数 GB）。
2. **pymeshlab 静默丢滤镜** — 宿主缺 `libOpenGL.so.0` 时 pymeshlab 插件加载失败且不报错，症状是 PBD 实体创建时 `AttributeError: ...meshing_isotropic_explicit_remeshing`。跑 `scripts/setup_host_libs.sh`。
3. **Genesis 1.x 粒子实体 API** — 粒子位置读取是 `get_particles_pos`（compat 层已兜 `get_particles` 旧名）。
4. **WSL2 GPU 直通检查** — `nvidia-smi` 在 WSL 内可用、`/usr/lib/wsl/lib/libcuda.so` 存在即可；无头渲染无需 X server。
