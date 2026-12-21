"""Trích rút đặc trưng và nạp dữ liệu vào lược đồ PostgreSQL 8 bảng chuẩn 3NF."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path

import numpy as np

from app.db import connect, initialize
from app.features import (
    FEATURE_CATALOG,
    FEATURE_DIMENSIONS,
    FEATURE_VERSION,
    LOG1P_INDICES,
    RAW_DIMENSIONS,
    SR,
    WEIGHT_GROUPS,
    extract_features,
    impute_raw_features,
    normalize_reference,
    ranking_embedding,
)

INSTRUMENT_INFO = {
    "Violin": {
        "family": "Strings",
        "primary_excitation": "Bowed",
        "typical_pitch_range": "G3–E7",
        "acoustic_notes": "Thân nhỏ nhất họ kéo vĩ, âm sắc sáng, centroid/rolloff cao nhất nhóm Bowed.",
    },
    "Viola": {
        "family": "Strings",
        "primary_excitation": "Bowed",
        "typical_pitch_range": "C3–E6",
        "acoustic_notes": "Âm vực thấp hơn Violin một quãng 5, màu âm ấm hơn; kho có 70 bản kéo vĩ và 5 bản pizzicato.",
    },
    "Cello": {
        "family": "Strings",
        "primary_excitation": "Bowed",
        "typical_pitch_range": "C2–A5",
        "acoustic_notes": "Thân cộng hưởng lớn, âm trung trầm dày, độ ngân ổn định với attack kéo dài.",
    },
    "Double Bass": {
        "family": "Strings",
        "primary_excitation": "Bowed",
        "typical_pitch_range": "E1–G4",
        "acoustic_notes": "Nhạc cụ lớn và trầm nhất bộ dây, centroid và rolloff thấp nhất toàn kho.",
    },
    "Guitar": {
        "family": "Strings",
        "primary_excitation": "Plucked",
        "typical_pitch_range": "E2–E6",
        "acoustic_notes": "Đàn gảy thùng gỗ rỗng, khởi âm nhanh, suy giảm biên độ tự nhiên kéo dài.",
    },
    "Banjo": {
        "family": "Strings",
        "primary_excitation": "Plucked",
        "typical_pitch_range": "C3–A5",
        "acoustic_notes": "Mặt cộng hưởng màng căng tạo tiếng gảy sắc, centroid cao và tắt âm rất nhanh.",
    },
    "Mandolin": {
        "family": "Strings",
        "primary_excitation": "Plucked",
        "typical_pitch_range": "G3–E7",
        "acoustic_notes": "Dây kim loại đôi âm vực cao tương tự Violin nhưng khởi âm sắc và nhiều năng lượng tần cao.",
    },
}

TECHNIQUE_DESCRIPTIONS = {
    "arco-normal": "Kéo vĩ thông thường, âm sắc ổn định.",
    "normal": "Gảy bình thường không dùng kỹ thuật đặc biệt.",
    "tremolo": "Rung nhanh liên tục bằng cách kéo vĩ hoặc gảy lặp lại.",
    "molto-vibrato": "Rung cao độ biên độ rộng khi kéo vĩ.",
    "non-vibrato": "Kéo vĩ thẳng, không rung cao độ.",
    "con-sord": "Gắn tiêu âm (mute) làm tối màu âm và giảm bồi âm cao.",
    "harmonics": "Kỹ thuật âm bội tự nhiên/nhân tạo trên đàn gảy.",
    "natural-harmonic": "Âm bội tự nhiên bằng cách chạm nhẹ tại nút sóng dây buông.",
    "artificial-harmonic": "Âm bội nhân tạo bằng cách chặn một nốt và chạm nút sóng phía trên.",
    "arco-glissando": "Trượt cao độ liên tục khi kéo vĩ.",
    "arco-detache": "Kéo từng nốt tách rời nhau dứt khoát.",
    "arco-legato": "Kéo nối liền các nốt mượt mà.",
    "arco-spiccato": "Nảy vĩ nhẹ trên dây tạo âm ngắn sắc nét.",
    "arco-staccato": "Kéo ngắn ngắt âm rõ ràng.",
    "arco-sul-ponticello": "Kéo sát ngựa đàn, tăng mạnh bồi âm cao và độ sắc.",
    "arco-sul-tasto": "Kéo phía trên cần đàn, âm mềm và dịu hơn.",
    "arco-col-legno-battuto": "Gõ nhẹ bằng cán gỗ cây vĩ lên dây.",
    "arco-col-legno-tratto": "Kéo bằng cán gỗ cây vĩ tạo âm xước nhẹ.",
    "arco-major-trill": "Láy rền nhanh giữa hai nốt cách nhau một cung.",
    "pizz-normal": "Búng dây bằng ngón tay (pizzicato) trên nhạc cụ họ kéo vĩ.",
    "pizz-glissando": "Trượt cao độ sau khi búng dây.",
    "snap-pizz": "Búng mạnh dây đập vào cần đàn (Bartók pizzicato).",
}


def read_metadata(dataset: Path) -> dict[str, dict[str, str]]:
    candidates = [dataset / "Metadata_CSDL_NhacCuBoDay - Untitled.csv", dataset / "metadata.csv"]
    for source in candidates:
        if source.is_file():
            with source.open(encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            return {row["New_Name"].casefold(): row for row in rows if row.get("New_Name")}
    return {}


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _group_weights_json() -> str:
    return json.dumps(
        [{"name": name, "start": s + 1, "end": e, "alpha": alpha} for name, s, e, alpha in WEIGHT_GROUPS],
        ensure_ascii=False,
    )


def index_dataset(dataset: Path, force: bool = False):
    dataset = dataset.resolve()
    metadata = read_metadata(dataset)
    files = sorted(
        p for p in dataset.rglob("*")
        if p.is_file() and p.suffix.lower() in {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac"}
    )
    if not files:
        raise RuntimeError(f"Không tìm thấy tệp âm thanh trong {dataset}")

    initialize()
    errors = []
    raw_rows = []
    with connect() as conn:
        previous = {} if force else {
            r["relative_path"]: (
                np.where(r["feature_valid"], r["features_raw"], np.nan),
                r["duration_s"],
                r["file_size_bytes"],
                r["sha256"],
            )
            for r in conn.execute(
                """SELECT af.relative_path, af.duration_s, af.file_size_bytes, af.sha256,
                          f.features_raw, f.feature_valid
                   FROM audio_files af
                   JOIN audio_features f ON f.file_id = af.file_id
                   WHERE f.feature_version = %s""",
                (FEATURE_VERSION,),
            ).fetchall()
        }

    for path in files:
        rel = path.relative_to(dataset).as_posix()
        meta = metadata.get(path.name.casefold(), {})
        fid = meta.get("File_ID") or path.stem
        try:
            if rel in previous:
                feat_arr, duration, file_size, sha = previous[rel]
                feature = np.asarray(feat_arr, dtype=np.float64)
            else:
                feature, duration = extract_features(path)
                file_size = path.stat().st_size
                sha = _file_sha256(path)
            raw_rows.append((path, rel, meta, fid, feature, duration, file_size, sha))
        except Exception as exc:  # keep indexing the rest of the catalogue
            errors.append({"file": rel, "error": str(exc)})

    if not raw_rows:
        raise RuntimeError("Không trích xuất được đặc trưng cho file nào.")

    raw_matrix = np.stack([r[4] for r in raw_rows])
    mean, scale, embeddings = normalize_reference(raw_matrix)
    embeddings = ranking_embedding(embeddings)
    validity = np.isfinite(raw_matrix)
    raw_imputed = np.stack([impute_raw_features(row, mean) for row in raw_matrix])

    # Gom danh mục nhạc cụ và kỹ thuật từ dữ liệu thực tế
    instruments_to_upsert: dict[str, tuple] = {}
    techniques_to_upsert: dict[str, tuple] = {}
    for path, _, meta, _, _, _, _, _ in raw_rows:
        inst = (meta.get("Instrument") or path.parent.name).strip()
        info = INSTRUMENT_INFO.get(inst, {})
        exc_raw = (meta.get("Excitation_Method") or info.get("primary_excitation") or "Bowed").strip()
        instruments_to_upsert[inst] = (
            inst,
            (meta.get("Family") or info.get("family") or "Strings").strip(),
            info.get("primary_excitation") or exc_raw,
            info.get("typical_pitch_range"),
            info.get("acoustic_notes"),
        )
        tech = (meta.get("Technique") or "").strip()
        if tech:
            techniques_to_upsert[tech] = (
                tech,
                TECHNIQUE_DESCRIPTIONS.get(tech, f"Kỹ thuật biểu diễn {tech}."),
            )

    audio_file_params = []
    audio_feature_params = []
    for row, vec_raw, emb, valid in zip(raw_rows, raw_imputed, embeddings, validity):
        path, rel, meta, fid, _, duration, file_size, sha = row
        inst = (meta.get("Instrument") or path.parent.name).strip()
        info = INSTRUMENT_INFO.get(inst, {})
        exc_method = (meta.get("Excitation_Method") or info.get("primary_excitation") or "Bowed").strip()
        tech = (meta.get("Technique") or "").strip() or None
        dur_val = float(meta["Duration_s"]) if meta.get("Duration_s") else float(duration)
        audio_file_params.append((
            fid,
            rel,
            meta.get("New_Name") or path.name,
            meta.get("Original_Name") or path.name,
            inst,
            exc_method,
            meta.get("Pitch") or None,
            meta.get("Dynamics") or None,
            tech,
            dur_val,
            SR,
            int(file_size) if file_size is not None else None,
            sha,
            meta.get("Drive_File_ID") or None,
            meta.get("View_URL") or None,
        ))

        raw_list = [float(x) for x in vec_raw]
        emb_list = [float(x) for x in emb]
        valid_list = [bool(x) for x in valid]
        audio_feature_params.append((
            fid,
            FEATURE_VERSION,
            raw_list[0:13],
            raw_list[13:26],
            raw_list[26:39],
            raw_list[39:52],
            raw_list[52:64],
            raw_list[64:76],
            raw_list[76],  # centroid_mean_hz
            raw_list[77],  # centroid_std_hz
            raw_list[78],  # rolloff_mean_hz
            raw_list[79],  # rolloff_std_hz
            raw_list[80],  # flux_mean
            raw_list[81],  # flux_std
            raw_list[82],  # zcr_mean
            raw_list[83],  # zcr_std
            raw_list[84],  # flatness_mean
            raw_list[85],  # flatness_std
            raw_list[86],  # attack_time_s
            raw_list[87],  # attack_slope
            raw_list[88],  # tail_ratio
            raw_list[89],  # onset_count
            raw_list,
            valid_list,
            emb_list,
            emb_list,      # embedding_cube via cube(%s::float8[])
        ))

    catalog_params = [
        (
            item["dim_index"],
            item["column_name"],
            item["feature_name"],
            item["group_name"],
            item["role"],
            item["unit"],
            item["formula"],
            item["purpose"],
        )
        for item in FEATURE_CATALOG
    ]
    log_dims_1based = [i + 1 for i in LOG1P_INDICES]

    with connect() as conn:
        with conn.cursor() as cur:
            # 1. Upsert danh mục (bảo toàn FK với query_logs)
            cur.executemany(
                """INSERT INTO instruments (name, family, primary_excitation, typical_pitch_range, acoustic_notes)
                   VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (name) DO UPDATE SET
                     family = EXCLUDED.family,
                     primary_excitation = EXCLUDED.primary_excitation,
                     typical_pitch_range = EXCLUDED.typical_pitch_range,
                     acoustic_notes = EXCLUDED.acoustic_notes""",
                list(instruments_to_upsert.values()),
            )
            if techniques_to_upsert:
                cur.executemany(
                    """INSERT INTO techniques (name, description)
                       VALUES (%s, %s)
                       ON CONFLICT (name) DO UPDATE SET description = EXCLUDED.description""",
                    list(techniques_to_upsert.values()),
                )
            cur.executemany(
                """INSERT INTO feature_catalog
                     (dim_index, column_name, feature_name, group_name, role, unit, formula, purpose)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (dim_index) DO UPDATE SET
                     column_name = EXCLUDED.column_name,
                     feature_name = EXCLUDED.feature_name,
                     group_name = EXCLUDED.group_name,
                     role = EXCLUDED.role,
                     unit = EXCLUDED.unit,
                     formula = EXCLUDED.formula,
                     purpose = EXCLUDED.purpose""",
                catalog_params,
            )

            # 2. Upsert feature_scaler (không DELETE để không phá FK từ query_logs)
            cur.execute(
                """INSERT INTO feature_scaler
                     (feature_version, dimensions, mean, scale, log_dims, group_weights, sample_count, updated_at)
                   VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, NOW())
                   ON CONFLICT (feature_version) DO UPDATE SET
                     dimensions = EXCLUDED.dimensions,
                     mean = EXCLUDED.mean,
                     scale = EXCLUDED.scale,
                     log_dims = EXCLUDED.log_dims,
                     group_weights = EXCLUDED.group_weights,
                     sample_count = EXCLUDED.sample_count,
                     updated_at = NOW()""",
                (
                    FEATURE_VERSION,
                    FEATURE_DIMENSIONS,
                    mean.tolist(),
                    scale.tolist(),
                    log_dims_1based,
                    _group_weights_json(),
                    len(raw_rows),
                ),
            )

            # 3. Làm mới audio_files (CASCADE xuống audio_features; query_logs.top1_file_id tự SET NULL)
            cur.execute("DELETE FROM audio_files")

            # 4. Nạp hàng loạt bằng executemany
            cur.executemany(
                """INSERT INTO audio_files
                     (file_id, relative_path, new_name, original_name, instrument_name,
                      excitation_method, pitch, dynamics, technique_name, duration_s,
                      sample_rate, file_size_bytes, sha256, drive_file_id, view_url)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                audio_file_params,
            )
            cur.executemany(
                """INSERT INTO audio_features
                     (file_id, feature_version,
                      mfcc_mean, mfcc_std, delta_mfcc_mean, delta_mfcc_std, chroma_mean, chroma_std,
                      centroid_mean_hz, centroid_std_hz, rolloff_mean_hz, rolloff_std_hz,
                      flux_mean, flux_std, zcr_mean, zcr_std, flatness_mean, flatness_std,
                      attack_time_s, attack_slope, tail_ratio, onset_count,
                      features_raw, feature_valid, embedding, embedding_cube)
                   VALUES (
                      %s, %s,
                      %s, %s, %s, %s, %s, %s,
                      %s, %s, %s, %s,
                      %s, %s, %s, %s, %s, %s,
                      %s, %s, %s, %s,
                      %s, %s, %s, cube(%s::float8[])
                   )""",
                audio_feature_params,
            )

            # 5. Đánh dấu hoàn tất
            cur.execute(
                """INSERT INTO index_state (name, value, updated_at)
                   VALUES ('dataset_indexed', 'complete', NOW())
                   ON CONFLICT (name) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()"""
            )

    # Cập nhật thống kê cho bộ tối ưu truy vấn và chỉ mục GiST
    with connect() as conn:
        conn.autocommit = True
        conn.execute("ANALYZE instruments")
        conn.execute("ANALYZE techniques")
        conn.execute("ANALYZE audio_files")
        conn.execute("ANALYZE audio_features")
        conn.execute("ANALYZE feature_catalog")

    error_file = dataset.parent / "index_errors.json"
    error_file.write_text(json.dumps(errors, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"Indexed {len(raw_rows)}/{len(files)} audio files; {len(errors)} failed; "
        f"version = {FEATURE_VERSION}; dimensions = {RAW_DIMENSIONS} (GiST cube ready)."
    )
    if errors:
        print(f"See {error_file}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extract and index audio features into PostgreSQL")
    parser.add_argument("--dataset", type=Path, default=Path(os.getenv("DATASET_DIR", "dataset")))
    parser.add_argument("--force", action="store_true", help="Re-extract all audio and rebuild the scaler")
    args = parser.parse_args()
    index_dataset(args.dataset, force=args.force)
