# CHEAT SHEET VẤN ĐÁP — HỆ CSDL & TÌM KIẾM NHẠC CỤ BỘ DÂY

> **Phiên bản hiện hành**: `report-90-v6` · PostgreSQL 18.6 · 8 bảng chuẩn 3NF + 2 Views + chỉ mục đa chiều GiST `cube` (90 chiều) · 524 bản thu Philharmonia (~18 MB trên đĩa, ~12 MB trong DB).
> Bộ câu hỏi đầy đủ **89 câu** + tính tay + SQL: [ON_TAP_VAN_DAP_CSDL.md](ON_TAP_VAN_DAP_CSDL.md).

---

## 1. Mẹo nghe trực tiếp phân biệt 7 nhạc cụ (KHÔNG nhìn tên file)

**Bước 1 — Tách cơ chế kích âm:**
- **Bowed (Kéo vĩ — 4 loại, 295 mẫu)**: âm lên từ từ (attack TB 0,28–1,26 s), có tiếng ma sát vĩ. *(Ngoại lệ: Viola có 5 bản `pizzicato` là Plucked: 2 `pizz-normal`, 2 `snap-pizz`, 1 `pizz-glissando`.)*
- **Plucked (Gảy — 3 loại, 229 mẫu)**: âm bật sắc nét (attack TB 0,05–0,18 s, trung vị Guitar/Banjo ~0,04 s), sau đó tắt dần.

**Bước 2 — Phân biệt theo âm vực & màu âm (kèm số TB từ `v_instrument_profile`):**
| Nhạc cụ | Cơ chế | Số mẫu | Centroid TB (Hz) | Rolloff TB (Hz) | Attack TB (s) | Mẹo nhận biết khi nghe |
|---|---|---:|---:|---:|---:|---|
| **Violin** | Bowed | 75 | 1763,8 | 1338,3 | 0,3271 | Cao nhất, sáng, sắc, tiếng mảnh. |
| **Viola** | Bowed (+5 pizz) | 75 | 1265,8 | 1009,1 | 1,2558 | Ấm, hơi đục hơn Violin, trung cao. |
| **Cello** | Bowed | 75 | 563,7 | 322,4 | 0,4564 | Trầm ấm, dày, gần giọng nam trung/trầm. |
| **Double Bass** | Bowed | 75 | 481,9 | 134,4 | 0,2756 | Trầm nhất toàn kho, sâu, rung bụng. |
| **Mandolin** | Plucked | 75 | 1163,3 | 738,4 | 0,1815 | Dây kim loại đôi cao, sáng; toàn bộ 39 mẫu `tremolo` của kho nằm ở Mandolin. |
| **Banjo** | Plucked | 74 | 763,0 | 458,5 | 0,0534 | Mặt màng căng đanh, nảy, tắt cực nhanh (Tail TB ≈ 0, Onset TB 1,01). |
| **Guitar** | Plucked | 75 | 533,8 | 218,0 | 0,1749 | Tiếng gỗ ấm tròn, ngân đều tự nhiên. |

---

## 2. Đặc trưng nằm ở đâu? Công thức? Để làm gì?

Mở bảng **`audio_features`** (giá trị thật) và **`feature_catalog`** (từ điển 90 chiều trong DB):

| Chiều | Cột trong `audio_features` | Vai trò | Công thức tóm tắt | Mục đích & lưu ý số liệu thật |
|---|---|---|---|---|
| 1–26 | `mfcc_mean[13]`, `mfcc_std[13]` | **Tương đồng** | `DCT-II(ln(MelBank_26 · \|X\|² + ε))`, khung RMS ≥ −35 dB | Bao phổ & **màu âm** hộp cộng hưởng. |
| 27–52 | `delta_mfcc_mean[13]`, `delta_mfcc_std[13]` | **Tương đồng** | `Σ(n=1..2) n·(c_{t+n} − c_{t−n}) / 10` | Xu hướng biến đổi màu âm theo thời gian. |
| 53–76 | `chroma_mean[12]`, `chroma_std[12]` | **Tương đồng** | Gom công suất phổ vào 12 lớp nốt MIDI, chuẩn tổng | Năng lượng **12 lớp cao độ** (bất biến quãng tám). |
| 77–78 | `centroid_mean_hz`, `centroid_std_hz` | **Phân biệt** | `Σ(f·A(f)) / (ΣA(f) + ε)` (khung hoạt động) | **Độ sáng** (Violin 1763,8 Hz > Double Bass 481,9 Hz). |
| 79–80 | `rolloff_mean_hz`, `rolloff_std_hz` | **Phân biệt** | Tần số chứa **85%** công suất phổ (khung hoạt động) | **Vùng năng lượng tần số** (Violin 1338,3 Hz > DB 134,4 Hz). |
| 81–82 | `flux_mean`, `flux_std` | **Phân biệt** | `Σ_k (A_{k,t} − A_{k,t−1})²` (**log1p** khi chuẩn hóa) | Mức biến động phổ. **Lưu ý:** phụ thuộc mạnh năng lượng/âm lượng — trong kho **Double Bass TB 270,9 cao nhất, Guitar 1,7 thấp nhất**. |
| 83–84 | `zcr_mean`, `zcr_std` | **Phân biệt** | Số lần đổi dấu / 550 | Tốc độ đổi dấu (DB 0,0130 < Violin 0,0798). |
| 85–86 | `flatness_mean`, `flatness_std` | **Phân biệt** | TB nhân(`A`) / TB cộng(`A`) (khung hoạt động) | Gần 0 = hài âm rõ, gần 1 = giống nhiễu. |
| 87 | `attack_time_s` | **Phân biệt** | `(t_90% − t_10%) · HOP / SR` (**log1p**) | Khởi âm: Plucked TB **0,05–0,18 s** < Bowed TB **0,28–1,26 s**. |
| 88 | `attack_slope` | **Phân biệt** | `0,8 / attack_time_s` (nếu > 0) | Độ dốc khởi âm (nếu = 0 thì `feature_valid[88]=false` và điền TB kho). |
| 89 | `tail_ratio` | **Phân biệt** | `E(10% mẫu cuối) / E(toàn tệp)` (**log1p**) | Độ ngân cuối tệp (Banjo TB ≈ 0). |
| 90 | `onset_count` | **Phân biệt** | Đỉnh flux dương ≥ `0,12·max`, cách ≥ 6 khung (**log1p**) | Đếm cả khởi âm thật lẫn dao động năng lượng mạnh (vibrato, đổi vĩ, bản dài): **Viola TB 32,56** (max 304 ở `VA_069` dài 26,62 s), Banjo **1,01**. |

*(Trong 524 bản thu hiện tại không có chiều nào `feature_valid = false`.)*

---

## 3. Đánh giá `report-90-v6` & nói trung thực về trade-off với `v4`

Số liệu từ `python -m tests.evaluate` ([test_audio/danh_gia_v6.json](test_audio/danh_gia_v6.json)):
- **LOO nội bộ (524 file, scaler fit trên toàn kho)**: Top-1 nhạc cụ **488/524 (93,1%)**, P@5 **2347/2620 (89,6%)**, Top-1 cơ chế kích âm **518/524 (98,9%)**. *(So với v4: 91,2% / 84,6%.)*
- **48 file ngoài kho** (`test_audio/external/manifest.csv`):
  - **Nhận diện cơ chế kích âm (`Bowed`/`Plucked`)**: v6 **35/48 (72,9%)**, P@5 172/240 (71,7%) — cao hơn v4 (28/48 = 58,3%).
  - **Top-1 nhãn nhạc cụ ngoài kho**: v6 **27/48 (56,2%)**, P@5 122/240 (50,8%) — **THẤP hơn v4** (32/48 = 66,7%). *(Lưu ý: trọng số 9 nhóm α kế thừa từ báo cáo 2, đã chọn trên dữ liệu phát triển → có nguy cơ khớp quá mức.)*
- **6 file demo**: v6 đúng cả 6 (Violin→`VN_031`, Double Bass→`DB_059` 5/5, Harp A2/A4→4/5 & 5/5 Plucked, Đàn tranh C♯2/C♯4→5/5 & 4/5 Plucked).
- **Nhất quán CSDL**: trích 90 → lưu 90 → chỉ mục GiST `cube` 90 → xếp hạng đủ 90 chiều.

---

## 4. 5 câu bắt bẻ cần nhớ nhất
1. **Sao lưu trùng (`20 cột tách riêng + features_raw`, `embedding + embedding_cube`)?** → Phi chuẩn hóa có chủ đích: 20 cột tách riêng (6 mảng + 14 cột số thực, tổng 27 cột trong `audio_features`) để dễ đọc/giải thích & thống kê View; `features_raw[90]`/`embedding[90]` phục vụ tính toán vector; `embedding_cube` phục vụ chỉ mục GiST. Đã kiểm tra khớp 0 bản ghi lệch.
2. **`excitation_method` có chặt 3NF không?** → Chưa tuyệt đối: thực chất suy ra từ `(nhạc cụ, kỹ thuật)` (ví dụ 5 bản Viola pizzicato là `Plucked`). Chấp nhận giữ trên `audio_files` để truy vấn/lọc nhanh; muốn chặt 3NF cần tách bảng ánh xạ `(instrument_name, technique_name) → excitation_method`.
3. **GiST 90 chiều trên 524 dòng có nhanh hơn quét tuần tự không?** → Với 524 dòng thì chênh lệch rất nhỏ (~4 ms `EXPLAIN ANALYZE` ngay trong DB), và ở 90 chiều GiST chịu "lời nguyền nhiều chiều" nên lọc kém dần khi dữ liệu rất lớn. Ở quy mô đồ án, GiST `cube` minh họa chỉ mục đa chiều ngay trong PostgreSQL; lên hàng trăm nghìn–triệu file cần `pgvector` (HNSW/IVFFlat).
4. **Cosine 0,65 có phải "giống 65%" không?** → Không. Đó là tích vô hướng trong không gian 90 chiều sau chuẩn hóa L2 (nằm trong [−1, 1]), dùng để xếp hạng tương đối chứ không phải xác suất.
5. **Chứng minh `<->` (Euclid) tương đương Cosine?** → Khi `||q|| = ||e|| = 1`: `d² = ||q − e||² = 2 − 2(q·e)` ⇒ **`cos(q, e) = 1 − d²/2`**.

---

## 5. Trình tự Demo 3 phút
1. Mở `http://127.0.0.1:8000` → mở panel **PostgreSQL · 524 tệp · 7 nhạc cụ · 8 bảng · GiST cube** (cho xem 8 bảng + `v_instrument_profile`).
2. Demo trong kho: `test_audio/Violin-440Hz.ogg` → `VN_031` (Violin, `0,654190`), `test_audio/BKCtbss_SusNV_A1_v3_rr1.wav` → `DB_059` (Double Bass, `0,716309`, 5/5 Double Bass).
3. Mở **kết quả trung gian (YC4b)**: đối chiếu `SQL KNN` ms, bảng đặc trưng vật lý, 6 khối, 9 nhóm trọng số α, bảng 90 chiều (cột DB, vai trò, công thức).
4. Demo ngoài kho: `test_audio/KSHarp_A4_mf1.wav` (5/5 Plucked), `test_audio/external/vcsl-dan-tranh-Csharp2-mf-1.wav` (5/5 Plucked).
5. Chạy [sql/kiem_tra_yc3.sql](sql/kiem_tra_yc3.sql) trong pgAdmin (show 8 bảng, FK, GiST, `EXPLAIN ANALYZE`, `query_logs`). Muốn show ERD: chuột phải DB `string_cbir` → **ERD For Database**.
