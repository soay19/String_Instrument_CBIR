"""Validate persistence parameters without requiring a running PostgreSQL."""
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
    def test_missing_measurements_are_filled_and_validity_is_saved(self):
        a = np.arange(90, dtype=float)
        b = a + 2
        b[87] = np.nan
        connection = MagicMock()
        connection.__enter__.return_value = connection
        with tempfile.TemporaryDirectory() as root:
            dataset = Path(root) / 'dataset'
            dataset.mkdir()
            for name in ('a.wav', 'b.wav'):
                (dataset / name).write_bytes(b'fixture; decoder is mocked')
            with patch('app.indexer.initialize'), \
                    patch('app.indexer.connect', return_value=connection), \
                    patch('app.indexer.extract_features', side_effect=[(a, 1.0), (b, 2.0)]), \
                    contextlib.redirect_stdout(io.StringIO()):
                index_dataset(dataset, force=True)
        calls = connection.execute.call_args_list
        insertions = [call.args for call in calls if 'INSERT INTO audio_files' in call.args[0]]
        self.assertEqual(len(insertions), 2)
        for sql, params in insertions:
            self.assertEqual(sql.count('%s'), len(params))
            self.assertEqual(params[14], FEATURE_VERSION)
            self.assertEqual(len(params[15]), 90)
            self.assertTrue(np.isfinite(params[15]).all())
            self.assertTrue(np.isfinite(params[16]).all())
            self.assertEqual(len(params[16]), 86)
            self.assertAlmostEqual(np.linalg.norm(params[16]), 1.0)
            self.assertEqual(len(params[17]), 90)
        self.assertEqual(insertions[1][1][15][87], a[87])
        self.assertFalse(insertions[1][1][17][87])
        self.assertTrue(insertions[0][1][17][87])


if __name__ == '__main__':
    unittest.main()
