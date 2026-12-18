"""PostgreSQL persistence and exact cosine ranking."""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import psycopg
from psycopg.rows import dict_row
from app import config  # load project .env before opening a connection


SCHEMA = Path(__file__).resolve().parent.parent / "sql" / "schema.sql"


def connect():
    dsn = os.getenv("DATABASE_URL", "").strip()
    if not dsn:
        raise RuntimeError("Chưa cấu hình DATABASE_URL cho PostgreSQL.")
    return psycopg.connect(dsn, row_factory=dict_row, connect_timeout=8)


def initialize():
    with connect() as conn:
        conn.execute(SCHEMA.read_text(encoding="utf-8"))


def get_index_state():
    with connect() as conn:
        row = conn.execute("SELECT value FROM index_state WHERE name='dataset_indexed'").fetchone()
        return row["value"] if row else None


def ensure_indexed(dataset: Path):
    """Index once per process startup, avoiding expensive decode in an HTTP request."""
    initialize()
    from app.features import FEATURE_VERSION
    with connect() as conn:
        scaler = conn.execute("SELECT sample_count FROM feature_scaler WHERE feature_version=%s", (FEATURE_VERSION,)).fetchone()
        counts = conn.execute("SELECT count(*) AS total, count(*) FILTER (WHERE feature_version=%s) AS current FROM audio_files", (FEATURE_VERSION,)).fetchone()
    if (get_index_state() == "complete" and scaler and
            scaler["sample_count"] == counts["total"] == counts["current"] and counts["total"] > 0):
        return
    from app.indexer import index_dataset
    index_dataset(dataset)


def search(raw: np.ndarray, limit: int = 5):
    from app.features import FEATURE_BLOCKS, FEATURE_VERSION, normalize_query, ranking_embedding

    with connect() as conn:
        # Scaler và vector phải đến từ cùng một ảnh chụp CSDL, kể cả khi chỉ mục đang cập nhật.
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        conn.read_only = True
        scaler = conn.execute(
            "SELECT mean, scale FROM feature_scaler WHERE feature_version=%s", (FEATURE_VERSION,)
        ).fetchone()
        rows = conn.execute(
            "SELECT file_id,relative_path,new_name,original_name,instrument,family,"
            "excitation_method,pitch,dynamics,technique,duration_s,view_url,embedding "
            "FROM audio_files WHERE feature_version=%s ORDER BY indexed_at, file_id", (FEATURE_VERSION,)
        ).fetchall()
    if not scaler or not rows:
        raise RuntimeError("CSDL chưa có chỉ mục đặc trưng hiện hành. Hãy chạy indexer.")
    query = ranking_embedding(normalize_query(raw, np.asarray(scaler["mean"]), np.asarray(scaler["scale"])))
    matrix = np.asarray([row["embedding"] for row in rows], dtype=np.float64)
    # Sau chuẩn L2, tích vô hướng của hai vector là điểm cosine dùng để xếp hạng.
    similarities = matrix @ query
    order = np.argsort(-similarities, kind="stable")[:limit]
    results = []
    for rank, idx in enumerate(order, 1):
        row = {key: value for key, value in rows[idx].items() if key != "embedding"}
        row["similarity"] = float(np.clip(similarities[idx], -1, 1))
        row["rank"] = rank
        results.append(row)

    top = int(order[0])
    top_embedding = matrix[top]
    products = query * top_embedding
    details = {
        "raw": [float(value) if np.isfinite(value) else None for value in raw],
        "normalized": query.tolist(),
        "top_embedding": top_embedding.tolist(),
        "cosine_unclipped": float(similarities[top]),
        "groups": [
            {"name": name, "start": start, "end": end, "contribution": float(products[start:end].sum())}
            for name, start, end in FEATURE_BLOCKS
        ],
    }
    return results, len(rows), details


def stats():
    with connect() as conn:
        # Đọc số tệp và cấu hình lưu thực tế để dùng ngay trong phần minh chứng YC3.
        return conn.execute("""WITH by_instrument AS (
          SELECT instrument, count(*) AS sample_count FROM audio_files GROUP BY instrument
        )
        SELECT count(*) AS indexed, count(DISTINCT instrument) AS instruments,
          min(feature_version) AS feature_version,
          min(array_length(embedding, 1)) AS feature_dimensions,
          min(array_length(features_raw, 1)) AS raw_feature_dimensions,
          min(sample_rate) AS sample_rate,
          (SELECT COALESCE(jsonb_object_agg(instrument, sample_count), '{}') FROM by_instrument)
            AS instrument_counts
        FROM audio_files""").fetchone()
