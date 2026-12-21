"""Trích rút và chuẩn hóa vector đặc trưng âm thanh 90 chiều (phiên bản report-90-v6)."""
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
FRAME = round(0.025 * SR)  # 551 mẫu (~25 ms)
N_FFT = 1024
HOP = round(0.010 * SR)    # 220 mẫu (~10 ms)
N_MFCC = 13
FEATURE_VERSION = "report-90-v6"
RAW_DIMENSIONS = 90
FEATURE_DIMENSIONS = 90
ACTIVE_DB = 35.0
EPS = 1e-12

# Chỉ số 0-based áp dụng T(x) = log1p(x) trước khi chuẩn hóa Z-score.
# Tương ứng chiều 1-based: 81 (flux_mean), 82 (flux_std), 87 (attack_time_s),
# 89 (tail_ratio), 90 (onset_count).
LOG1P_INDICES = (80, 81, 86, 88, 89)
Z_CLIP = 3.0

# 6 khối đặc trưng [start, end) dùng để tổng hợp giải thích đóng góp cosine.
FEATURE_BLOCKS = (
    ("MFCC", 0, 26),
    ("Delta MFCC", 26, 52),
    ("Chroma", 52, 76),
    ("Centroid / Rolloff / Flux", 76, 82),
    ("ZCR / Flatness", 82, 86),
    ("Thời gian (Attack / Tail / Onset)", 86, 90),
)

# 9 nhóm con kèm trọng số alpha (tổng ≈ 1.0) theo cấu hình report-90-v6.
WEIGHT_GROUPS = (
    ("MFCC c0 (TB)", 0, 1, 0.002),
    ("MFCC c1–12 (TB)", 1, 13, 0.229601205),
    ("MFCC (ĐLC)", 13, 26, 0.0110002148),
    ("Delta MFCC (TB)", 26, 39, 0.0227733951),
    ("Delta MFCC (ĐLC)", 39, 52, 0.182411916),
    ("Chroma", 52, 76, 0.239027435),
    ("Centroid / Rolloff / Flux", 76, 82, 0.133359909),
    ("ZCR / Flatness", 82, 86, 0.0304846786),
    ("Thời gian (Attack/Tail/Onset)", 86, 90, 0.149341247),
)

# 9 cột đặc trưng vật lý dễ đọc dùng để đối chiếu trực quan trong API & UI.
SCALAR_DISPLAY_FIELDS = (
    ("centroid_mean_hz", 76, "Spectral Centroid (TB)", "Hz"),
    ("rolloff_mean_hz", 78, "Spectral Rolloff 85% (TB)", "Hz"),
    ("flux_mean", 80, "Spectral Flux (TB)", "biên độ²"),
    ("zcr_mean", 82, "Zero-Crossing Rate (TB)", "tỷ lệ"),
    ("flatness_mean", 84, "Spectral Flatness (TB)", "tỷ lệ"),
    ("attack_time_s", 86, "Attack Time (10%→90%)", "s"),
    ("attack_slope", 87, "Attack Slope", "1/s"),
    ("tail_ratio", 88, "Tail Energy Ratio (10% cuối)", "tỷ lệ"),
    ("onset_count", 89, "Onset Count", "sự kiện"),
)

_NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_MEL_BANK = librosa.filters.mel(sr=SR, n_fft=N_FFT, n_mels=26, htk=False, norm="slaney", dtype=np.float64)
_FREQUENCIES = np.fft.rfftfreq(N_FFT, 1 / SR)
_CHROMA_CLASSES = np.rint(12 * np.log2(_FREQUENCIES[1:] / 440.0) + 9).astype(int) % 12
_HAMMING = np.hamming(FRAME)[:, None]


def build_feature_catalog() -> list[dict]:
    """Sinh từ điển 90 chiều đặc trưng (dim_index 1..90) để nạp vào bảng feature_catalog."""
    rows: list[dict] = []

    def add(dim_index: int, column_name: str, feature_name: str, group_name: str,
            role: str, unit: str, formula: str, purpose: str):
        rows.append({
            "dim_index": dim_index,
            "column_name": column_name,
            "feature_name": feature_name,
            "group_name": group_name,
            "role": role,
            "unit": unit,
            "formula": formula,
            "purpose": purpose,
        })

    # 1–26: MFCC (mean 1..13, std 14..26)
    for k in range(N_MFCC):
        add(
            1 + k, f"mfcc_mean[{k + 1}]", f"MFCC c{k} (TB)", "MFCC", "Tương đồng",
            "hệ số DCT",
            "DCT-II(ln(MelBank_26 · |X|² + ε))[k], TB trên khung RMS ≥ -35 dB",
            "Mô tả bao phổ và màu âm đặc trưng (timbre) của thân cộng hưởng nhạc cụ."
            if k > 0 else "Đại diện năng lượng tổng quát trên thang Mel; được giảm trọng số để tránh phụ thuộc âm lượng.",
        )
    for k in range(N_MFCC):
        add(
            14 + k, f"mfcc_std[{k + 1}]", f"MFCC c{k} (ĐLC)", "MFCC", "Tương đồng",
            "hệ số DCT",
            "std(MFCC_k, ddof=0) trên các khung có RMS ≥ -35 dB so với đỉnh",
            "Đo mức độ biến thiên màu âm trong suốt thời lượng nốt nhạc.",
        )

    # 27–52: Delta MFCC (mean 27..39, std 40..52)
    for k in range(N_MFCC):
        add(
            27 + k, f"delta_mfcc_mean[{k + 1}]", f"ΔMFCC c{k} (TB)", "Delta MFCC", "Tương đồng",
            "hệ số/khung",
            "Σ(n=1..2) n·(c_{t+n} - c_{t-n}) / 10 (lặp biên), TB toàn bộ khung",
            "Bắt xu hướng biến đổi bao phổ trung bình theo thời gian giữa các pha khởi âm, ngân và tắt dần.",
        )
    for k in range(N_MFCC):
        add(
            40 + k, f"delta_mfcc_std[{k + 1}]", f"ΔMFCC c{k} (ĐLC)", "Delta MFCC", "Tương đồng",
            "hệ số/khung",
            "std(ΔMFCC_k, ddof=0) trên toàn bộ chuỗi khung",
            "Phản ánh độ mạnh của sự thay đổi màu âm tại giai đoạn khởi âm và dao động (vibrato/tremolo).",
        )

    # 53–76: Chroma (mean 53..64, std 65..76)
    for c_idx, note in enumerate(_NOTE_NAMES):
        add(
            53 + c_idx, f"chroma_mean[{c_idx + 1}]", f"Chroma {note} (TB)", "Chroma", "Tương đồng",
            "tỷ lệ năng lượng",
            "Σ P(f) thuộc lớp nốt " + note + " / Σ P(f>0), TB toàn bộ khung",
            "Biểu diễn phân bố năng lượng theo lớp cao độ 12 bán âm (bất biến quãng tám).",
        )
    for c_idx, note in enumerate(_NOTE_NAMES):
        add(
            65 + c_idx, f"chroma_std[{c_idx + 1}]", f"Chroma {note} (ĐLC)", "Chroma", "Tương đồng",
            "tỷ lệ năng lượng",
            "std(Chroma_" + note + ", ddof=0) trên toàn bộ chuỗi khung",
            "Đo mức độ ổn định hay ngân rung cao độ quanh lớp nốt " + note + ".",
        )

    # 77–86: Spectral discriminators
    add(77, "centroid_mean_hz", "Spectral Centroid (TB)", "Centroid / Rolloff / Flux", "Phân biệt", "Hz",
        "Σ(f·A(f)) / (ΣA(f) + ε), TB trên khung RMS ≥ -35 dB",
        "Trọng tâm phổ — đo độ 'sáng' của âm thanh (trong kho: Violin TB 1763,8 Hz cao nhất, Double Bass TB 481,9 Hz thấp nhất).")
    add(78, "centroid_std_hz", "Spectral Centroid (ĐLC)", "Centroid / Rolloff / Flux", "Phân biệt", "Hz",
        "std(Centroid, ddof=0) trên khung RMS ≥ -35 dB",
        "Đo mức độ dịch chuyển trọng tâm phổ (độ sáng) theo thời gian trong suốt bản thu.")
    add(79, "rolloff_mean_hz", "Spectral Rolloff 85% (TB)", "Centroid / Rolloff / Flux", "Phân biệt", "Hz",
        "f nhỏ nhất sao cho Σ_{≤f} A(f)² ≥ 0.85·Σ A(f)², TB khung hoạt động",
        "Tần số ngưỡng chứa 85% công suất phổ — phân biệt vùng năng lượng thấp/cao (Double Bass TB 134,4 Hz, Violin TB 1338,3 Hz).")
    add(80, "rolloff_std_hz", "Spectral Rolloff 85% (ĐLC)", "Centroid / Rolloff / Flux", "Phân biệt", "Hz",
        "std(Rolloff_85%, ddof=0) trên khung RMS ≥ -35 dB",
        "Đo độ dao động dải tần trên của phổ năng lượng trong quá trình phát âm.")
    add(81, "flux_mean", "Spectral Flux (TB)", "Centroid / Rolloff / Flux", "Phân biệt", "biên độ²",
        "Σ_k (A_{k,t} - A_{k,t-1})² (dùng log1p khi chuẩn hóa), TB toàn khung",
        "Đo mức thay đổi phổ biên độ giữa hai khung liên tiếp; giá trị tuyệt đối phụ thuộc mạnh vào năng lượng/âm lượng (Double Bass TB 270,9 lớn nhất kho, Guitar TB 1,7 nhỏ nhất), nên dùng log1p trước Z-score; phản ánh độ biến động phổ (khởi âm, vibrato, tremolo).")
    add(82, "flux_std", "Spectral Flux (ĐLC)", "Centroid / Rolloff / Flux", "Phân biệt", "biên độ²",
        "std(Spectral Flux, ddof=0) (dùng log1p khi chuẩn hóa)",
        "Đo mức phân tán của độ biến thiên phổ theo thời gian (phụ thuộc năng lượng và kỹ thuật chơi, dùng log1p khi chuẩn hóa).")
    add(83, "zcr_mean", "Zero-Crossing Rate (TB)", "ZCR / Flatness", "Phân biệt", "tỷ lệ",
        "(số lần đổi dấu trong khung) / (N - 1), với N = 551",
        "Tốc độ đổi dấu miền thời gian — liên hệ thành phần tần số cao và nhiễu cọ xát (Double Bass TB 0,0130, Violin TB 0,0798).")
    add(84, "zcr_std", "Zero-Crossing Rate (ĐLC)", "ZCR / Flatness", "Phân biệt", "tỷ lệ",
        "std(ZCR, ddof=0) trên toàn bộ chuỗi khung",
        "Đo mức độ thay đổi tỷ lệ đổi dấu từ phần khởi âm sang phần ngân.")
    add(85, "flatness_mean", "Spectral Flatness (TB)", "ZCR / Flatness", "Phân biệt", "tỷ lệ",
        "exp(mean(ln(A + ε))) / (mean(A) + ε), TB khung RMS ≥ -35 dB",
        "Độ phẳng phổ (gần 0 là âm sắc nhạc hài âm rõ, gần 1 là giống nhiễu trắng).")
    add(86, "flatness_std", "Spectral Flatness (ĐLC)", "ZCR / Flatness", "Phân biệt", "tỷ lệ",
        "std(Flatness, ddof=0) trên khung RMS ≥ -35 dB",
        "Đo mức thay đổi giữa pha có nhiễu (khởi âm) và pha hài âm thuần khiết (ngân).")

    # 87–90: Temporal discriminators
    add(87, "attack_time_s", "Attack Time (10%→90%)", "Thời gian (Attack / Tail / Onset)", "Phân biệt", "s",
        "(t_90 - t_10) · HOP / SR trên bao RMS 1024 mẫu (dùng log1p khi chuẩn hóa)",
        "Thời gian tăng biên độ từ 10% lên 90% đỉnh RMS — phân biệt rõ nhóm Gảy (TB 0,05–0,18 s) và Kéo vĩ (TB 0,28–1,26 s); dùng log1p khi chuẩn hóa.")
    add(88, "attack_slope", "Attack Slope", "Thời gian (Attack / Tail / Onset)", "Phân biệt", "1/s",
        "0.8 / Attack Time nếu Attack Time > 0 (ngược lại đánh dấu thiếu & điền TB kho)",
        "Độ dốc khởi âm phản ánh độ sắc nét khi bật dây hoặc hạ vĩ.")
    add(89, "tail_ratio", "Tail Energy Ratio", "Thời gian (Attack / Tail / Onset)", "Phân biệt", "tỷ lệ",
        "Σ y[90%..100%]² / (Σ y² + ε) (dùng log1p khi chuẩn hóa)",
        "Tỷ lệ năng lượng còn lại ở 10% cuối tệp — đo độ ngân/tắt dần (Banjo TB ≈ 0 do tắt nhanh).")
    add(90, "onset_count", "Onset Count", "Thời gian (Attack / Tail / Onset)", "Phân biệt", "sự kiện",
        "Số đỉnh flux dương ≥ 0.12·max, cách nhau ≥ 6 khung (dùng log1p khi chuẩn hóa)",
        "Đếm đỉnh flux dương gồm cả khởi âm thật lẫn dao động năng lượng mạnh (vibrato, đổi vĩ, tremolo, bản thu dài), nên đàn kéo vĩ có thể > 10 đỉnh dù chỉ một nốt (Viola TB 32,56); Banjo tắt nhanh chỉ 1–2 đỉnh (TB 1,01). Dùng log1p khi chuẩn hóa.")

    assert len(rows) == RAW_DIMENSIONS
    return rows


FEATURE_CATALOG = build_feature_catalog()


def frame_signal(y: np.ndarray, length: int = FRAME) -> np.ndarray:
    """Cắt khung đầy đủ từ mẫu 0; chỉ đệm 0 khi tín hiệu ngắn hơn một khung."""
    if len(y) < length:
        y = np.pad(y, (0, length - len(y)))
    return librosa.util.frame(y, frame_length=length, hop_length=HOP)


def spectrum_features(y: np.ndarray) -> dict[str, np.ndarray]:
    """Tính các chuỗi đặc trưng phổ và miền thời gian theo đúng quy ước report-90-v6."""
    frames = frame_signal(y)
    frame_rms = np.sqrt(np.mean(frames ** 2, axis=0))
    peak_rms = float(np.max(frame_rms))
    active = frame_rms >= peak_rms * (10.0 ** (-ACTIVE_DB / 20.0)) if peak_rms > 0 else np.zeros(frames.shape[1], dtype=bool)
    if not np.any(active):
        active = np.ones(frames.shape[1], dtype=bool)

    S = np.abs(np.fft.rfft(frames * _HAMMING, n=N_FFT, axis=0))
    power = S ** 2

    mfcc = dct(np.log(_MEL_BANK @ power + EPS), type=2, axis=0, norm="ortho")[:N_MFCC]
    padded = np.pad(mfcc, ((0, 0), (2, 2)), mode="edge")
    count = mfcc.shape[1]
    delta = sum(n * (padded[:, 2 + n:2 + n + count] - padded[:, 2 - n:2 - n + count])
                for n in (1, 2)) / 10.0

    chroma = np.zeros((12, count))
    np.add.at(chroma, _CHROMA_CLASSES, power[1:])
    chroma /= power[1:].sum(axis=0, keepdims=True) + EPS

    energy = power.sum(axis=0)
    valid = (energy > EPS) & active

    centroid = (_FREQUENCIES[:, None] * S).sum(axis=0) / (S.sum(axis=0) + EPS)
    rolloff = _FREQUENCIES[np.argmax(np.cumsum(power, axis=0) >= 0.85 * energy, axis=0)].copy()
    flatness = np.exp(np.mean(np.log(S + EPS), axis=0)) / (S.mean(axis=0) + EPS)
    centroid[~valid] = np.nan
    rolloff[~valid] = np.nan
    flatness[~valid] = np.nan

    # Theo report-90-v6: Flux là tổng bình phương hiệu phổ biên độ (không lấy căn).
    flux = np.sum(np.diff(S, axis=1) ** 2, axis=0)
    signs = frames >= 0
    zcr = np.count_nonzero(signs[1:] != signs[:-1], axis=0) / (FRAME - 1)
    onset = np.sum(np.maximum(np.diff(S, axis=1), 0.0), axis=0)

    return dict(
        active=active,
        mfcc=mfcc,
        delta=delta,
        chroma=chroma,
        centroid=centroid,
        rolloff=rolloff,
        flux=flux,
        zcr=zcr,
        flatness=flatness,
        onset=onset,
    )


def _summary(values: np.ndarray) -> list[float]:
    finite = values[np.isfinite(values)]
    return [float(np.mean(finite)), float(np.std(finite))] if finite.size else [np.nan, np.nan]


def load_audio(path: str | Path) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            with Path(path).open("rb") as stream:
                y, _ = librosa.load(stream, sr=SR, mono=True, dtype=np.float64)
        except SoundFileRuntimeError:
            decoders = [decoder for decoder in available_backends() if decoder is not RawAudioFile]
            reader = audio_open(str(path), backends=decoders)
            y, _ = librosa.load(reader, sr=SR, mono=True, dtype=np.float64)
    if y.size < FRAME or not np.all(np.isfinite(y)):
        raise ValueError("Tệp không chứa đủ âm thanh hợp lệ để phân tích.")
    if np.max(np.abs(y)) < 1e-7:
        raise ValueError("Tệp âm thanh bị im lặng.")
    return y


def extract_features(path: str | Path) -> tuple[np.ndarray, float]:
    """Trả về vector thô 90 chiều (chưa điền thiếu) và thời lượng gốc (giây)."""
    y = load_audio(path)
    return measure_features(y), float(len(y) / SR)


def measure_features(y: np.ndarray) -> np.ndarray:
    """Trích 90 đặc trưng trên toàn tệp theo quy ước report-90-v6 (không cắt 3s, không trim, không chuẩn đỉnh)."""
    y = np.clip(np.rint(y * 32768), -32768, 32767).astype(np.int16).astype(np.float64) / 32768.0
    if not np.any(y):
        raise ValueError("Tệp âm thanh bị im lặng sau lượng tử PCM16.")

    values = spectrum_features(y)
    active = values["active"]
    mfcc_active = values["mfcc"][:, active]
    delta, chroma = values["delta"], values["chroma"]

    envelope_hop = HOP
    rms = np.sqrt(np.mean(frame_signal(y, 1024) ** 2, axis=0))
    rms = np.convolve(np.pad(rms, (1, 1), mode="edge"), np.ones(3) / 3.0, mode="valid")
    rms /= max(float(np.max(rms)), EPS)
    rising = rms[:int(np.argmax(rms)) + 1]
    t10 = int(np.flatnonzero(rising >= 0.1)[0])
    t90 = int(np.flatnonzero(rising >= 0.9)[0])
    attack_time = float((t90 - t10) * envelope_hop / SR)
    attack_slope = 0.8 / attack_time if attack_time > 0 else np.nan
    tail_ratio = float(np.sum(y[int(len(y) * 0.9):].astype(float) ** 2)
                       / (np.sum(y.astype(float) ** 2) + EPS))
    envelope = np.pad(values["onset"], (1, 0))
    peaks, _ = find_peaks(
        envelope,
        height=max(float(np.max(envelope)) * 0.12, 1e-8),
        distance=max(1, int(0.06 * SR / HOP)),
    )
    onset_count = float(len(peaks))

    parts = [
        np.mean(mfcc_active, axis=1), np.std(mfcc_active, axis=1),
        np.mean(delta, axis=1), np.std(delta, axis=1),
        np.mean(chroma, axis=1), np.std(chroma, axis=1),
        _summary(values["centroid"]), _summary(values["rolloff"]),
        _summary(values["flux"]), _summary(values["zcr"]),
        _summary(values["flatness"]),
        [attack_time, attack_slope, tail_ratio, onset_count],
    ]
    vector = np.concatenate([np.asarray(part, dtype=np.float64).ravel() for part in parts])
    if vector.shape != (RAW_DIMENSIONS,) or np.any(np.isinf(vector)):
        raise ValueError("Không thể tạo vector đặc trưng 90 chiều hữu hạn.")
    return vector


def transform_features(values: np.ndarray) -> np.ndarray:
    """Biến đổi T(x) = log1p(x) cho các chiều lệch phải; giữ nguyên NaN."""
    transformed = np.asarray(values, dtype=np.float64).copy()
    for idx in LOG1P_INDICES:
        col = transformed[..., idx]
        transformed[..., idx] = np.where(np.isfinite(col), np.log1p(np.maximum(col, 0.0)), np.nan)
    return transformed


def impute_features(values: np.ndarray, mean: np.ndarray) -> np.ndarray:
    """Điền giá trị thiếu trong miền T bằng trung bình tham chiếu."""
    return np.where(np.isfinite(values), values, mean)


def impute_raw_features(raw: np.ndarray, mean: np.ndarray) -> np.ndarray:
    """Điền giá trị thiếu ở đơn vị gốc (dùng expm1(mean) cho các chiều đã log1p)."""
    fill = np.asarray(mean, dtype=np.float64).copy()
    for idx in LOG1P_INDICES:
        fill[idx] = np.expm1(fill[idx])
    return np.where(np.isfinite(raw), raw, fill)


def _weight_and_normalize(z: np.ndarray) -> np.ndarray:
    u = np.zeros_like(z, dtype=np.float64)
    for _, start, end, alpha in WEIGHT_GROUPS:
        block = z[..., start:end]
        norm = np.linalg.norm(block, axis=-1, keepdims=True)
        u[..., start:end] = np.where(norm > EPS, np.sqrt(alpha) * block / np.maximum(norm, EPS), 0.0)
    total = np.linalg.norm(u, axis=-1, keepdims=True)
    return u / np.maximum(total, EPS)


def normalize_reference(features: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Biến đổi T -> Z-score (clip [-3, 3]) -> cân bằng 9 nhóm con có trọng số alpha -> chuẩn L2."""
    transformed = transform_features(features)
    valid = np.isfinite(transformed)
    counts = valid.sum(axis=0)
    mean = np.divide(
        np.where(valid, transformed, 0.0).sum(axis=0),
        counts,
        out=np.zeros(transformed.shape[1], dtype=np.float64),
        where=counts > 0,
    )
    filled = impute_features(transformed, mean)
    scale = np.std(filled, axis=0)
    constant = ~np.isfinite(scale) | (scale < 1e-8)
    scale[constant] = 0.0
    z = np.clip((filled - mean) / np.where(constant, 1.0, scale), -Z_CLIP, Z_CLIP)
    z[:, constant] = 0.0
    return mean, scale, _weight_and_normalize(z)


def normalize_query(features: np.ndarray, mean: np.ndarray, scale: np.ndarray) -> np.ndarray:
    """Chuẩn hóa vector truy vấn 90 chiều bằng đúng tham số mean, scale của kho tham chiếu."""
    transformed = transform_features(features)
    filled = impute_features(transformed, mean)
    constant = scale < 1e-8
    z = np.clip((filled - mean) / np.where(constant, 1.0, scale), -Z_CLIP, Z_CLIP)
    z[constant] = 0.0
    return _weight_and_normalize(z)


def ranking_embedding(embedding: np.ndarray) -> np.ndarray:
    """Chuẩn L2 an toàn trên đủ 90 chiều xếp hạng."""
    active = embedding[..., :FEATURE_DIMENSIONS]
    return active / np.maximum(np.linalg.norm(active, axis=-1, keepdims=True), EPS)
