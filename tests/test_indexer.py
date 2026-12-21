"""Kiểm tra indexer nạp đúng schema 8 bảng chuẩn 3NF mà không cần PostgreSQL đang chạy."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np

from app.features import FEATURE_VERSION
from app.indexer import index_dataset


class IndexerTests(unittest.TestCase):
    def test_missing_measurements_are_filled_and_batch_inserted(self):
        a = np.arange(90, dtype=float)
        b = a + 2.0
        b[87] = np.nan

        cursor = MagicMock()
        cursor.__enter__.return_value = cursor
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.cursor.return_value = cursor

        with tempfile.TemporaryDirectory() as root:
            dataset = Path(root) / "dataset"
            dataset.mkdir()
            for name in ("a.wav", "b.wav"):
                (dataset / name).write_bytes(b"fixture; decoder is mocked")
            with patch("app.indexer.initialize"), \
                    patch("app.indexer.connect", return_value=connection), \
                    patch("app.indexer.extract_features", side_effect=[(a, 1.0), (b, 2.0)]), \
                    contextlib.redirect_stdout(io.StringIO()):
                index_dataset(dataset, force=True)

        # Kiểm tra không xoá feature_scaler để giữ toàn vẹn khoá ngoại query_logs
        single_sqls = [c.args[0] for c in cursor.execute.call_args_list]
        self.assertFalse(any("DELETE FROM feature_scaler" in s for s in single_sqls))
        self.assertTrue(any("INSERT INTO feature_scaler" in s and "ON CONFLICT" in s for s in single_sqls))

        batch_calls = {
            c.args[0].splitlines()[0]: c.args[1]
            for c in cursor.executemany.call_args_list
        }
        feat_key = next(k for k in batch_calls if "INSERT INTO audio_features" in k)
        feat_rows = batch_calls[feat_key]
        self.assertEqual(len(feat_rows), 2)
        for params in feat_rows:
            self.assertEqual(params[1], FEATURE_VERSION)
            self.assertEqual(len(params[22]), 90)  # features_raw
            self.assertEqual(len(params[23]), 90)  # feature_valid
            self.assertEqual(len(params[24]), 90)  # embedding
            self.assertEqual(len(params[25]), 90)  # embedding_cube
            self.assertTrue(np.isfinite(params[22]).all())
            self.assertTrue(np.isfinite(params[24]).all())
            self.assertAlmostEqual(np.linalg.norm(params[24]), 1.0, places=6)

        self.assertEqual(feat_rows[1][22][87], a[87])
        self.assertTrue(feat_rows[0][23][87])
        self.assertFalse(feat_rows[1][23][87])


if __name__ == "__main__":
    unittest.main()
