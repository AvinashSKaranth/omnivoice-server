# FastAPI TTS API Design

## Overview

Expose the `omnivoice.cpp` TTS and voice-cloning capabilities as a REST API using FastAPI. The service shells out to the pre-built `omnivoice-tts` binary, optionally post-processes the output with ffmpeg for speed adjustment, and streams the resulting WAV back to the client.

## Architecture

```
┌─────────────────────────────────────────┐
│  FastAPI Service (Python 3.11 + uvicorn) │
│  ┌──────────────┐  ┌──────────────────┐   │
│  │ /tts endpoint│  │ /clone endpoint  │   │
│  └──────┬───────┘  └────────┬─────────┘   │
│         │                   │              │
│    ┌────▼───────────────────▼────┐          │
│    │   subprocess: omnivoice-tts│          │
│    │   (temp wav output)        │          │
│    └────┬───────────────────────┘          │
│         │                                  │
│    ┌────▼────┐                            │
│    │ ffmpeg  │  (atempo filter)          │
│    └────┬────┘                            │
│         │                                  │
│    ┌────▼────┐                            │
│    │ response│  (StreamingResponse wav)    │
│    └─────────┘                            │
└─────────────────────────────────────────┘
           │
    ┌──────▼──────┐
    │ models/     │  (bind-mounted volume)
    │   *.gguf    │
    └─────────────┘
```

## API Endpoints

### `POST /tts`

Voice-design TTS without a reference sample.

**Request (multipart/form-data):**

| Field      | Type   | Required | Default                        | Description                           |
|------------|--------|----------|--------------------------------|---------------------------------------|
| `text`     | string | yes      | —                              | Text to synthesize                    |
| `instruct` | string | no       | `"male, young adult, moderate pitch"` | Voice design prompt                   |
| `lang`     | string | no       | `"English"`                    | Language hint                         |
| `speed`    | float  | no       | `1.0`                          | Playback speed (0.5 – 2.0)            |

**Response:** `audio/wav` (`StreamingResponse`)

### `POST /clone`

Zero-shot voice cloning from a reference WAV + transcript.

**Request (multipart/form-data):**

| Field      | Type       | Required | Default     | Description                           |
|------------|------------|----------|-------------|---------------------------------------|
| `text`     | string     | yes      | —           | Text to synthesize                    |
| `ref_wav`  | UploadFile | yes      | —           | Reference voice WAV (24 kHz mono)     |
| `ref_text` | string     | yes      | —           | Transcript of the reference voice       |
| `lang`     | string     | no       | `"English"` | Language hint                         |
| `speed`    | float      | no       | `1.0`       | Playback speed (0.5 – 2.0)            |

**Response:** `audio/wav` (`StreamingResponse`)

## Data Flow

1. Client uploads form data (and `ref_wav` for `/clone`).
2. FastAPI writes uploaded files to a temporary directory.
3. Service constructs the `omnivoice-tts` command line:
   - `--model` and `--codec` from environment variables
   - `--instruct` (for `/tts`) or `--ref-wav` + `--ref-text` (for `/clone`)
   - `--lang`, `-o` pointing to a temp output file
   - Input text piped via stdin
4. `subprocess.run` executes the binary.
5. If `speed != 1.0`, ffmpeg applies the `atempo` filter and overwrites the temp file.
6. The final WAV is returned as a `StreamingResponse`.
7. Temp files are cleaned up.

## Error Handling

- Non-zero exit code from `omnivoice-tts` → HTTP 500 with stderr in the detail.
- Missing required fields → HTTP 422 (handled by FastAPI/Pydantic).
- `speed` outside the ffmpeg `atempo` range (0.5–2.0, or compounded for wider ranges) → clamped or rejected with HTTP 400.

## Docker & Build

### Multi-stage Dockerfile

1. **Builder stage** (`ubuntu:22.04`)
   - Install `cmake`, `build-essential`, `git`, `python3`.
   - Copy source and submodules.
   - Run `./buildcpu.sh` to produce `build/omnivoice-tts`.

2. **Runtime stage** (`python:3.11-slim`)
   - Copy the `omnivoice-tts` binary from the builder.
   - Install `ffmpeg`.
   - Install Python deps: `fastapi`, `uvicorn`, `python-multipart`.
   - Copy `api/main.py`.
   - Expose port 8000 internally.

### docker-compose.yml

```yaml
services:
  omnivoice-api:
    build: .
    ports:
      - "8003:8000"
    volumes:
      - ../models:/app/models:ro
    environment:
      - MODEL_PATH=/app/models/omnivoice-base-Q4_K_M.gguf
      - CODEC_PATH=/app/models/omnivoice-tokenizer-Q4_K_M.gguf
```

- Models are mounted read-only from `../models` on the host.
- Host port `8003` maps to container port `8000`.

## File Layout

```
.
├── api/
│   └── main.py          # FastAPI application
├── Dockerfile           # Multi-stage build
├── docker-compose.yml   # Orchestration
└── requirements.txt     # Python dependencies
```

## Assumptions & Constraints

- The `omnivoice-tts` binary is built for CPU in the Docker image (`buildcpu.sh`). GPU backends can be added later by swapping the build script or installing CUDA in the builder stage.
- FFmpeg `atempo` filter natively supports 0.5–2.0. Values outside this range will be compounded (e.g., 3.0 → `atempo=2.0,atempo=1.5`).
- The API is synchronous; TTS inference may take several seconds for long inputs.
