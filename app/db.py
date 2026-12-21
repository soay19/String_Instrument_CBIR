"""Quản trị PostgreSQL 8 bảng chuẩn 3NF và tìm kiếm tương đồng trực tiếp bằng SQL / GiST cube."""
from __future__ import annotations

import json
import os
from pathlib import Path
from time import perf_counter

import numpy as np
import psycopg
from psycopg.rows import dict_row

from app import config  # nạp .env trước khi mở kết nối

SCHEMA = Path(__file__).resolve().parent.parent / "sql" / "schema.sql"
VALID_METHODS = {"gist_knn", "exact_sql"}
TABLE_NAMES = (
    "instruments",
    "techniques",
    "audio_files",
    "audio_features",
    "feature_catalog",
    "feature_scaler",
    "query_logs",
    "index_state",
)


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
    """Chỉ lập chỉ mục khi khởi động nếu schema mới chưa có dữ liệu hoặc lệch phiên bản."""
    initialize()
    from app.features import FEATURE_VERSION

    with connect() as conn:
        scaler = conn.execute(
            "SELECT sample_count FROM feature_scaler WHERE feature_version=%s",
            (FEATURE_VERSION,),
        ).fetchone()
        counts = conn.execute(
            """SELECT
                 (SELECT count(*) FROM audio_files) AS files_total,
                 (SELECT count(*) FROM audio_features WHERE feature_version=%s) AS features_current,
                 (SELECT count(*) FROM feature_catalog) AS catalog_total""",
            (FEATURE_VERSION,),
        ).fetchone()
    if (
        get_index_state() == "complete"
        and scaler
        and scaler["sample_count"] == counts["files_total"] == counts["features_current"]
        and counts["files_total"] > 0
        and counts["catalog_total"] == 90
    ):
        return
    from app.indexer import index_dataset

    index_dataset(dataset)


def search(
    raw: np.ndarray,
    limit: int = 5,
    method: str = "gist_knn",
    query_filename: str = "",
    query_duration_s: float | None = None,
):
    from app.features import (
        FEATURE_BLOCKS,
        FEATURE_VERSION,
        SCALAR_DISPLAY_FIELDS,
        WEIGHT_GROUPS,
        normalize_query,
        ranking_embedding,
    )

    if method not in VALID_METHODS:
        raise ValueError(f"Phương thức tìm kiếm không hợp lệ: {method}. Chọn 'gist_knn' hoặc 'exact_sql'.")

    started = perf_counter()
    with connect() as conn:
        # Đọc scaler, vector và catalog trong cùng một snapshot REPEATABLE READ nhất quán.
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        conn.read_only = True

        scaler = conn.execute(
            "SELECT mean, scale FROM feature_scaler WHERE feature_version=%s",
            (FEATURE_VERSION,),
        ).fetchone()
        if not scaler:
            raise RuntimeError("CSDL chưa có bộ chuẩn hóa cho phiên bản hiện hành. Hãy chạy indexer.")

        query = ranking_embedding(
            normalize_query(raw, np.asarray(scaler["mean"], dtype=np.float64), np.asarray(scaler["scale"], dtype=np.float64))
        )
        q_float8 = query.tolist()
        q_float4 = [float(x) for x in q_float8]

        total_row = conn.execute(
            "SELECT count(*) AS cnt FROM audio_features WHERE feature_version=%s",
            (FEATURE_VERSION,),
        ).fetchone()
        candidate_count = int(total_row["cnt"]) if total_row else 0
        if candidate_count == 0:
            raise RuntimeError("CSDL chưa có đặc trưng nào cho phiên bản hiện hành. Hãy chạy indexer.")

        sql_started = perf_counter()
        if method == "gist_knn":
            rows = conn.execute(
                """SELECT af.file_id, af.relative_path, af.new_name, af.original_name,
                          af.instrument_name AS instrument, i.family, af.excitation_method,
                          af.pitch, af.dynamics, af.technique_name AS technique,
                          af.duration_s, af.view_url,
                          f.embedding, f.features_raw,
                          f.centroid_mean_hz, f.rolloff_mean_hz, f.flux_mean,
                          f.zcr_mean, f.flatness_mean, f.attack_time_s,
                          f.attack_slope, f.tail_ratio, f.onset_count,
                          (f.embedding_cube <-> cube(%s::float8[])) AS l2_dist,
                          cosine_similarity_arr(f.embedding, %s::real[]) AS similarity
                   FROM audio_features f
                   JOIN audio_files af ON af.file_id = f.file_id
                   JOIN instruments i ON i.name = af.instrument_name
                   WHERE f.feature_version = %s
                   ORDER BY f.embedding_cube <-> cube(%s::float8[]) ASC, af.file_id ASC
                   LIMIT %s""",
                (q_float8, q_float4, FEATURE_VERSION, q_float8, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT af.file_id, af.relative_path, af.new_name, af.original_name,
                          af.instrument_name AS instrument, i.family, af.excitation_method,
                          af.pitch, af.dynamics, af.technique_name AS technique,
                          af.duration_s, af.view_url,
                          f.embedding, f.features_raw,
                          f.centroid_mean_hz, f.rolloff_mean_hz, f.flux_mean,
                          f.zcr_mean, f.flatness_mean, f.attack_time_s,
                          f.attack_slope, f.tail_ratio, f.onset_count,
                          (f.embedding_cube <-> cube(%s::float8[])) AS l2_dist,
                          cosine_similarity_arr(f.embedding, %s::real[]) AS similarity
                   FROM audio_features f
                   JOIN audio_files af ON af.file_id = f.file_id
                   JOIN instruments i ON i.name = af.instrument_name
                   WHERE f.feature_version = %s
                   ORDER BY cosine_similarity_arr(f.embedding, %s::real[]) DESC, af.file_id ASC
                   LIMIT %s""",
                (q_float8, q_float4, FEATURE_VERSION, q_float4, limit),
            ).fetchall()
        sql_ms = (perf_counter() - sql_started) * 1000.0

        catalog = conn.execute(
            """SELECT dim_index, column_name, feature_name, group_name, role, unit, formula, purpose
               FROM feature_catalog
               ORDER BY dim_index"""
        ).fetchall()

    db_query_ms = (perf_counter() - started) * 1000.0

    results = []
    for rank, r in enumerate(rows, 1):
        sim = float(r["similarity"])
        results.append({
            "rank": rank,
            "file_id": r["file_id"],
            "relative_path": r["relative_path"],
            "new_name": r["new_name"],
            "original_name": r["original_name"],
            "instrument": r["instrument"],
            "family": r["family"],
            "excitation_method": r["excitation_method"],
            "pitch": r["pitch"],
            "dynamics": r["dynamics"],
            "technique": r["technique"],
            "duration_s": r["duration_s"],
            "view_url": r["view_url"],
            "similarity": float(np.clip(sim, -1.0, 1.0)),
            "l2_dist": float(r["l2_dist"]),
        })

    top_row = rows[0]
    top_embedding = np.asarray(top_row["embedding"], dtype=np.float64)
    products = query * top_embedding

    top1_scalar_comparison = []
    for col_name, idx, label, unit in SCALAR_DISPLAY_FIELDS:
        q_val = raw[idx]
        t_val = top_row[col_name]
        top1_scalar_comparison.append({
            "column_name": col_name,
            "label": label,
            "unit": unit,
            "query_value": float(q_val) if np.isfinite(q_val) else None,
            "top1_value": float(t_val) if t_val is not None and np.isfinite(t_val) else None,
        })

    details = {
        "raw": [float(value) if np.isfinite(value) else None for value in raw],
        "normalized": query.tolist(),
        "top_embedding": top_embedding.tolist(),
        "cosine_unclipped": float(top_row["similarity"]),
        "top1_l2_dist": float(top_row["l2_dist"]),
        "search_method": method,
        "sql_ms": sql_ms,
        "db_query_ms": db_query_ms,
        "groups": [
            {
                "name": name,
                "start": start,
                "end": end,
                "contribution": float(products[start:end].sum()),
            }
            for name, start, end in FEATURE_BLOCKS
        ],
        "weight_groups": [
            {
                "name": name,
                "start": start,
                "end": end,
                "alpha": alpha,
                "contribution": float(products[start:end].sum()),
            }
            for name, start, end, alpha in WEIGHT_GROUPS
        ],
        "top1_scalar_comparison": top1_scalar_comparison,
        "catalog": catalog,
    }

    if query_filename:
        _record_query_log(
            query_filename=query_filename,
            query_duration_s=query_duration_s,
            feature_version=FEATURE_VERSION,
            search_method=method,
            candidate_count=candidate_count,
            processing_ms=sql_ms,
            top1_file_id=results[0]["file_id"],
            top1_similarity=results[0]["similarity"],
            top5_results=[
                {
                    "rank": r["rank"],
                    "file_id": r["file_id"],
                    "instrument": r["instrument"],
                    "excitation_method": r["excitation_method"],
                    "pitch": r["pitch"],
                    "similarity": round(r["similarity"], 6),
                }
                for r in results
            ],
        )

    return results, candidate_count, details


def _record_query_log(
    *,
    query_filename: str,
    query_duration_s: float | None,
    feature_version: str,
    search_method: str,
    candidate_count: int,
    processing_ms: float,
    top1_file_id: str | None,
    top1_similarity: float | None,
    top5_results: list[dict],
):
    with connect() as conn:
        conn.execute(
            """INSERT INTO query_logs
                 (query_filename, query_duration_s, feature_version, search_method,
                  candidate_count, processing_ms, top1_file_id, top1_similarity, top5_results)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)""",
            (
                query_filename,
                float(query_duration_s) if query_duration_s is not None else None,
                feature_version,
                search_method,
                candidate_count,
                float(processing_ms),
                top1_file_id,
                float(top1_similarity) if top1_similarity is not None else None,
                json.dumps(top5_results, ensure_ascii=False),
            ),
        )


def stats():
    with connect() as conn:
        row = conn.execute(
            """WITH by_instrument AS (
                 SELECT instrument_name, count(*) AS sample_count
                 FROM audio_files
                 GROUP BY instrument_name
               )
               SELECT count(af.*) AS indexed,
                      count(DISTINCT af.instrument_name) AS instruments,
                      min(f.feature_version) AS feature_version,
                      min(array_length(f.embedding, 1)) AS feature_dimensions,
                      min(array_length(f.features_raw, 1)) AS raw_feature_dimensions,
                      min(af.sample_rate) AS sample_rate,
                      (SELECT COALESCE(jsonb_object_agg(instrument_name, sample_count), '{}') FROM by_instrument)
                        AS instrument_counts,
                      (SELECT count(*) FROM pg_tables WHERE schemaname = current_schema() AND tablename = ANY(%s))
                        AS table_count,
                      (SELECT EXISTS(
                         SELECT 1 FROM pg_indexes
                         WHERE schemaname = current_schema()
                           AND indexname = 'audio_features_embedding_gist_idx'
                       )) AS has_gist_index,
                      (SELECT count(*) FROM query_logs) AS query_log_count
               FROM audio_files af
               JOIN audio_features f ON f.file_id = af.file_id""",
            (list(TABLE_NAMES),),
        ).fetchone()
    return row


def db_overview():
    """Trả về thông tin tổng thể CSDL (8 bảng, chỉ mục, View hồ sơ nhạc cụ, lịch sử truy vấn)."""
    with connect() as conn:
        conn.read_only = True
        ext = conn.execute(
            "SELECT extname, extversion FROM pg_extension WHERE extname = 'cube'"
        ).fetchone()

        table_counts = []
        for tname in TABLE_NAMES:
            cnt = conn.execute(f"SELECT count(*) AS cnt FROM {tname}").fetchone()["cnt"]
            table_counts.append({"name": tname, "row_count": int(cnt)})

        indexes = conn.execute(
            """SELECT tablename, indexname, indexdef
               FROM pg_indexes
               WHERE schemaname = current_schema()
                 AND tablename = ANY(%s)
               ORDER BY tablename, indexname""",
            (list(TABLE_NAMES),),
        ).fetchall()

        profiles = conn.execute("SELECT * FROM v_instrument_profile").fetchall()
        # Chuyển Decimal sang float để serialize JSON an toàn
        for p in profiles:
            for k, v in list(p.items()):
                if hasattr(v, "is_finite"):
                    p[k] = float(v)

        recent_queries = conn.execute(
            """SELECT query_id, queried_at, query_filename, query_duration_s,
                      feature_version, search_method, candidate_count,
                      processing_ms, top1_file_id, top1_similarity, top5_results
               FROM query_logs
               ORDER BY queried_at DESC, query_id DESC
               LIMIT 10"""
        ).fetchall()
        for q in recent_queries:
            if q["queried_at"] is not None:
                q["queried_at"] = q["queried_at"].isoformat()

    return {
        "stats": stats(),
        "extension_cube": ext["extversion"] if ext else None,
        "views": ["v_audio_summary", "v_instrument_profile"],
        "tables": table_counts,
        "indexes": indexes,
        "instrument_profiles": profiles,
        "recent_queries": recent_queries,
    }
