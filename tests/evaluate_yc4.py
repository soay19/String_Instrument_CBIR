"""Đánh giá YC4 theo hai tập nguồn ngoài và đối chứng giữ riêng cao độ.

Chạy tại thư mục dự án: python -X utf8 -m tests.evaluate_yc4
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

# Tránh mỗi tác vụ trích rút song song tự khởi tạo nhiều luồng BLAS.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import librosa
import numpy as np
import soundfile

from app.db import connect
from app.features import FEATURE_VERSION, FRAME, HOP, SR, extract_features, normalize_query, normalize_reference
from tests.check_live import ROOT, file_sha256

MODELS = ("production", "mfcc", "mfcc_chroma", "trim_35db", "cap_3s", "peak_095", "all")
PREPROCESSING = MODELS[3:]
MFCC = np.arange(26)
MFCC_CHROMA = np.r_[MFCC, 52:76]
FIELDS = ("instrument", "pitch_midi", "excitation_method")
NOTE_OFFSETS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def midi_pitch(value):
    """Cao độ tuyệt đối, so bằng số bán cung kể cả các tên nốt tương đương."""
    match = re.fullmatch(r"([A-Ga-g])([#b]?)(-?\d+)", (value or "").strip().replace("♯", "#").replace("♭", "b"))
    if not match:
        return None
    letter, accidental, octave = match.groups()
    return 12 * (int(octave) + 1) + NOTE_OFFSETS[letter.upper()] + {"": 0, "#": 1, "b": -1}[accidental]


def with_labels(row):
    row = {**row, "pitch_midi": midi_pitch(row.get("pitch"))}
    for field in ("instrument", "excitation_method"):
        row[field] = (row.get(field) or "").strip() or None
    return row


def read_manifest(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        records = [with_labels(row) for row in csv.DictReader(stream)]
    if not 30 <= len(records) <= 50:
        raise ValueError(f"Cần từ 30 đến 50 tệp ngoài kho, hiện có {len(records)}.")
    groups = defaultdict(set)
    seen = set()
    for row in records:
        folder = path.parent.resolve()
        audio_path = (folder / row["filename"]).resolve()
        if not audio_path.is_relative_to(folder) or not audio_path.is_file() or audio_path in seen:
            raise ValueError(f"Đường dẫn âm thanh sai hoặc trùng: {row['filename']}")
        seen.add(audio_path)
        if row["split"] not in {"validation", "test"}:
            raise ValueError(f"Tập không hợp lệ: {row['split']}")
        if not row["source_group"] or not row["source_url"]:
            raise ValueError(f"Thiếu bằng chứng nguồn: {row['filename']}")
        groups[row["split"]].add(row["source_group"])
    if not groups["validation"] or not groups["test"] or groups["validation"] & groups["test"]:
        raise ValueError("Validation và test cần có nhóm nguồn riêng.")
    return records


def preprocess(signal, name):
    if name in ("trim_35db", "all"):
        trimmed, _ = librosa.effects.trim(signal, top_db=35, frame_length=1024, hop_length=HOP)
        # Giữ mẫu hợp lệ khi khoảng còn lại ngắn hơn một khung đặc trưng.
        if len(trimmed) >= FRAME:
            signal = trimmed
    if name in ("cap_3s", "all"):
        signal = signal[:3 * SR]
    if name in ("peak_095", "all"):
        signal = signal * (0.95 / np.max(np.abs(signal)))
    return signal


def extract_variants(paths, measure_original=False):
    with TemporaryDirectory(prefix="yc4-audio-") as temp:
        folder = Path(temp)

        def measure(item):
            i, path = item
            signal, _ = librosa.load(path, sr=SR, mono=True, dtype=np.float64)
            pcm = np.clip(np.rint(signal * 32768), -32768, 32767).astype("<i2")
            hashes = {"sha256": file_sha256(path), "canonical_pcm16_sha256": hashlib.sha256(pcm.tobytes()).hexdigest()}
            vectors = {"production": extract_features(path)[0]} if measure_original else {}
            wav = folder / f"{i}.wav"
            for variant in PREPROCESSING:
                # WAV double giữ tín hiệu float64; khâu PCM16 và DSP do hàm của web thực hiện.
                soundfile.write(wav, preprocess(signal, variant), SR, subtype="DOUBLE")
                vectors[variant] = extract_features(wav)[0]
            return vectors, hashes

        with ThreadPoolExecutor(max_workers=4) as executor:
            return list(executor.map(measure, enumerate(paths)))


def read_catalogue():
    with connect() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        rows = conn.execute("SELECT * FROM audio_files WHERE feature_version=%s ORDER BY indexed_at,file_id",
                            (FEATURE_VERSION,)).fetchall()
        scaler = conn.execute("SELECT * FROM feature_scaler WHERE feature_version=%s", (FEATURE_VERSION,)).fetchone()
        state = conn.execute("SELECT value FROM index_state WHERE name='dataset_indexed'").fetchone()
    if state != {"value": "complete"} or not scaler or scaler["sample_count"] != len(rows) or len(rows) != 524:
        raise ValueError("Cần lập chỉ mục đủ 524 tệp trước khi đánh giá.")
    return [with_labels(row) for row in rows], scaler


def unit(vectors):
    return vectors / np.maximum(np.linalg.norm(vectors, axis=-1, keepdims=True), 1e-12)


def top5(scores, rows):
    order = np.argsort(-scores, kind="stable")[:5]
    return [{"file_id": rows[j]["file_id"], "pitch": rows[j]["pitch"], "similarity": float(np.clip(scores[j], -1, 1)),
             **{field: rows[j][field] for field in FIELDS}} for j in order]


def rank_metrics(retrievals, field, available_values):
    annotated = [(query[field], results) for query, results in retrievals if query[field] is not None]
    usable = [(label, results) for label, results in annotated if label in available_values]
    first = sum(results[0][field] == label for label, results in usable)
    five = sum(r[field] == label for label, results in usable for r in results)
    return {
        "queries": len(retrievals), "labeled_queries": len(annotated), "eligible_queries": len(usable),
        "missing_label_queries": len(retrievals) - len(annotated),
        "label_absent_from_catalogue_queries": len(annotated) - len(usable),
        "top1_hits": first, "top1_total": len(usable), "top1": first / len(usable) if usable else None,
        "top5_hits": five, "top5_total": len(usable) * 5, "precision_at_5": five / (len(usable) * 5) if usable else None,
    }


def confusion_matrix(retrievals, query_labels, reference_labels):
    counts = Counter((query["instrument"], results[0]["instrument"])
                     for query, results in retrievals if query["instrument"] is not None)
    return {
        "actual_labels": query_labels,
        "predicted_labels": reference_labels,
        "counts": [[counts[(actual, predicted)] for predicted in reference_labels] for actual in query_labels],
    }


def evaluate_split(records, measurements, rows, scaler, embedded, fitted):
    mean, scale = np.asarray(scaler["mean"]), np.asarray(scaler["scale"])
    options = {field: {row[field] for row in rows if row[field] is not None} for field in FIELDS}
    actual_labels = sorted({row["instrument"] for row in records if row["instrument"] is not None})
    reference_labels = sorted(options["instrument"])
    results = {name: [] for name in MODELS}
    for row, (vectors, _) in zip(records, measurements, strict=True):
        query = normalize_query(vectors["production"], mean, scale)
        scores = {
            "production": embedded @ query,
            "mfcc": fitted["mfcc"] @ unit(query[MFCC]),
            "mfcc_chroma": fitted["mfcc_chroma"] @ unit(query[MFCC_CHROMA]),
        }
        for name in PREPROCESSING:
            center, variation, matrix = fitted[name]
            scores[name] = matrix @ normalize_query(vectors[name], center, variation)
        for name in MODELS:
            results[name].append((row, top5(scores[name], rows)))
    return {
        name: {
            **{field: rank_metrics(pairs, field, options[field]) for field in FIELDS},
            "instrument_top1_confusion": confusion_matrix(pairs, actual_labels, reference_labels),
            "per_query": [{"filename": row["filename"], "top5": matches} for row, matches in pairs],
        }
        for name, pairs in results.items()
    }


def leave_one_pitch_out(rows, raw):
    pitches = np.array([row["pitch_midi"] if row["pitch_midi"] is not None else -100 for row in rows])
    results = []
    for pitch in sorted(set(pitches) - {-100}):
        # Không cho nốt cùng MIDI ở bất kỳ nhạc cụ nào vào kho của lượt giữ riêng.
        is_reference = (pitches != pitch) & (pitches != -100)
        reference = [row for row, keep in zip(rows, is_reference) if keep]
        mean, scale, matrix = normalize_reference(raw[is_reference])
        known = {row["instrument"] for row in reference}
        for i in np.flatnonzero(pitches == pitch):
            scores = matrix @ normalize_query(raw[i], mean, scale)
            nearest = top5(scores, reference)
            assert all(row["pitch_midi"] != pitch for row in nearest)
            results.append({"file_id": rows[i]["file_id"], "pitch_midi": int(pitch), "instrument": rows[i]["instrument"],
                            "reference_count": len(reference), "instrument_available": rows[i]["instrument"] in known,
                            "top5": nearest})
    annotated = [(row, row["top5"]) for row in results]
    assert all(row["instrument_available"] for row in results)
    return {"distinct_held_out_pitches": len(set(pitches) - {-100}), "unlabeled_queries_skipped": int(sum(pitches == -100)),
            "instrument": rank_metrics(annotated, "instrument", {row["instrument"] for row in rows}), "per_query": results}


def distinct_evidence(rows, measurements):
    distinct = defaultdict(list)
    for row, (_, hashes) in zip(rows, measurements, strict=True):
        distinct[hashes["canonical_pcm16_sha256"]].append(row["file_id"])
    return {
        "count": len(rows), "canonical_pcm16_distinct": len(distinct),
        "file_sha256_distinct": len({h["sha256"] for _, h in measurements}),
        "canonical_pcm16_duplicates": [group for group in distinct.values() if len(group) > 1],
        "guitar_073": next({"relative_path": row["relative_path"], "original_name": row["original_name"], **hashes}
                           for row, (_, hashes) in zip(rows, measurements, strict=True) if row["file_id"] == "GT_073"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=ROOT / "test_audio" / "external" / "manifest.csv")
    parser.add_argument("--output", type=Path, default=ROOT / "test_audio" / "danh_gia_yc4.json")
    args = parser.parse_args()
    manifest_sha256 = file_sha256(args.manifest)
    manifest = read_manifest(args.manifest)
    dataset = (ROOT / os.getenv("DATASET_DIR", "dataset")).resolve()
    rows, scaler = read_catalogue()
    raw = np.where([row["feature_valid"] for row in rows], [row["features_raw"] for row in rows], np.nan)
    print("Đang đo giữ riêng cao độ...", flush=True)
    pitch_holdout = leave_one_pitch_out(rows, raw)
    print("Pitch holdout", pitch_holdout["instrument"], flush=True)

    embedded = np.asarray([row["embedding"] for row in rows])
    fitted = {"mfcc": unit(embedded[:, MFCC]), "mfcc_chroma": unit(embedded[:, MFCC_CHROMA])}
    print("Đang trích lại 524 tệp theo bốn cách tiền xử lý...", flush=True)
    reference = extract_variants([dataset / row["relative_path"] for row in rows])
    ref_evidence = distinct_evidence(rows, reference)
    reference_hashes = {name: {h[name] for _, h in reference} for name in ("sha256", "canonical_pcm16_sha256")}
    for name in PREPROCESSING:
        fitted[name] = normalize_reference(np.stack([vectors[name] for vectors, _ in reference]))

    split_metrics = {}
    seen_hashes = {"sha256": set(), "canonical_pcm16_sha256": set()}
    manifest_results = []
    for split in ("validation", "test"):
        records = [row for row in manifest if row["split"] == split]
        # Test được mở và đánh giá sau khi đã chốt cấu hình theo validation.
        measured = extract_variants([args.manifest.parent / row["filename"] for row in records], measure_original=True)
        for row, (_, hashes) in zip(records, measured, strict=True):
            for key, value in hashes.items():
                if value in reference_hashes[key] or value in seen_hashes[key]:
                    raise ValueError(f"Tệp ngoài bị trùng nội dung: {row['filename']} ({key})")
                seen_hashes[key].add(value)
            manifest_results.append({**row, **hashes})
        split_metrics[split] = evaluate_split(records, measured, rows, scaler, embedded, fitted)
        counts = {name: (v["instrument"]["top1_hits"], v["instrument"]["top5_hits"])
                  for name, v in split_metrics[split].items()}
        print(split, counts, flush=True)
        if split == "validation":
            assert all(v["instrument"]["eligible_queries"] for v in split_metrics[split].values())
            chosen = max(MODELS, key=lambda name: counts[name])
            print("Selected before test:", chosen, flush=True)

    if file_sha256(args.manifest) != manifest_sha256:
        raise RuntimeError("Manifest đã thay đổi trong khi đánh giá. Hãy chạy lại trên bản đã chốt.")
    evidence = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "feature_version": FEATURE_VERSION, "manifest_sha256": manifest_sha256,
        "catalogue": {**ref_evidence, "metadata_sha256": file_sha256(dataset / "metadata.csv"),
                      "index_scaler_updated_at": scaler["updated_at"].isoformat()},
        "protocol": {
            "comparison_order": MODELS,
            "selection": "Instrument Top-1, then instrument P@5 on validation, then first in fixed comparison order.",
            "known_label_metric": "Each field has its own denominator. It requires a known query label present in the catalogue.",
            "pitch_metric": "Exact MIDI pitch including octave. Enharmonic spellings for the same MIDI number count as equal.",
            "confusion_matrix": "Test and validation count all annotated instruments including any absent from catalogue.",
            "baseline_subspaces": {"mfcc": "1–26", "mfcc_chroma": "1–26 and 53–76"},
            "trim": "librosa.effects.trim, 35 dB below peak frame RMS, 1024-sample frames, 220-sample hop",
            "cap": "first 3 seconds",
            "peak": "peak magnitude 0.95",
            "all": "trim, then cap, then normalize peak",
            "preprocessing_fit": "Apply the same transform to queries and every reference. Scalers use reference vectors only.",
            "pitch_holdout": "Exclude every reference with the query MIDI pitch. Fit scaler and rank on the remaining labeled files.",
        },
        "external_manifest": manifest_results,
        "selected_model": chosen, "external": split_metrics, "leave_one_pitch_out": pitch_holdout,
    }
    with TemporaryDirectory(dir=args.output.parent) as temp:
        pending = Path(temp) / args.output.name
        pending.write_text(json.dumps(evidence, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        pending.replace(args.output)
    print("Evidence written to", args.output)


if __name__ == "__main__":
    main()
