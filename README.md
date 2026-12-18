# String Instrument CBIR

Ứng dụng truy vấn âm thanh theo nội dung cho 524 mẫu thuộc Violin, Viola, Cello, Double Bass, Guitar, Banjo và Mandolin. Cấu hình `report-86-v4` trích và lưu 90 đặc trưng, dùng 86 chiều để xếp hạng năm bản thu gần nhất.

## Chạy trên Windows

1. Cài Python 3.11 và PostgreSQL 15 trở lên. Tạo CSDL và người dùng PostgreSQL, sao chép `.env.example` thành `.env` rồi điền `DATABASE_URL`. Bộ demo MP3, OGG và WAV chạy với thư viện đi kèm. FFmpeg trong PATH hỗ trợ giải mã thêm các tệp M4A, AAC và MP4. [Cách tạo CSDL và điền thông tin kết nối](HUONG_DAN_CHAY.md).
2. Chạy `setup.bat` để tạo môi trường ảo và cài thư viện.
3. Chạy `start.bat`. Ứng dụng tự tạo schema và lập chỉ mục bộ dữ liệu lần đầu. Mở http://127.0.0.1:8000.

Có thể chạy `python -m app.indexer` để lập lại/chèn các tệp còn thiếu. Tuỳ chọn `--force` trích xuất lại toàn bộ. Cấu hình PostgreSQL qua `DATABASE_URL`, thư mục dữ liệu qua `DATASET_DIR`.

## Đặc trưng và so khớp

Kho tham chiếu và tệp truy vấn dùng cùng chuỗi tiền xử lý. Hệ thống giải mã về mono 22.050 Hz, cắt lặng biên với ngưỡng 35 dB, lấy tối đa 3 giây đầu, chuẩn hóa biên độ đỉnh về 0,95 rồi lượng tử PCM16. Nếu đoạn còn lại sau cắt lặng ngắn hơn một khung, hệ thống giữ tín hiệu trước cắt.

Khung 25 ms (551 mẫu), bước 10 ms (220 mẫu), cửa sổ Hamming đối xứng và FFT 1024 điểm. MFCC dùng 26 bộ lọc Mel Slaney chuẩn hóa theo diện tích, log tự nhiên với epsilon 10⁻¹², DCT-II trực chuẩn và 13 hệ số. Delta MFCC dùng hồi quy với Θ = 2 và lặp giá trị ở biên. Chroma gán công suất phổ tần số dương vào 12 lớp nốt MIDI rồi chia cho tổng công suất dương mỗi khung. Centroid và Flatness dùng phổ biên độ, Rolloff lấy ngưỡng 85% công suất, Flux dùng chênh lệch phổ có dấu và ZCR chia cho N − 1.

Xếp hạng dùng z-score theo tham số kho, cân bằng năm khối MFCC, Delta MFCC, Chroma, Centroid/Rolloff/Flux và ZCR/Flatness có lần lượt 26, 26, 24, 6 và 4 chiều, sau đó chuẩn hóa L2 và tính cosine. Bốn chiều bao năng lượng và onset được lưu để đối chiếu phép trích rút theo PDF.

## CSDL

PostgreSQL lưu metadata, đường dẫn, `features_raw` 90 giá trị, `feature_valid` 90 cờ và `embedding` 86 giá trị trong `audio_files`. Bảng `feature_scaler` lưu trung bình 90 chiều, độ lệch chuẩn 90 chiều và số mẫu theo phiên bản. Bảng `index_state` lưu trạng thái lập chỉ mục. Khóa ngoại `audio_files.feature_version` tham chiếu `feature_scaler.feature_version`. Script `sql/schema.sql` có thể chạy độc lập.

Tệp MP3 gốc được giữ trong dataset; tải file truy vấn chỉ lưu tạm và xoá ngay sau khi trích đặc trưng. File không hợp lệ được ghi lại trong `index_errors.json` và không cản trở những mẫu khác. Nếu một lượt mới đưa các file lỗi về hợp lệ, có thể chạy lại indexer.

## Demo và dẫn chứng

[Báo cáo YC3 và YC4](Bao_cao_CSDL_nhac_cu_bo_day_YC3_YC4.docx) trình bày trích rút 90 chiều, lược đồ PostgreSQL, xếp hạng 86 chiều và đánh giá trên 48 truy vấn ngoài kho. [Hướng dẫn chạy và demo](HUONG_DAN_CHAY.md) có trình tự trình diễn sáu tệp.

Để tái tạo số liệu trong báo cáo, giữ web đang chạy rồi mở PowerShell khác ở thư mục dự án.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tests.check_live --output test_audio/ket_qua_truy_van.json
```

Nhật ký API ghi năm hạng, điểm cosine, số liệu trung gian và kiểm tra phát lại theo HTTP Range. Kho có 524 bản thu phân biệt theo SHA-256 của tệp và của tín hiệu PCM chuẩn hóa. Phép thử nội bộ tính lại tham số sau khi loại bản truy vấn và các bản trùng PCM nếu có. [Nhật ký API và PostgreSQL](test_audio/ket_qua_truy_van.json) · [Kết quả truy vấn Harp và đàn tranh](test_audio/external/outside_catalogue_results.json).

Chạy [truy vấn chỉ đọc kiểm tra YC3](sql/kiem_tra_yc3.sql) trong pgAdmin để đối chiếu số bản ghi, khóa ngoại, chỉ mục, 90 đặc trưng đo và vector so khớp 86 chiều. Hai lệnh sau tạo lại đánh giá mở rộng và đo thời gian lập chỉ mục trong lược đồ PostgreSQL tạm.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tests.evaluate_yc4
.\.venv\Scripts\python.exe -X utf8 -m tests.measure_index
```

[Manifest đánh giá](test_audio/external/manifest.csv) ghi 24 bản thu validation và 24 bản thu test, chia theo nguồn thu. Cấu hình `all_86` được chọn trên validation theo Top-1 nhạc cụ rồi P@5 nhạc cụ. Lần chạy hiện hành chỉ chấm cấu hình đã chọn trên test. Top-1 theo nhạc cụ đạt 13/24 trên validation và 19/24 trên test. Tập test đã được xem trong phân tích trước, nên kết quả test là đối chiếu hồi cứu. [Kết quả đánh giá](test_audio/danh_gia_yc4.json).

Phép đối chiếu từ 524 MP3 và 48 tệp truy vấn chạy được khi PostgreSQL và web đang tắt.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tests.diagnose_preprocessing
```

Các nhận xét thăm dò trước khi cập nhật hệ thống có trong đối chứng tiền xử lý và phân tích xếp hạng của `report-90-v3`. Tệp kiểm chứng bổ sung ghi các mốc kích âm, số tệp bị giới hạn ở 3 giây và đối chứng giữ riêng nốt của Viola và Banjo. [Đối chứng tiền xử lý](test_audio/doi_chieu_tien_xu_ly.json) · [Phân tích xếp hạng v3](test_audio/phan_tich_xep_hang.json) · [Kiểm chứng bổ sung](test_audio/kiem_chung_bo_sung_yc4.json).

## Quy ước trích rút theo báo cáo PDF

Các mục 3.1–3.3 mô tả phép trích rút. Bảng cuối mục 3.3.1 quy định thứ tự 90 chiều, gồm MFCC và Delta MFCC. Cả kho và truy vấn dùng khung đầy đủ đặt từ đầu tín hiệu và độ lệch chuẩn tổng thể. Phần thống kê Centroid, Rolloff và Flatness chỉ lấy khung có năng lượng. Flux tính trên từng cặp khung liên tiếp.

Bao RMS dùng khung 1.024 mẫu, bước 220 mẫu và trung bình trượt ba khung với lặp giá trị ở biên, sau đó chuẩn hóa theo đỉnh. Attack tính từ lần vượt ngưỡng 10% đến lần vượt ngưỡng 90% trước đỉnh RMS. Tail dùng 10% số mẫu cuối. Onset lấy đỉnh của flux dương với chiều cao tương đối 0,12 và khoảng cách tối thiểu `int(0.06 * 22050 / 220)` khung.

Khi độ dốc attack chưa đo được, `feature_valid` đánh dấu giá trị thiếu. Hệ thống điền trung bình từ các phép đo hợp lệ của kho trước khi tính độ lệch chuẩn. Chiều thiếu toàn bộ có trung bình và độ lệch chuẩn bằng 0, đóng góp 0 vào điểm so khớp. Truy vấn dùng lại trung bình tham chiếu đã lưu.

Ứng dụng kiểm tra phiên bản chỉ mục khi khởi động và trích lại dữ liệu cũ cho `report-86-v4`. Có thể yêu cầu lập lại từ thư mục dự án.

```powershell
.\.venv\Scripts\python.exe -m app.indexer --force
```

Kiểm tra đơn vị và công thức.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Một số quy ước số học của báo cáo lần 1 còn thiếu. Phép trích rút hiện hành ghi rõ quy ước trong mã nguồn, và phép đo lại trên 524 MP3 chỉ ra các số liệu khác với bảng in trước đây. [Đối chiếu báo cáo lần 1](test_audio/doi_chieu_bao_cao_1.json).
