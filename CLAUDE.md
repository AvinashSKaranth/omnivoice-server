# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

omnivoice.cpp is a C++17 port of OmniVoice (k2-fsa/OmniVoice), a multilingual zero-shot text-to-speech system. It uses GGML for tensor operations and supports CPU, CUDA, Vulkan, and Metal backends. The project produces two CLI tools (`omnivoice-tts`, `omnivoice-codec`) and a public C ABI (`omnivoice.h`) for embedding.

The project depends on a GGML fork (`ServeurpersoCom/ggml`) that adds two custom ops: `GGML_OP_SNAKE` and `GGML_OP_COL2IM_1D`.

## Build Commands

### Quick builds (shell scripts)

```bash
./buildcpu.sh                    # CPU with BLAS
./buildcuda.sh                   # NVIDIA GPU
./buildvulkan.sh                 # AMD/Intel GPU (Vulkan)
./buildall.sh                    # All backends with runtime DL loading
NVCC_CCBIN=g++-13 ./buildcuda.sh # Rolling-release distros (Arch with GCC 16, etc.)
```

### Windows builds (cmd scripts)

```cmd
buildcuda.cmd
buildvulkan.cmd
```

### Manual CMake

```bash
cmake -B build -DGGML_CUDA=ON -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release -j $(nproc)
```

Key CMake options:
- `-DGGML_CUDA=ON` / `-DGGML_VULKAN=ON` / `-DGGML_METAL=ON` — GPU backends
- `-DGGML_BLAS=ON` — CPU BLAS acceleration
- `-DGGML_BACKEND_DL=ON` — Runtime dynamic loading of backends
- `-DOMNIVOICE_SHARED=ON` — Build `libomnivoice.so` / `.dll` for ABI consumers
- `-DCMAKE_CUDA_ARCHITECTURES=native` — Override default CUDA arch list (Turing-Blackwell)

Build artifacts land in `build/` (or `build/Release/` on Windows with MSVC). The CMake forces `CMAKE_RUNTIME_OUTPUT_DIRECTORY` and `CMAKE_LIBRARY_OUTPUT_DIRECTORY` to the build root so `ggml_backend_load_all()` can find backend `.so` files.

## Test Commands

The only built-in test target is `test-abi-c`, which compiles and links on every build with `-std=c99 -Wall -Werror -pedantic`. It does not load a model; it validates that the public C header (`omnivoice.h`) remains C-consumable and that all `ov_*` symbols link correctly.

```bash
cmake --build build --target test-abi-c
./build/test-abi-c
```

### Validation / Cosine-similarity tests

These require the PyTorch reference environment and model files:

```bash
# TTS path (voice design)
GGML_BACKEND=CUDA0 ./tests/debug-tts-cossim.py --quant Q8_0

# Voice cloning path
GGML_BACKEND=CUDA0 ./tests/debug-clone-cossim.py --quant Q8_0
```

Backend values: `CPU`, `CUDA0`, `Vulkan0`, etc. Quant values: `F32`, `BF16`, `Q8_0`, `Q4_K_M`.

## Running the CLI Tools

Model files are required. Pre-converted GGUFs are available at `Serveurperso/OmniVoice-GGUF` on Hugging Face.

### Basic TTS (voice design)

```bash
echo "Hello world." | ./build/omnivoice-tts \
    --model models/omnivoice-base-Q8_0.gguf \
    --codec models/omnivoice-tokenizer-F32.gguf \
    --lang English -o hello.wav
```

### Voice cloning

```bash
./build/omnivoice-tts \
    --model models/omnivoice-base-Q8_0.gguf \
    --codec models/omnivoice-tokenizer-F32.gguf \
    --ref-wav ref.wav --ref-text ref.txt \
    --lang English -o out.wav < prompt.txt
```

### Codec round-trip

```bash
./build/omnivoice-codec --model models/omnivoice-tokenizer-F32.gguf -i clip.wav
```

## Running the FastAPI Service

```bash
docker compose up --build
```

The service exposes:
- `POST /tts` — Voice design TTS
- `POST /clone` — Voice cloning
- Swagger UI at `http://localhost:8003/docs`

Model paths are controlled via `MODEL_PATH` and `CODEC_PATH` environment variables (defaulting to Q4_K_M quantizations in the Docker setup).

## High-Level Architecture

### Two executables, one static library, one optional shared library

- `omnivoice-core` (static) — The default build target. Contains `src/omnivoice.cpp`, `src/pipeline-tts.cpp`, `src/pipeline-codec.cpp`. The CLI tools link against this directly so debug paths (`--llm-test`, `--maskgit-test`) can access internal symbols.
- `omnivoice` (shared, opt-in via `-DOMNIVOICE_SHARED=ON`) — Exports only `ov_*` symbols with hidden visibility for everything else. This is the target for Python ctypes, Rust bindgen, Go cgo, etc.
- `omnivoice-tts` — End-to-end TTS CLI.
- `omnivoice-codec` — Standalone audio tokenizer CLI (WAV <-> RVQ codes).
- `quantize` — GGUF requantizer (BF16 -> K-quants).
- `test-abi-c` — C99 ABI smoke test, always built.

### Two APIs

1. **Public C ABI** (`src/omnivoice.h`) — Single-header, `extern "C"`, plain C99. Opaque `ov_context` handle. One init, one free, one synthesize call. Built with `-std=c99 -Wall -Werror -pedantic` on every build so any C++ leakage breaks the build immediately.
2. **Low-level C++ API** (`src/pipeline-tts.h`, `src/pipeline-codec.h`) — Direct access to LM forward, MaskGIT decoder, codec encode/decode. Not exported from the shared library; intended for in-tree debug paths and the cossim test harness.

### Inference Pipeline

The TTS pipeline is orchestrated in `src/pipeline-tts.cpp`:

1. **Text chunking** (`src/text-chunker.h`) — Splits long input on punctuation into ~15-second chunks. Chunk 0 establishes the speaker identity; subsequent chunks reuse chunk 0's audio tokens as the voice prompt.
2. **Prompt building** (`src/prompt-tts.h`) — Constructs the MaskGIT prompt from denoise token, language, instruction, text, reference audio codes (if cloning), and mask tokens.
3. **MaskGIT decoder** (`src/maskgit-tts.h`) — Iterative non-autoregressive decoder (32 steps default). Each step is a full LLM prefill (no KV cache reuse) because the attention is bidirectional. Runs conditional + unconditional (CFG) in a batched forward.
4. **Audio tokenizer decode** (`src/pipeline-codec.cpp`) — RVQ decode -> DAC decoder -> 24 kHz mono PCM.
5. **Post-processing** (`src/audio-postproc.h`) — Cross-fade between chunks, silence removal (pydub-strict port), fade in/out, peak normalization.

### Audio Tokenizer Architecture

The codec (`omnivoice-tokenizer-*.gguf`) is a separate GGUF from the language model. It contains:

- **HuBERT base** (`src/hubert-enc.h`) — 12-layer transformer, feature extractor with 7 Conv1D layers. Averages across all 13 hidden states (input + 12 layer outputs), which is unusual.
- **Semantic encoder** (`src/semantic-enc.h`) — Conv blocks downsampling by 2.
- **DAC encoder/decoder** (`src/dac-encoder.h`, `src/dac-decoder.h`) — 5 blocks with ratios `[8, 5, 4, 2, 3]`. Uses Snake activation (`ggml_snake`) and ConvTranspose1d decomposed to GEMM + `ggml_col2im_1d`.
- **RVQ** (`src/rvq-codec.h`) — 8 codebooks, 1024 entries each, residual quantization at 25 fps.

### Language Model Architecture

The base model (`omnivoice-base-*.gguf`) is a Qwen3 0.6B backbone with custom I/O:

- **Input embed** — Hybrid text + audio, weighted sum across 8 codebooks gated by `audio_mask`.
- **Output head** — Custom `audio_heads` Linear `(8200, 1024)` instead of a text `lm_head`. No bias.
- **Tie word embeddings** — `lm_head` is absent; output goes through `audio_heads`.

Qwen3 specifics: 28 layers, hidden 1024, intermediate 3072, GQA 16/8 heads, head_dim 128, per-head RMSNorm on Q/K before RoPE, RoPE theta = 1e6, SwiGLU MLP, no bias on Q/K/V/O/MLP.

### Backend Lifecycle

`backend_init("MOD")` initializes backends and is shared across modules. The GPU backend is the default; CPU is a scheduler fallback. Backend handles are refcounted. When `-DGGML_BACKEND_DL=ON` is used, backends are loaded at runtime via `dlopen` and are not linked at build time.

### GGML Tensor Conventions

- PyTorch Linear weight `(out, in)` -> ggml `ne=(in, out)`.
- PyTorch Conv1d weight `(OC, IC, K)` -> ggml `ne=(K, IC, OC)`.
- PyTorch ConvTranspose1d weight `(IC, OC, K)` -> permuted at load time to ggml `ne=(IC, K*OC)` for `ggml_col2im_1d`.
- `ggml_mul_mat(A, B)` with `A.ne=(K, M)`, `B.ne=(K, N)` produces output `(N, M)`, equivalent to PyTorch `A @ B.T`.

## Model Conversion

To convert from the original PyTorch checkpoint:

```bash
./checkpoints.sh      # Download k2-fsa/OmniVoice -> checkpoints/
./convert.py          # Produce 2 GGUFs in BF16 -> models/
./quantize.sh         # Quantize base LM to Q8_0 (tokenizer stays F32)
```

Outputs:
- `models/omnivoice-base-BF16.gguf` — 1.2 GB (LLM + audio_emb + audio_heads + tokenizer)
- `models/omnivoice-base-Q8_0.gguf` — 626 MB
- `models/omnivoice-tokenizer-F32.gguf` — 702 MB (HuBERT + DAC + RVQ)

The tokenizer stays at F32 because intermediate weights in the 8-stage RVQ residual chain are sensitive to rounding; late codebooks fall below 50% codebook match against the reference if truncated to BF16.

## Key Files for Navigation

- `src/omnivoice.h` — Public C API (the ABI contract).
- `src/pipeline-tts.{h,cpp}` — Full TTS orchestration, single-shot and chunked.
- `src/pipeline-codec.{h,cpp}` — Audio tokenizer encode/decode.
- `src/maskgit-tts.h` — MaskGIT iterative decoder.
- `src/omnivoice-llm.h` — LLM weights and graph helpers.
- `src/qwen3-enc.h` — Qwen3 transformer blocks.
- `src/dac-decoder.h`, `src/dac-encoder.h` — DAC acoustic codec.
- `src/hubert-enc.h` — HuBERT semantic encoder.
- `src/rvq-codec.h` — Residual VQ encode/decode.
- `docs/ARCHITECTURE.md` — Exhaustive technical reference covering GGUF layout, tensor shapes, validation results, and glossary.
- `HOWTO.md` — FastAPI service usage guide.

## Important Implementation Notes

- **No KV cache across MaskGIT steps**: The attention is fully bidirectional, so prefix hidden states depend on the current target state through every layer. Each MaskGIT step is a full LLM prefill.
- **Determinism**: With `class_temperature = 0` and `position_temperature = 0`, the decoder is bit-deterministic. Higher temperatures use a seedable Philox4x32-10 PRNG. The Philox counter is threaded across MaskGIT calls so chunked inference matches the global RNG drift of the PyTorch reference.
- **Inner-loop optimizations**: `pipeline_tts_llm_forward_batched` narrows GPU output to the audio window only via `ggml_view_4d` + `ggml_cont`, reducing GPU->CPU copy by ~5.6x on typical shapes. `MaskgitBatchedCtx` precomputes the F16 attention bias once per chunk instead of per step.
- **C++17 standard**: The codebase uses C++17. No newer standards without checking CMake and compiler support in `build*.sh` scripts.
- **Thread safety**: The public C API is not explicitly thread-safe. Each thread should have its own `ov_context`.

