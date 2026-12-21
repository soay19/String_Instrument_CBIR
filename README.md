# String Instrument CBIR

Hệ CSDL đa phương tiện lưu trữ và tìm kiếm âm thanh tương đồng cho **524 bản thu** thuộc 7 nhạc cụ bộ dây (Violin, Viola, Cello, Double Bass, Guitar, Banjo, Mandolin). Phiên bản hiện hành **`report-90-v6`** trích rút, lưu trữ, đánh chỉ mục đa chiều GiST (`cube`) và xếp hạng trên **đủ 90 chiều** ngay trong **PostgreSQL 18**.

## Chạy nhanh trên Windows

1. Cài Python 3.11+ và PostgreSQL 15+ (đã xác minh trên PostgreSQL 18.6; cần extension có sẵn `cube`). Tạo DB `string_cbir`, sao chép `.env.example` thành `.env` rồi điền `DATABASE_URL`. FFmpeg trong `PATH` chỉ cần khi giải mã thêm M4A/AAC/MP4. Xem chi tiết tại [HUONG_DAN_CHAY.md](HUONG_DAN_CHAY.md).
2. Chạy `setup.bat` để tạo môi trường ảo và cài thư viện.
3. Chạy `start.bat` (lần đầu tự khởi tạo schema và lập chỉ mục 524 tệp). Mở `http://127.0.0.1:8000`.

Lệnh quản trị chỉ mục:
- `.\.venv\Scripts\python.exe -X utf8 -m app.indexer` — cập nhật danh mục/`feature_catalog` và chỉ trích tệp mới (tái dùng đặc trưng đã lưu).
- `.\.venv\Scripts\python.exe -X utf8 -m app.indexer --force` — trích rút lại toàn bộ 524 tệp và tính lại scaler.

## Kiến trúc CSDL PostgreSQL (8 bảng chuẩn 3NF + 2 Views + GiST `cube`)

Tệp âm thanh gốc (~18 MB) được giữ trong `dataset/`, không nhúng BLOB vào DB (~12 MB) để hỗ trợ stream HTTP Range qua `/audio`. Lược đồ định nghĩa tại [sql/schema.sql](sql/schema.sql):

| Đối tượng | Vai trò |
| --- | --- |
| `instruments` (7 dòng) | Danh mục nhạc cụ bộ dây, `primary_excitation`, âm vực, ghi chú âm học. |
| `techniques` (22 dòng) | Danh mục kỹ thuật biểu diễn (`arco-normal`, `tremolo`, `pizz-normal`…). |
| `feature_scaler` (1 dòng) | Tham số chuẩn hóa `mean[90]`, `scale[90]`, `log_dims`, trọng số 9 nhóm `group_weights` theo `feature_version`. |
| `audio_files` (524 dòng) | Metadata quản lý tệp, `relative_path` UNIQUE, `sha256`, `file_size_bytes`, FK tới `instruments` & `techniques`. |
| `audio_features` (524 dòng) | 6 mảng nhóm tương đồng (`mfcc`, `delta_mfcc`, `chroma`), 14 cột vật lý tách tường minh, `features_raw[90]`, `feature_valid[90]`, `embedding[90]` và `embedding_cube` (`cube` 90D có chỉ mục **GiST**). |
| `feature_catalog` (90 dòng) | Từ điển 90 chiều ngay trong DB: cột DB, nhóm, vai trò (`Tương đồng`/`Phân biệt`), đơn vị, công thức, mục đích. |
| `query_logs` | Lịch sử truy vấn demo (thời gian thực thi câu SQL KNN `processing_ms`, Top-5 JSONB); không lưu tệp tải lên. |
| `index_state` | Cờ trạng thái lập chỉ mục (`dataset_indexed = complete`). |
| `v_audio_summary` (View) | Ghép `audio_files` + `instruments` + `audio_features` cho góc nhìn 1 dòng/tệp dễ đọc. |
| `v_instrument_profile` (View) | Thống kê trung bình đặc trưng vật lý theo từng nhạc cụ và cơ chế kích âm. |

Tìm kiếm hỗ trợ 2 chế độ ngay trong PostgreSQL:
- **`gist_knn`** (mặc định): truy vấn KNN bằng chỉ mục đa chiều GiST `ORDER BY embedding_cube <-> cube($1) ASC LIMIT 5`. Vì vector đã chuẩn hóa L2, khoảng cách Euclid `d` tương đương Cosine: `cos(q, e) = 1 − d² / 2`.
- **`exact_sql`**: tính trực tiếp tích vô hướng qua hàm SQL `cosine_similarity_arr(embedding, $1)` để đối chiếu 100%.

## Quy ước đặc trưng `report-90-v6`

Toàn tệp được giải mã về mono 22.050 Hz, lượng tử PCM16 rồi xử lý DSP `float64` (không cắt 3 giây, không trim biên, không chuẩn đỉnh trước DSP). Khung 25 ms (`551` mẫu), bước 10 ms (`220` mẫu), cửa sổ Hamming đối xứng, rFFT `1024` điểm:

- **MFCC tĩnh (1–26), Centroid/Rolloff (77–80), Flatness (85–86)**: tổng hợp trên các khung hoạt động có RMS không cửa sổ ≥ −35 dB so với đỉnh RMS.
- **ΔMFCC (27–52)**: hồi quy `Θ = 2` (lặp biên), **Chroma (53–76)**: gom công suất tần số dương vào 12 lớp nốt MIDI, **Flux (81–82)**: tổng bình phương hiệu phổ biên độ `Σ(A_{k,t} − A_{k,t−1})²`, **ZCR (83–84)**: chia `550`.
- **Thời gian (87–90)**: Attack Time (10%→90% đỉnh trên bao RMS 1024 mẫu làm trơn 3 khung), Attack Slope (`0,8 / attack_time_s`), Tail Energy Ratio (10% mẫu cuối), Onset Count (đỉnh flux dương ≥ `0,12·max`, cách ≥ 6 khung).
- **Chuẩn hóa**: biến đổi `T(x) = log1p(x)` tại 5 chiều lệch phải `(81, 82, 87, 89, 90)` → điền thiếu bằng `mean` kho trong miền `T` → Z-score `clip([-3, 3])` → chuẩn L2 riêng 9 nhóm con nhân `√α` → chuẩn L2 toàn vector 90 chiều.

## Kiểm thử & Đánh giá

```powershell
# Unit test (trích rút, công thức v6, feature_catalog, indexer batch insert)
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Đánh giá offline trên 524 file kho (LOO), 48 file ngoài kho và 6 file demo -> test_audio/danh_gia_v6.json
.\.venv\Scripts\python.exe -X utf8 -m tests.evaluate
```

Kết quả đo hiện hành từ `tests.evaluate` ([test_audio/danh_gia_v6.json](test_audio/danh_gia_v6.json)):
- **LOO nội bộ (524 file, scaler fit toàn kho)**: Top-1 nhạc cụ **488/524 (93,1%)**, P@5 **2347/2620 (89,6%)**, Top-1 cơ chế kích âm **518/524 (98,9%)**.
- **48 file ngoài kho**: Top-1 cơ chế kích âm **35/48 (72,9%)**, P@5 kích âm **172/240 (71,7%)**; Top-1 nhạc cụ **27/48 (56,2%)**, P@5 nhạc cụ **122/240 (50,8%)**. *(Lưu ý: trọng số α kế thừa từ báo cáo 2, đã được chọn trên dữ liệu phát triển nên có nguy cơ khớp quá mức.)*

## Tài liệu ôn vấn đáp & pgAdmin

- [sql/kiem_tra_yc3.sql](sql/kiem_tra_yc3.sql) — 9 câu SQL trình diễn trực tiếp trên pgAdmin (8 bảng, FK, GiST, `feature_catalog`, `v_audio_summary`, `v_instrument_profile`, KNN + `EXPLAIN ANALYZE`, `query_logs`).
- [HUONG_DAN_CHAY.md](HUONG_DAN_CHAY.md) — hướng dẫn cài đặt, chạy web và kịch bản demo 6 tệp.
- [CHEAT_SHEET_VAN_DAP.md](CHEAT_SHEET_VAN_DAP.md) — tóm tắt 1 trang để đọc lướt trước giờ bảo vệ.
- [ON_TAP_VAN_DAP_CSDL.md](ON_TAP_VAN_DAP_CSDL.md) — bộ câu hỏi–đáp chi tiết 4 mức (89 câu + tính tay bằng số thật + SQL minh họa).
