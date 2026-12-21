# Kết nối PostgreSQL và chạy demo

## 1. Tạo cơ sở dữ liệu

Mở **pgAdmin 4** từ Start. Trong cây bên trái, mở **Servers → PostgreSQL 18** (tên có thể khác). Nhấp chuột phải **Databases → Create → Database…**, điền **Database** là `string_cbir`, giữ **Owner** là `postgres`, nhấn **Save**.

> Ứng dụng cần extension **`cube`** (đi kèm sẵn trong PostgreSQL 18 trên Windows) để tạo chỉ mục đa chiều GiST 90 chiều. Script `sql/schema.sql` tự chạy `CREATE EXTENSION IF NOT EXISTS cube;`.

## 2. Điền thông tin kết nối

Sao chép `.env.example` thành `.env` (nếu chưa có) và chỉnh sửa:

```dotenv
DATABASE_URL=postgresql://postgres:your_password@localhost:5432/string_cbir
DATASET_DIR=dataset
```

Nếu mật khẩu có ký tự đặc biệt, mã hóa URL: `@` → `%40`, `#` → `%23`, `%` → `%25`, `:` → `%3A`, `/` → `%2F`, `?` → `%3F`, khoảng trắng → `%20`.

## 3. Cài đặt và khởi động

1. Nhấp đúp `setup.bat` để tạo `.venv` và cài thư viện.
2. Nhấp đúp `start.bat` (giữ cửa sổ mở). Lần đầu hệ thống tự tạo schema 8 bảng + 2 Views + chỉ mục GiST `cube` và lập chỉ mục 524 tệp MP3 (~20–30 giây). Khi hiện `Application startup complete`, mở `http://127.0.0.1:8000`.
3. Kiểm tra trạng thái tại `http://127.0.0.1:8000/health`: `status: "ok"`, `indexed: 524`, `instruments: 7`, `feature_version: "report-90-v6"`, `raw_feature_dimensions: 90`, `feature_dimensions: 90`, `table_count: 8`, `has_gist_index: true`.
4. Tổng quan JSON đầy đủ (8 bảng, Views, `v_instrument_profile`, 10 dòng `query_logs` mới nhất): `http://127.0.0.1:8000/api/db-overview`.

## 4. Kịch bản demo 6 tệp (kết quả thật `report-90-v6`)

| Tệp truy vấn | Loại | Hạng 1 | Cosine | Plucked@5 |
| --- | --- | --- | ---: | ---: |
| [Violin A4](test_audio/Violin-440Hz.ogg) | Trong kho (Violin) | `VN_031` Violin (A4) | `0.654190` | 0/5 |
| [Double Bass](test_audio/BKCtbss_SusNV_A1_v3_rr1.wav) | Trong kho (Double Bass) | `DB_059` Double Bass (G♯1) | `0.716309` | 0/5 |
| [Harp A2](test_audio/KSHarp_A2_mf1.wav) | Ngoài kho (Plucked) | `GT_013` Guitar (A♯2) | `0.535170` | **4/5** |
| [Harp A4](test_audio/KSHarp_A4_mf1.wav) | Ngoài kho (Plucked) | `GT_074` Guitar (A3) | `0.715286` | **5/5** |
| [Đàn tranh C♯2](test_audio/external/vcsl-dan-tranh-Csharp2-mf-1.wav) | Ngoài kho (Plucked) | `GT_007` Guitar (G2) | `0.711259` | **5/5** |
| [Đàn tranh C♯4](test_audio/external/vcsl-dan-tranh-Csharp4-mf-1.wav) | Ngoài kho (Plucked) | `GT_075` Guitar (D4) | `0.602091` | **4/5** |

*Trên giao diện có thể chuyển đổi giữa **`PostgreSQL GiST KNN (cube 90D)`** và **`PostgreSQL Exact Cosine SQL`** — cả hai trả về cùng thứ hạng Top-5. Thời gian **`SQL KNN`** đo riêng câu `SELECT` tìm kiếm trong PostgreSQL; **`DB tổng`** gồm cả mở kết nối, đọc scaler/catalog.*

## 5. Trình diễn trực tiếp trong pgAdmin

1. **Mở sơ đồ ERD trực tiếp từ DB thật** (không cần ảnh tĩnh): trong pgAdmin, chuột phải database **`string_cbir` → ERD For Database** để hiển thị đủ 8 bảng và 6 khóa ngoại.
2. **Chạy kịch bản SQL kiểm chứng**: mở [sql/kiem_tra_yc3.sql](sql/kiem_tra_yc3.sql) trong Query Tool rồi nhấn F5 (hoặc bôi đen từng câu):
   - Câu 1: số dòng của 8 bảng (`instruments` 7, `techniques` 22, `audio_files` 524, `audio_features` 524, `feature_catalog` 90, `feature_scaler` 1, `index_state` 1, `query_logs`).
   - Câu 2: 6 khóa ngoại với `convalidated = true`.
   - Câu 3: 15 chỉ mục (có `audio_features_embedding_gist_idx USING gist (embedding_cube)`).
   - Câu 4 / 4b: từ điển `feature_catalog` (cột DB, vai trò, đơn vị, công thức, mục đích).
   - Câu 5–6: View `v_audio_summary` và `v_instrument_profile`.
   - Câu 7–8: truy vấn KNN bằng `embedding_cube <->` đối chiếu `cosine_similarity_arr` và **`EXPLAIN (ANALYZE, BUFFERS)`**.
   - Câu 9: lịch sử `query_logs` vừa được ghi từ web demo.

## 6. Lệnh tái tạo & kiểm thử

```powershell
# Chạy lại unit test
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Tái lập đánh giá offline (LOO 524 + 48 ngoài kho + 6 demo) -> test_audio/danh_gia_v6.json
.\.venv\Scripts\python.exe -X utf8 -m tests.evaluate

# Cập nhật danh mục / feature_catalog (không trích lại audio)
.\.venv\Scripts\python.exe -X utf8 -m app.indexer

# Trích xuất lại toàn bộ 524 tệp và tính lại scaler
.\.venv\Scripts\python.exe -X utf8 -m app.indexer --force
```
