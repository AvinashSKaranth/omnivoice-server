# How to Use the OmniVoice FastAPI Service

## Quick Start

Build and run the API with Docker Compose:

```bash
docker compose up --build
```

The service will be available at `http://localhost:8003`.

Ensure the model files are placed in `../models/` relative to the `docker-compose.yml`:

```
../models/
  omnivoice-base-Q4_K_M.gguf
  omnivoice-tokenizer-Q4_K_M.gguf
```

---

## Endpoints

### Voice Design TTS

`POST /tts` — Generate speech using a text description of the desired voice.

**Parameters (multipart/form-data):**

| Field      | Required | Default                        | Description                           |
|------------|----------|--------------------------------|---------------------------------------|
| `text`     | yes      | —                              | Text to synthesize                    |
| `instruct` | no       | `"male, young adult, moderate pitch"` | Voice design prompt                   |
| `lang`     | no       | `"English"`                    | Language hint                         |
| `speed`    | no       | `1.0`                          | Playback speed (0.5 – 2.0)            |

**Example curl command:**

```bash
curl -X POST "http://localhost:8003/tts" \
  -F "text=Hello, this is a test of the voice design endpoint." \
  -F "instruct=female, young adult, soft pitch" \
  -F "lang=English" \
  -F "speed=1.2" \
  --output output.wav
```

Play the result:

```bash
ffplay output.wav
```

---

### Voice Clone

`POST /clone` — Clone a voice from a reference audio sample and its transcript.

**Parameters (multipart/form-data):**

| Field      | Required | Default     | Description                           |
|------------|----------|-------------|---------------------------------------|
| `text`     | yes      | —           | Text to synthesize                    |
| `ref_wav`  | yes      | —           | Reference voice WAV (24 kHz mono)     |
| `ref_text` | yes      | —           | Transcript of the reference voice       |
| `lang`     | no       | `"English"` | Language hint                         |
| `speed`    | no       | `1.0`       | Playback speed (0.5 – 2.0)            |

**Example curl command:**

```bash
curl -X POST "http://localhost:8003/clone" \
  -F "text=This sentence is spoken in the cloned voice." \
  -F "ref_wav=@reference.wav" \
  -F "ref_text=This is the transcript of the reference audio." \
  -F "lang=English" \
  -F "speed=0.8" \
  --output cloned.wav
```

Play the result:

```bash
ffplay cloned.wav
```

---

## Speed Adjustment

The `speed` parameter uses ffmpeg's `atempo` filter.

- `1.0` — normal speed
- `0.5` – `2.0` — direct adjustment
- Values outside this range are compounded automatically (e.g. `3.0` applies `atempo=2.0,atempo=1.5`)

---

## OpenAPI Documentation

Once the service is running, interactive documentation is available at:

- Swagger UI: `http://localhost:8003/docs`
- ReDoc: `http://localhost:8003/redoc`

---

## Environment Variables

You can override model paths via environment variables in `docker-compose.yml`:

| Variable       | Default                                      |
|----------------|----------------------------------------------|
| `MODEL_PATH`   | `/app/models/omnivoice-base-Q4_K_M.gguf`     |
| `CODEC_PATH`   | `/app/models/omnivoice-tokenizer-Q4_K_M.gguf`|

---

## Troubleshooting

**Build fails with BLAS errors:** The Dockerfile disables BLAS automatically. If building manually, use:

```bash
cmake -B build -DGGML_BLAS=OFF -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release -j $(nproc)
```

**Model not found:** Verify `../models/` contains the `.gguf` files and the volume mount in `docker-compose.yml` points to the correct host path.

**Port already in use:** Change the host port in `docker-compose.yml`:

```yaml
ports:
  - "8004:8000"
```
