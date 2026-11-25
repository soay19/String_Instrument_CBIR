"""Stable, report-aligned 90-dimensional audio feature extraction."""
from __future__ import annotations

import warnings
from pathlib import Path

import librosa
import numpy as np
from audioread import audio_open, available_backends
from audioread.rawread import RawAudioFile
from scipy.fft import dct
from scipy.signal import find_peaks
from soundfile import SoundFileRuntimeError

SR = 22_050
FRAME = round(0.025 * SR)
N_FFT = 1024
HOP = round(0.010 * SR)
N_MFCC = 13
FEATURE_VERSION = "report-90-v3"
EPS = 1e-12
# Phạm vi [start, end) dùng chung để chuẩn hoá và giải thích điểm cosine.
FEATURE_BLOCKS = (
    ("MFCC", 0, 26),
    ("Delta MFCC", 26, 52),
    ("Chroma", 52, 76),
    ("Centroid / Rolloff / Flux", 76, 82),
    ("ZCR / Flatness", 82, 86),
    ("Bao năng lượng / Onset", 86, 90),
)


def frame_signal(y: np.ndarray, length: int = FRAME) -> np.ndarray:
    """Full frames starting at zero; pad only audio shorter than one frame."""
    if len(y) < length:
        y = np.pad(y, (0, length - len(y)))
    return librosa.util.frame(y, frame_length=length, hop_length=HOP)


def spectrum_features(y: np.ndarray) -> dict[str, np.ndarray]:
    """Explicit formulas from report sections 3.1 and 3.2."""
    frames = frame_signal(y)
    # Tách phổ biên độ và phổ công suất vì hai nhóm công thức dùng trọng số khác nhau.
    S = np.abs(np.fft.rfft(frames * np.hamming(FRAME)[:, None], n=N_FFT, axis=0))
    power = S ** 2
    frequencies = np.fft.rfftfreq(N_FFT, 1 / SR)
    # Cố định quy ước Mel Slaney và chuẩn hoá diện tích cho cả kho và truy vấn.
    bank = librosa.filters.mel(sr=SR, n_fft=N_FFT, n_mels=26,
                               htk=False, norm="slaney", dtype=np.float64)
    mfcc = dct(np.log(bank @ power + EPS), type=2, axis=0, norm="ortho")[:N_MFCC]
    # Delta MFCC dùng hồi quy với Theta = 2, lặp giá trị ở hai biên dãy khung.
    padded = np.pad(mfcc, ((0, 0), (2, 2)), mode="edge")
    count = mfcc.shape[1]
    delta = sum(n * (padded[:, 2+n:2+n+count] - padded[:, 2-n:2-n+count])
                for n in (1, 2)) / 10
    # Bảng 90 chiều được triển khai gồm MFCC và delta MFCC, sau đó đến Chroma.
    chroma = np.zeros((12, count))
    classes = np.rint(12 * np.log2(frequencies[1:] / 440) + 9).astype(int) % 12
    np.add.at(chroma, classes, power[1:])
    chroma /= power[1:].sum(axis=0, keepdims=True) + EPS
    centroid = (frequencies[:, None] * S).sum(axis=0) / (S.sum(axis=0) + EPS)
    energy = power.sum(axis=0)
    rolloff = frequencies[np.argmax(np.cumsum(power, axis=0) >= 0.85 * energy, axis=0)].copy()
    valid = energy > EPS
    centroid[~valid] = np.nan
    rolloff[~valid] = np.nan
    flux = np.sqrt(np.sum(np.diff(S, axis=1) ** 2, axis=0))
    signs = frames >= 0
    zcr = np.count_nonzero(signs[1:] != signs[:-1], axis=0) / (FRAME - 1)
    flatness = np.exp(np.mean(np.log(S + EPS), axis=0)) / (S.mean(axis=0) + EPS)
    flatness[~valid] = np.nan
    return dict(mfcc=mfcc, delta=delta, chroma=chroma, centroid=centroid,
                rolloff=rolloff, flux=flux, zcr=zcr, flatness=flatness,
                onset=np.sum(np.maximum(np.diff(S, axis=1), 0), axis=0))


def _summary(values: np.ndarray) -> list[float]:
    finite = values[np.isfinite(values)]
    return [float(np.mean(finite)), float(np.std(finite))] if finite.size else [np.nan, np.nan]


def extract_features(path: str | Path) -> tuple[np.ndarray, float]:
    """Return 90 measured features + duration; NaN marks an unmeasurable value.

    Missing dimensions are imputed using reference means BEFORE persistence or
    matching, and their validity is stored separately. Final vectors are finite.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            with Path(path).open("rb") as stream:
                y, sr = librosa.load(stream, sr=SR, mono=True, dtype=np.float64)
        except SoundFileRuntimeError:
            # RawAudioFile có thể giữ file hỏng mở trên Windows khi gặp EOFError.
            decoders = [decoder for decoder in available_backends() if decoder is not RawAudioFile]
            reader = audio_open(str(path), backends=decoders)
            y, sr = librosa.load(reader, sr=SR, mono=True, dtype=np.float64)
    if y.size < FRAME or not np.all(np.isfinite(y)):
        raise ValueError("Tệp không chứa đủ âm thanh hợp lệ để phân tích.")
    duration = float(len(y) / sr)
    if np.max(np.abs(y)) < 1e-7:
        raise ValueError("Tệp âm thanh bị im lặng.")

    # Lượng tử PCM16 trước khi chuyển lại về float để tính các đặc trưng.
    y = np.clip(np.rint(y * 32768), -32768, 32767).astype(np.int16).astype(np.float64) / 32768
    if not np.any(y):
        raise ValueError("Tệp âm thanh bị im lặng sau lượng tử PCM16.")
    values = spectrum_features(y)
    mfcc, delta, chroma = (values[k] for k in ("mfcc", "delta", "chroma"))
    envelope_hop = HOP
    rms = np.sqrt(np.mean(frame_signal(y, 1024) ** 2, axis=0))
    rms = np.convolve(np.pad(rms, (1, 1), mode="edge"), np.ones(3) / 3, mode="valid")
    rms /= max(float(np.max(rms)), 1e-12)
    rising = rms[:int(np.argmax(rms)) + 1]
    t10 = int(np.flatnonzero(rising >= 0.1)[0])
    t90 = int(np.flatnonzero(rising >= 0.9)[0])
    attack_time = float((t90 - t10) * envelope_hop / sr)
    # Giữ dấu NaN cho độ dốc chưa đo được khi hai ngưỡng nằm trong cùng một khung.
    attack_slope = 0.8 / attack_time if attack_time > 0 else np.nan
    tail_ratio = float(np.sum(y[int(len(y) * 0.9):].astype(float) ** 2)
                       / (np.sum(y.astype(float) ** 2) + 1e-12))
    envelope = np.pad(values["onset"], (1, 0))
    # Giữ cùng ngưỡng đỉnh onset cho tất cả các tệp để các vector có thể so sánh.
    peaks, _ = find_peaks(envelope, height=max(float(np.max(envelope)) * 0.12, 1e-8),
                          distance=max(1, int(0.06 * sr / HOP)))
    onset_count = float(len(peaks))

    parts = [np.mean(mfcc, axis=1), np.std(mfcc, axis=1),
             np.mean(delta, axis=1), np.std(delta, axis=1),
             np.mean(chroma, axis=1), np.std(chroma, axis=1),
             _summary(values["centroid"]), _summary(values["rolloff"]),
             _summary(values["flux"]), _summary(values["zcr"]),
             _summary(values["flatness"]),
             [attack_time, attack_slope, tail_ratio, onset_count]]
    vector = np.concatenate([np.asarray(part, dtype=np.float64).ravel() for part in parts])
    if vector.shape != (90,) or np.any(np.isinf(vector)):
        raise ValueError("Không thể tạo vector đặc trưng 90 chiều hữu hạn.")
    return vector, duration


def impute_features(features: np.ndarray, mean: np.ndarray) -> np.ndarray:
    """Fill missing measurements with saved reference means, never query means."""
    return np.where(np.isfinite(features), features, mean)


def normalize_reference(features: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Z-score each dimension, balance six feature blocks, then unit-normalize."""
    valid = np.isfinite(features)
    counts = valid.sum(axis=0)
    mean = np.divide(np.where(valid, features, 0).sum(axis=0), counts,
                     out=np.zeros(features.shape[1]), where=counts > 0)
    features = impute_features(features, mean)
    scale = np.std(features, axis=0)
    constant = ~np.isfinite(scale) | (scale < 1e-8)
    scale[constant] = 0.0
    z = (features - mean) / np.where(constant, 1.0, scale)
    z[:, constant] = 0.0
    # Chia căn bậc hai của số chiều để cân bằng các khối trước chuẩn L2.
    for _, start, end in FEATURE_BLOCKS:
        z[:, start:end] /= np.sqrt(end - start)
    norms = np.linalg.norm(z, axis=1, keepdims=True)
    z /= np.maximum(norms, 1e-12)
    return mean, scale, z


def normalize_query(features: np.ndarray, mean: np.ndarray, scale: np.ndarray) -> np.ndarray:
    z = (impute_features(features, mean) - mean) / np.where(scale < 1e-8, 1.0, scale)
    z[scale < 1e-8] = 0.0
    for _, start, end in FEATURE_BLOCKS:
        z[start:end] /= np.sqrt(end - start)
    norm = np.linalg.norm(z)
    return z / max(norm, 1e-12)
