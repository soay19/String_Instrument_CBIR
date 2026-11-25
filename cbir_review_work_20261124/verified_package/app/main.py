"""FastAPI web interface and query-by-example endpoint."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from time import perf_counter

import psycopg
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.db import ensure_indexed, search, stats
from app.features import FEATURE_VERSION, extract_features


ROOT = Path(__file__).resolve().parent.parent
DATASET = Path(os.getenv("DATASET_DIR", ROOT / "dataset")).resolve()
app = FastAPI(title="String Instrument CBIR", version="1.0.0")
app.mount("/audio", StaticFiles(directory=str(DATASET), check_dir=False), name="audio")


@app.on_event("startup")
def startup():
    try:
        ensure_indexed(DATASET)
    except Exception as exc:
        # Keep the upload interface alive so that a missing PostgreSQL setup is clearly diagnosed.
        app.state.startup_error = str(exc)
    else:
        app.state.startup_error = None


@app.get("/health")
def health():
    if app.state.startup_error:
        return {"status": "needs_setup", "detail": app.state.startup_error}
    try:
        return {"status": "ok", **stats()}
    except Exception as exc:
        return {"status": "error", "detail": str(exc)}


@app.get("/", response_class=HTMLResponse)
def home():
    return (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")


@app.post("/api/search")
# Handler đồng bộ chạy trong thread pool để giải mã dài không chặn các request khác.
def search_audio(file: UploadFile = File(...)):
    if app.state.startup_error:
        raise HTTPException(503, "CSDL PostgreSQL chưa sẵn sàng: " + app.state.startup_error)
    suffix = Path(file.filename or "query.wav").suffix.lower()
    if suffix not in {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".mp4"}:
        raise HTTPException(415, "Hỗ trợ MP3, WAV, FLAC và OGG. M4A, AAC và MP4 cần FFmpeg.")
    temp_path = None
    try:
        data = file.file.read(50 * 1024 * 1024 + 1)
        if len(data) > 50 * 1024 * 1024:
            raise HTTPException(413, "Tệp tải lên vượt quá 50 MB.")
        if not data:
            raise HTTPException(400, "Tệp tải lên trống.")
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp:
            temp_path = Path(temp.name)
            temp.write(data)
        started = perf_counter()
        try:
            raw, duration = extract_features(temp_path)
        except Exception as exc:
            raise HTTPException(422, "Không giải mã hoặc phân tích được âm thanh này. Hãy thử một file âm thanh khác.") from exc
        results, count, details = search(raw)
        return {"filename": file.filename, "query_duration_s": duration,
                "indexed_count": count, "feature_version": FEATURE_VERSION, "results": results,
                "details": details, "processing_ms": (perf_counter() - started) * 1000}
    except psycopg.Error as exc:
        raise HTTPException(503, "Không thể truy cập PostgreSQL. Hãy kiểm tra DATABASE_URL và service PostgreSQL.") from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    finally:
        if temp_path:
            temp_path.unlink(missing_ok=True)
