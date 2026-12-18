# Kết nối PostgreSQL và chạy web

## 1. Tạo cơ sở dữ liệu

Mở **pgAdmin 4** từ Start. Trong cây bên trái, mở **Servers → PostgreSQL 18** (tên có thể khác). Nếu được hỏi, nhập mật khẩu tài khoản `postgres` đã đặt lúc cài PostgreSQL. Mật khẩu mở khóa pgAdmin có thể khác mật khẩu PostgreSQL.

Nhấp chuột phải **Databases → Create → Database…**. Điền **Database** là `string_cbir`, giữ **Owner** là `postgres`, rồi nhấn **Save**.

Nếu không nhớ mật khẩu PostgreSQL, báo lại để được hướng dẫn bước tiếp theo; không cần sửa cấu hình xác thực.

## 2. Điền thông tin kết nối

Mở `.env` trong thư mục dự án bằng Notepad. Khi chạy từ gói tái lập, sao chép `.env.example` thành `.env` trước. Điền thông tin kết nối theo mẫu dưới đây.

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

Trang trạng thái đọc từ PostgreSQL. Khi sẵn sàng, phản hồi có `status: ok`, `indexed: 524`, `instruments: 7`, `raw_feature_dimensions: 90`, `feature_dimensions: 86` và `feature_version: report-86-v4`. Nếu có `needs_setup`, kiểm tra dịch vụ PostgreSQL và cấu hình `.env`. [Trang trạng thái](http://127.0.0.1:8000/health).

## 4. Trình tự demo YC3 và YC4

1. **YC3.** Cho xem quy mô kho trên trang web, rồi chạy câu SQL bên dưới trong pgAdmin. PostgreSQL lưu đủ 524 hàng, mỗi hàng có 90 giá trị đo, 90 cờ hợp lệ và embedding 86 chiều. Bộ chuẩn hóa tính trên 524 bản tham chiếu và có 90 phần tử trong mỗi mảng trung bình, độ lệch chuẩn. [Trang web](http://127.0.0.1:8000/).
2. **YC4 với nhạc cụ đã có.** Tải tệp Violin hoặc Double Bass trong bảng bên dưới, tìm năm âm thanh tương tự và phát thử một kết quả. Mở phần giá trị trung gian để đối chiếu centroid ở chiều 77 và tổng đóng góp của năm khối vào cosine. Điểm cosine biểu thị độ tương tự đặc trưng.
3. **YC4 với nhạc cụ ngoài danh mục.** Tải một tệp Harp hoặc đàn tranh. Kho có 0 bản thu cùng loại cho mỗi nhạc cụ này. Đếm vị trí có `Excitation_Method = Plucked` trong năm hạng để đối chiếu `Plucked@5`.
4. **Đánh giá.** Bộ đánh giá định lượng gồm 48 bản thu, chia 24 validation và 24 test theo nguồn. Chương trình chọn `all_86` trên validation theo Top-1 nhạc cụ rồi P@5 nhạc cụ, sau đó chỉ chấm cấu hình ấy trên test. Tập test đã được xem trong phân tích trước, nên số liệu test là đối chiếu hồi cứu. [Chỉ số, ma trận nhầm lẫn và đối chứng giữ riêng cao độ](test_audio/danh_gia_yc4.json).

| Tệp truy vấn | Hạng 1 | Cosine | Plucked@5 cho nhạc cụ ngoài danh mục |
| --- | --- | ---: | ---: |
| [Violin A4](test_audio/Violin-440Hz.ogg) | Viola `VA_038`, A4 | 0,732422 | |
| [Double Bass](test_audio/BKCtbss_SusNV_A1_v3_rr1.wav) | Cello `VC_060`, A2 | 0,824912 | |
| [Harp A2](test_audio/KSHarp_A2_mf1.wav) | Guitar `GT_001`, E2 | 0,864563 | 4/5 |
| [Harp A4](test_audio/KSHarp_A4_mf1.wav) | Guitar `GT_074`, A3 | 0,609015 | 3/5 |
| [Đàn tranh, tệp nguồn C♯2](test_audio/external/vcsl-dan-tranh-Csharp2-mf-1.wav) | Banjo `BJ_028` | 0,648663 | 2/5 |
| [Đàn tranh, tệp nguồn C♯4](test_audio/external/vcsl-dan-tranh-Csharp4-mf-1.wav) | Violin `VN_022` | 0,574606 | 2/5 |

```sql
SELECT count(*) AS files, count(DISTINCT instrument) AS instruments,
       count(*) FILTER (WHERE cardinality(features_raw) = 90
                         AND cardinality(feature_valid) = 90
                         AND cardinality(embedding) = 86
                         AND feature_version = 'report-86-v4') AS complete_v4
FROM public.audio_files;
SELECT feature_version, sample_count,
       cardinality(mean) AS mean_dims, cardinality(scale) AS scale_dims
FROM public.feature_scaler WHERE feature_version = 'report-86-v4';
SELECT file_id, relative_path, features_raw[77] AS centroid_mean_hz,
       embedding[77] AS coordinate_77
FROM public.audio_files WHERE file_id = 'VA_038';
```

## 5. Tái lập phép đo

Giữ web đang chạy và mở một PowerShell khác tại thư mục dự án.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tests.check_live --output test_audio/ket_qua_truy_van.json
.\.venv\Scripts\python.exe -X utf8 -m tests.evaluate_yc4
.\.venv\Scripts\python.exe -X utf8 -m tests.measure_index --output test_audio/thoi_gian_lap_chi_muc.json
```

Trong nhật ký kiểm tra API, `queries[].dimensions` ghi giá trị từng chiều, `top1_block_contributions` ghi đóng góp từng khối và `queries[].api_response.results` ghi thứ hạng. Phép thử trong `internal_leave_one_out` tính lại bộ chuẩn hóa sau khi loại mẫu truy vấn và các bản trùng PCM. Các truy vấn Harp và đàn tranh cũng có kết quả và lệnh chạy trong hướng dẫn ngoài danh mục. [Nhật ký kiểm tra API](test_audio/ket_qua_truy_van.json) · [Hướng dẫn truy vấn ngoài danh mục](test_audio/external/README.md).

Khi cần trình diễn bước trích rút của YC3, có thể chủ động lập lại chỉ mục trước buổi demo.

```powershell
.\.venv\Scripts\python.exe -m app.indexer --force
```

### Đối chiếu kết quả từ tệp âm thanh

Từ thư mục gốc có `dataset/` và `test_audio/`, lệnh sau chạy được khi PostgreSQL và web đang tắt.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tests.diagnose_preprocessing
```

Chương trình đối chiếu kết quả đánh giá `report-86-v4` với các tệp âm thanh và kiểm tra các phép phân tích tiền xử lý lịch sử. Trong nhật ký lịch sử, `instrument_ablation` so sánh tiền xử lý và số chiều, `diagnostic_examples` ghi ví dụ đặc trưng, còn `paired_preprocessing_90d` ghép thứ hạng trước và sau tiền xử lý trên cùng bản thu. [Đối chiếu tiền xử lý](test_audio/doi_chieu_tien_xu_ly.json).
