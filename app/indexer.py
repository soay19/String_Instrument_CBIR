"""Populate PostgreSQL from the supplied instrument folders and CSV metadata."""
from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path

import numpy as np

from app.db import connect, initialize
from app.features import (FEATURE_DIMENSIONS, FEATURE_VERSION, RAW_DIMENSIONS, SR,
                          extract_features, normalize_reference, impute_features, ranking_embedding)


def read_metadata(dataset: Path):
    candidates = [dataset / "Metadata_CSDL_NhacCuBoDay - Untitled.csv", dataset / "metadata.csv"]
    for source in candidates:
        if source.is_file():
            with source.open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            return {row["New_Name"].casefold(): row for row in rows if row.get("New_Name")}
    return {}


def index_dataset(dataset: Path, force: bool = False):
    dataset = dataset.resolve()
    metadata = read_metadata(dataset)
    files = sorted(p for p in dataset.rglob("*") if p.is_file() and p.suffix.lower() in {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac"})
    if not files:
        raise RuntimeError(f"Không tìm thấy tệp âm thanh trong {dataset}")
    initialize()
    errors = []
    raw_rows = []
    with connect() as conn:
        # Khôi phục NaN theo mặt nạ để lượt tính scaler mới chỉ lấy các giá trị đo được.
        previous = {} if force else {r["relative_path"]: (
            np.where(r["feature_valid"], r["features_raw"], np.nan), r["duration_s"])
            for r in conn.execute("SELECT relative_path,features_raw,feature_valid,duration_s FROM audio_files WHERE feature_version=%s", (FEATURE_VERSION,)).fetchall()}
    for path in files:
        rel = path.relative_to(dataset).as_posix()
        meta = metadata.get(path.name.casefold(), {})
        fid = meta.get("File_ID") or path.stem
        try:
            if rel in previous:
                feature, duration = np.asarray(previous[rel][0], dtype=np.float64), previous[rel][1]
            else:
                feature, duration = extract_features(path)
            raw_rows.append((path, rel, meta, fid, feature, duration))
        except Exception as exc:  # keep indexing the rest of the catalogue
            errors.append({"file": rel, "error": str(exc)})
    if not raw_rows:
        raise RuntimeError("Không trích xuất được đặc trưng cho file nào.")
    raw = np.stack([r[4] for r in raw_rows])
    mean, scale, embeddings = normalize_reference(raw)
    embeddings = ranking_embedding(embeddings)
    validity = np.isfinite(raw)
    raw = impute_features(raw, mean)
    with connect() as conn:
        # Công bố dữ liệu và scaler cùng trong một giao dịch để truy vấn dùng một bộ nhất quán.
        conn.execute("DELETE FROM audio_files")
        conn.execute("DELETE FROM feature_scaler")
        conn.execute("""INSERT INTO feature_scaler(feature_version,mean,scale,sample_count)
          VALUES (%s,%s,%s,%s)""", (FEATURE_VERSION, mean.tolist(), scale.tolist(), len(raw_rows)))
        for row, vector, embedding, valid in zip(raw_rows, raw, embeddings, validity):
            path, rel, meta, fid, _, duration = row
            conn.execute("""INSERT INTO audio_files
              (file_id,relative_path,new_name,original_name,instrument,family,excitation_method,
               pitch,dynamics,technique,drive_file_id,view_url,duration_s,sample_rate,
               feature_version,features_raw,embedding,feature_valid)
              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
              (fid, rel, meta.get("New_Name", path.name), meta.get("Original_Name", path.name),
               meta.get("Instrument") or path.parent.name, meta.get("Family"), meta.get("Excitation_Method"),
               meta.get("Pitch"), meta.get("Dynamics"), meta.get("Technique"), meta.get("Drive_File_ID"),
               meta.get("View_URL"), float(meta["Duration_s"]) if meta.get("Duration_s") else duration,
               SR, FEATURE_VERSION, vector.tolist(), embedding.tolist(), valid.tolist()))
        conn.execute("""INSERT INTO index_state(name,value) VALUES ('dataset_indexed','complete')
          ON CONFLICT(name) DO UPDATE SET value=EXCLUDED.value,updated_at=NOW()""")
    error_file = dataset.parent / "index_errors.json"
    error_file.write_text(json.dumps(errors, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Indexed {len(raw_rows)}/{len(files)} audio files; {len(errors)} failed; "
          f"raw features = {RAW_DIMENSIONS}, ranking dimensions = {FEATURE_DIMENSIONS}.")
    if errors:
        print(f"See {error_file}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extract and index audio features into PostgreSQL")
    parser.add_argument("--dataset", type=Path, default=Path(os.getenv("DATASET_DIR", "dataset")))
    parser.add_argument("--force", action="store_true", help="Re-extract all audio and rebuild the scaler")
    args = parser.parse_args()
    index_dataset(args.dataset, force=args.force)
