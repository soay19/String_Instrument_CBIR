# Tệp âm thanh dùng để thử truy vấn

Bốn bản thu trong thư mục này nằm ngoài bộ 524 tệp Philharmonia. Mỗi tệp được tải nguyên bản ngày 18/11/2026 từ nguồn ghi ở bảng dưới. Cột “Số bản thu cùng nhạc cụ” đếm các tệp tham chiếu có cùng loại đàn theo [metadata của dự án](../dataset/metadata.csv).

| Tệp truy vấn | Nhạc cụ và nốt theo nguồn | Số bản thu cùng nhạc cụ trong kho | Tác giả, nguồn và giấy phép |
| --- | --- | ---: | --- |
| [Violin-440Hz.ogg](Violin-440Hz.ogg) | Violin A4 | 75 | SVGguru, [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Violin-440Hz.ogg), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |
| [BKCtbss_SusNV_A1_v3_rr1.wav](BKCtbss_SusNV_A1_v3_rr1.wav) | Double Bass A1 | 75 | Versilian Studios, [VSCO 2 Community Edition](https://github.com/sgossner/VSCO-2-CE/blob/master/Strings/Solo%20Contrabass/SusNV/BKCtbss_SusNV_A1_v3_rr1.wav), [CC0 1.0](https://github.com/sgossner/VSCO-2-CE/blob/master/LICENSE) |
| [KSHarp_A2_mf1.wav](KSHarp_A2_mf1.wav) | Harp A2 | 0 | Versilian Studios, [VCSL Concert Harp](https://github.com/sgossner/VCSL/blob/master/Chordophones/Composite%20Chordophones/Concert%20Harp/KSHarp_A2_mf1.wav), [CC0 1.0](https://github.com/sgossner/VCSL/blob/master/LICENSE) |
| [KSHarp_A4_mf1.wav](KSHarp_A4_mf1.wav) | Harp A4 | 0 | Versilian Studios, [VCSL Concert Harp](https://github.com/sgossner/VCSL/blob/master/Chordophones/Composite%20Chordophones/Concert%20Harp/KSHarp_A4_mf1.wav), [CC0 1.0](https://github.com/sgossner/VCSL/blob/master/LICENSE) |

Đã đối chiếu 524 dòng CSV, đủ 12 trường trên từng bản ghi PostgreSQL và 524 đường dẫn tệp thật. Cả bốn mẫu thử đều khác các tệp tham chiếu theo tên (New_Name và Original_Name), SHA-256 của tệp và SHA-256 của tín hiệu giải mã về mono PCM16 ở 22.050 Hz. Truy vấn dùng cấu hình `report-86-v4` với 90 giá trị đo và 86 chiều so khớp.

Hai bản thu đàn tranh bổ sung minh họa thêm trường hợp nhạc cụ ngoài danh mục. [Nguồn, kết quả và cách chạy các mẫu Harp và đàn tranh](external/README.md#truy-vấn-minh-họa-nhạc-cụ-ngoài-danh-mục).

## Chạy thử

Để kiểm tra PostgreSQL, chạy lại bốn truy vấn trong bảng và đối chiếu nội bộ, giữ API đang chạy rồi thực thi lệnh sau từ thư mục dự án.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m tests.check_live --output test_audio/ket_qua_truy_van.json
```

Mở start.bat ở thư mục dự án. Truy cập http://127.0.0.1:8000 và chọn một trong bốn tệp, hoặc chạy đoạn sau trong PowerShell ở gốc dự án.

```powershell
$api = "http://127.0.0.1:8000/api/search"
Invoke-RestMethod http://127.0.0.1:8000/health
Get-ChildItem .\test_audio -File |
  Where-Object { $_.Extension -in '.wav', '.ogg' } |
  ForEach-Object {
    $_.Name
    $r = curl.exe -fsS -F "file=@$($_.FullName)" $api | ConvertFrom-Json
    $r.results | Format-Table rank, file_id, new_name, instrument, similarity
  }
```

[Nhật ký kết quả](ket_qua_truy_van.json) lưu phản hồi gốc trong `api_response`. Các trường đi kèm lưu nguồn tệp, kiểm chứng với metadata, 90 giá trị đo, trung gian của 86 chiều so khớp, đóng góp của năm khối vào cosine hạng 1 và kiểm tra phát lại bằng HTTP Range. Giá trị `raw` bằng `null` biểu thị một đặc trưng chưa đo được trước khi điền bằng trung bình kho.

`external_evaluation` tổng hợp bốn truy vấn trên. `internal_leave_one_out` ghi từng lượt đối chứng trong kho. Mỗi lượt tính lại bộ chuẩn hóa sau khi loại tệp truy vấn cùng mọi ứng viên trùng SHA-256 của tín hiệu PCM nếu có. Kho hiện có 524 nội dung phân biệt, nên từng lượt có 523 ứng viên. [Bộ 48 bản thu ngoài kho](external/README.md) dùng riêng cho đánh giá mở rộng.

Với 48 tệp ngoài kho, lần đánh giá hiện hành so sánh chín cấu hình trên validation và chỉ chấm `all_86`, cấu hình chọn từ validation, trên test. Tập test đã được xem trong phân tích trước, nên kết quả test là đối chiếu hồi cứu. [Kết quả đánh giá report-86-v4](danh_gia_yc4.json).

Chạy `python -X utf8 -m tests.diagnose_preprocessing` từ gốc dự án để tính lại dữ liệu đánh giá và đối chiếu các phép thăm dò trước đó. Mục `paired_preprocessing_90d` ghi thay đổi hạng đầu theo nhạc cụ trên vector 90 chiều. [Đối chứng tiền xử lý lịch sử](doi_chieu_tien_xu_ly.json).

