# ÔN TẬP VẤN ĐÁP CSDL ĐA PHƯƠNG TIỆN — HỆ TÌM KIẾM NHẠC CỤ BỘ DÂY

> **Phiên bản hệ thống hiện hành**: `report-90-v6` · **PostgreSQL 18.6** · **8 bảng chuẩn 3NF** + **2 Views** + **6 khóa ngoại** + **15 chỉ mục** (có chỉ mục đa chiều **GiST `cube` 90 chiều**) · **524 bản thu** (7 nhạc cụ, ~18 MB trên đĩa, ~12 MB trong DB).
>
> *Mọi con số và câu SQL trong tài liệu này được đo trực tiếp từ CSDL và mã nguồn hiện hành (`test_audio/danh_gia_v6.json`, `v_instrument_profile`, `EXPLAIN ANALYZE`). Các câu SQL trong khối `sql` đều là truy vấn chỉ đọc và đã được chạy thử thành công.*

---

## Phần 0 — Bản đồ "Cái gì ở đâu?" & Sơ đồ khối (YC4a)

### 0.1 Bảng ánh xạ nhanh: Khái niệm → Code → Bảng.Cột DB

| Khái niệm / thành phần | File : Hàm trong code | Bảng / Đối tượng trong PostgreSQL |
| --- | --- | --- |
| Lược đồ CSDL, FK, GiST, View | `sql/schema.sql` | 8 bảng + 2 Views + hàm `cosine_similarity_arr` |
| Trích rút 90 đặc trưng | `app/features.py: extract_features`, `measure_features`, `spectrum_features` | → nạp vào `audio_features` |
| Từ điển 90 chiều (công thức, vai trò) | `app/features.py: build_feature_catalog`, `FEATURE_CATALOG` | `feature_catalog` (90 dòng) |
| Biến đổi `log1p` 5 chiều lệch phải | `app/features.py: LOG1P_INDICES`, `transform_features` | `feature_scaler.log_dims` (`{81,82,87,89,90}`) |
| Tham số chuẩn hóa `μ`, `σ` | `app/features.py: normalize_reference`, `normalize_query` | `feature_scaler.mean[90]`, `feature_scaler.scale[90]` |
| Trọng số 9 nhóm con `α` | `app/features.py: WEIGHT_GROUPS` | `feature_scaler.group_weights` (JSONB) |
| Centroid (TB) | `measure_features` (index 76) | `audio_features.centroid_mean_hz` = `features_raw[77]` |
| Vector xếp hạng 90 chiều | `app/features.py: ranking_embedding` | `audio_features.embedding` (`REAL[90]`) & `embedding_cube` (`cube` 90D) |
| Chỉ mục đa chiều GiST | `sql/schema.sql` | `audio_features_embedding_gist_idx` (`USING gist (embedding_cube)`) |
| Nạp dữ liệu vào DB | `app/indexer.py: index_dataset` | Transaction ACID nạp 8 bảng (`UPSERT` + `executemany`) |
| Tìm kiếm Top-5 | `app/db.py: search` (`gist_knn` / `exact_sql`) | `audio_features` JOIN `audio_files` JOIN `instruments` + ghi `query_logs` |
| API web | `app/main.py`: `/`, `/health`, `/api/db-overview`, `/api/search` | Giao tiếp với `app/db.py` + phục vụ `/audio` từ `dataset/` |
| Đánh giá offline | `tests/evaluate.py` | Ghi `test_audio/danh_gia_v6.json` |
| Kịch bản SQL trình diễn pgAdmin | `sql/kiem_tra_yc3.sql` | 9 câu truy vấn kiểm chứng |

### 0.2 Sơ đồ khối tuyến nhập kho & tuyến truy vấn (YC4a)

```mermaid
flowchart LR
  subgraph INGEST["Tuyến nhập kho (offline / khởi động)"]
    A1["524 tệp MP3 + metadata.csv"] --> A2["app/features.py\nGiải mã 22.050 Hz mono\nTrích 90 đặc trưng v6"]
    A2 --> A3["normalize_reference\nlog1p -> Z-score clip ±3\n9 nhóm α -> L2 = 1"]
    A3 --> A4["app/indexer.py\n1 Transaction ACID\nexecutemany + ANALYZE"]
    A4 --> DB[("PostgreSQL 18\n8 bảng + 2 Views\nGiST cube 90D")]
  end

  subgraph QUERY["Tuyến truy vấn (online)"]
    Q1["Người dùng tải file mới\n(≤ 50 MB)"] --> Q2["POST /api/search\nLưu tạm -> xoá sau xử lý"]
    Q2 --> Q3["app/features.py\nextract_features (90 chiều thô)"]
    Q3 --> Q4["app/db.py: search\nSnapshot REPEATABLE READ\nLấy mean/scale -> normalize_query"]
    DB --> Q4
    Q4 --> Q5["SQL KNN: GiST <->\nhoặc Exact Cosine SQL\nTop-5 + ghi query_logs"]
    Q5 --> Q6["Giao diện web\nTop-5 + phát /audio\n+ bảng trung gian YC4b"]
  end
```

---

## Mức 1 — Cơ bản (20 câu)

### Câu 1. "Show database cho thầy xem đi."
- **Trả lời nói**: Dạ em dùng PostgreSQL 18.6, database tên `string_cbir` (tổng dung lượng ~12 MB). Em có sẵn 8 bảng chuẩn 3NF, 2 View (`v_audio_summary`, `v_instrument_profile`) và 6 khóa ngoại đã kiểm chứng (`convalidated = true`). Em mở `sql/kiem_tra_yc3.sql` trong pgAdmin hoặc bấm phải DB chọn *ERD For Database* để thầy xem ngay.
- **Ở đâu**: `sql/schema.sql`, `sql/kiem_tra_yc3.sql`.
```sql
SELECT 'instruments' AS table_name, COUNT(*) AS row_count FROM public.instruments
UNION ALL SELECT 'techniques', COUNT(*) FROM public.techniques
UNION ALL SELECT 'audio_files', COUNT(*) FROM public.audio_files
UNION ALL SELECT 'audio_features', COUNT(*) FROM public.audio_features
UNION ALL SELECT 'feature_catalog', COUNT(*) FROM public.feature_catalog
UNION ALL SELECT 'feature_scaler', COUNT(*) FROM public.feature_scaler
UNION ALL SELECT 'query_logs', COUNT(*) FROM public.query_logs
UNION ALL SELECT 'index_state', COUNT(*) FROM public.index_state;
```

### Câu 2. Hệ CSDL có những bảng nào? Vai trò từng bảng?
- **Trả lời nói**: Có 8 bảng: `instruments` (7 nhạc cụ), `techniques` (22 kỹ thuật), `audio_files` (524 tệp + metadata), `audio_features` (đặc trưng tách cột + vector 90D + `cube`), `feature_catalog` (từ điển 90 chiều), `feature_scaler` (tham số `mean`/`scale`/`log_dims`/`group_weights`), `query_logs` (lịch sử truy vấn) và `index_state` (trạng thái lập chỉ mục).
- **Ở đâu**: `sql/schema.sql` (dòng 24–158).

### Câu 3. Liệt kê khóa chính (PK) và khóa ngoại (FK) của các bảng?
- **Trả lời nói**: PK lần lượt là: `instruments(name)`, `techniques(name)`, `feature_scaler(feature_version)`, `audio_files(file_id)`, `audio_features(file_id)`, `feature_catalog(dim_index)`, `query_logs(query_id)`, `index_state(name)`. Có 6 FK đều `convalidated = true`.
- **Ở đâu**: `sql/schema.sql`.
```sql
SELECT conrelid::regclass AS source_table, conname,
       pg_get_constraintdef(oid) AS definition, convalidated
FROM pg_constraint
WHERE contype = 'f' AND connamespace = 'public'::regnamespace
ORDER BY source_table, conname;
```

### Câu 4. Quan hệ giữa `audio_files` và `audio_features` là 1-1 hay 1-n?
- **Trả lời nói**: Là **1-1** vì `audio_features.file_id` vừa là PK vừa là FK tham chiếu `audio_files(file_id) ON DELETE CASCADE`. Em tách ra để tách phần metadata quản lý nhẹ khỏi dữ liệu vector 90 chiều và chỉ mục GiST nặng.
- **Ở đâu**: `sql/schema.sql` (`audio_features.file_id`).

### Câu 5. Tại sao không lưu file MP3 dạng BLOB (`BYTEA`) trực tiếp trong PostgreSQL?
- **Trả lời nói**: 524 file MP3 nặng khoảng 18 MB; nếu nhúng BLOB vào DB sẽ làm phình bảng, WAL và chậm backup/restore. Theo chuẩn CSDL đa phương tiện, em lưu tệp gốc trên đĩa (`dataset/`) và chỉ lưu đường dẫn `relative_path`, kích thước, `sha256` trong DB, đồng thời web phát âm thanh trực tiếp qua HTTP Range (`/audio`).
- **Ở đâu**: `audio_files.relative_path`, `app/main.py` (`app.mount("/audio", ...)`).

### Câu 6. File âm thanh gốc đang nằm ở đâu? Có đảm bảo không trùng đường dẫn không?
- **Trả lời nói**: Nằm trong thư mục `dataset/` chia 7 thư mục con (`01_Violin` đến `07_Mandolin`). Trong DB, cột `relative_path` có ràng buộc `UNIQUE NOT NULL` nên không thể có 2 bản ghi trỏ cùng một tệp.
- **Ở đâu**: `audio_files.relative_path`.
```sql
SELECT file_id, instrument_name, relative_path
FROM public.audio_files
ORDER BY file_id
LIMIT 7;
```

### Câu 7. Bộ dữ liệu có bao nhiêu file, mấy nhạc cụ, phân bố ra sao?
- **Trả lời nói**: Có **524 bản thu** thuộc **7 nhạc cụ bộ dây**: 6 nhạc cụ có đúng 75 bản (Violin, Viola, Cello, Double Bass, Guitar, Mandolin) và Banjo có 74 bản. Tính theo cơ chế kích âm từng bản thu có **295 Bowed** và **229 Plucked** (do Viola có 5 bản pizzicato).
- **Ở đâu**: `dataset/metadata.csv`, bảng `audio_files`.
```sql
SELECT instrument_name, excitation_method, COUNT(*) AS cnt
FROM public.audio_files
GROUP BY instrument_name, excitation_method
ORDER BY instrument_name, excitation_method;
```

### Câu 8. Thời lượng các file âm thanh nằm trong khoảng nào?
- **Trả lời nói**: Thời lượng ngắn nhất **0,73 s**, dài nhất **26,62 s** (`VA_069`), trung bình **2,85 s** — đủ chứa pha khởi âm, ngân và tắt dần của từng nốt.
- **Ở đâu**: `audio_files.duration_s`.
```sql
SELECT ROUND(MIN(duration_s)::numeric, 2) AS min_s,
       ROUND(AVG(duration_s)::numeric, 2) AS avg_s,
       ROUND(MAX(duration_s)::numeric, 2) AS max_s
FROM public.audio_files;
```

### Câu 9. Định dạng lưu trữ và thông số chuẩn hóa khi giải mã là gì?
- **Trả lời nói**: Kho lưu dạng MP3 gốc. Khi trích rút đặc trưng (cả kho lẫn truy vấn), hệ thống giải mã về **mono**, tần số lấy mẫu **22.050 Hz**, lượng tử **PCM16** rồi xử lý DSP ở `float64`. API hỗ trợ tải lên `.mp3`, `.wav`, `.flac`, `.ogg`, `.m4a`, `.aac`, `.mp4` (M4A/AAC/MP4 cần FFmpeg).
- **Ở đâu**: `app/features.py: SR = 22_050`, `load_audio`, `app/main.py: /api/search`.

### Câu 10. Metadata của mỗi file gồm những trường nào?
- **Trả lời nói**: Gồm `file_id`, `relative_path`, `new_name`, `original_name`, `instrument_name`, `excitation_method`, `pitch` (72 giá trị cao độ), `dynamics` (9 mức cường độ), `technique_name` (22 kỹ thuật), `duration_s`, `sample_rate`, `file_size_bytes`, `sha256`, `drive_file_id`, `view_url`, `indexed_at`.
- **Ở đâu**: `sql/schema.sql` (`audio_files`).

### Câu 11. Cột `sha256` và `file_size_bytes` để làm gì?
- **Trả lời nói**: Dùng để kiểm tra tính toàn vẹn tệp âm thanh trên đĩa và phát hiện tệp trùng lặp. Trong kho hiện tại, cả **524/524** tệp có `sha256` phân biệt hoàn toàn.
- **Ở đâu**: `app/indexer.py: _file_sha256`, `audio_files.sha256`.
```sql
SELECT COUNT(*) AS total, COUNT(DISTINCT sha256) AS distinct_sha256,
       pg_size_pretty(SUM(file_size_bytes)) AS disk_size
FROM public.audio_files;
```

### Câu 12. Quy ước `file_id` như thế nào?
- **Trả lời nói**: Tiền tố 2 chữ cái theo nhạc cụ + số thứ tự 3 chữ số: `VN_` (Violin), `VA_` (Viola), `VC_` (Cello), `DB_` (Double Bass), `GT_` (Guitar), `BJ_` (Banjo), `MD_` (Mandolin).
- **Ở đâu**: `dataset/metadata.csv`, `audio_files.file_id`.

### Câu 13. Bảng `feature_catalog` để làm gì?
- **Trả lời nói**: Là từ điển dữ liệu ngay trong DB mô tả đủ **90 chiều đặc trưng** (`dim_index` 1–90): tên cột thật trong `audio_features`, tên đặc trưng, nhóm, vai trò (`Tương đồng`/`Phân biệt`), đơn vị, công thức và mục đích. Giao diện web đọc bảng này trực tiếp khi hiển thị bảng trung gian YC4b.
- **Ở đâu**: `feature_catalog`, `app/features.py: build_feature_catalog`, `app/db.py: search`.
```sql
SELECT group_name, role, COUNT(*) AS dims,
       MIN(dim_index) || '–' || MAX(dim_index) AS dim_range
FROM public.feature_catalog
GROUP BY group_name, role
ORDER BY MIN(dim_index);
```

### Câu 14. Bảng `query_logs` lưu gì? Có lưu file người dùng tải lên không?
- **Trả lời nói**: Không lưu file tải lên (tệp tạm bị xóa ngay trong khối `finally` của `/api/search`). `query_logs` chỉ lưu metadata lượt truy vấn: thời điểm, tên file, thời lượng, `feature_version`, `search_method`, `candidate_count`, thời gian thực thi câu SQL tìm kiếm (`processing_ms`), `top1_file_id`, `top1_similarity` và JSONB `top5_results`.
- **Ở đâu**: `app/main.py` (`finally: temp_path.unlink(missing_ok=True)`), `app/db.py: _record_query_log`.
```sql
SELECT query_id, query_filename, search_method,
       ROUND(processing_ms::numeric, 2) AS sql_ms, top1_file_id,
       ROUND(top1_similarity::numeric, 6) AS top1_cos
FROM public.query_logs
ORDER BY queried_at DESC, query_id DESC
LIMIT 5;
```

### Câu 15. Bảng `index_state` để làm gì?
- **Trả lời nói**: Lưu cờ trạng thái quá trình lập chỉ mục (`name = 'dataset_indexed'`, `value = 'complete'`). Khi web khởi động, `ensure_indexed()` kiểm tra cờ này cùng `feature_scaler` và đủ 524/90 dòng để biết có cần chạy lại `indexer` không.
- **Ở đâu**: `app/db.py: ensure_indexed`, `get_index_state`.
```sql
SELECT * FROM public.index_state;
```

### Câu 16. Hai SQL View trong DB là gì và dùng khi nào?
- **Trả lời nói**: `v_audio_summary` ghép `audio_files` + `instruments` + `audio_features` để xem nhanh đặc trưng vật lý từng bản thu; `v_instrument_profile` tính trung bình các đặc trưng theo từng nhạc cụ và cơ chế kích âm, dùng ngay trên giao diện web và khi kiểm chứng YC1–YC2.
- **Ở đâu**: `sql/schema.sql` (cuối file).
```sql
SELECT * FROM public.v_instrument_profile;
```

### Câu 17. Có những ràng buộc `CHECK` nào đảm bảo chất lượng dữ liệu?
- **Trả lời nói**: Có `CHECK` ép đúng độ dài mảng (`mfcc_mean/std`, `delta_mfcc_mean/std` = 13; `chroma_mean/std` = 12; `features_raw`, `feature_valid`, `embedding`, `mean`, `scale` = 90; `cube_dim(embedding_cube) = 90`), `excitation_method IN ('Bowed','Plucked')`, `duration_s > 0`, `dim_index BETWEEN 1 AND 90`, `role IN ('Tương đồng','Phân biệt')`, `sample_count > 0`.
- **Ở đâu**: `sql/schema.sql`.
```sql
SELECT conrelid::regclass AS tbl, conname, pg_get_constraintdef(oid) AS defn
FROM pg_constraint
WHERE contype = 'c' AND connamespace = 'public'::regnamespace
ORDER BY tbl, conname
LIMIT 12;
```

### Câu 18. Toàn bộ DB hiện chiếm bao nhiêu dung lượng?
- **Trả lời nói**: Cả database `string_cbir` khoảng **12 MB**; lớn nhất là bảng `audio_features` (~2,16 MB gồm dữ liệu bảng ~1,05 MB và chỉ mục ~0,81 MB, riêng chỉ mục GiST `cube` ~752 kB).
- **Ở đâu**: PostgreSQL metadata.
```sql
SELECT tablename,
       pg_size_pretty(pg_relation_size(quote_ident(tablename))) AS heap_size,
       pg_size_pretty(pg_indexes_size(quote_ident(tablename))) AS idx_size,
       pg_size_pretty(pg_total_relation_size(quote_ident(tablename))) AS total_size
FROM pg_tables
WHERE schemaname = 'public'
ORDER BY pg_total_relation_size(quote_ident(tablename)) DESC;
```

### Câu 19. Muốn xem kỹ thuật `tremolo` hay `pizzicato` trong kho thì truy vấn sao?
- **Trả lời nói**: Lọc trên `audio_files` theo `technique_name`. Trong kho, toàn bộ **39** bản `tremolo` thuộc về **Mandolin**; còn các bản `pizzicato` thuộc về **Viola** (5 bản).
- **Ở đâu**: `audio_files.technique_name`.
```sql
SELECT instrument_name, technique_name, excitation_method, COUNT(*) AS cnt
FROM public.audio_files
WHERE technique_name IN ('tremolo', 'pizz-normal', 'snap-pizz', 'pizz-glissando')
GROUP BY 1, 2, 3
ORDER BY 2, 1;
```

### Câu 20. Có nhãn nhạc cụ nào bị thiếu, hoặc bản ghi nào thiếu vector không?
- **Trả lời nói**: Không. Tất cả `524` dòng trong `audio_files` đều khớp 1-1 với `audio_features`, không có `technique_name IS NULL` và không có chiều nào `feature_valid = false`.
- **Ở đâu**: `audio_files`, `audio_features`.
```sql
SELECT COUNT(*) AS files,
       COUNT(f.file_id) AS with_features,
       COUNT(*) FILTER (WHERE af.technique_name IS NULL) AS null_tech
FROM public.audio_files af
LEFT JOIN public.audio_features f ON f.file_id = af.file_id;
```

---

## Mức 2 — Trung bình (25 câu)

### Câu 21. Nhóm đặc trưng MFCC (chiều 1–26) lưu ở đâu, công thức, để làm gì?
- **Trả lời nói**: Lưu ở `audio_features.mfcc_mean[13]` (chiều 1–13) và `mfcc_std[13]` (chiều 14–26), cũng nằm trong `features_raw[1:26]`. Vai trò: **Tương đồng** — mô tả bao phổ và màu âm đặc trưng của hộp cộng hưởng. Công thức: 26 bộ lọc Mel Slaney chuẩn diện tích → `ln(bank · |X|² + ε)` → `DCT-II` trực chuẩn lấy 13 hệ số, tổng hợp TB & ĐLC trên các khung RMS ≥ −35 dB.
- **Ở đâu**: `app/features.py: spectrum_features`, `audio_features.mfcc_mean/mfcc_std`.

### Câu 22. Tại sao `MFCC c0` lại có trọng số `α` rất nhỏ (`0.002`)?
- **Trả lời nói**: Vì hệ số `c0` phản ánh chủ yếu năng lượng tổng (âm lượng to/nhỏ của bản thu) chứ không phải màu âm nhạc cụ. Giảm `α` của `c0` xuống `0.002` giúp hệ thống ít bị lệ thuộc vào mức thu âm lớn nhỏ giữa các phòng thu khác nhau.
- **Ở đâu**: `app/features.py: WEIGHT_GROUPS`, `feature_scaler.group_weights`.

### Câu 23. Delta MFCC (chiều 27–52) tính thế nào và khác MFCC tĩnh ra sao?
- **Trả lời nói**: Lưu ở `delta_mfcc_mean[13]` và `delta_mfcc_std[13]`. Tính bằng hồi quy bậc 1 với `Θ = 2`: `Δc_t = Σ(n=1..2) n·(c_{t+n} − c_{t−n}) / 10` (lặp giá trị biên). Nếu MFCC mô tả màu âm *tại một khung*, thì ΔMFCC bắt *tốc độ thay đổi màu âm theo thời gian* (vai trò **Tương đồng**).
- **Ở đâu**: `app/features.py: spectrum_features` (`delta`).

### Câu 24. Chroma (chiều 53–76) lưu ở đâu, có nhạy quãng tám không?
- **Trả lời nói**: Lưu ở `chroma_mean[12]` (chiều 53–64) và `chroma_std[12]` (chiều 65–76) theo thứ tự 12 lớp nốt `C, C#, D, ..., B`. Gán bin công suất tần số dương `f > 0` về lớp nốt `round(12·log2(f/440) + 9) mod 12` rồi chia tổng công suất khung. Chroma **bất biến quãng tám** (A3 và A4 cùng dồn vào vị trí `A` = `chroma_mean[10]`).
- **Ở đâu**: `app/features.py: _CHROMA_CLASSES`, `audio_features.chroma_mean/chroma_std`.
```sql
SELECT af.file_id, af.pitch, ROUND(f.chroma_mean[10]::numeric, 4) AS chroma_a_mean
FROM public.audio_files af
JOIN public.audio_features f ON f.file_id = af.file_id
WHERE af.file_id IN ('VN_001', 'VN_031')
ORDER BY af.file_id;
```

### Câu 25. Spectral Centroid (chiều 77–78) ở đâu, công thức, ý nghĩa?
- **Trả lời nói**: Cột `centroid_mean_hz` (`features_raw[77]`) và `centroid_std_hz` (`features_raw[78]`). Công thức: `Σ(f·A(f)) / (ΣA(f) + ε)` dùng **phổ biên độ** `A(f)` trên khung RMS ≥ −35 dB. Vai trò **Phân biệt** — đo độ "sáng": Violin TB **1763,8 Hz**, Double Bass TB **481,9 Hz**.
- **Ở đâu**: `app/features.py: spectrum_features`, `audio_features.centroid_mean_hz`.

### Câu 26. Spectral Rolloff 85% (chiều 79–80) dùng phổ biên độ hay công suất?
- **Trả lời nói**: Dùng **phổ công suất** `A(f)²`: là tần số nhỏ nhất `f` sao cho năng lượng tích lũy từ 0 tới `f` đạt `≥ 85%` tổng công suất khung. Lưu ở `rolloff_mean_hz` và `rolloff_std_hz`. Phân biệt mạnh vùng năng lượng tần số: Double Bass TB **134,4 Hz**, Violin TB **1338,3 Hz**.
- **Ở đâu**: `app/features.py: spectrum_features` (`rolloff`), `audio_features.rolloff_mean_hz`.

### Câu 27. Spectral Flux (chiều 81–82) trong code tính bằng công thức nào?
- **Trả lời nói**: Trong `report-90-v6`, Flux là **tổng bình phương hiệu phổ biên độ** giữa 2 khung liên tiếp: `SF(t) = Σ_k (A_{k,t} − A_{k,t−1})²` (**không lấy căn**). Khác với `onset` vốn chỉ lấy phần tăng dương `max(diff, 0)`. Lưu ở `flux_mean` và `flux_std`, khi chuẩn hóa có `log1p`.
- **Ở đâu**: `app/features.py: spectrum_features` (`flux`), `audio_features.flux_mean/flux_std`.

### Câu 28. ZCR (chiều 83–84) và Spectral Flatness (chiều 85–86) ở đâu, để làm gì?
- **Trả lời nói**: Lưu ở `zcr_mean/zcr_std` và `flatness_mean/flatness_std` (vai trò **Phân biệt**). ZCR đếm số lần đổi dấu chia `N − 1 = 550` (Double Bass TB `0,0130`, Violin TB `0,0798`). Flatness = trung bình nhân / trung bình cộng của phổ biên độ (gần 0 là âm hài rõ, gần 1 là giống nhiễu).
- **Ở đâu**: `app/features.py: spectrum_features`, `audio_features`.

### Câu 29. 4 đặc trưng miền thời gian (chiều 87–90) là gì và ở cột nào?
- **Trả lời nói**: Lưu tách ở `attack_time_s` (87), `attack_slope` (88), `tail_ratio` (89), `onset_count` (90). Tính trên toàn tín hiệu: Attack trên bao RMS 1024 mẫu (làm trơn 3 khung, 10%→90% đỉnh); Slope = `0,8 / attack_time_s`; Tail = năng lượng 10% mẫu cuối / toàn tệp; Onset = số đỉnh flux dương ≥ `0,12·max`, cách ≥ 6 khung.
- **Ở đâu**: `app/features.py: measure_features`.
```sql
SELECT file_id, instrument_name, attack_time_s, attack_slope, tail_ratio, onset_count
FROM public.v_audio_summary
WHERE file_id IN ('VN_001', 'BJ_001', 'GT_001', 'DB_001');
```

### Câu 30. Thông số khung 551, bước 220, Hamming, FFT 1024 từ đâu ra?
- **Trả lời nói**: Ở `SR = 22.050 Hz`: khung 25 ms = `round(0.025 × 22050) = 551` mẫu; bước 10 ms = `round(0.010 × 22050) = 220` mẫu (chồng lấp ~60%). Cửa sổ Hamming giảm rò rỉ phổ; đệm 0 lên `1024` (lũy thừa 2) để FFT chạy nhanh và tăng độ phân giải nội suy tần số (~21,5 Hz/bin).
- **Ở đâu**: `app/features.py` (dòng 15–18).

### Câu 31. Mặt nạ RMS −35 dB hoạt động như thế nào và áp dụng cho nhóm nào?
- **Trả lời nói**: Tính RMS của từng khung 551 mẫu *không cửa sổ*, chỉ giữ các khung có `RMS ≥ peak_RMS × 10^(−35/20)` (~1,78% đỉnh). Áp dụng khi tổng hợp **MFCC tĩnh, Centroid, Rolloff, Flatness** để tránh các đoạn im lặng đầu/cuối kéo tụt thống kê. ΔMFCC, Chroma, Flux, ZCR và 4 đặc trưng thời gian dùng toàn chuỗi khung / toàn tệp.
- **Ở đâu**: `app/features.py: spectrum_features` (`active`).

### Câu 32. Vì sao không cắt ngắn 3 giây hay trim im lặng biên ở `report-90-v6`?
- **Trả lời nói**: Để giữ nguyên thời lượng thật của bản thu và giữ chính xác 4 đặc trưng thời gian (đặc biệt `tail_ratio` và `onset_count` ở các file dài hơn 3 giây), đồng thời vẫn chống nhiễu khung lặng bằng mặt nạ RMS −35 dB.
- **Ở đâu**: `app/features.py: measure_features`.

### Câu 33. Cột `feature_valid BOOLEAN[90]` dùng để làm gì?
- **Trả lời nói**: Đánh dấu từng chiều có đo trực tiếp được (`true`) hay không đo được (`false`), ví dụ `attack_slope` khi `attack_time_s = 0` (tín hiệu tăng từ 10% lên 90% trong cùng 1 khung 10 ms). Chiều `false` sẽ được điền bằng trung bình tham chiếu (dùng `expm1(mean)` ở đơn vị gốc nếu là chiều `log1p`), đảm bảo DB không bao giờ chứa `NaN`/`Infinity`.
- **Ở đâu**: `app/features.py: impute_features`, `impute_raw_features`, `app/indexer.py`.

### Câu 34. Khi `VN_001` có giá trị cụ thể, làm sao kiểm tra nhanh các cột đặc trưng trên DB?
- **Trả lời nói**: Em query trực tiếp từ `audio_features` hoặc `v_audio_summary` theo `file_id = 'VN_001'`. Ví dụ `VN_001` có `mfcc_mean[1] = -41,90028`, `rolloff_mean_hz = 810,5974 Hz`, `centroid_mean_hz = 1272,8278 Hz`, `attack_time_s = 0,2794 s`, `onset_count = 10`.
- **Ở đâu**: `audio_features`.
```sql
SELECT file_id, ROUND(mfcc_mean[1]::numeric, 5) AS mfcc0,
       ROUND(centroid_mean_hz::numeric, 4) AS centroid_hz,
       ROUND(rolloff_mean_hz::numeric, 4) AS rolloff_hz,
       ROUND(flux_mean::numeric, 4) AS flux,
       ROUND(attack_time_s::numeric, 4) AS attack_s,
       onset_count
FROM public.audio_features
WHERE file_id = 'VN_001';
```

### Câu 35. `indexer.py` nạp dữ liệu vào DB theo trình tự nào? Nếu lỗi giữa chừng thì sao?
- **Trả lời nói**: Toàn bộ thao tác ghi 8 bảng nằm trong **1 transaction ACID** duy nhất: (1) upsert `instruments`, `techniques`, `feature_catalog`, (2) upsert `feature_scaler`, (3) `DELETE FROM audio_files` (cascade `audio_features`), (4) `executemany` 524 dòng vào `audio_files` và `audio_features`, (5) cập nhật `index_state = 'complete'`. Nếu lỗi giữa chừng, PostgreSQL tự `ROLLBACK`, dữ liệu cũ còn nguyên vẹn.
- **Ở đâu**: `app/indexer.py: index_dataset` (dòng 248–340).

### Câu 36. Vì sao `indexer.py` dùng `UPSERT` cho `feature_scaler` mà không `DELETE` rồi `INSERT`?
- **Trả lời nói**: Vì bảng `query_logs` có khóa ngoại `feature_version REFERENCES feature_scaler(feature_version)`. Nếu `DELETE FROM feature_scaler` sẽ bị PostgreSQL chặn do vi phạm toàn vẹn tham chiếu khi `query_logs` đã có dữ liệu.
- **Ở đâu**: `app/indexer.py` (`ON CONFLICT (feature_version) DO UPDATE`), `sql/schema.sql`.

### Câu 37. `ON DELETE CASCADE` và `ON DELETE SET NULL` được đặt ở đâu, để làm gì?
- **Trả lời nói**: `audio_features.file_id` dùng `ON DELETE CASCADE` — xóa một file âm thanh thì đặc trưng của nó tự mất theo (không để bản ghi mồ côi). `query_logs.top1_file_id` dùng `ON DELETE SET NULL` — nếu chạy lại `indexer` (xóa và nạp lại `audio_files`), lịch sử truy vấn vẫn được giữ lại, chỉ `top1_file_id` tạm đặt `NULL` còn mã Top-1 vẫn nằm trong JSONB `top5_results`. Hiện DB đã dọn sạch các dòng cũ bị `NULL`, chỉ giữ lại **12 dòng** truy vấn hợp lệ đầy đủ `top1_file_id` và `sql_ms`.
- **Ở đâu**: `sql/schema.sql`.

### Câu 38. Tại sao dùng `executemany` thay vì chạy 524 câu `INSERT` rời trong vòng `for`?
- **Trả lời nói**: Gom lô qua `cur.executemany(...)` giúp giảm overhead giao thức/lập kế hoạch giữa Python và PostgreSQL, nạp nhanh 524 dòng chỉ trong tích tắc. Sau khi commit còn chạy `ANALYZE` để bộ tối ưu truy vấn cập nhật thống kê mới cho chỉ mục GiST.
- **Ở đâu**: `app/indexer.py` (dòng 299–338).

### Câu 39. Những B-tree index nào đang có và phục vụ truy vấn nào?
- **Trả lời nói**: Ngoài PK/UNIQUE (tự tạo B-tree), có: `audio_files_instrument_idx` (lọc/nhóm theo nhạc cụ), `audio_files_technique_idx` (lọc kỹ thuật), `audio_files_excitation_idx` (lọc Bowed/Plucked), `audio_features_version_idx` (lọc `WHERE feature_version = 'report-90-v6'`), `query_logs_queried_at_idx` (sắp xếp `DESC` 10 truy vấn gần nhất). Tổng cộng có **15 chỉ mục** (14 B-tree + 1 GiST).
- **Ở đâu**: `sql/schema.sql`.
```sql
SELECT tablename, indexname,
       CASE WHEN indexdef ILIKE '%USING gist%' THEN 'GiST' ELSE 'B-tree' END AS index_type
FROM pg_indexes
WHERE schemaname = 'public'
ORDER BY index_type DESC, tablename, indexname;
```

### Câu 40. Chế độ `gist_knn` khác `exact_sql` ở chỗ nào?
- **Trả lời nói**: Cả hai đều chạy trong PostgreSQL trên cùng snapshot `REPEATABLE READ READ ONLY`. `gist_knn` sắp xếp theo `ORDER BY embedding_cube <-> cube($1) ASC LIMIT 5` (dùng chỉ mục đa chiều GiST), còn `exact_sql` sắp xếp theo `ORDER BY cosine_similarity_arr(embedding, $1) DESC LIMIT 5` (tính trực tiếp tích vô hướng mọi dòng). Trên cả 6 file demo, Top-5 của hai chế độ **khớp 100%**.
- **Ở đâu**: `app/db.py: search`.

### Câu 41. Hàm SQL `cosine_similarity_arr(a REAL[], b REAL[])` viết thế nào?
- **Trả lời nói**: Là hàm SQL thuần `IMMUTABLE STRICT PARALLEL SAFE` dùng `unnest(a, b)` rồi `SUM((x * y)::DOUBLE PRECISION)`. Vì `a`, `b` đã chuẩn hóa L2 = 1 nên tích vô hướng chính là Cosine Similarity.
- **Ở đâu**: `sql/schema.sql` (`cosine_similarity_arr`).
```sql
SELECT pg_get_functiondef('public.cosine_similarity_arr(real[], real[])'::regprocedure);
```

### Câu 42. `ensure_indexed()` khi khởi động server kiểm tra gì?
- **Trả lời nói**: Kiểm tra 4 điều kiện cùng lúc: `index_state = 'complete'`, có `feature_scaler` đúng `FEATURE_VERSION`, `scaler.sample_count = count(audio_files) = count(audio_features WHERE version)`, và `count(feature_catalog) = 90`. Đủ cả 4 thì bỏ qua bước nạp để web lên ngay.
- **Ở đâu**: `app/db.py: ensure_indexed`.

### Câu 43. Chạy `python -m app.indexer` (không `--force`) khác gì `--force`?
- **Trả lời nói**: Không có `--force` sẽ tái sử dụng `features_raw` (phục hồi `NaN` theo `feature_valid`) đã lưu trong DB của các file cùng `feature_version`, chỉ giải mã file mới — phù hợp khi cập nhật `feature_catalog` hoặc thêm vài file. Có `--force` sẽ giải mã và trích lại toàn bộ 524 file từ đĩa.
- **Ở đâu**: `app/indexer.py: index_dataset` (`previous = {} if force else ...`).

### Câu 44. Quy trình xử lý một request `POST /api/search` từ đầu đến cuối?
- **Trả lời nói**: (1) Kiểm tra DB sẵn sàng, `method`, đuôi file, kích thước ≤ 50 MB, không rỗng; (2) lưu file tạm bằng `NamedTemporaryFile`; (3) gọi `extract_features(temp_path)` lấy vector 90 chiều thô; (4) gọi `app.db.search(...)` chạy SQL KNN và ghi `query_logs`; (5) trả JSON kết quả + chi tiết trung gian YC4b; (6) luôn xóa file tạm trong `finally`.
- **Ở đâu**: `app/main.py: search_audio`.

### Câu 45. Trong `sql_ms` và `db_query_ms`, con số nào dùng để so sánh GiST vs Exact SQL?
- **Trả lời nói**: **`sql_ms`**, vì nó chỉ đo đúng thời gian thực thi câu `SELECT ... ORDER BY ... LIMIT 5` (execute + fetchall). Còn `db_query_ms` gồm cả mở kết nối, đọc `feature_scaler`, đếm số ứng viên, `normalize_query` và đọc `feature_catalog`. Đo thực tế trên 6 file demo: `sql_ms` của **`gist_knn` là 10–29 ms**, còn **`exact_sql` là 43–72 ms** (GiST nhanh hơn khoảng **2–6 lần** khi tách riêng câu SQL).
- **Ở đâu**: `app/db.py: search` (`sql_started`), `query_logs.processing_ms`.

---

## Mức 3 — Khó (20 câu)

### Câu 46. Extension `cube` trong PostgreSQL là gì và giới hạn bao nhiêu chiều?
- **Trả lời nói**: `cube` là extension chuẩn đi kèm PostgreSQL để biểu diễn điểm/khối đa chiều (tối đa **100 chiều** mặc định). Vector của em có đúng **90 chiều** nên dùng `cube` + chỉ mục **GiST** được ngay trên PostgreSQL 18 mà không phải cài thư viện ngoài.
- **Ở đâu**: `sql/schema.sql`, `audio_features.embedding_cube`.
```sql
SELECT extname, extversion FROM pg_extension WHERE extname = 'cube';
```

### Câu 47. GiST hoạt động thế nào khi truy vấn KNN với toán tử `<->`?
- **Trả lời nói**: GiST (Generalized Search Tree) xây cây các hình hộp bao (bounding boxes) chứa các điểm `cube` 90 chiều. Khi chạy `ORDER BY embedding_cube <-> query LIMIT 5`, PostgreSQL dùng hàng đợi ưu tiên (branch-and-bound) duyệt từ hộp gần nhất trước, bỏ qua các nhánh có khoảng cách tối thiểu lớn hơn ứng viên thứ 5 hiện tại.
- **Ở đâu**: `audio_features_embedding_gist_idx`.

### Câu 48. Chứng minh toán học vì sao khoảng cách Euclid `<->` tương đương Cosine Similarity?
- **Trả lời nói**: Mọi vector `q` và `e` đều được chuẩn hóa L2 (`‖q‖₂ = ‖e‖₂ = 1`). Khai triển bình phương khoảng cách Euclid:
  `d² = ‖q − e‖₂² = ‖q‖₂² + ‖e‖₂² − 2(qᵀe) = 1 + 1 − 2·cos(q, e) = 2 − 2·cos(q, e)`.
  Suy ra **`cos(q, e) = 1 − d² / 2`**. Vì hàm `1 − d²/2` nghịch biến nghiêm ngặt theo `d ≥ 0`, sắp xếp `d` tăng dần cho thứ hạng **giống hệt** sắp xếp Cosine giảm dần.
- **Ở đâu**: `app/features.py: _weight_and_normalize`, `app/db.py: search`.

### Câu 49. Đọc kết quả `EXPLAIN (ANALYZE, BUFFERS)` của truy vấn KNN như thế nào?
- **Trả lời nói**: Kế hoạch thực thi thật trên DB cho thấy PostgreSQL chọn **`Index Scan using audio_features_embedding_gist_idx`** (không phải Seq Scan!), có `Order By: (embedding_cube <-> (InitPlan 1).col1)`, đọc `shared hit=120` buffers, và thời gian thực thi **~4,06 ms** trên 524 bản ghi.
- **Ở đâu**: `sql/kiem_tra_yc3.sql` (câu 8).
```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT f.file_id,
       f.embedding_cube <-> (SELECT embedding_cube FROM public.audio_features WHERE file_id = 'VN_001') AS dist
FROM public.audio_features f
WHERE f.feature_version = 'report-90-v6'
ORDER BY dist ASC
LIMIT 5;
```

### Câu 50. `REPEATABLE READ READ ONLY` trong `search()` chống lỗi gì?
- **Trả lời nói**: Ngăn lỗi *non-repeatable read* khi `indexer` đang ghi lại kho song song với lúc có truy vấn: đảm bảo `feature_scaler` (`mean`, `scale`), `audio_features` (`embedding`, `embedding_cube`) và `feature_catalog` đều được đọc từ **cùng một ảnh chụp (snapshot)** nhất quán.
- **Ở đâu**: `app/db.py: search` (dòng 94–96).

### Câu 51. Tại sao dùng `T(x) = log1p(x)` đúng ở 5 chiều `(81, 82, 87, 89, 90)`?
- **Trả lời nói**: Đó là `flux_mean`, `flux_std`, `attack_time_s`, `tail_ratio`, `onset_count` — đều không âm và có phân bố **lệch phải mạnh** (ví dụ `flux_mean` từ ~1 đến 926,97 ở `DB_005`; `onset_count` từ 1 đến 304 ở `VA_069`). `log1p(x) = ln(1 + x)` nén đuôi phải và vẫn xác định tại `x = 0`, giúp Z-score ổn định hơn.
- **Ở đâu**: `app/features.py: LOG1P_INDICES = (80, 81, 86, 88, 89)`.
```sql
SELECT feature_version, log_dims, sample_count FROM public.feature_scaler;
```

### Câu 52. Tại sao phải `clip` Z-score vào `[-3, 3]`?
- **Trả lời nói**: Để chặn các giá trị ngoại lai (ví dụ `Violin-440Hz.ogg` có `Chroma A` raw `z = 3,803` > 3, bị kẹp về `3,000`). Nếu không kẹp, một chiều ngoại lai có thể chiếm ưu thế quá lớn khi tính chuẩn L2 của khối và làm méo điểm cosine.
- **Ở đâu**: `app/features.py: Z_CLIP = 3.0`.

### Câu 53. Tại sao lại chuẩn hóa L2 riêng từng nhóm trong 9 nhóm con trước khi nhân `√α`?
- **Trả lời nói**: Nếu gộp chung 90 chiều rồi chuẩn L2, nhóm nhiều chiều (Chroma 24 chiều) sẽ tự động lấn át nhóm ít chiều (Thời gian 4 chiều). Khi chuẩn L2 *riêng từng khối* rồi nhân `√α_b`, bình phương chuẩn của khối `b` đúng bằng `α_b` (với `Σ α_b ≈ 1`) — tức đóng góp tối đa của từng nhóm được kiểm soát rõ ràng.
- **Ở đâu**: `app/features.py: WEIGHT_GROUPS`, `_weight_and_normalize`.
```sql
SELECT jsonb_pretty(group_weights) AS weights_9_groups FROM public.feature_scaler;
```

### Câu 54. Vì sao `mean` và `scale` trong `feature_scaler` phải fit chỉ trên kho tham chiếu?
- **Trả lời nói**: Để mọi vector (kho và truy vấn) cùng được ánh xạ vào **một hệ tọa độ duy nhất**. Nếu tính lại `mean`/`scale` có cả file truy vấn thì tọa độ kho bị thay đổi sau mỗi lượt hỏi và chỉ mục GiST `embedding_cube` đã xây sẽ mất hiệu lực. Ngoài ra với 1 file truy vấn riêng lẻ, `std = 0` nên Z-score vô nghĩa.
- **Ở đâu**: `app/features.py: normalize_reference`, `normalize_query`.

### Câu 55. Với `mean`/`scale` ở các chiều `log1p`, chúng mang đơn vị gì?
- **Trả lời nói**: Mang đơn vị **sau biến đổi `T(x) = log1p(x)`**, *không* cùng đơn vị với `features_raw`! Vì vậy khi cần điền giá trị thiếu về lại đơn vị gốc cho `features_raw` hoặc các cột scalar, code phải biến đổi ngược bằng `expm1(mean[idx])`.
- **Ở đâu**: `app/features.py: impute_raw_features`.

### Câu 56. Chuyện gì xảy ra nếu một chiều có độ lệch chuẩn gần 0 (`scale < 1e-8`)?
- **Trả lời nói**: Code coi đó là chiều hằng số: gán `scale = 0`, chia an toàn cho `1.0` rồi gán thẳng `z = 0.0` cho chiều đó (kể cả khi file truy vấn có giá trị bất thường ở chiều đó). Có unit test `test_constant_dimensions_do_not_affect_new_queries` kiểm chứng.
- **Ở đâu**: `app/features.py: normalize_reference`, `normalize_query`.

### Câu 57. Độ phức tạp thời gian của tìm kiếm `exact_sql` so với `gist_knn` là bao nhiêu?
- **Trả lời nói**: `exact_sql` luôn phải quét tuyến tính toàn bộ `n` bản ghi: `O(n · d)` (với `n = 524`, `d = 90` là 47.160 phép nhân). `gist_knn` trung bình `O(log n)` ở số chiều thấp, **nhưng** ở `d = 90` do lời nguyền nhiều chiều, số hộp bao phải thăm tăng mạnh nên khi `n` lớn có thể tiệm cận `O(n)`.
- **Ở đâu**: `app/db.py: search`.

### Câu 58. Nếu kho tăng lên 100.000 hoặc 1.000.000 file âm thanh, hệ thống cần đổi gì?
- **Trả lời nói**: (1) Thay `cube` (giới hạn 100 chiều, GiST lọc kém ở chiều cao) bằng **`pgvector`** với kiểu `vector(90)` và chỉ mục ANN **`HNSW`** hoặc `IVFFlat` (hoặc FAISS/Qdrant tách riêng); (2) dùng **connection pool** (`psycopg_pool`) thay vì mở kết nối mỗi request; (3) bỏ tính `cosine_similarity_arr` kèm trong SELECT khi đã sắp xếp xong; (4) lập chỉ mục song song đa tiến trình và phân trang/lưu trữ audio trên Object Storage (S3/MinIO).
- **Ở đâu**: `app/db.py`, `sql/schema.sql`.

### Câu 59. Tại sao `embedding` dùng `REAL[]` (float32) thay vì `DOUBLE PRECISION[]` (float64)?
- **Trả lời nói**: `REAL` tốn 4 byte/phần tử (360 byte cho vector 90 chiều), bằng một nửa `DOUBLE PRECISION` (8 byte), đủ độ chính xác cho xếp hạng Cosine trong khi giảm dung lượng lưu trữ và I/O đĩa. Sai số làm tròn so với float64 rất nhỏ.
- **Ở đâu**: `sql/schema.sql` (`audio_features.embedding`).

### Câu 60. Tại sao kiểm tra chuẩn L2 của `embedding` trong DB lại ra `0.99999985` đến `1.00000018`?
- **Trả lời nói**: Do Python tính chuẩn L2 ở `float64` rồi ép sang `REAL[]` (float32, ~7 chữ số có nghĩa) khi lưu vào PostgreSQL. Độ lệch ~`1.8 × 10⁻⁷` hoàn toàn nằm trong sai số biểu diễn `float32`, không ảnh hưởng thứ hạng.
- **Ở đâu**: `audio_features.embedding`.
```sql
SELECT MIN(sqrt(s)) AS min_norm, MAX(sqrt(s)) AS max_norm
FROM (
  SELECT (SELECT SUM((x * x)::double precision) FROM UNNEST(embedding) x) AS s
  FROM public.audio_features
) t;
```

### Câu 61. So sánh `1 - d²/2` (tính từ `cube` float64) với `cosine_similarity_arr` (tính từ `REAL[]`) có lệch không?
- **Trả lời nói**: Có lệch cực nhỏ ở chữ số thập phân thứ 8 (~`10⁻⁸`) vì `embedding_cube` lưu float64 còn `embedding` lưu float32. Ví dụ với `Violin-440Hz.ogg` → `VN_031`: `exact_cosine = 0.65419048`, `1 - d²/2 = 0.65419047`.
- **Ở đâu**: `sql/kiem_tra_yc3.sql` (câu 7).

### Câu 62. Trong `EXPLAIN ANALYZE` vừa rồi có dòng `Filter: (feature_version = 'report-90-v6')` — có nghĩa gì?
- **Trả lời nói**: Chỉ mục GiST chỉ lập trên `embedding_cube` nên PostgreSQL duyệt theo thứ tự khoảng cách GiST rồi lọc `feature_version` trên heap. Khi chỉ có 1 phiên bản thì mọi dòng đều khớp; nếu sau này có nhiều phiên bản trong cùng bảng, nên tạo **partial GiST index** (`WHERE feature_version = 'report-90-v6'`).
- **Ở đâu**: `sql/schema.sql`.

### Câu 63. Tại sao `connection` trong `app/db.py` hiện chưa dùng connection pool?
- **Trả lời nói**: Trong quy mô demo một giảng viên/một người dùng, mở kết nối `psycopg.connect` trực tiếp là đơn giản và ít lỗi trạng thái. Khi triển khai tải đồng thời lớn, nâng lên `psycopg_pool.ConnectionPool` sẽ giảm đáng kể phần chênh lệch giữa `sql_ms` (~15 ms) và `db_query_ms` (~151 ms).
- **Ở đâu**: `app/db.py: connect`.

### Câu 64. Đổi sang `feature_version` mới (ví dụ `v7`) thì schema xử lý thế nào?
- **Trả lời nói**: `feature_scaler` có khóa chính `feature_version` nên lưu song song nhiều phiên bản được; **riêng `audio_features` hiện đặt `PK` là `file_id`**, nên mỗi file chỉ lưu 1 phiên bản tại một thời điểm (khi nâng phiên bản mới sẽ chạy `indexer --force` thay thế bộ đặc trưng cũ). Muốn lưu song song nhiều phiên bản cho cùng 1 file thì cần đổi khóa chính sang phức hợp `(file_id, feature_version)` (xem thêm **Câu 88**).
- **Ở đâu**: `sql/schema.sql`, `app/features.py: FEATURE_VERSION`.

### Câu 65. Có lỗ hổng SQL Injection nào trong `app/db.py` không?
- **Trả lời nói**: Mọi dữ liệu đầu vào người dùng (tên file, phương thức, vector truy vấn, `limit`) đều truyền qua **tham số hóa `%s`** của `psycopg`. Ở `db_overview()`, tên bảng lấy từ hằng số cố định `TABLE_NAMES` trong code (không lấy từ request). `method` được kiểm tra nằm trong tập `VALID_METHODS`.
- **Ở đâu**: `app/db.py: search`, `db_overview`, `VALID_METHODS`, `TABLE_NAMES`.

---

## Mức 4 — Bắt bẻ & Hỏi xoáy (24 câu)

### Câu 66. "Chuẩn 3NF sao bảng `audio_features` lại lưu trùng: vừa có 20 cột đặc trưng tách riêng, vừa có `features_raw[90]`, vừa có `embedding` lại thêm `embedding_cube`?"
- **Trả lời nói**: Em thừa nhận đây là **phi chuẩn hóa có chủ đích** ở tầng biểu diễn vật lý để phục vụ 3 mục tiêu khác nhau: (1) **20 cột đặc trưng tách riêng** (6 mảng + 14 cột số thực, trong tổng 27 cột của `audio_features`) giúp con người đọc, thống kê `v_instrument_profile` và giải thích trực tiếp khi vấn đáp; (2) `features_raw[90]`/`embedding[90]` giữ đúng dạng mảng để tái nạp/kiểm tra `cosine_similarity_arr` và hiển thị 90 chiều; (3) `embedding_cube` kiểu `cube` là bắt buộc để PostgreSQL tạo chỉ mục GiST. Em đã chạy SQL đối chiếu trực tiếp đủ 20 cột với `features_raw` và có **0 dòng lệch**.
- **Ở đâu**: `sql/schema.sql`, `app/indexer.py`.
```sql
SELECT COUNT(*) AS mismatch_count
FROM public.audio_features
WHERE ABS(features_raw[77] - centroid_mean_hz) > 1e-2
   OR ABS(features_raw[90] - onset_count) > 1e-3;
```

### Câu 67. "Bảng `audio_files` có cột `excitation_method`, mà thực ra nó phụ thuộc vào `(instrument_name, technique_name)` (ví dụ Viola + `pizz-normal` thì là Plucked). Vậy đã chặt 3NF chưa?"
- **Trả lời nói**: Em xin nhận xét thẳng: **chưa tuyệt đối chặt 3NF** nếu xét phụ thuộc hàm `(instrument_name, technique_name) → excitation_method`. Cụ thể trong kho có 5 bản Viola dùng kỹ thuật pizzicato (`pizz-normal` ×2, `snap-pizz` ×2, `pizz-glissando` ×1) mang nhãn `Plucked` khác với `instruments.primary_excitation = 'Bowed'`. Em cố ý giữ `excitation_method` trên `audio_files` (có `CHECK` và B-tree index) để truy vấn và đếm `Plucked@5` nhanh. Nếu chuẩn hóa triệt để hơn sẽ tách bảng `instrument_technique_excitation(instrument_name, technique_name, excitation_method)` làm FK kép.
- **Ở đâu**: `sql/schema.sql`, `audio_files.excitation_method`.
```sql
SELECT af.instrument_name, af.technique_name, af.excitation_method, COUNT(*) AS cnt
FROM public.audio_files af
JOIN public.instruments i ON i.name = af.instrument_name
WHERE af.excitation_method <> i.primary_excitation
GROUP BY 1, 2, 3;
```

### Câu 68. "Nói Flux cao khi gảy, sao trên bảng `v_instrument_profile` Double Bass lại tới 270,9 còn Guitar chỉ 1,7?"
- **Trả lời nói**: Vì `flux_mean = Σ(A_{k,t} − A_{k,t−1})²` là tổng bình phương chênh lệch biên độ **chưa chuẩn hóa âm lượng**. Những bản Double Bass `fortissimo`/`forte` dải trầm có biên độ phổ cực lớn nên Flux vọt lên (ví dụ `DB_005 = 926,97`, `DB_010 = 905,28`, `DB_006 = 819,16`). Em đã sửa mô tả trong `feature_catalog` để phản ánh đúng số liệu thật và dùng `log1p` nén thang đo trước khi chuẩn hóa Z-score.
- **Ở đâu**: `feature_catalog` (chiều 81), `v_instrument_profile`.
```sql
SELECT af.file_id, af.instrument_name, af.pitch, af.dynamics,
       ROUND(f.flux_mean::numeric, 2) AS flux_mean
FROM public.audio_features f
JOIN public.audio_files af ON af.file_id = f.file_id
ORDER BY f.flux_mean DESC
LIMIT 5;
```

### Câu 69. "Mỗi file chỉ có 1 nốt mà sao `onset_count` trung bình của Viola tận 32,56, có file tới 304?"
- **Trả lời nói**: Thuật toán `onset_count` đếm *mọi đỉnh flux dương* cao ≥ `0,12·max`, cách ≥ 6 khung (60 ms), không phân biệt khởi âm nốt mới với **dao động năng lượng mạnh** do vibrato, đổi hướng vĩ, kỹ thuật kéo dài trên bản thu rất dài. File `VA_069` (`con-sord`) dài tới **26,62 s** nên có **304** đỉnh; ngược lại Banjo tắt nhanh nên chỉ 1–2 đỉnh (TB **1,01**).
- **Ở đâu**: `app/features.py: measure_features`, `feature_catalog` (chiều 90).
```sql
SELECT af.file_id, af.instrument_name, af.technique_name,
       ROUND(af.duration_s::numeric, 2) AS dur_s, f.onset_count
FROM public.audio_features f
JOIN public.audio_files af ON af.file_id = f.file_id
ORDER BY f.onset_count DESC
LIMIT 5;
```

### Câu 70. "Thế bản 90 chiều `v6` có thực sự tốt hơn 86 chiều `v4` về mọi mặt không?"
- **Trả lời nói**: **Không về mọi mặt**, em nói trung thực: trên **48 file ngoài kho**, Top-1 theo **nhạc cụ** của `v6` là **27/48 (56,2%)**, **thấp hơn** `v4` (**32/48 = 66,7%**). Tuy nhiên `v6` vượt trội ở **LOO nội bộ** (93,1% / P@5 89,6% vs 91,2% / 84,6%), vượt trội ở **phân biệt cơ chế kích âm Bowed/Plucked** (35/48 = 72,9% vs 28/48 = 58,3%), đúng cả **6 file demo**, và giữ nhất quán đủ 90 chiều trong DB.
- **Ở đâu**: `test_audio/danh_gia_v6.json`, `tests/evaluate.py`.

### Câu 71. "Trọng số 9 nhóm `α` lấy ở đâu? Có bị overfit không?"
- **Trả lời nói**: 9 trọng số `α` kế thừa từ báo cáo 2 (tổng ≈ 1,0), vốn đã được chọn trên tập dữ liệu phát triển — do đó **có nguy cơ khớp quá mức (overfitting)** khi đem ra nguồn thu hoàn toàn mới. Đó cũng là lý do kết quả trên 48 file ngoài kho (56,2%) thấp hơn nhiều so với LOO nội bộ (93,1%) — em ghi rõ lưu ý này ngay trong `test_audio/danh_gia_v6.json`.
- **Ở đâu**: `app/features.py: WEIGHT_GROUPS`, `test_audio/danh_gia_v6.json`.

### Câu 72. "Có 524 dòng mà tạo chỉ mục GiST 752 kB thì có thực sự cần thiết không?"
- **Trả lời nói**: Ở 524 dòng, `EXPLAIN ANALYZE` nội bộ mất **~4,06 ms** với `Index Scan using audio_features_embedding_gist_idx`, còn đo qua Python (`sql_ms` trên 6 file demo): **`gist_knn` mất 10–29 ms** so với **`exact_sql` mất 43–72 ms** (nhanh hơn khoảng **2–6 lần**). Chỉ mục GiST `cube` vừa chứng minh hiệu quả khi tách riêng câu SQL, vừa minh họa thiết kế CSDL đa phương tiện có chỉ mục đa chiều ngay trong DBMS.
- **Ở đâu**: `sql/kiem_tra_yc3.sql` (câu 8).

### Câu 73. "Sao không dùng `pgvector` HNSW cho chuẩn vector DB hiện đại?"
- **Trả lời nói**: Em đã kiểm tra PostgreSQL 18.6 cài trên máy (`pg_available_extensions`): chỉ có sẵn `cube` (1.5) và `pg_trgm` (1.6), **không có sẵn `pgvector`**. Dùng `cube` + GiST đảm bảo chạy ngay mà không cần cài thêm binary ngoài; nếu triển khai production với hàng trăm nghìn bản thu thì nên cài `pgvector` (HNSW).
- **Ở đâu**: PostgreSQL 18.6 extensions.
```sql
SELECT name, default_version, installed_version
FROM pg_available_extensions
WHERE name IN ('vector', 'cube', 'pg_trgm');
```

### Câu 74. "File truy vấn là nhạc cụ CHƯA có trong kho (Harp, Đàn tranh), sao không báo 'không tìm thấy'?"
- **Trả lời nói**: Theo đúng yêu cầu đề bài (YC4): với cả nhạc cụ thuộc loại đã có và *không có* trong dữ liệu, hệ thống vẫn phải trả về **5 files giống nhất** xếp giảm dần theo độ tương đồng nội dung. Hệ thống hiện chưa đặt ngưỡng từ chối (rejection threshold); thay vào đó với Harp và Đàn tranh (đều là đàn gảy), kết quả trả về chủ yếu nhóm **Plucked** (4/5 đến 5/5).
- **Ở đâu**: `test_audio/danh_gia_v6.json` (`demo_files`).

### Câu 75. "Điểm cosine `0.654190` của Violin A4 có nghĩa là 'giống 65,4%' không?"
- **Trả lời nói**: **Không**. Cosine là tích vô hướng trong không gian đặc trưng 90 chiều đã chuẩn hóa L2 (miền `[−1, 1]`), có thể âm nếu hai vector ngược hướng. Nó chỉ dùng để **xếp hạng tương đối** xem file nào gần hơn trong kho, không phải xác suất hay phần trăm giống theo tai nghe.
- **Ở đâu**: `app/db.py: search`.

### Câu 76. "Thêm hoặc xóa 1 file trong kho thì có phải tính lại `feature_scaler` không?"
- **Trả lời nói**: Chênh lệch 1 file trên 524 (~0,2%) hầu như không làm thay đổi `mean`/`scale`, nên khi thêm ít file có thể dùng scaler cũ để tránh đổi toàn bộ `embedding`. Nhưng khi thêm/xóa nhiều file hoặc đổi phân bố kho, nên chạy `python -m app.indexer` để fit lại scaler và tính lại `embedding` đồng bộ trong 1 transaction.
- **Ở đâu**: `app/indexer.py: index_dataset`.

### Câu 77. "Nếu thầy đưa file stereo 44.1 kHz, file im lặng, hoặc file hỏng thì sao?"
- **Trả lời nói**: Stereo 44.1 kHz được `librosa.load(..., sr=22050, mono=True)` tự động trộn về mono và resample về 22.050 Hz. File im lặng (biên độ đỉnh `< 1e-7` hoặc toàn 0 sau lượng tử PCM16) hay ngắn hơn 551 mẫu sẽ bị từ chối rõ ràng với lỗi HTTP `422`. File sai định dạng trả `415`, rỗng `400`, quá 50 MB `413`.
- **Ở đâu**: `app/features.py: load_audio`, `app/main.py: search_audio`.

### Câu 78. "Nếu file âm thanh có tiếng HAI nhạc cụ chơi cùng lúc thì hệ thống xử lý sao?"
- **Trả lời nói**: Đề bài quy định mỗi file chỉ chứa tiếng 1 nhạc cụ. Nếu đưa file phối nhiều nhạc cụ vào, hệ thống vẫn trích 1 vector trung bình duy nhất nên phổ bị trộn và kết quả xếp hạng sẽ không đáng tin cậy — muốn hỗ trợ cần thêm bước tách nguồn âm (source separation) trước khi trích đặc trưng.
- **Ở đâu**: Giới hạn thiết kế YC1.

### Câu 79. "Vì sao `sql_ms` chỉ ~15 ms mà người dùng phải chờ hàng trăm ms?"
- **Trả lời nói**: Vì tổng thời gian người dùng chờ (`processing_ms` trả về từ API) gồm: đọc tệp upload + giải mã âm thanh + FFT/MFCC trích 90 đặc trưng + mở kết nối PostgreSQL + đọc scaler/catalog + câu SQL KNN + ghi `query_logs`. Riêng câu SQL thực thi trong DB chỉ ~4–15 ms; phần lớn thời gian nằm ở giải mã và trích đặc trưng phía Python.
- **Ở đâu**: `app/main.py: search_audio`, `app/db.py: search`.

### Câu 80. "Tại sao `test_audio/danh_gia_v6.json` có LOO cao tới 93,1% mà ngoài kho chỉ 56,2%?"
- **Trả lời nói**: Vì cả 524 bản thu trong kho cùng đến từ một nguồn (Philharmonia) với cùng phòng thu/micro/đặc tính thu âm (domain shift). Khi thử nghiệm trên bản thu ngoài kho từ nguồn khác (University of Iowa, Karoryfer, VSCO), âm sắc phòng thu khác đi nên độ chính xác giảm mạnh. Ngoài ra ở LOO, `scaler` đã fit trên toàn bộ 524 mẫu nên có phần lạc quan nhẹ.
- **Ở đâu**: `tests/evaluate.py`, `test_audio/danh_gia_v6.json`.

### Câu 81. "Nếu chạy lại `indexer` mà `query_logs.top1_file_id` bị chuyển thành `NULL` thì có mất dữ liệu lịch sử không?"
- **Trả lời nói**: **Không mất**. Vì `query_logs.top1_file_id` có ràng buộc `ON DELETE SET NULL`: khi `indexer` xóa và nạp lại `audio_files`, bản ghi log vẫn được giữ nguyên, chỉ cột FK `top1_file_id` bị đặt tạm về `NULL`, còn chi tiết mã Top-1 đến Top-5 vẫn còn đầy đủ trong cột JSONB `top5_results`. Hiện em đã dọn sạch các dòng cũ bị `NULL` nên 12 dòng trong `query_logs` đều có đủ `top1_file_id` và `sql_ms`.
- **Ở đâu**: `sql/schema.sql`, `query_logs`.
```sql
SELECT query_id, query_filename, top1_file_id, top5_results->0->>'file_id' AS saved_top1
FROM public.query_logs
ORDER BY query_id DESC
LIMIT 5;
```

### Câu 82. "Thầy chỉ vào một file bật tiếng hỏi: 'Đây là nhạc cụ gì?' (không được nhìn tên file)."
- **Trả lời nói**: Em nghe theo 2 bước: (1) xét **khởi âm** để tách kéo vĩ (`Bowed`: lên từ từ, mượt) vs gảy (`Plucked`: bật nhanh, dứt khoát); (2) xét **âm vực & màu âm** — trong `Bowed`: trầm sâu là Double Bass, trầm ấm là Cello, trung ấm là Viola, cao sáng là Violin; trong `Plucked`: màng căng tắt cực nhanh là Banjo, dây đôi cao sáng/hay rung là Mandolin, gỗ ấm ngân đều là Guitar. Sau đó đối chiếu bằng `Centroid`, `Rolloff`, `Attack Time` và kết quả Top-5 của hệ thống.
- **Ở đâu**: `CHEAT_SHEET_VAN_DAP.md` (mục 1).

### Câu 83. "Viola được xếp là kéo vĩ, sao lại có 5 bản `Plucked`?"
- **Trả lời nói**: Vì nhạc cụ họ dây vĩ vẫn chơi được kỹ thuật búng dây (`pizzicato`): trong 75 mẫu Viola có 70 bản `Bowed` và 5 bản `Plucked` (`pizz-normal` ×2, `snap-pizz` ×2, `pizz-glissando` ×1). Em giữ `instruments.primary_excitation = 'Bowed'` cho loại nhạc cụ, còn `audio_files.excitation_method` phản ánh cách kích âm thực tế của từng bản thu.
- **Ở đâu**: `audio_files`, `instruments`.

### Câu 84. "Có phải cột `audio_features.features_raw` chứa dữ liệu đã qua `log1p` không?"
- **Trả lời nói**: **Không**. `features_raw` và tất cả **20 cột đặc trưng tách riêng** (tổng 27 cột trong `audio_features`) đều ở **đơn vị vật lý gốc** (Hz, giây, biên độ², sự kiện) để dễ đọc và đối chiếu; phép `log1p` chỉ áp dụng khi tính Z-score trong `normalize_reference` / `normalize_query` để tạo ra `embedding` và `embedding_cube`.
- **Ở đâu**: `app/features.py: transform_features`, `app/indexer.py`.

### Câu 85. "Nếu em chỉ có 1 câu SQL để chứng minh hệ thống chạy bằng PostgreSQL thật chứ không phải code Python giả lập?"
- **Trả lời nói**: Em chạy câu truy vấn `EXPLAIN (ANALYZE, BUFFERS)` dùng toán tử `embedding_cube <->` ngay trong pgAdmin — kế hoạch thực thi ghi rõ `Index Scan using audio_features_embedding_gist_idx`, đồng thời đối chiếu trực tiếp kết quả với hàm `cosine_similarity_arr` và kiểm tra bảng `query_logs` tăng thêm 1 dòng sau mỗi lần bấm tìm kiếm trên web.
- **Ở đâu**: `sql/kiem_tra_yc3.sql` (câu 7–9).

### Câu 86. "Mở ERD trong pgAdmin cho thầy xem và đọc các quan hệ 1-1 / 1-n đi!"
- **Trả lời nói**: Trong pgAdmin, em bấm phải vào database `string_cbir` → **ERD For Database**. Hệ thống có 8 bảng và **6 đường khóa ngoại** gồm **1 quan hệ 1-1** (`audio_files.file_id ↔ audio_features.file_id` vì `file_id` ở `audio_features` vừa là PK vừa là FK) và **5 quan hệ 1-n**: `instruments → audio_files`, `techniques → audio_files`, `feature_scaler → audio_features`, `feature_scaler → query_logs`, và `audio_files → query_logs` (cột `top1_file_id`). Hai bảng `feature_catalog` và `index_state` là bảng từ điển/trạng thái độc lập.
- **Ở đâu**: `sql/schema.sql`, pgAdmin *ERD For Database*.

### Câu 87. "Sao 14 đặc trưng phổ/thời gian tách cột đơn mà MFCC/ΔMFCC/Chroma vẫn để dạng mảng `REAL[13]`, `REAL[12]`? Có vi phạm 1NF không?"
- **Trả lời nói**: Nếu xét lý thuyết quan hệ thuần (strict 1NF), kiểu mảng là giá trị không nguyên tố. Đây là **đánh đổi thực dụng của PostgreSQL ORDBMS** (hệ quản trị hướng đối tượng–quan hệ) để tránh tạo bảng hơn 90 cột rời rạc khó đọc và khó bảo trì. Em vẫn giữ tính chặt chẽ bằng ràng buộc `CHECK (array_length(...) = 13/12)` cố định độ dài và bảng `feature_catalog` ánh xạ rõ từng phần tử (`mfcc_mean[1]` … `chroma_std[12]`).
- **Ở đâu**: `sql/schema.sql` (`audio_features`), `feature_catalog`.

### Câu 88. "Bảng `audio_features` có cột `feature_version`, vậy có lưu song song 2 phiên bản (ví dụ `v4` và `v6`) cho cùng 1 file được không?"
- **Trả lời nói**: **Hiện tại thì KHÔNG**, vì khóa chính của `audio_features` đang là `file_id` duy nhất — mỗi file chỉ có 1 dòng đặc trưng tại một thời điểm (còn `feature_scaler` thì lưu được nhiều phiên bản vì PK là `feature_version`). Muốn lưu song song nhiều phiên bản cho cùng 1 file (ví dụ chạy A/B test), em sẽ đổi PK của `audio_features` thành **khóa chính phức hợp `(file_id, feature_version)`** và tạo partial GiST index riêng theo từng `feature_version`.
- **Ở đâu**: `sql/schema.sql` (`audio_features` PK).

### Câu 89. "Lưu file MP3 ngoài ổ đĩa thay vì BLOB thì có rủi ro mất đồng bộ (DB còn dòng nhưng file trên đĩa bị xóa). Xử lý thế nào?"
- **Trả lời nói**: Em xử lý theo 3 lớp: (1) lưu `file_size_bytes` và mã băm `sha256` trong `audio_files` để có thể viết script quét định kỳ phát hiện file bị mất hoặc bị sửa đổi trên đĩa; (2) khi người dùng bấm phát một file bị thiếu, giao diện hiển thị thông báo lỗi phát rõ ràng thay vì sập trang; (3) chạy `python -m app.indexer` sẽ tự quét lại thư mục `dataset/` và đồng bộ bảng `audio_files` theo đúng các tệp còn tồn tại trên đĩa.
- **Ở đâu**: `app/indexer.py: _file_sha256`, `app/static/index.html` (`playback-error`).

---

## Phần tính tay bằng số thật (từ `Violin-440Hz.ogg` → `VN_031`)

Các con số dưới đây trích trực tiếp từ DB (`feature_scaler`, `audio_features`) và `search(method='gist_knn')` cho truy vấn `test_audio/Violin-440Hz.ogg` (4,17388 s):

### Ví dụ A — Tính Z-score & kẹp `[-3, 3]` ở 3 loại chiều
1. **Chiều tuyến tính — Chiều 77 (`centroid_mean_hz`)**:
   - `x_77 = 2369,675992 Hz` (không `log1p` ⇒ `T(x) = 2369,675992`)
   - Từ `feature_scaler`: `μ_77 = 933,948500`, `σ_77 = 589,031560`
   - `z = (2369,675992 − 933,948500) / 589,031560 = 2,437437` (nằm trong `[-3, 3]` nên không bị kẹp)
   - Trong nhóm `Centroid / Rolloff / Flux` (chiều 77–82, `α = 0,133359909`, `‖z_block‖₂ = 4,150254`):
     `u_77 = √0,133359909 × 2,437437 / 4,150254 = 0,214472` ⇒ `q_77 = 0,214472`
   - Với `VN_031`: `e_77 = 0,154084` ⇒ đóng góp chiều 77: `q_77 × e_77 = 0,033047`.
2. **Chiều bị kẹp `clip` — Chiều 62 (`chroma_mean[10]`, nốt A)**:
   - `x_62 = 0,659711`, `μ_62 = 0,139896`, `σ_62 = 0,136682`
   - `z_raw = (0,659711 − 0,139896) / 0,136682 = 3,803084` → **bị kẹp về `3,000000`**.
   - Sau chuẩn nhóm & L2: `q_62 = 0,231020`, `e_62 = 0,265978` ⇒ đóng góp **`0,061446`**.
3. **Chiều dùng `log1p` — Chiều 90 (`onset_count`)**:
   - `x_90 = 46` ⇒ `T(x_90) = ln(1 + 46) = ln(47) = 3,850148`
   - Từ `feature_scaler` (miền `T`): `μ_90 = 2,258492`, `σ_90 = 1,046048`
   - `z = (3,850148 − 2,258492) / 1,046048 = 1,521590`
   - Sau chuẩn nhóm & L2: `q_90 = 0,172430`, `e_90 = 0,285493` ⇒ đóng góp **`0,049227`**.

### Ví dụ B — Đổi khoảng cách Euclid `d` từ GiST `cube` sang Cosine
Với Hạng 1 **`VN_031`** (`d = 0,83163638`):
- `d² = (0,83163638)² = 0,69161906`
- `cos = 1 − d² / 2 = 1 − 0,34580953 =` **`0,65419047`**
- So với `cosine_similarity_arr` trong PostgreSQL: **`0,65419048`** (sai khác `1 × 10⁻⁸` do `embedding` lưu `REAL[]` float32 còn `embedding_cube` lưu float64).

### Ví dụ C — Cộng đóng góp 6 khối đặc trưng = Tổng Cosine
| Khối đặc trưng | Chiều | Tổng tích `Σ qᵢ × eᵢ` |
| --- | --- | ---: |
| MFCC | 1–26 | `0,205313` |
| Delta MFCC | 27–52 | `0,177312` |
| Chroma | 53–76 | `0,169194` |
| Centroid / Rolloff / Flux | 77–82 | `0,054966` |
| ZCR / Flatness | 83–86 | `0,021911` |
| Thời gian (Attack / Tail / Onset) | 87–90 | `0,025494` |
| **Tổng cộng** | **1–90** | **`0,654190`** |

*(Khớp tuyệt đối với điểm cosine `0,65419047` từ `SUM(q_i * e_i)` — không có làm tròn trung gian.)*

---

## Phụ lục — 10 câu SQL "show cho thầy" hay dùng nhất

1. **Đếm số dòng 8 bảng** → xem Câu 1.
2. **Xem 6 khóa ngoại** → xem Câu 3.
3. **Xem 15 chỉ mục (GiST + B-tree)** → xem Câu 39.
4. **Xem 14 đặc trưng vật lý trong `feature_catalog`**:
```sql
SELECT dim_index, column_name, feature_name, role, unit, formula
FROM public.feature_catalog
WHERE dim_index BETWEEN 77 AND 90
ORDER BY dim_index;
```
5. **Xem hồ sơ trung bình 7 nhạc cụ**:
```sql
SELECT * FROM public.v_instrument_profile;
```
6. **Xem 7 bản thu đại diện đủ 7 nhạc cụ**:
```sql
SELECT file_id, instrument_name, excitation_method, pitch, dynamics, technique_name,
       duration_s, centroid_mean_hz, rolloff_mean_hz, flux_mean, attack_time_s, onset_count
FROM public.v_audio_summary
WHERE file_id IN ('VN_001', 'VA_001', 'VC_001', 'DB_001', 'GT_001', 'BJ_001', 'MD_001')
ORDER BY excitation_method, centroid_mean_hz;
```
7. **Truy vấn KNN Top-5 giống `VN_001` bằng GiST `cube` + đối chiếu Exact Cosine**:
```sql
WITH q AS (SELECT embedding, embedding_cube FROM public.audio_features WHERE file_id = 'VN_001')
SELECT af.file_id, af.instrument_name, af.excitation_method, af.pitch,
       ROUND((f.embedding_cube <-> q.embedding_cube)::numeric, 6) AS l2_dist_gist,
       ROUND(public.cosine_similarity_arr(f.embedding, q.embedding)::numeric, 6) AS exact_cos,
       ROUND((1 - POWER(f.embedding_cube <-> q.embedding_cube, 2) / 2.0)::numeric, 6) AS cos_from_l2
FROM public.audio_features f
JOIN public.audio_files af ON af.file_id = f.file_id
CROSS JOIN q
WHERE f.feature_version = 'report-90-v6'
ORDER BY f.embedding_cube <-> q.embedding_cube ASC, af.file_id ASC
LIMIT 5;
```
8. **`EXPLAIN (ANALYZE, BUFFERS)` chứng minh dùng GiST** → xem Câu 49.
9. **Kiểm tra 0 dòng lệch giữa cột tách riêng và `features_raw`** → xem Câu 66.
10. **Xem lịch sử truy vấn demo gần nhất** → xem Câu 14.
