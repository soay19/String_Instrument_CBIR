import tempfile
import unittest
from pathlib import Path

import numpy as np
import librosa
from audioread import NoBackendError
from scipy.io.wavfile import write

from app.features import (SR, FRAME, HOP, N_FFT, extract_features, normalize_query,
                          normalize_reference, impute_features, spectrum_features)


class FeatureTests(unittest.TestCase):
    def test_default_extraction_applies_three_stages_and_keeps_raw_features(self):
        tone = 0.3 * np.sin(2 * np.pi * 440 * np.arange(4 * SR) / SR)
        signal = np.r_[np.zeros(SR), tone, np.zeros(SR)]
        trimmed, _ = librosa.effects.trim(signal, top_db=35, frame_length=1024, hop_length=HOP)
        processed = trimmed[:3 * SR]
        processed = processed * (0.95 / np.max(np.abs(processed)))
        with tempfile.TemporaryDirectory() as directory:
            original = Path(directory) / "original.wav"
            preprocessed = Path(directory) / "preprocessed.wav"
            write(original, SR, signal)
            write(preprocessed, SR, processed)
            measured, duration = extract_features(original)
            expected, _ = extract_features(preprocessed, preprocessing=None)
        self.assertEqual(duration, 6.0)
        self.assertEqual(measured.shape, (90,))
        np.testing.assert_allclose(measured, expected)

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
            self.assertAlmostEqual(float(scores[index]), 1, places=6)

    def test_report_formulas_on_synthetic_tone(self):
        # Independent direct formula checks prevent returning to library defaults.
        self.assertEqual((FRAME, HOP, N_FFT), (551, 220, 1024))
        y = np.sin(2 * np.pi * 440 * np.arange(SR) / SR)
        result = spectrum_features(y)
        frames = np.stack([y[start:start+551] for start in range(0, len(y)-550, 220)], axis=1)
        spec = np.abs(np.fft.rfft(frames * np.hamming(551)[:, None], n=1024, axis=0))
        np.testing.assert_allclose(result['chroma'].sum(axis=0), 1)
        self.assertEqual(int(np.argmax(result['chroma'].mean(axis=1))), 9)
        np.testing.assert_allclose(result['flux'], np.linalg.norm(np.diff(spec, axis=1), axis=0))
        expected = np.exp(np.mean(np.log(spec + 1e-12), axis=0)) / (spec.mean(axis=0) + 1e-12)
        np.testing.assert_allclose(result['flatness'], expected)
        crossings = np.sum(np.diff(frames >= 0, axis=0), axis=0) / 550
        np.testing.assert_allclose(result['zcr'], crossings)

    def test_missing_values_use_reference_statistics(self):
        raw = np.zeros((3, 90))
        raw[:, 87] = [2, np.nan, 4]
        raw[:, 89] = np.nan  # all missing: explicit zero-variance fallback
        mean, scale, embedded = normalize_reference(raw)
        self.assertEqual(mean[87], 3)
        self.assertEqual(mean[89], 0)
        filled = impute_features(raw, mean)
        self.assertEqual(filled[1, 87], 3)
        self.assertTrue(np.isfinite(filled).all())
        self.assertTrue(np.isfinite(embedded).all())
        np.testing.assert_allclose(normalize_query(raw[1], mean, scale), embedded[1])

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
        raw[:, 0] = [-1, 0, 1]
        mean, scale, _ = normalize_reference(raw)
        query = raw[2].copy()
        query[1:] = 100
        normalized = normalize_query(query, mean, scale)
        np.testing.assert_array_equal(normalized[1:], 0)
        self.assertAlmostEqual(normalized[0], 1)


if __name__ == "__main__":
    unittest.main()
