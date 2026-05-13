from fastapi import FastAPI, Form, UploadFile, File, HTTPException
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask
import subprocess
import tempfile
import os
import shutil

app = FastAPI(title="OmniVoice TTS API")

MODEL_PATH = os.environ.get("MODEL_PATH", "/app/models/omnivoice-base-Q4_K_M.gguf")
CODEC_PATH = os.environ.get("CODEC_PATH", "/app/models/omnivoice-tokenizer-Q4_K_M.gguf")
OMNIVOICE_TTS = os.environ.get("OMNIVOICE_TTS", "/app/omnivoice-tts")


_LOG_PREFIXES = {
    "[CLI]", "[OmniVoice]", "[Load]", "[GGUF]", "[LM-Load]", "[Qwen3]",
    "[WeightCtx]", "[BPE]", "[DAC]", "[DAC-Enc]", "[Sem-Enc]",
    "[HuBERT-Feat]", "[HuBERT-Proj]", "[HuBERT-EncInit]", "[HuBERT-Stack]",
    "[PipelineCodec]",
}


def _clean_stderr(stderr: str) -> str:
    lines = []
    for line in stderr.splitlines():
        stripped = line.strip()
        if any(stripped.startswith(p) for p in _LOG_PREFIXES):
            continue
        lines.append(line)
    cleaned = "\n".join(lines).strip()
    return cleaned if cleaned else stderr


def run_omnivoice_tts(
    text: str,
    output_path: str,
    instruct: str = None,
    ref_wav_path: str = None,
    ref_text: str = None,
    lang: str = "English",
):
    cmd = [
        OMNIVOICE_TTS,
        "--model", MODEL_PATH,
        "--codec", CODEC_PATH,
        "--lang", lang,
        "-o", output_path,
    ]

    if instruct:
        cmd += ["--instruct", instruct]

    if ref_wav_path and ref_text:
        cmd += ["--ref-wav", ref_wav_path, "--ref-text", ref_text]

    result = subprocess.run(
        cmd,
        input=text,
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        raise HTTPException(status_code=500, detail=f"TTS generation failed: {_clean_stderr(result.stderr)}")


def apply_speed(wav_path: str, speed: float) -> str:
    if speed == 1.0:
        return wav_path

    # ffmpeg atempo range is 0.5 to 2.0; compound for values outside
    filters = []
    remaining = speed
    while remaining > 2.0:
        filters.append("atempo=2.0")
        remaining /= 2.0
    while remaining < 0.5:
        filters.append("atempo=0.5")
        remaining /= 0.5
    filters.append(f"atempo={remaining}")

    filter_str = ",".join(filters)
    tmp_fd, tmp_path = tempfile.mkstemp(suffix=".wav")
    os.close(tmp_fd)

    result = subprocess.run(
        ["ffmpeg", "-y", "-i", wav_path, "-af", filter_str, tmp_path],
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        os.unlink(tmp_path)
        raise HTTPException(status_code=500, detail=f"ffmpeg speed adjustment failed: {result.stderr}")

    shutil.move(tmp_path, wav_path)
    return wav_path


@app.post("/tts")
async def tts(
    text: str = Form(...),
    instruct: str = Form("male, young adult, moderate pitch"),
    lang: str = Form("English"),
    speed: float = Form(1.0),
):
    tmp_dir = tempfile.mkdtemp()
    out_path = os.path.join(tmp_dir, "out.wav")
    try:
        run_omnivoice_tts(text=text, output_path=out_path, instruct=instruct, lang=lang)
        apply_speed(out_path, speed)
    except Exception:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise

    def iterfile():
        with open(out_path, "rb") as f:
            yield from f

    return StreamingResponse(
        iterfile(),
        media_type="audio/wav",
        background=BackgroundTask(shutil.rmtree, tmp_dir, ignore_errors=True),
    )


@app.post("/clone")
async def clone(
    text: str = Form(...),
    ref_wav: UploadFile = File(...),
    ref_text: str = Form(...),
    lang: str = Form("English"),
    speed: float = Form(1.0),
):
    tmp_dir = tempfile.mkdtemp()
    ref_wav_path = os.path.join(tmp_dir, "ref.wav")
    out_path = os.path.join(tmp_dir, "out.wav")
    try:
        with open(ref_wav_path, "wb") as f:
            f.write(await ref_wav.read())

        run_omnivoice_tts(text=text, output_path=out_path, ref_wav_path=ref_wav_path, ref_text=ref_text, lang=lang)
        apply_speed(out_path, speed)
    except Exception:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise

    def iterfile():
        with open(out_path, "rb") as f:
            yield from f

    return StreamingResponse(
        iterfile(),
        media_type="audio/wav",
        background=BackgroundTask(shutil.rmtree, tmp_dir, ignore_errors=True),
    )
