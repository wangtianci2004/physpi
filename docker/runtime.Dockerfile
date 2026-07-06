# PhysPi runtime sandbox image (WP-0.1).
# CUDA base + pinned Genesis + headless rendering deps (EGL/OSMesa).
# Build:  docker build -f docker/runtime.Dockerfile -t physpi-runtime:0.1 .
# Run  :  used by physpi_runtime.sandbox.DockerSandbox with --network none,
#         run dir mounted rw, assets/sdk mounted ro, --gpus all.
#
# NOTE(M0): on this dev machine the default sandbox is LocalSandbox
# (PHYSPI_SANDBOX=local). This image is the CI / benchmark path and is kept
# in-repo from day one so the environment gets frozen early (risk R1).

FROM nvidia/cuda:12.4.1-runtime-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    # Headless rendering: prefer EGL on GPU, fall back to OSMesa.
    PYOPENGL_PLATFORM=egl

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.10 python3.10-venv python3-pip \
    libegl1 libgl1 libgles2 libglvnd0 libglx0 \
    libosmesa6 libglu1-mesa \
    libx11-6 libxext6 libxrender1 \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# NVIDIA EGL vendor config (headless EGL inside containers)
RUN mkdir -p /usr/share/glvnd/egl_vendor.d && \
    printf '{"file_format_version":"1.0.0","ICD":{"library_path":"libEGL_nvidia.so.0"}}\n' \
    > /usr/share/glvnd/egl_vendor.d/10_nvidia.json

WORKDIR /opt/physpi

# Layer 1: pinned heavy deps (torch via genesis) — cache-friendly
COPY packages/runtime/pyproject.toml /opt/physpi/packages/runtime/pyproject.toml
RUN python3.10 -m venv /opt/venv && \
    /opt/venv/bin/pip install --no-cache-dir -U pip && \
    /opt/venv/bin/pip install --no-cache-dir genesis-world==1.2.1

# Layer 2: physpi packages (changes often)
COPY packages/runtime /opt/physpi/packages/runtime
COPY packages/schemas /opt/physpi/packages/schemas
RUN /opt/venv/bin/pip install --no-cache-dir /opt/physpi/packages/runtime

ENV PATH="/opt/venv/bin:${PATH}" \
    NVIDIA_DRIVER_CAPABILITIES=all

# The sandbox runs: python /work/sim_script.py  with PHYSPI_JOB pointing at the
# mounted job snapshot (/work/job/job-<n>.json). No ENTRYPOINT on purpose —
# command comes from executor.
