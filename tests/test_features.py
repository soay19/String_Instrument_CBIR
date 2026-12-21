import tempfile
import unittest
from pathlib import Path

import numpy as np
from audioread import NoBackendError
from scipy.io.wavfile import write

from app.features import (
    FEATURE_CATALOG,
    FRAME,
    HOP,
    LOG1P_INDICES,
    N_FFT,
    SR,
    extract_features,
    impute_features,
    impute_raw_features,
    normalize_query,
    normalize_reference,
    spectrum_features,
    transform_features,
)


class FeatureTests(unittest.TestCase):
    def test_v6_keeps_full_signal_duration_and_active_mask(self):
        tone = 0.3 * np.sin(2 * np.pi * 440 * np.arange(4 * SR) / SR)
        signal = np.r_[np.zeros(SR), tone, np.zeros(SR)]
        with tempfile.TemporaryDirectory() as directory:
            original = Path(directory) / "original.wav"
            tone_only = Path(directory) / "tone_only.wav"
            write(original, SR, signal)
            write(tone_only, SR, tone)
            measured, duration = extract_features(original)
            expected_tone, _ = extract_features(tone_only)
        self.assertEqual(duration, 6.0)
        self.assertEqual(measured.shape, (90,))
        # Không cắt lặng biên & không cắt 3 giây: 10% cuối (0.6s) là im lặng nên tail_ratio ~ 0.
        self.assertLess(measured[88], 1e-6)
        # RMS mask (-35 dB) bỏ qua khung lặng nên Centroid & Rolloff bám sát tín hiệu tone gốc.
        self.assertAlmostEqual(measured[76], expected_tone[76], delta=10.0)
        self.assertAlmostEqual(measured[78], 452.2, delta=25.0)

    def test_real_dataset_and_self_retrieval(self):
        samples = [next(folder.glob("*.mp3")) for folder in sorted(Path("dataset").iterdir()) if folder.is_dir()]
        raw = np.stack([extract_features(path)[0] for path in samples])
        self.assertEqual(raw.shape, (7, 90))
        self.assertFalse(np.isinf(raw).any())
        self.assertTrue(((raw[:, 88] >= 0) & (raw[:, 88] <= 1)).all())
        mean, scale, embeddings = normalize_reference(raw)
        for index, vector in enumerate(raw):
            scores = embeddings @ normalize_query(vector, mean, scale)
            self.assertEqual(int(np.argmax(scores)), index)
            self.assertAlmostEqual(float(scores[index]), 1.0, places=6)

    def test_report_v6_formulas_on_synthetic_tone(self):
        self.assertEqual((FRAME, HOP, N_FFT), (551, 220, 1024))
        y = np.sin(2 * np.pi * 440 * np.arange(SR) / SR)
        result = spectrum_features(y)
        frames = np.stack([y[start:start + 551] for start in range(0, len(y) - 550, 220)], axis=1)
        spec = np.abs(np.fft.rfft(frames * np.hamming(551)[:, None], n=1024, axis=0))
        np.testing.assert_allclose(result["chroma"].sum(axis=0), 1.0)
        self.assertEqual(int(np.argmax(result["chroma"].mean(axis=1))), 9)
        # v6 quy định Flux là tổng bình phương hiệu phổ biên độ (không lấy căn bậc hai).
        np.testing.assert_allclose(result["flux"], np.sum(np.diff(spec, axis=1) ** 2, axis=0))
        expected = np.exp(np.mean(np.log(spec + 1e-12), axis=0)) / (spec.mean(axis=0) + 1e-12)
        np.testing.assert_allclose(result["flatness"], expected)
        crossings = np.sum(np.diff(frames >= 0, axis=0), axis=0) / 550
        np.testing.assert_allclose(result["zcr"], crossings)

    def test_missing_values_use_reference_statistics_and_log_domain(self):
        raw = np.zeros((3, 90))
        raw[:, 86] = [0.0, np.nan, np.expm1(2.0)]  # log1p index -> mean(T) = 1.0
        raw[:, 87] = [2.0, np.nan, 4.0]             # linear index -> mean = 3.0
        raw[:, 89] = np.nan                         # all missing -> fallback 0
        mean, scale, embedded = normalize_reference(raw)
        self.assertAlmostEqual(mean[86], 1.0, places=6)
        self.assertAlmostEqual(mean[87], 3.0, places=6)
        self.assertEqual(mean[89], 0.0)
        filled_t = impute_features(transform_features(raw), mean)
        self.assertAlmostEqual(filled_t[1, 86], 1.0, places=6)
        filled_raw = impute_raw_features(raw[1], mean)
        self.assertAlmostEqual(filled_raw[86], np.expm1(1.0), places=6)
        self.assertAlmostEqual(filled_raw[87], 3.0, places=6)
        self.assertTrue(np.isfinite(filled_raw).all())
        self.assertTrue(np.isfinite(embedded).all())
        np.testing.assert_allclose(normalize_query(raw[1], mean, scale), embedded[1])
        self.assertIn(86, LOG1P_INDICES)

    def test_feature_catalog_covers_all_90_dimensions(self):
        self.assertEqual(len(FEATURE_CATALOG), 90)
        self.assertEqual([r["dim_index"] for r in FEATURE_CATALOG], list(range(1, 91)))
        self.assertTrue(all(r["role"] in {"Tương đồng", "Phân biệt"} for r in FEATURE_CATALOG))
        self.assertTrue(all(r["formula"] and r["purpose"] and r["column_name"] for r in FEATURE_CATALOG))

    def test_silence_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "silence.wav"
            write(path, SR, np.zeros(SR, dtype=np.float32))
            with self.assertRaises(ValueError):
                extract_features(path)

    def test_corrupt_file_can_be_removed_while_decode_error_propagates(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.wav"
            path.write_bytes(b"bad")
            with self.assertRaises(NoBackendError):
                try:
                    extract_features(path)
                finally:
                    path.unlink()

    def test_constant_dimensions_do_not_affect_new_queries(self):
        raw = np.zeros((3, 90))
        raw[:, 0] = [-1.0, 0.0, 1.0]
        mean, scale, _ = normalize_reference(raw)
        query = raw[2].copy()
        query[1:] = 100.0
        normalized = normalize_query(query, mean, scale)
        np.testing.assert_array_equal(normalized[1:], 0.0)
        self.assertAlmostEqual(normalized[0], 1.0, places=6)


if __name__ == "__main__":
    unittest.main()
