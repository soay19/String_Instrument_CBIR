# String Instrument CBIR

Ứng dụng CBIR cho 524 mẫu thuộc Violin, Viola, Cello, Double Bass, Guitar, Banjo và Mandolin. Thực hiện vector 90 chiều và chuẩn hoá/truy vấn theo báo cáo PDF trong thư mục gốc.

## Chạy trên Windows

1. Cài Python 3.11 và PostgreSQL 15 trở lên. Tạo CSDL/user PostgreSQL và đặt biến `DATABASE_URL`, ví dụ `postgresql://postgres:matkhau@localhost:5432/string_cbir`. Bộ demo MP3, OGG và WAV chạy với thư viện đi kèm. FFmpeg trong PATH hỗ trợ giải mã thêm các tệp M4A, AAC và MP4.
2. Chạy `setup.bat` để tạo môi trường ảo và cài thư viện.
3. Chạy `start.bat`. Ứng dụng tự tạo schema và lập chỉ mục bộ dữ liệu lần đầu. Mở http://127.0.0.1:8000.

Có thể chạy `python -m app.indexer` để lập lại/chèn các tệp còn thiếu. Tuỳ chọn `--force` trích xuất lại toàn bộ. Cấu hình PostgreSQL qua `DATABASE_URL`, thư mục dữ liệu qua `DATASET_DIR`.

## Đặc trưng và so khớp

Mono 22.050 Hz; PCM16 quantization before floating-point DSP. Full left-aligned 25 ms frames (551 samples), 10 ms hop (220 samples), symmetric Hamming window, zero-padded FFT 1024. MFCC uses 26 Slaney/area-normalized Mel filters, natural log with epsilon=1e-12, orthonormal DCT-II and 13 coefficients. Delta uses regression Theta=2 with replicated edges. Chroma maps positive-frequency power directly to rounded MIDI pitch classes, then normalizes each frame by total positive-frequency power. Centroid uses magnitude; Rolloff uses 85% power; Flux uses both signs of spectral differences; ZCR divides by N-1; Flatness uses magnitude. Mean/std and the four envelope/event descriptors preserve the report's final 90-dimensional order. Z-score, six fixed feature blocks (26,26,24,6,4,4) and L2 normalization precede exact cosine ranking.

## CSDL

Lược đồ PostgreSQL gồm `audio_files` (metadata, đường dẫn, đặc trưng và embedding), `feature_scaler` (trung bình, độ lệch chuẩn và số mẫu theo phiên bản), `index_state` (trạng thái lập chỉ mục). Khóa ngoại `audio_files.feature_version` tham chiếu `feature_scaler.feature_version`. Script `sql/schema.sql` có thể chạy độc lập. Ứng dụng đọc bộ tham số và embedding từ PostgreSQL rồi xếp hạng theo tích vô hướng trên các vector đã chuẩn hóa L2.

Tệp MP3 gốc được giữ trong dataset; tải file truy vấn chỉ lưu tạm và xoá ngay sau khi trích đặc trưng. File không hợp lệ được ghi lại trong `index_errors.json` và không cản trở những mẫu khác. Nếu một lượt mới đưa các file lỗi về hợp lệ, có thể chạy lại indexer.

## Demo và dẫn chứng

[Báo cáo YC3 và YC4](Bao_cao_CSDL_nhac_cu_bo_day_YC3_YC4.docx) trình bày trích rút 90 chiều, lược đồ PostgreSQL và đánh giá trên 48 truy vấn ngoài kho. [Hướng dẫn chạy và demo](HUONG_DAN_CHAY.md) có trình tự trình diễn. [Nguồn bốn tệp thử](test_audio/README.md) ghi nhạc cụ, nốt, tác giả và giấy phép.

Để tái tạo số liệu trong báo cáo, giữ web đang chạy rồi mở PowerShell khác ở thư mục dự án.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tests.check_live --output test_audio/ket_qua_truy_van.json
```

[Nhật ký phép đo](test_audio/ket_qua_truy_van.json) ghi nguồn của Bảng 5.3–5.9. Kho hiện có 524 tệp phân biệt theo cả SHA-256 của tệp và PCM chuẩn hóa. Phép thử nội bộ giữ riêng bản truy vấn và loại thêm mọi ứng viên trùng PCM nếu có.

Chạy [truy vấn chỉ đọc kiểm tra YC3](sql/kiem_tra_yc3.sql) trong pgAdmin để đối chiếu số bản ghi, khóa ngoại, chỉ mục và 90 chiều của VN_001. [Manifest](test_audio/external/manifest.csv) ghi nguồn 48 bản thu ngoài kho chia thành 24 validation và 24 test. Ba lệnh sau tạo lại [đánh giá mở rộng](test_audio/danh_gia_yc4.json), [phân tích xếp hạng](test_audio/phan_tich_xep_hang.json) và đo thời gian lập chỉ mục trong lược đồ PostgreSQL tạm.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tests.evaluate_yc4
.\.venv\Scripts\python.exe -X utf8 -m tests.analyze_retrieval
.\.venv\Scripts\python.exe -X utf8 -m tests.measure_index
```

Để đối chiếu kết quả trực tiếp từ 524 MP3 và 48 truy vấn, có thể chạy từ thư mục dự án khi PostgreSQL và web đang tắt.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tests.diagnose_preprocessing
```

Lệnh kiểm tra 1.680 vị trí Top 5 trên validation và test, rồi ghi [kết quả đối chứng](test_audio/doi_chieu_tien_xu_ly.json). Mục `instrument_ablation` cho biết tác động của tiền xử lý và việc bỏ bốn chiều thời gian. Mục `paired_preprocessing_90d` ghép cùng tệp trước và sau tiền xử lý để lập Bảng 5.18.

## Alignment with the fixed PDF (feature version report-90-v3)

The PDF is unchanged. Sections 3.1--3.3 define extraction; the final table in section 3.3.1 defines the 90 dimensions. Delta-delta is discussed in prose but excluded from that final table, so it is not appended to the retrieval vector.

Implementation choices left open by the PDF are fixed for both catalogue and queries: Slaney Mel scale with area-normalized filters; orthonormal DCT-II (explicitly allowed by the PDF); epsilon 1e-12; left-aligned full frames without centered padding; symmetric Hamming. Spectral statistics use population standard deviation. Frames with zero spectral energy are excluded from centroid/rolloff/flatness summaries. Flux statistics use consecutive frame pairs only (no artificial leading zero).

Envelope RMS uses full 1024-sample frames, hop 220, three-frame moving average with replicated edges, and peak normalization. Attack is the first 10%-to-90% crossing before the global RMS peak. Tail energy uses the last 10% of samples. Onset uses positive spectral flux, relative peak height 0.12 and minimum distance int(0.06*22050/220) frames; the PDF does not specify these two thresholds. They remain fixed for all inputs.

An undefined attack slope is initially marked missing. Reference means are computed from valid measurements, then used to fill missing values before fitting the scale and saving vectors. A fully missing dimension falls back to zero mean/zero scale and contributes nothing to matching. PostgreSQL stores the pre-imputation validity mask in audio_files.feature_valid. No NaN or infinity is saved in features_raw or embedding. Queries reuse the saved reference means for imputation.

Existing v2 vectors are not reused. On next startup, the feature-version check automatically triggers extraction and replacement with v3. An idempotent schema migration adds feature_valid. Manual rebuild from the project folder:

```powershell
.\.venv\Scripts\python.exe -m app.indexer --force
```

Unit/formula checks:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Report example numbers are historical measurements, not hard-coded targets. Agreement with the stated formulas does not guarantee exact reproduction of every printed number: the PDF leaves some numerical conventions unspecified and contains a delta/delta-delta ambiguity. Reproducing the historical figures requires their original measurement script/configuration. Current code does not tune values by File_ID or change the PDF.
