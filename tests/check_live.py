"""Tái lập bằng chứng YC3–YC4 với ứng dụng đang chạy ở 127.0.0.1:8000.

Tại gốc dự án: python -X utf8 -m tests.check_live --output test_audio/ket_qua_truy_van.json
"""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
import math
import os
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen
import warnings
import wave

import librosa
import numpy as np
import soundfile

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from app.db import connect
from app.features import (FEATURE_BLOCKS, FEATURE_DIMENSIONS, FEATURE_VERSION, RAW_DIMENSIONS,
                          SR, extract_features, normalize_query, normalize_reference)

BASE = "http://127.0.0.1:8000"
AUDIO_EXTENSIONS = {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac"}
CSV_FIELDS = {
    "File_ID": "file_id", "New_Name": "new_name", "Original_Name": "original_name",
    "Instrument": "instrument", "Family": "family", "Excitation_Method": "excitation_method",
    "Pitch": "pitch", "Dynamics": "dynamics", "Technique": "technique",
    "Drive_File_ID": "drive_file_id", "View_URL": "view_url", "Duration_s": "duration_s",
}
VSCO = "https://github.com/sgossner/VSCO-2-CE/blob/master/Strings/Solo%20Contrabass/SusNV/"
VCSL = "https://github.com/sgossner/VCSL/blob/master/Chordophones/Composite%20Chordophones/Concert%20Harp/"
QUERIES = (
    ("Violin-440Hz.ogg", "Violin", "https://commons.wikimedia.org/wiki/File:Violin-440Hz.ogg"),
    ("BKCtbss_SusNV_A1_v3_rr1.wav", "Double Bass", VSCO + "BKCtbss_SusNV_A1_v3_rr1.wav"),
    ("KSHarp_A2_mf1.wav", "Harp", VCSL + "KSHarp_A2_mf1.wav"),
    ("KSHarp_A4_mf1.wav", "Harp", VCSL + "KSHarp_A4_mf1.wav"),
)


def upload(name, content):
    boundary = "cbir-integration-boundary"
    header = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
              "Content-Type: application/octet-stream\r\n\r\n").encode()
    body = header + content + f"\r\n--{boundary}--\r\n".encode()
    request = Request(BASE + "/api/search", data=body,
                      headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urlopen(request, timeout=120) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        with error:
            body = error.read().decode("utf-8", errors="replace")
            if error.headers.get_content_type() == "application/json":
                return error.code, json.loads(body)
            return error.code, body


def check_results(result):
    rows = result["results"]
    assert len(rows) == len({row["file_id"] for row in rows}) == 5
    assert [row["rank"] for row in rows] == [1, 2, 3, 4, 5]
    scores = [row["similarity"] for row in rows]
    assert all(math.isfinite(score) and -1 <= score <= 1 for score in scores)
    assert scores == sorted(scores, reverse=True)
    return rows


def catalogue():
    # Lấy thứ tự cùng với API để đối chiếu cả trường hợp bằng điểm.
    with connect() as conn:
        rows = conn.execute("SELECT * FROM audio_files ORDER BY indexed_at, file_id").fetchall()
        scaler = conn.execute("SELECT * FROM feature_scaler WHERE feature_version=%s",
                              (FEATURE_VERSION,)).fetchone()
        state = conn.execute("SELECT value FROM index_state WHERE name='dataset_indexed'").fetchone()
    return rows, scaler, state


def file_sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def pcm_sha256(path):
    # So sánh tín hiệu đã tiền xử lý để loại cả bản trùng được đóng gói khác định dạng.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        samples, _ = librosa.load(path, sr=SR, mono=True, dtype=np.float64)
    pcm = np.clip(np.rint(samples * 32768), -32768, 32767).astype("<i2")
    return hashlib.sha256(pcm.tobytes()).hexdigest()


def verify_catalogue(dataset, rows, scaler, state):
    metadata = dataset / "metadata.csv"
    with metadata.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == list(CSV_FIELDS)
        records = list(reader)
    csv_rows = {row["File_ID"]: row for row in records}

    paths = {path.relative_to(dataset).as_posix() for path in dataset.rglob("*")
             if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS}
    assert len(rows) == len(records) == len(csv_rows) == len(paths) == scaler["sample_count"] == 524
    assert paths == {row["relative_path"] for row in rows}
    assert state == {"value": "complete"}
    assert len(scaler["mean"]) == len(scaler["scale"]) == RAW_DIMENSIONS
    assert all(math.isfinite(v) for v in scaler["mean"] + scaler["scale"])

    counts = Counter()
    files_by_hash = defaultdict(list)
    rows_by_pcm = defaultdict(list)
    names = set()
    for row in rows:
        source = csv_rows[row["file_id"]]
        path = dataset / row["relative_path"]
        assert path.name == row["new_name"]
        for csv_field, db_field in CSV_FIELDS.items():
            expected = float(source[csv_field]) if csv_field == "Duration_s" else source[csv_field]
            assert row[db_field] == expected, (row["file_id"], db_field)
        assert row["feature_version"] == FEATURE_VERSION
        assert row["sample_rate"] == SR
        assert len(row["features_raw"]) == len(row["feature_valid"]) == RAW_DIMENSIONS
        assert len(row["embedding"]) == FEATURE_DIMENSIONS
        assert all(math.isfinite(v) for v in row["features_raw"] + row["embedding"])
        assert math.isclose(np.linalg.norm(row["embedding"]), 1.0, abs_tol=1e-6)
        counts[row["instrument"]] += 1
        files_by_hash[file_sha256(path)].append(row["relative_path"])
        rows_by_pcm[pcm_sha256(path)].append(row["file_id"])
        names.update((row["new_name"].casefold(), row["original_name"].casefold()))

    evidence = {
        "file": "dataset/metadata.csv", "sha256": file_sha256(metadata),
        "csv_columns": list(CSV_FIELDS), "csv_rows": len(csv_rows),
        "matched_database_rows_all_columns": len(rows), "matched_files": len(paths),
        "instrument_counts": dict(counts), "reference_sample_count": scaler["sample_count"],
        "canonical_pcm_format": "mono, 22050 Hz, signed little-endian PCM16 (librosa load, round and clip)",
        "distinct_file_sha256": len(files_by_hash), "distinct_canonical_pcm_sha256": len(rows_by_pcm),
        "duplicate_file_sha256_paths": [group for group in files_by_hash.values() if len(group) > 1],
        "duplicate_canonical_pcm_file_ids": [group for group in rows_by_pcm.values() if len(group) > 1],
        "stored_feature_version": scaler["feature_version"], "sample_rate": SR,
        "complete_raw_and_validity_lengths_90": len(rows), "complete_embedding_length_86": len(rows),
        "finite_features_and_unit_embedding_rows": len(rows), "index_state": state["value"],
        "scaler_updated_at_utc": scaler["updated_at"].astimezone(timezone.utc).isoformat(timespec="seconds"),
        "scaler_mean_dimensions": len(scaler["mean"]), "scaler_scale_dimensions": len(scaler["scale"]),
    }
    return evidence, names, files_by_hash, rows_by_pcm


def verify_external_query(query, dataset, rows, scaler, counts, names, files_by_hash, rows_by_pcm):
    filename, instrument, source = query
    path = ROOT / "test_audio" / filename
    digest, pcm_digest = file_sha256(path), pcm_sha256(path)
    membership = {
        "matches_catalogue_filename": filename.casefold() in names,
        "matches_catalogue_file_sha256": digest in files_by_hash,
        "canonical_pcm_sha256": pcm_digest,
        "matches_catalogue_canonical_pcm_sha256": pcm_digest in rows_by_pcm,
        "reference_recordings_of_query_instrument": counts.get(instrument, 0),
    }
    assert not any(v for k, v in membership.items() if k.startswith("matches_"))
    status, result = upload(filename, path.read_bytes())
    assert status == 200, (filename, result)
    assert result["filename"] == filename and result["indexed_count"] == len(rows)
    assert result["feature_version"] == FEATURE_VERSION
    hits = check_results(result)

    # Tính độc lập từ tệp truy vấn và các vector đã lưu, sau đó đối chiếu phản hồi HTTP.
    raw, duration = extract_features(path)
    assert math.isclose(duration, result["query_duration_s"], abs_tol=1e-8)
    mean, scale = np.asarray(scaler["mean"]), np.asarray(scaler["scale"])
    active = slice(FEATURE_DIMENSIONS)
    embedding = normalize_query(raw[active], mean[active], scale[active])
    matrix = np.asarray([row["embedding"] for row in rows], dtype=np.float64)
    scores = matrix @ embedding
    order = np.argsort(-scores, kind="stable")[:5]
    assert [hit["file_id"] for hit in hits] == [rows[i]["file_id"] for i in order]
    np.testing.assert_allclose([hit["similarity"] for hit in hits],
                               np.clip(scores[order], -1, 1), atol=1e-10, rtol=1e-10)

    audio_checks = []
    for hit, index in zip(hits, order):
        assert all(v == rows[index][k] for k, v in hit.items() if k in rows[index]), hit
        url = "/audio/" + quote(hit["relative_path"])
        request = Request(BASE + url, headers={"Range": "bytes=0-99"})
        with urlopen(request, timeout=15) as response, (dataset / hit["relative_path"]).open("rb") as file:
            payload = response.read()
            assert response.status == 206 and len(payload) == 100 and payload == file.read(100)
            audio_checks.append({"file_id": hit["file_id"], "url": url, "http_status": response.status,
                                 "content_range": response.headers["Content-Range"], "bytes_verified": len(payload)})

    # Lưu từng tọa độ để tính lại cosine bằng tay. Các tổng dùng số chưa làm tròn.
    winner = rows[order[0]]
    top = matrix[order[0]]
    products = embedding * top
    contributions = [float(products[start:end].sum()) for _, start, end in FEATURE_BLOCKS]
    assert math.isclose(sum(contributions), scores[order[0]], abs_tol=1e-12)
    z = np.divide(np.where(np.isfinite(raw), raw, mean) - mean, scale,
                  out=np.zeros_like(raw), where=scale >= 1e-8)
    details = result["details"]
    np.testing.assert_allclose(np.asarray(details["raw"], dtype=float), raw, equal_nan=True)
    np.testing.assert_allclose(details["normalized"], embedding)
    np.testing.assert_allclose(details["top_embedding"], top)
    np.testing.assert_allclose([g["contribution"] for g in details["groups"]], contributions)
    assert math.isclose(details["cosine_unclipped"], scores[order[0]], abs_tol=1e-12)
    audio_info = soundfile.info(path)
    return {
        "instrument": instrument, "source": source, "sha256": digest,
        "source_audio": {"format": audio_info.format, "sample_rate": audio_info.samplerate,
                         "channels": audio_info.channels},
        "has_same_instrument_in_catalogue": instrument in counts,
        "http_status": status, "api_response": result, "audio_range_checks": audio_checks,
        "catalogue_membership": membership,
        "dimensions": [
            {"dimension": j + 1, "raw": float(raw[j]) if np.isfinite(raw[j]) else None,
             "mean": m, "scale": s, "z": zj, "query_embedding": q, "top1_embedding": e, "product": p}
            for j, (m, s, zj, q, e, p) in enumerate(zip(mean.tolist(), scale.tolist(),
                  z.tolist(), embedding.tolist(), top.tolist(), products.tolist()))
        ],
        "top1_block_contributions": contributions, "top1_reference_features_raw": winner["features_raw"],
        "top1_reference_feature_valid": winner["feature_valid"],
    }


def evaluate_internal(rows, rows_by_pcm, *, ranking_dimensions=FEATURE_DIMENSIONS):
    labels = np.array([row["instrument"] for row in rows])
    ids = np.array([row["file_id"] for row in rows])
    measured = np.where([row["feature_valid"] for row in rows], [row["features_raw"] for row in rows], np.nan)
    measured = measured[:, :ranking_dimensions]
    same_pcm = {fid: group for group in rows_by_pcm.values() for fid in group}
    per_query = []
    for i, fid in enumerate(ids):
        # Mỗi lượt tính lại scaler; bỏ cả bản truy vấn và mọi bản sao PCM trùng với nó.
        included = ~np.isin(ids, same_pcm[fid])
        mean, scale, embedded = normalize_reference(measured[included])
        scores = np.einsum("ij,j->i", embedded, normalize_query(measured[i], mean, scale))
        order = np.argsort(-scores, kind="stable")
        relevant = labels[included][order] == labels[i]
        positions = np.flatnonzero(relevant) + 1
        per_query.append({
            "file_id": str(fid), "instrument": str(labels[i]),
            "reference_size": int(included.sum()), "excluded_file_ids": ids[~included].tolist(),
            "top5_file_ids": ids[included][order[:5]].tolist(),
            "top1_hit": bool(relevant[0]), "top5_label_hits": int(relevant[:5].sum()),
            "average_precision": float(np.mean(np.arange(1, len(positions) + 1) / positions)),
            "reciprocal_rank": float(1 / positions[0]),
        })

    def aggregate(group):
        return {
            "queries": len(group), "top1_hits": sum(r["top1_hit"] for r in group),
            "top5_label_hits": sum(r["top5_label_hits"] for r in group),
            "P@5": sum(r["top5_label_hits"] for r in group) / (5 * len(group)),
            "MAP": float(np.mean([r["average_precision"] for r in group])),
            "MRR": float(np.mean([r["reciprocal_rank"] for r in group])),
        }

    total = aggregate(per_query)
    return {
        "queries": total["queries"], "top1_hits": total["top1_hits"],
        "top5_label_hits": total["top5_label_hits"], "overall_precision_at_5": total["P@5"],
        "mean_average_precision": total["MAP"], "mean_reciprocal_rank": total["MRR"],
        "excluded": "query row and any other row with the same canonical mono PCM16 SHA-256",
        "scaler_refit_per_query": True,
        "reference_size_distribution": dict(Counter(r["reference_size"] for r in per_query)),
        "by_instrument": {label: aggregate([r for r in per_query if r["instrument"] == label])
                          for label in dict.fromkeys(labels.tolist())},
        "per_query": per_query,
    }


def check_other_http_cases(dataset, rows):
    # Truy vấn lại một MP3 có sẵn cho mỗi nhạc cụ chỉ kiểm tra đường ống, không dùng đo chất lượng.
    seen = set()
    for row in rows:
        if row["instrument"] in seen:
            continue
        seen.add(row["instrument"])
        path = dataset / row["relative_path"]
        status, result = upload(path.name, path.read_bytes())
        assert status == 200, result
        winner = check_results(result)[0]
        assert winner["file_id"] == row["file_id"] and winner["similarity"] > 0.9999, winner

    signal = (np.sin(2 * np.pi * 330 * np.arange(SR) / SR) * 16000).astype("<i2")
    stream = io.BytesIO()
    with wave.open(stream, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(SR)
        output.writeframes(signal.tobytes())
    status, result = upload("new_unlabelled.wav", stream.getvalue())
    assert status == 200, result
    check_results(result)

    invalid = {}
    for name, content, expected in [("bad.txt", b"bad", 415), ("empty.wav", b"", 400),
                                    ("bad.wav", b"not audio", 422), ("tiny-bad.wav", b"bad", 422)]:
        status, response = upload(name, content)
        assert status == expected, (name, status, response)
        invalid[name] = status
    return {"self_query_count": len(seen), "synthetic_unlabelled_http_status": 200, "invalid_uploads": invalid}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Ghi đầy đủ kết quả kiểm chứng thành JSON.")
    args = parser.parse_args()
    dataset = (ROOT / os.getenv("DATASET_DIR", "dataset")).resolve()
    with urlopen(BASE + "/health", timeout=15) as response:
        health = json.load(response)
    assert health["status"] == "ok" and health["indexed"] == 524 and health["instruments"] == 7, health
    with urlopen(BASE, timeout=15) as response:
        assert response.status == 200 and b"/api/search" in response.read()

    before = catalogue()
    rows, scaler, _ = before
    verification, names, files_by_hash, rows_by_pcm = verify_catalogue(dataset, *before)
    counts = verification["instrument_counts"]
    assert health["instrument_counts"] == counts
    assert health["feature_version"] == FEATURE_VERSION and health["feature_dimensions"] == FEATURE_DIMENSIONS
    assert health["raw_feature_dimensions"] == RAW_DIMENSIONS
    assert health["sample_rate"] == SR
    print(f"PASS PostgreSQL and metadata: 524 rows, 7 instruments, {RAW_DIMENSIONS} raw features, "
          f"{FEATURE_DIMENSIONS} ranking dimensions", flush=True)
    queries = []
    for query in QUERIES:
        case = verify_external_query(query, dataset, rows, scaler, counts, names, files_by_hash, rows_by_pcm)
        queries.append(case)
        ranked = case["api_response"]["results"]
        print(f"PASS external query and audio ranges: {query[0]}: "
              + ", ".join(f"{r['file_id']} {r['similarity']:.6f}" for r in ranked), flush=True)
    for key, membership_key in (
        ("test_files_matching_new_or_original_name", "matches_catalogue_filename"),
        ("test_files_matching_file_sha256", "matches_catalogue_file_sha256"),
        ("test_files_matching_canonical_pcm_sha256", "matches_catalogue_canonical_pcm_sha256"),
    ):
        verification[key] = sum(case["catalogue_membership"][membership_key] for case in queries)

    known = [case for case in queries if case["has_same_instrument_in_catalogue"]]
    outside = {
        "queries": len(queries), "successful_http_queries": len(queries),
        "matching_catalogue_results": sum(len(q["audio_range_checks"]) for q in queries),
        "verified_playback_ranges": sum(len(q["audio_range_checks"]) for q in queries),
        "known_instrument_queries": len(known), "unknown_instrument_queries": len(queries) - len(known),
        "known_top1_hits": sum(q["api_response"]["results"][0]["instrument"] == q["instrument"] for q in known),
        "known_top5_label_hits": sum(r["instrument"] == q["instrument"] for q in known
                                     for r in q["api_response"]["results"]),
        "known_top5_positions": 5 * len(known),
    }
    outside["known_precision_at_5"] = outside["known_top5_label_hits"] / outside["known_top5_positions"]

    http_checks = check_other_http_cases(dataset, rows)
    assert catalogue() == before, "HTTP queries changed catalogue or scaler"
    stored = next(row for row in rows if row["file_id"] == "VN_001")
    fresh, _ = extract_features(dataset / stored["relative_path"])
    np.testing.assert_allclose([fresh[0], fresh[78]], [stored["features_raw"][0], stored["features_raw"][78]],
                               rtol=1e-6)
    evaluation = evaluate_internal(rows, rows_by_pcm)
    print(f"PASS duplicate-aware leave-one-out: {evaluation['top1_hits']}/{evaluation['queries']} Top-1, "
          f"{evaluation['top5_label_hits']}/{5 * evaluation['queries']} Top-5 label hits", flush=True)

    if args.output:
        evidence = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "runtime": {"python": sys.version.split()[0], "numpy": np.__version__,
                        "librosa": librosa.__version__, "soundfile": soundfile.__version__},
            "health": health, "dataset_file_count": len(rows), "feature_version": FEATURE_VERSION,
            "queries": queries, "catalogue_and_scaler_unchanged": True, "catalogue_verification": verification,
            "external_evaluation": outside, "internal_leave_one_out": evaluation, "other_http_checks": http_checks,
            "feature_storage_check": {
                "file_id": stored["file_id"], "path": stored["relative_path"],
                "current_version": FEATURE_VERSION, "current_db_mfcc0_mean": stored["features_raw"][0],
                "current_db_rolloff_mean_hz": stored["features_raw"][78], "remeasured_mfcc0_mean": float(fresh[0]),
                "remeasured_rolloff_mean_hz": float(fresh[78]),
            },
        }
        args.output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                               encoding="utf-8")
        print(f"Evidence written to {args.output}")


if __name__ == "__main__":
    main()
