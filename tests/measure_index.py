"""Đo lập chỉ mục toàn bộ kho trong schema và thư mục tạm.

Từ gốc dự án: python -X utf8 -m tests.measure_index --output test_audio/thoi_gian_lap_chi_muc.json
"""

import argparse
from datetime import datetime, timezone
from hashlib import file_digest
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

from app.config import ROOT
from app.db import connect
from app.features import FEATURE_DIMENSIONS, FEATURE_VERSION, RAW_DIMENSIONS


def cpu_name():
    if sys.platform == "win32":
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            return winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    return platform.processor() or platform.machine()


def measure():
    source = (ROOT / os.getenv("DATASET_DIR", "dataset")).resolve()
    schema = "cbir_yc3_bench_" + uuid4().hex
    identifier = sql.Identifier(schema)
    with connect() as db:
        pg_version = db.execute("SHOW server_version").fetchone()["server_version"]
        db.execute(sql.SQL("CREATE SCHEMA {}").format(identifier))

    try:
        # Chỉ dùng schema mới trong tiến trình con, kể cả khi .env trỏ vào CSDL demo.
        dsn = make_conninfo(os.environ["DATABASE_URL"], options=f"-c search_path={schema}")
        env = {**os.environ, "DATABASE_URL": dsn, "OPENBLAS_NUM_THREADS": "1"}
        with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=8) as db:
            active = db.execute("SELECT current_schema() AS name").fetchone()["name"]
        if active != schema:
            raise RuntimeError("Tiến trình lập chỉ mục cần dùng đúng schema tạm.")

        with tempfile.TemporaryDirectory(prefix="cbir-yc3-bench-") as scratch:
            # Mã lập chỉ mục ghi index_errors.json cạnh dataset, nên chép sang thư mục tạm.
            dataset = Path(scratch) / "dataset"
            shutil.copytree(source, dataset)
            with (dataset / "metadata.csv").open("rb") as stream:
                metadata_sha256 = file_digest(stream, "sha256").hexdigest()
            command = [sys.executable, "-X", "utf8", "-m", "app.indexer",
                       "--dataset", str(dataset), "--force"]
            started = perf_counter()
            run = subprocess.run(command, cwd=ROOT, env=env, capture_output=True,
                                 encoding="utf-8", check=True)
            elapsed = perf_counter() - started
            errors = json.loads((dataset.parent / "index_errors.json").read_text(encoding="utf-8"))

        with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=8) as db:
            audio = db.execute("""SELECT count(*) AS rows, count(DISTINCT instrument) AS instruments,
              count(*) FILTER (WHERE array_length(features_raw, 1)=%s
                 AND array_length(feature_valid, 1)=%s) AS complete_raw_and_validity,
              count(*) FILTER (WHERE array_length(embedding, 1)=%s) AS complete_embeddings,
              min(array_length(features_raw, 1)) AS raw_dimensions,
              min(array_length(embedding, 1)) AS ranking_dimensions
              FROM audio_files""", (RAW_DIMENSIONS, RAW_DIMENSIONS, FEATURE_DIMENSIONS)).fetchone()
            scaler = db.execute("SELECT feature_version, sample_count FROM feature_scaler").fetchall()
            state = db.execute("SELECT name, value FROM index_state").fetchall()
            fk = db.execute("""SELECT conname AS name, pg_get_constraintdef(oid) AS definition,
              convalidated AS validated FROM pg_constraint
              WHERE conrelid='audio_files'::regclass AND confrelid='feature_scaler'::regclass
                AND conname='audio_files_feature_version_fkey'""").fetchone()
        assert audio == {"rows": 524, "instruments": 7, "complete_raw_and_validity": 524,
                         "complete_embeddings": 524, "raw_dimensions": RAW_DIMENSIONS,
                         "ranking_dimensions": FEATURE_DIMENSIONS} and errors == [], (audio, errors)
        assert scaler == [{"feature_version": FEATURE_VERSION, "sample_count": 524}], scaler
        assert state == [{"name": "dataset_indexed", "value": "complete"}], state
        assert fk == {"name": "audio_files_feature_version_fkey",
                      "definition": "FOREIGN KEY (feature_version) REFERENCES feature_scaler(feature_version)",
                      "validated": True}, fk
    finally:
        # DROP mặc định RESTRICT bảo vệ mọi đối tượng nằm ngoài ba bảng do lần đo tạo ra.
        tables = sql.SQL(", ").join(sql.Identifier(schema, name)
                                    for name in ("audio_files", "feature_scaler", "index_state"))
        with connect() as db:
            db.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(tables))
            db.execute(sql.SQL("DROP SCHEMA {}").format(identifier))

    return {
        "measured_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "command": "python -X utf8 -m app.indexer --dataset <temporary-copy> --force",
        "measurement": "Elapsed wall time around one fresh indexer subprocess, including process startup, "
                       "schema initialization, decode, extraction, normalization, database commit and error log. "
                       "Staging, result checks and cleanup are outside the timer. The OS cache was not cleared.",
        "elapsed_seconds": round(elapsed, 3),
        "metadata_sha256": metadata_sha256,
        "runtime": {"os_kernel": f"{platform.system()} {platform.version()}",
                    "cpu": cpu_name(), "python": platform.python_version(),
                    "librosa": version("librosa"), "fastapi": version("fastapi"),
                    "numpy": version("numpy"), "postgresql": pg_version, "openblas_num_threads": 1},
        "indexer_stdout": run.stdout.strip(),
        "audio_files": audio,
        "feature_scaler": scaler,
        "index_state": state,
        "foreign_key": fk,
        "index_errors": errors,
        "temporary_schema_removed": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Lưu số đo và kết quả kiểm tra vào JSON.")
    args = parser.parse_args()
    receipt = json.dumps(measure(), ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(receipt, encoding="utf-8")
    print(receipt, end="")


if __name__ == "__main__":
    main()
