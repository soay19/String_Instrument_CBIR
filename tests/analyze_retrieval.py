"""Đo độ nhạy của xếp hạng từ PostgreSQL và các tệp truy vấn, không ghi vào CSDL.

Từ thư mục dự án: python -X utf8 -m tests.analyze_retrieval
"""
from collections import defaultdict
from datetime import datetime, timezone
import json
import os

import numpy as np
from scipy.stats import spearmanr

from app.db import connect
from app.features import FEATURE_BLOCKS, FEATURE_VERSION, extract_features, normalize_query, normalize_reference
from tests.check_live import QUERIES, ROOT, catalogue, pcm_sha256

TEMPORAL = slice(86, 90)
TEMPORAL_NAMES = ("Attack Time (s)", "Attack Slope (1/s)", "Tail Energy Ratio", "Onset Count")
BLOCK_KEYS = ("mfcc", "delta_mfcc", "chroma", "spectral", "zcr_flatness", "temporal")
DROP_BLOCKS = {f"drop_{key}": slice(start, end) for key, (_, start, end) in zip(BLOCK_KEYS, FEATURE_BLOCKS)}
BLOCK_DIVISORS = np.repeat([np.sqrt(end - start) for _, start, end in FEATURE_BLOCKS],
                           [end - start for _, start, end in FEATURE_BLOCKS])


def unit(vectors):
    return vectors / np.maximum(np.linalg.norm(vectors, axis=-1, keepdims=True), 1e-12)


def z_score(raw, mean, scale):
    return np.divide(np.where(np.isfinite(raw), raw, mean) - mean, scale,
                     out=np.zeros_like(raw), where=scale >= 1e-8)


def change_weight(embedding, block, weight):
    # Có thể nhân trọng số trên embedding rồi chuẩn L2 lại, tương đương nhân trước L2.
    new = embedding.copy()
    new[..., block] *= weight
    return unit(new)


def clip_temporal(z):
    clipped = z.copy()
    clipped[..., TEMPORAL] = np.clip(clipped[..., TEMPORAL], -3, 3)
    return unit(clipped / BLOCK_DIVISORS)


def rankings(scores, rows, label):
    order = np.argsort(-scores, kind="stable")

    def record(i, rank):
        return {"rank": rank, "file_id": rows[i]["file_id"], "instrument": rows[i]["instrument"],
                "pitch": rows[i]["pitch"], "similarity": float(scores[i])}

    closest = next(((rank, i) for rank, i in enumerate(order, 1) if rows[i]["instrument"] == label), None)
    top5 = [record(i, rank) for rank, i in enumerate(order[:5], 1)]
    return {
        "top5": top5,
        "best_same_instrument": record(closest[1], closest[0]) if closest else None,
        "same_instrument_in_top5": sum(r["instrument"] == label for r in top5) if closest else None,
    }


def pair_details(row, raw, query_z, query_embedding, reference_z, reference_embedding):
    products = query_embedding * reference_embedding
    groups = [float(products[start:end].sum()) for _, start, end in FEATURE_BLOCKS]
    cosine = float(np.dot(query_embedding, reference_embedding))
    np.testing.assert_allclose(sum(groups), cosine, atol=1e-12)
    return {
        "file_id": row["file_id"], "instrument": row["instrument"], "reference_duration_metadata_s": row["duration_s"],
        "reference_pitch": row["pitch"], "reference_technique": row["technique"],
        "cosine": cosine, "other_blocks_sum": sum(groups[:-1]),
        "groups": dict(zip(BLOCK_KEYS, groups)),
        "temporal_norm_squared_query": float(np.square(query_embedding[TEMPORAL]).sum()),
        "temporal_norm_squared_reference": float(np.square(reference_embedding[TEMPORAL]).sum()),
        "temporal_coordinates": [
            {"dimension": j + 1, "feature": name,
             "query_raw": float(raw[j]) if np.isfinite(raw[j]) else None,
             "reference_raw": row["features_raw"][j] if row["feature_valid"][j] else None,
             "query_z": float(query_z[j]), "reference_z": float(reference_z[j]),
             "query_embedding": float(query_embedding[j]), "reference_embedding": float(reference_embedding[j]),
             "product": float(products[j])}
            for j, name in enumerate(TEMPORAL_NAMES, TEMPORAL.start)
        ],
    }


def temporal_distribution(rows, raw, mean, scale):
    durations = np.array([row["duration_s"] for row in rows])
    stats = []
    for j, feature in enumerate(TEMPORAL_NAMES, TEMPORAL.start):
        valid = np.isfinite(raw[:, j])
        x = raw[valid, j]
        stats.append({
            "dimension": j + 1, "name": feature, "n_valid": int(valid.sum()),
            "mean": float(mean[j]), "scale": float(scale[j]),
            "quantiles": dict(zip(("min", "median", "p90", "p95", "p99", "max"),
                                  np.quantile(x, [0, 0.5, 0.90, 0.95, 0.99, 1]).tolist())),
            "metadata_duration_pearson": float(np.corrcoef(durations[valid], x)[0, 1]),
            "metadata_duration_spearman": float(spearmanr(durations[valid], x).statistic),
        })
    return stats


def rolloff_sql():
    # features_raw[79] là trung bình Rolloff theo khung của mỗi tệp. Chiều 80 là độ lệch chuẩn.
    with connect() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        return conn.execute("""
            SELECT count(*) AS reference_count,
                   count(*) FILTER (WHERE a.feature_valid[79]) AS valid_rolloff_count,
                   avg(a.features_raw[79]::double precision) AS average_file_rolloff_mean_hz,
                   avg(a.features_raw[80]::double precision) AS average_file_rolloff_std_hz,
                   f.mean[79] AS scaler_rolloff_mean_hz, f.scale[79] AS scaler_rolloff_scale_hz,
                   f.mean[80] AS scaler_average_rolloff_std_hz,
                   max(a.features_raw[79]) FILTER (WHERE a.file_id='DB_062') AS db_062_rolloff_mean_hz
            FROM audio_files a JOIN feature_scaler f USING (feature_version)
            WHERE a.feature_version=%s GROUP BY f.mean, f.scale
            """, (FEATURE_VERSION,)).fetchone()


def external_analysis(rows, raw, mean, scale):
    embedded = np.asarray([row["embedding"] for row in rows])
    reference_z = z_score(raw, mean, scale)
    # Hai biến thể cắt/ngắt thay đổi cả vector tham chiếu lẫn truy vấn theo cùng quy tắc.
    variants = {key: change_weight(embedded, block, 0) for key, block in DROP_BLOCKS.items()}
    variants["baseline"] = embedded
    variants["half_temporal"] = change_weight(embedded, TEMPORAL, 0.5)
    variants["clip_temporal_z_3"] = clip_temporal(reference_z)
    file_indices = {row["file_id"]: i for i, row in enumerate(rows)}
    cases = []
    for filename, label, _ in QUERIES:
        query_raw, duration = extract_features(ROOT / "test_audio" / filename)
        query_z = z_score(query_raw, mean, scale)
        query = normalize_query(query_raw, mean, scale)
        np.testing.assert_allclose(query, unit(query_z / BLOCK_DIVISORS), atol=1e-12)
        query_variants = {key: change_weight(query, block, 0) for key, block in DROP_BLOCKS.items()}
        query_variants["baseline"] = query
        query_variants["half_temporal"] = change_weight(query, TEMPORAL, 0.5)
        query_variants["clip_temporal_z_3"] = clip_temporal(query_z)
        table = {key: rankings(matrix @ query_variants[key], rows, label)
                 for key, matrix in variants.items()}
        baseline = table["baseline"]
        chosen = [baseline["top5"][0]]
        if baseline["best_same_instrument"] and baseline["best_same_instrument"] != chosen[0]:
            chosen.append(baseline["best_same_instrument"])
        traces = []
        for record in chosen:
            i = file_indices[record["file_id"]]
            traces.append({"baseline_rank": record["rank"], **pair_details(
                rows[i], query_raw, query_z, query, reference_z[i], embedded[i])})

        # Sau khi chuẩn L2 đúng bằng 1, khoảng cách bình phương bằng 2 - 2*cosine.
        unit_references = unit(embedded)
        distance_squared = np.square(unit_references - query).sum(axis=1)
        np.testing.assert_allclose(distance_squared, 2 - 2 * (unit_references @ query), atol=1e-12)
        nearest = [rows[i]["file_id"] for i in np.argsort(distance_squared, kind="stable")[:5]]
        assert nearest == [row["file_id"] for row in baseline["top5"]]
        cases.append({"filename": filename, "instrument": label, "decoded_duration_s": duration,
                      "reference_count_same_instrument": sum(row["instrument"] == label for row in rows),
                      "query_rolloff_mean_hz": float(query_raw[78]),
                      "baseline_trace": traces, "variants": table})

    known = [case for case in cases if case["reference_count_same_instrument"]]
    summary = {}
    for key in variants:
        relevant = [case["variants"][key] for case in known]
        first = sum(row["best_same_instrument"]["rank"] == 1 for row in relevant)
        five = sum(row["same_instrument_in_top5"] for row in relevant)
        summary[key] = metrics(len(known), first, five)
    return cases, summary


def metrics(queries, first, five):
    return {
        "queries": queries, "top1_hits": first, "top1_accuracy": first / queries,
        "top5_label_hits": five, "top5_positions": 5 * queries, "precision_at_5": five / (5 * queries),
    }


def internal_analysis(rows, raw, dataset):
    groups = defaultdict(list)
    for i, row in enumerate(rows):
        groups[pcm_sha256(dataset / row["relative_path"])].append(i)
    same_pcm = {i: group for group in groups.values() for i in group}
    labels = np.array([row["instrument"] for row in rows])
    counts = {key: [0, 0] for key in ("baseline", "drop_temporal", "half_temporal", "clip_temporal_z_3")}
    for i in range(len(rows)):
        # Giữ riêng bản truy vấn và mọi bản sao PCM của nó trước khi tính lại μ, σ.
        include = np.ones(len(rows), dtype=bool)
        include[same_pcm[i]] = False
        mean, scale, matrix = normalize_reference(raw[include])
        query = normalize_query(raw[i], mean, scale)
        versions = {
            "baseline": (matrix, query),
            "drop_temporal": (change_weight(matrix, TEMPORAL, 0), change_weight(query, TEMPORAL, 0)),
            "half_temporal": (change_weight(matrix, TEMPORAL, 0.5), change_weight(query, TEMPORAL, 0.5)),
            "clip_temporal_z_3": (clip_temporal(z_score(raw[include], mean, scale)),
                                  clip_temporal(z_score(raw[i], mean, scale))),
        }
        for key, (embedded, vector) in versions.items():
            scores = np.einsum("ij,j->i", embedded, vector)
            order = np.argsort(-scores, kind="stable")[:5]
            hits = labels[include][order] == labels[i]
            counts[key][0] += int(hits[0])
            counts[key][1] += int(hits.sum())
    return {
        "excluded": "query and catalogue rows with the same canonical mono PCM16 SHA-256",
        "duplicate_file_id_groups": [[rows[i]["file_id"] for i in group] for group in groups.values()
                                     if len(group) > 1],
        "scaler_refit_per_query": True,
        "variants": {key: metrics(len(rows), *hits) for key, hits in counts.items()},
    }


def main():
    dataset = (ROOT / os.getenv("DATASET_DIR", "dataset")).resolve()
    rows, scaler, state = catalogue()
    assert state == {"value": "complete"} and len(rows) == scaler["sample_count"] == 524
    assert all(row["feature_version"] == FEATURE_VERSION for row in rows)
    raw = np.where([row["feature_valid"] for row in rows], [row["features_raw"] for row in rows], np.nan)
    mean, scale = np.asarray(scaler["mean"]), np.asarray(scaler["scale"])
    rolloff = rolloff_sql()
    assert rolloff["reference_count"] == rolloff["valid_rolloff_count"] == len(rows)
    np.testing.assert_allclose(rolloff["average_file_rolloff_mean_hz"], [mean[78], np.mean(raw[:, 78])],
                               rtol=1e-7)
    direct_bass, _ = extract_features(dataset / next(row["relative_path"] for row in rows
                                                     if row["file_id"] == "DB_062"))
    rolloff["remeasured_db_062_rolloff_mean_hz"] = float(direct_bass[78])
    np.testing.assert_allclose(rolloff["db_062_rolloff_mean_hz"], direct_bass[78], rtol=1e-7)
    cases, external = external_analysis(rows, raw, mean, scale)
    print("External (only known-label queries):", external, flush=True)
    internal = internal_analysis(rows, raw, dataset)
    print("Internal duplicate-aware leave-one-out:", internal["variants"], flush=True)
    evidence = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "feature_version": FEATURE_VERSION, "reference_count": len(rows),
        "rolloff": rolloff, "temporal_distribution": temporal_distribution(rows, raw, mean, scale),
        "variants": {
            "baseline": "saved PostgreSQL embeddings and the saved scaler",
            "drop_blocks": "set the selected group's coordinates to zero on both vectors and repeat L2",
            "half_temporal": "multiply coordinates 87–90 by 0.5 on both vectors and repeat L2",
            "clip_temporal_z_3": "clip z of coordinates 87–90 to [-3, 3] on both sides before block scaling and L2",
        },
        "external_queries": cases, "external_known_label_metrics": external, "internal_leave_one_out": internal,
    }
    path = ROOT / "test_audio" / "phan_tich_xep_hang.json"
    path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print("Evidence written to", path)


if __name__ == "__main__":
    main()
