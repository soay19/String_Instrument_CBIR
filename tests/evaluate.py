"""Đánh giá offline độ chính xác truy hồi của cấu hình report-90-v6 (không cần PostgreSQL).

Chạy tại thư mục gốc: .\\.venv\\Scripts\\python.exe -X utf8 -m tests.evaluate
Kết quả ghi vào: test_audio/danh_gia_v6.json
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from app.features import (
    FEATURE_DIMENSIONS,
    FEATURE_VERSION,
    RAW_DIMENSIONS,
    extract_features,
    normalize_query,
    normalize_reference,
    ranking_embedding,
)

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "dataset"
MANIFEST = ROOT / "test_audio" / "external" / "manifest.csv"
OUTPUT = ROOT / "test_audio" / "danh_gia_v6.json"

DEMO_FILES = (
    ("test_audio/Violin-440Hz.ogg", "Violin", "Bowed"),
    ("test_audio/BKCtbss_SusNV_A1_v3_rr1.wav", "Double Bass", "Bowed"),
    ("test_audio/KSHarp_A2_mf1.wav", "Harp (ngoài kho)", "Plucked"),
    ("test_audio/KSHarp_A4_mf1.wav", "Harp (ngoài kho)", "Plucked"),
    ("test_audio/external/vcsl-dan-tranh-Csharp2-mf-1.wav", "Đàn tranh (ngoài kho)", "Plucked"),
    ("test_audio/external/vcsl-dan-tranh-Csharp4-mf-1.wav", "Đàn tranh (ngoài kho)", "Plucked"),
)


def _read_catalogue_meta() -> dict[str, dict[str, str]]:
    with (DATASET / "metadata.csv").open(encoding="utf-8-sig", newline="") as f:
        return {r["New_Name"].casefold(): r for r in csv.DictReader(f) if r.get("New_Name")}


def _score_queries(items: list[dict]) -> dict:
    n = len(items)
    inst_t1 = sum(x["inst_top1"] for x in items)
    inst_p5 = sum(x["inst_hits_5"] for x in items)
    exc_t1 = sum(x["exc_top1"] for x in items)
    exc_p5 = sum(x["exc_hits_5"] for x in items)
    return {
        "queries": n,
        "instrument_top1_hits": inst_t1,
        "instrument_top1": round(inst_t1 / n, 4) if n else 0.0,
        "instrument_p5_hits": inst_p5,
        "instrument_p5_total": 5 * n,
        "instrument_p5": round(inst_p5 / (5 * n), 4) if n else 0.0,
        "excitation_top1_hits": exc_t1,
        "excitation_top1": round(exc_t1 / n, 4) if n else 0.0,
        "excitation_p5_hits": exc_p5,
        "excitation_p5_total": 5 * n,
        "excitation_p5": round(exc_p5 / (5 * n), 4) if n else 0.0,
    }


def main():
    meta_map = _read_catalogue_meta()
    files = sorted(DATASET.rglob("*.mp3"))
    cat_meta = []
    raw_list = []
    for p in files:
        m = meta_map[p.name.casefold()]
        vec, dur = extract_features(p)
        cat_meta.append({
            "file_id": m["File_ID"],
            "relative_path": p.relative_to(DATASET).as_posix(),
            "instrument": m["Instrument"],
            "excitation_method": m["Excitation_Method"],
            "pitch": m["Pitch"],
            "technique": m["Technique"],
            "duration_s": dur,
        })
        raw_list.append(vec)

    raw_matrix = np.stack(raw_list)
    mean, scale, emb_matrix = normalize_reference(raw_matrix)
    emb_matrix = ranking_embedding(emb_matrix)

    # (a) LOO nội bộ: loại chính bản thu đó khỏi ứng viên (lưu ý scaler được fit trên toàn kho 524 mẫu).
    sim_loo = emb_matrix @ emb_matrix.T
    np.fill_diagonal(sim_loo, -2.0)
    loo_items = []
    loo_by_inst: dict[str, list[dict]] = defaultdict(list)
    for i, meta in enumerate(cat_meta):
        top5 = np.argsort(-sim_loo[i], kind="stable")[:5]
        item = {
            "file_id": meta["file_id"],
            "instrument": meta["instrument"],
            "inst_top1": int(cat_meta[top5[0]]["instrument"] == meta["instrument"]),
            "inst_hits_5": int(sum(cat_meta[j]["instrument"] == meta["instrument"] for j in top5)),
            "exc_top1": int(cat_meta[top5[0]]["excitation_method"] == meta["excitation_method"]),
            "exc_hits_5": int(sum(cat_meta[j]["excitation_method"] == meta["excitation_method"] for j in top5)),
        }
        loo_items.append(item)
        loo_by_inst[meta["instrument"]].append(item)

    loo_summary = {
        "note": "LOO loại chính tệp truy vấn khỏi danh sách ứng viên; scaler (mean, scale) fit trên toàn bộ 524 bản thu tham chiếu.",
        "overall": _score_queries(loo_items),
        "by_instrument": {k: _score_queries(v) for k, v in sorted(loo_by_inst.items())},
    }

    # (b) 48 bản thu ngoài kho trong manifest.csv
    with MANIFEST.open(encoding="utf-8-sig", newline="") as f:
        ext_rows = list(csv.DictReader(f))

    ext_items = []
    ext_by_split: dict[str, list[dict]] = defaultdict(list)
    ext_by_inst: dict[str, list[dict]] = defaultdict(list)
    for r in ext_rows:
        p = ROOT / "test_audio" / "external" / r["filename"]
        q_raw, q_dur = extract_features(p)
        q_emb = ranking_embedding(normalize_query(q_raw, mean, scale))
        sims = emb_matrix @ q_emb
        top5 = np.argsort(-sims, kind="stable")[:5]
        item = {
            "filename": r["filename"],
            "split": r["split"],
            "instrument": r["instrument"],
            "excitation_method": r["excitation_method"],
            "duration_s": round(q_dur, 4),
            "inst_top1": int(cat_meta[top5[0]]["instrument"] == r["instrument"]),
            "inst_hits_5": int(sum(cat_meta[j]["instrument"] == r["instrument"] for j in top5)),
            "exc_top1": int(cat_meta[top5[0]]["excitation_method"] == r["excitation_method"]),
            "exc_hits_5": int(sum(cat_meta[j]["excitation_method"] == r["excitation_method"] for j in top5)),
            "top5": [
                {
                    "rank": rank,
                    "file_id": cat_meta[j]["file_id"],
                    "instrument": cat_meta[j]["instrument"],
                    "excitation_method": cat_meta[j]["excitation_method"],
                    "cosine": round(float(np.clip(sims[j], -1.0, 1.0)), 6),
                }
                for rank, j in enumerate(top5, 1)
            ],
        }
        ext_items.append(item)
        ext_by_split[r["split"]].append(item)
        ext_by_inst[r["instrument"]].append(item)

    external_summary = {
        "note": "Trọng số 9 nhóm alpha của report-90-v6 kế thừa từ báo cáo 2 (đã được chọn trên dữ liệu phát triển), nên kết quả ngoài kho cần lưu ý nguy cơ khớp quá mức.",
        "overall": _score_queries(ext_items),
        "by_split": {k: _score_queries(v) for k, v in sorted(ext_by_split.items())},
        "by_instrument": {k: _score_queries(v) for k, v in sorted(ext_by_inst.items())},
        "per_query": ext_items,
    }

    # (c) 6 tệp demo
    demo_results = []
    for rel, label, exc in DEMO_FILES:
        p = ROOT / rel
        q_raw, q_dur = extract_features(p)
        q_emb = ranking_embedding(normalize_query(q_raw, mean, scale))
        sims = emb_matrix @ q_emb
        top5 = np.argsort(-sims, kind="stable")[:5]
        rows = [
            {
                "rank": rank,
                "file_id": cat_meta[j]["file_id"],
                "instrument": cat_meta[j]["instrument"],
                "excitation_method": cat_meta[j]["excitation_method"],
                "pitch": cat_meta[j]["pitch"],
                "cosine": round(float(np.clip(sims[j], -1.0, 1.0)), 6),
            }
            for rank, j in enumerate(top5, 1)
        ]
        demo_results.append({
            "path": rel,
            "label": label,
            "excitation_method": exc,
            "duration_s": round(q_dur, 4),
            "plucked_in_top5": sum(x["excitation_method"] == "Plucked" for x in rows),
            "top5": rows,
        })

    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "feature_version": FEATURE_VERSION,
        "raw_dimensions": RAW_DIMENSIONS,
        "ranking_dimensions": FEATURE_DIMENSIONS,
        "catalogue_count": len(cat_meta),
        "internal_loo": loo_summary,
        "external": external_summary,
        "demo_files": demo_results,
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    ov_loo = loo_summary["overall"]
    ov_ext = external_summary["overall"]
    print(f"=== EVALUATION {FEATURE_VERSION} ({len(cat_meta)} catalogue files) ===")
    print(f"Internal LOO: Inst Top-1={ov_loo['instrument_top1_hits']}/{ov_loo['queries']} ({ov_loo['instrument_top1']*100:.1f}%), "
          f"Inst P@5={ov_loo['instrument_p5_hits']}/{ov_loo['instrument_p5_total']} ({ov_loo['instrument_p5']*100:.1f}%), "
          f"Exc Top-1={ov_loo['excitation_top1_hits']}/{ov_loo['queries']} ({ov_loo['excitation_top1']*100:.1f}%)")
    print(f"External ALL: Inst Top-1={ov_ext['instrument_top1_hits']}/{ov_ext['queries']} ({ov_ext['instrument_top1']*100:.1f}%), "
          f"Inst P@5={ov_ext['instrument_p5_hits']}/{ov_ext['instrument_p5_total']} ({ov_ext['instrument_p5']*100:.1f}%), "
          f"Exc Top-1={ov_ext['excitation_top1_hits']}/{ov_ext['queries']} ({ov_ext['excitation_top1']*100:.1f}%), "
          f"Exc P@5={ov_ext['excitation_p5_hits']}/{ov_ext['excitation_p5_total']} ({ov_ext['excitation_p5']*100:.1f}%)")
    for sp, s in sorted(external_summary["by_split"].items()):
        print(f"  External [{sp}]: Inst Top-1={s['instrument_top1_hits']}/{s['queries']} ({s['instrument_top1']*100:.1f}%), "
              f"Inst P@5={s['instrument_p5_hits']}/{s['instrument_p5_total']} ({s['instrument_p5']*100:.1f}%), "
              f"Exc Top-1={s['excitation_top1_hits']}/{s['queries']} ({s['excitation_top1']*100:.1f}%)")
    print("External by instrument:")
    for inst, s in sorted(external_summary["by_instrument"].items()):
        print(f"  {inst:12s}: Top-1={s['instrument_top1_hits']}/{s['queries']}, P@5={s['instrument_p5_hits']}/{s['instrument_p5_total']}, Exc Top-1={s['excitation_top1_hits']}/{s['queries']}")
    print("6 Demo files:")
    for d in demo_results:
        t1 = d["top5"][0]
        print(f"  {d['path']} [{d['label']}]: Top1={t1['file_id']} {t1['instrument']} cos={t1['cosine']:.6f} | Plucked={d['plucked_in_top5']}/5")
    print(f"Saved: {OUTPUT}")


if __name__ == "__main__":
    main()
