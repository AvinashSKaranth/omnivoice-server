# syntax=docker/dockerfile:1

# ── Builder stage ────────────────────────────────────────────────────────────
FROM nvidia/cuda:12.6.3-devel-ubuntu22.04 AS builder
ENV DEBIAN_FRONTEND=noninteractive
ENV TZ=Asia/Kolkata
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    build-essential \
    cmake \
    git \
    python3 \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src
COPY . .
RUN git submodule update --init --recursive

# Remove any host build artefacts (Windows CMake cache confuses Linux cmake)
RUN rm -rf build && \
    cmake -S . -B build -DGGML_CUDA=ON -DGGML_CUDA_NO_VMM=ON -DGGML_BLAS=OFF -DCMAKE_EXE_LINKER_FLAGS="-lcuda" -DCMAKE_BUILD_TYPE=Release && \
    cmake --build build --config Release -j "$(nproc)"

# ── Runtime stage ────────────────────────────────────────────────────────────
FROM nvidia/cuda:12.6.3-runtime-ubuntu22.04
ENV DEBIAN_FRONTEND=noninteractive
ENV TZ=Asia/Kolkata
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    software-properties-common \
    && add-apt-repository -y ppa:deadsnakes/ppa \
    && apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    python3.11 \
    python3.11-venv \
    ffmpeg \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Bootstrap pip for python3.11
RUN python3.11 -m ensurepip --upgrade

WORKDIR /app

COPY --from=builder /src/build/omnivoice-tts /app/omnivoice-tts
COPY --from=builder /src/build/*.so* /app/
ENV LD_LIBRARY_PATH=/app:$LD_LIBRARY_PATH
COPY requirements.txt .
RUN python3.11 -m pip install --no-cache-dir -r requirements.txt

COPY api/main.py ./api/main.py

ENV MODEL_PATH=/app/models/omnivoice-base-Q4_K_M.gguf
ENV CODEC_PATH=/app/models/omnivoice-tokenizer-Q4_K_M.gguf
ENV OMNIVOICE_TTS=/app/omnivoice-tts

EXPOSE 8000

CMD ["python3.11", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
