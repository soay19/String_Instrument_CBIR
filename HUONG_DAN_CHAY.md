# Kết nối PostgreSQL và chạy web

## 1. Tạo cơ sở dữ liệu

Mở **pgAdmin 4** từ Start. Trong cây bên trái, mở **Servers → PostgreSQL 18** (tên có thể khác). Nếu được hỏi, nhập mật khẩu tài khoản `postgres` đã đặt lúc cài PostgreSQL. Mật khẩu mở khóa pgAdmin có thể khác mật khẩu PostgreSQL.

Nhấp chuột phải **Databases → Create → Database…**. Điền **Database** là `string_cbir`, giữ **Owner** là `postgres`, rồi nhấn **Save**.

Nếu không nhớ mật khẩu PostgreSQL, báo lại để được hướng dẫn bước tiếp theo; không cần sửa cấu hình xác thực.

## 2. Điền thông tin kết nối

Mở file `.env` trong thư mục dự án bằng Notepad. File này đã được tạo sẵn, hãy sửa dòng đầu:

```dotenv
DATABASE_URL=postgresql://postgres:your_password@localhost:5432/string_cbir
DATASET_DIR=dataset
```

Thay riêng `your_password` bằng mật khẩu PostgreSQL ở bước 1 rồi lưu. Ví dụ với mật khẩu minh họa `abc123`, dòng kết nối là:

```dotenv
DATABASE_URL=postgresql://postgres:abc123@localhost:5432/string_cbir
```

Nếu mật khẩu chứa ký tự đặc biệt, phần mật khẩu trong URL phải được mã hóa: `@` → `%40`, `#` → `%23`, `%` → `%25`, `:` → `%3A`, `/` → `%2F`, `?` → `%3F`, khoảng trắng → `%20`. Không đổi mật khẩu thật trong PostgreSQL. Nếu server dùng cổng khác 5432, sửa cổng theo mục Properties → Connection của server trong pgAdmin.

## 3. Cài và mở ứng dụng

Nhấp đúp `setup.bat`, chờ cài thư viện xong. Sau đó nhấp đúp `start.bat`, giữ cửa sổ đó mở. Lần đầu hệ thống trích xuất đặc trưng cho 524 file nên cần chờ; khi có dòng `Application startup complete`, mở http://127.0.0.1:8000.

Trang [trạng thái](http://127.0.0.1:8000/health) đọc từ PostgreSQL. Khi sẵn sàng, phản hồi có `status: ok`, `indexed: 524`, `instruments: 7`, `feature_dimensions: 90` và `feature_version: report-90-v3`. Nếu có `needs_setup`, kiểm tra service PostgreSQL và cấu hình `.env`.

## 4. Trình tự demo YC3 và YC4

1. **YC3.** Mở [trang web](http://127.0.0.1:8000/) và cho xem quy mô kho, rồi chạy câu SQL bên dưới trong pgAdmin để chứng minh PostgreSQL lưu đủ 524 hàng và ba mảng 90 phần tử mỗi hàng.
2. **YC4 với nhạc cụ đã có.** Chọn `test_audio/Violin-440Hz.ogg` và tìm năm âm thanh tương tự. Mở phần giá trị trung gian, chỉ chiều 77 và tổng đóng góp của sáu khối. Hạng đầu là Viola `VA_038`, nốt A4, cosine `0,620043`. Phát mẫu truy vấn và một kết quả để người xem tự đối chiếu.
3. **YC4 với nhạc cụ chưa có.** Chọn `test_audio/KSHarp_A2_mf1.wav`. Kho có 0 Harp. Truy vấn trả năm bản Double Bass, hạng đầu `DB_062` có cosine `0,672504`. Harp A4 cho một ví dụ với hạng đầu là Guitar.
4. **Đánh giá.** Bốn mẫu demo minh họa cách xếp hạng. Bộ đánh giá định lượng gồm 48 bản thu, chia 24 validation và 24 test theo nguồn. Kết quả ba tiêu chí, ma trận nhầm lẫn và đối chứng giữ riêng cao độ nằm trong [nhật ký đánh giá mở rộng](test_audio/danh_gia_yc4.json).

```sql
SELECT count(*) AS files, count(DISTINCT instrument) AS instruments,
       count(*) FILTER (WHERE cardinality(features_raw) = 90
                         AND cardinality(feature_valid) = 90
                         AND cardinality(embedding) = 90) AS complete_90d
FROM public.audio_files;
SELECT feature_version, sample_count FROM public.feature_scaler;
SELECT file_id, relative_path, features_raw[77] AS centroid_mean_hz,
       embedding[77] AS coordinate_77
FROM public.audio_files WHERE file_id = 'VA_038';
```

## 5. Tái lập phép đo

Giữ web đang chạy và mở một PowerShell khác tại thư mục dự án.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tests.check_live --output test_audio/ket_qua_truy_van.json
```

Trong [nhật ký](test_audio/ket_qua_truy_van.json), mục 5.3 của báo cáo lấy từ `queries[].dimensions` và `top1_block_contributions`. Mục 5.4 lấy từ `queries[].api_response.results`. Mục 5.5 lấy từ `external_evaluation` và `internal_leave_one_out`. Phép thử nội bộ tính lại bộ chuẩn hóa sau khi loại mẫu truy vấn và các bản trùng PCM.

Khi cần trình diễn bước trích rút của YC3, có thể chủ động lập lại chỉ mục trước buổi demo.

```powershell
.\.venv\Scripts\python.exe -m app.indexer --force
```

### Đối chiếu kết quả từ tệp âm thanh

Từ thư mục gốc có `dataset/` và `test_audio/`, lệnh sau chạy được khi PostgreSQL và web đang tắt.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tests.diagnose_preprocessing
```

Chương trình trích lại đặc trưng, đối chiếu thứ hạng cho 7 cấu hình trên 48 tệp và kiểm tra hai phép giữ riêng trong kho. Trong [kết quả](test_audio/doi_chieu_tien_xu_ly.json), dùng `instrument_ablation` cho Bảng 5.16, `diagnostic_examples` cho Bảng 5.17 và `paired_preprocessing_90d.test` cho Bảng 5.18. Tập test gồm 6 tệp của mỗi nhạc cụ Violin, Cello, Double Bass và Guitar.
