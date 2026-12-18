"""Tái lập đối chứng v3 về tiền xử lý và khối thời gian, đối chiếu với đánh giá YC4.

Chạy tại thư mục dự án: python -X utf8 -m tests.diagnose_preprocessing
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from tests import evaluate_yc4 as ev
import numpy as np
from app.features import FEATURE_DIMENSIONS, RAW_DIMENSIONS, impute_features, normalize_query, normalize_reference
from app.indexer import read_metadata
from tests.check_live import ROOT, evaluate_internal, file_sha256


EXAMPLES = (("Violin-440Hz.ogg", "VA_038"), ("BKCtbss_SusNV_A1_v3_rr1.wav", "VA_069"))
DIAGNOSTICS = {"mfcc0_mean": 0, "attack_time_s": 86, "tail_energy_ratio": 88, "onset_count": 89}
WITHOUT_TIME = slice(FEATURE_DIMENSIONS)
HISTORICAL_MODELS = ev.MODELS[:-2]


def subspace_result(query, reference, rows, keep):
    scores = ev.unit(reference[:, keep]) @ ev.unit(query[keep])
    return ev.top5(scores, rows)


def witness(vector, mean, scale):
    filled = impute_features(vector, mean)
    z = (filled - mean) / np.where(scale < 1e-8, 1.0, scale)
    z[scale < 1e-8] = 0.0
    return {name: {"raw": float(vector[i]) if np.isfinite(vector[i]) else None, "z": float(z[i])}
            for name, i in DIAGNOSTICS.items()}


def compare_preprocessing_by_instrument(records, original, processed):
    """Ghép cùng tệp để đếm các hạng đầu đổi đúng/sai sau ba bước tiền xử lý."""
    transitions = {
        (True, True): "correct_both", (False, True): "became_correct",
        (True, False): "became_incorrect", (False, False): "incorrect_both",
    }
    fields = (*transitions.values(), "top5_before", "top5_after")
    by_instrument = {label: dict.fromkeys(fields, 0) for label in sorted({r["instrument"] for r in records})}
    for record, before, after in zip(records, original, processed, strict=True):
        if before["filename"] != record["filename"] or after["filename"] != record["filename"]:
            raise ValueError("Hai xếp hạng phải thuộc cùng một tệp truy vấn.")
        label = record["instrument"]
        before_hits = [r["instrument"] == label for r in before["top5"]]
        after_hits = [r["instrument"] == label for r in after["top5"]]
        counts = by_instrument[label]
        counts[transitions[before_hits[0], after_hits[0]]] += 1
        counts["top5_before"] += sum(before_hits)
        counts["top5_after"] += sum(after_hits)
    totals = {field: sum(row[field] for row in by_instrument.values()) for field in fields}
    return {"by_instrument": by_instrument, "total": totals}


def run(dataset, external_folder, evidence_folder):
    manifest_path = external_folder / "manifest.csv"
    manifest = ev.read_manifest(manifest_path)
    archive = json.loads((evidence_folder / "danh_gia_yc4.json").read_text(encoding="utf-8"))
    historical = json.loads((evidence_folder / "doi_chieu_tien_xu_ly.json").read_text(encoding="utf-8"))
    if (file_sha256(manifest_path) != archive["manifest_sha256"]
            or file_sha256(dataset / "metadata.csv") != archive["catalogue"]["metadata_sha256"]):
        raise ValueError("Manifest hoặc metadata khác bản gắn với kết quả cần kiểm chứng.")

    paths = {p.name.casefold(): p for p in dataset.rglob("*.mp3")}
    metadata = sorted(read_metadata(dataset).values(), key=lambda item: item["File_ID"])
    rows = [ev.with_labels({"file_id": item["File_ID"], "pitch": item["Pitch"],
                            "instrument": item["Instrument"], "excitation_method": item["Excitation_Method"]})
            for item in metadata]
    reference = ev.extract_variants([paths[item["New_Name"].casefold()] for item in metadata])
    print(f"Kho tham chiếu: đã trích lại {len(rows)} tệp cho 5 chế độ tín hiệu.", flush=True)
    signals = ("production", *ev.PREPROCESSING)
    raw = {mode: np.stack([vectors[mode] for vectors, _ in reference]) for mode in signals}
    fitted = {mode: normalize_reference(raw[mode]) for mode in signals}
    identities = {kind: {h[kind] for _, h in reference} for kind in ("sha256", "canonical_pcm16_sha256")}
    if any(len(values) != len(rows) for values in identities.values()):
        raise ValueError("Phát hiện nội dung lặp trong kho.")
    per_split = {}
    checks = {}
    paired_preprocessing = {}
    historical_choice = None
    archived_files = {row["filename"]: row for row in archive["external_manifest"]}
    for split in ("validation", "test"):
        records = [r for r in manifest if r["split"] == split]
        models = ev.MODELS if split == "validation" else tuple(dict.fromkeys(("production", "all", archive["selected_model"])))
        modes = tuple(dict.fromkeys(ev.SIGNAL_MODES[name] for name in models))
        measured = ev.extract_variants([external_folder / r["filename"] for r in records], modes)
        for record, (_, hashes) in zip(records, measured, strict=True):
            for key, value in hashes.items():
                if value in identities[key] or archived_files[record["filename"]][key] != value:
                    raise ValueError(f"Nội dung âm thanh trùng hoặc đã đổi: {record['filename']}")
                identities[key].add(value)
        scores = ev.evaluate_split(records, measured, rows, fitted, models)
        if split == "validation":
            historical_choice = max(HISTORICAL_MODELS, key=lambda m: (scores[m]["instrument"]["top1_hits"],
                                                                    scores[m]["instrument"]["top5_hits"]))
            revised_choice = max(ev.MODELS, key=lambda m: (scores[m]["instrument"]["top1_hits"],
                                                          scores[m]["instrument"]["top5_hits"]))
            if revised_choice != archive["selected_model"]:
                raise ValueError("Cấu hình v4 theo validation khác bản lưu.")
        checks[split] = {}
        for name, archived in archive["external"][split].items():
            result = scores[name]
            actual_rank = [[m["file_id"] for m in p["top5"]] for p in result["per_query"]]
            stored_rank = [[m["file_id"] for m in p["top5"]] for p in archived["per_query"]]
            if actual_rank != stored_rank or any(result[key] != archived[key] for key in (*ev.FIELDS, "instrument_top1_confusion")):
                raise ValueError(f"Xếp hạng khác bản lưu: {split} / {name}")
            checks[split][name] = len(actual_rank) * 5
        paired_preprocessing[split] = compare_preprocessing_by_instrument(
            records, scores["production"]["per_query"], scores["all"]["per_query"])
        by_mode = {}
        for mode in ("production", "all"):
            center, variation, embedded = fitted[mode]
            pairs = []
            for row, (vectors, _) in zip(records, measured, strict=True):
                query = normalize_query(vectors[mode], center, variation)
                pairs.append((row, subspace_result(query, embedded, rows, WITHOUT_TIME)))
            by_mode[mode] = {
                "full": scores[mode]["instrument"],
                "without_time": ev.rank_metrics(pairs, "instrument", {r["instrument"] for r in rows}),
                "without_time_top5": {r["filename"]: [m["file_id"] for m in matches] for r, matches in pairs},
            }
        per_split[split] = by_mode
        if by_mode != historical["instrument_ablation"][split]:
            raise ValueError(f"Số liệu bỏ nhóm thời gian khác bản lưu: {split}")
        print(f"{split}: khớp số liệu đối chứng v3 và đánh giá chính thức v4.", flush=True)

    example_vectors = ev.extract_variants([evidence_folder / name for name, _ in EXAMPLES], ("production", "all"))
    examples = {}
    for (name, fid), (vectors, _) in zip(EXAMPLES, example_vectors, strict=True):
        i = next(i for i, row in enumerate(rows) if row["file_id"] == fid)
        examples[name] = {"original_top1_id": fid}
        for mode in ("production", "all"):
            center, variation, embedded = fitted[mode]
            query = normalize_query(vectors[mode], center, variation)
            examples[name][mode] = {
                "query": witness(vectors[mode], center, variation),
                "original_top1_reference": witness(raw[mode][i], center, variation),
                "reranked_top5": ev.top5(embedded @ query, rows),
            }

    # PostgreSQL lưu REAL[] (float32). Dùng chính độ chính xác đó ở đối chứng nội bộ.
    db_raw = raw["production"].astype(np.float32).astype(np.float64)
    pitch = ev.leave_one_pitch_out(rows, db_raw, ranking_dimensions=RAW_DIMENSIONS)
    by_pcm = {h["canonical_pcm16_sha256"]: [r["file_id"]] for r, (_, h) in zip(rows, reference, strict=True)}
    db_rows = [{**r, "features_raw": v, "feature_valid": np.isfinite(v)} for r, v in zip(rows, db_raw, strict=True)]
    by_file = evaluate_internal(db_rows, by_pcm, ranking_dimensions=RAW_DIMENSIONS)
    if (pitch["instrument"] != historical["internal"]["pitch"]
            or any(by_file[k] != v for k, v in historical["internal"]["file"].items())
            or historical_choice != historical["selected_from_validation"]
            or paired_preprocessing != historical["paired_preprocessing_90d"]):
        raise ValueError("Đối chứng nội bộ hoặc cấu hình đã chọn khác bản lưu.")
    return {
        "feature_version": "report-90-v3", "manifest_sha256": archive["manifest_sha256"],
        "metadata_sha256": archive["catalogue"]["metadata_sha256"], "catalogue_size": len(rows),
        "protocol": "Phân tích bổ sung sau đánh giá. 90D giữ sáu khối. 86D bỏ chiều 87–90 ở cả hai phía rồi chuẩn L2 lại. "
                    "Dùng cùng kho, cùng split và scaler học từ kho riêng cho mỗi cách tiền xử lý. "
                    "Mỗi z tính trước cân bằng khối và L2. Không chọn lại mô hình từ phép đối chứng này.",
        "selected_from_validation": historical_choice, "verified_top5_positions_v4": checks,
        "internal": {"file": {k: by_file[k] for k in ("queries", "top1_hits", "top5_label_hits")},
                     "pitch_groups": pitch["distinct_held_out_pitches"], "pitch": pitch["instrument"]},
        "instrument_ablation": per_split, "diagnostic_examples": examples,
        "paired_preprocessing_90d": paired_preprocessing,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=ROOT / "dataset")
    parser.add_argument("--evidence", type=Path, default=ROOT / "test_audio")
    parser.add_argument("--output", type=Path, help="Ghi kết quả chạy lại vào đường dẫn chỉ định.")
    args = parser.parse_args()
    result = run(args.dataset, args.evidence / "external", args.evidence)
    if args.output is None:
        print("Đã đối chiếu lại kết quả đối chứng và đánh giá.")
        return
    with TemporaryDirectory(dir=args.output.parent) as temp:
        staged = Path(temp) / args.output.name
        staged.write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
        staged.replace(args.output)
    print("Đã ghi", args.output)


if __name__ == "__main__":
    main()
