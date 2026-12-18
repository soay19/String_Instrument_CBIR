# Bộ truy vấn ngoài kho cho YC4

[Manifest](manifest.csv) ghi 48 bản thu đơn nốt từ các nguồn ngoài kho Philharmonia. Mỗi tập có 6 bản Violin, 6 Cello, 6 Double Bass và 6 Guitar. Với Violin, Cello và Double Bass, mỗi loại có 3 bản kéo vĩ và 3 bản gảy pizzicato. Cả 6 bản Guitar trong mỗi tập là nốt gảy.

| Tập | Số tệp | Thư viện và loại nhạc cụ |
| --- | ---: | --- |
| `validation` | 24 | VSCO 2 Community Edition cho Violin và Double Bass. Karoryfer x bigcat Cello cho Cello. Karoryfer Shinyguitar cho Guitar. |
| `test` | 24 | University of Iowa Musical Instrument Samples cho Violin, Cello và Double Bass. FreePats Spanish Classical Guitar cho Guitar. |

Hai tập dùng các thư viện và nhóm thu khác nhau, với cùng danh sách cao độ và cơ chế kích âm theo từng loại nhạc cụ. Việc chia theo nguồn được cố định trước khi chọn cấu hình truy vấn. `source_group` ghi nhóm bản thu theo nhạc cụ trong từng thư viện. Số bản thu trong cùng một nhóm không tương đương số nhạc công độc lập. Bộ này chỉ đo bốn loại đã có trong kho.

## Nguồn và giấy phép

- Các bản độc tấu Violin và Double Bass lấy từ VSCO 2 Community Edition của Versilian Studios. Nguồn ghi Sam Gossner và Simon Dalzell phụ trách thu âm, Elan Hickler/Soundemote phụ trách cắt mẫu. [Kho gốc và giấy phép CC0 1.0](https://github.com/sgossner/VSCO-2-CE)
- Các bản Cello do Kamila Borowiak trình diễn. Hai nhóm được chọn từ các tệp sustain kéo vĩ và pizzicato trong thư viện Karoryfer x bigcat Cello. [Kho gốc và giấy phép CC0 1.0](https://github.com/sfzinstruments/karoryfer-bigcat.cello)
- Sáu bản Shinyguitar là tín hiệu thu mic của một đàn guitar archtop do D. Smolken chơi. Các tệp được chọn là nốt chính trong nhánh `Samples/acoustic`. [Mô tả của Karoryfer](https://shop.karoryfer.com/pages/free-shinyguitar), [kho gốc và giấy phép CC0 1.0](https://github.com/sfzinstruments/karoryfer.shinyguitar)
- Mười tám bản Violin, Cello và Double Bass của University of Iowa là các bản stereo đơn nốt, có nhãn `arco` và `pizz` trên trang của từng nhạc cụ. Electronic Music Studios cho phép tải và dùng các bản thu cho mọi dự án. [Điều khoản sử dụng](https://theremin.music.uiowa.edu/mis.html), [Violin](https://theremin.music.uiowa.edu/MIS-Pitches-2012/MISViolin2012.html), [Cello](https://theremin.music.uiowa.edu/MIS-Pitches-2012/MISCello2012.html), [Double Bass](https://theremin.music.uiowa.edu/MIS-Pitches-2012/MISDoubleBass2012.html)
- Sáu bản guitar dây nylon được thu từ một đàn Tây Ban Nha năm 2008 bởi Roberto cho FreePats. [Mô tả và giấy phép CC0 1.0](https://freepats.zenvoid.org/Guitar/acoustic-guitar.html), [kho chứa tệp gốc](https://github.com/freepats/spanish-classical-guitar)

## Định dạng và nhãn

`source_url` dẫn đến đúng bản gốc, trong đó liên kết GitHub được cố định theo phiên bản. Nhóm lưu nguyên byte các WAV nguồn. Các tệp Iowa AIFF và FreePats FLAC được chuyển sang vỏ WAV để tải được lên web. Nhóm kiểm tra các mẫu PCM giải mã, tần số lấy mẫu, số kênh, số mẫu và độ sâu bit trước và sau khi chuyển. Không cắt, đổi cao độ, đổi tốc độ hay chỉnh âm lượng.

`pitch` dùng ký hiệu cao độ khoa học, với C4 là nốt MIDI 60 và các dấu giáng được viết dưới dạng đồng âm thăng. Cột `source_pitch` giữ nốt đọc từ tên tệp. Với các mẫu Double Bass của VSCO 2 Community Edition và Cello của Karoryfer, tên tệp dùng quy ước quãng tám thấp hơn tín hiệu đo được một quãng tám. Các hàng `source_note_class_acoustic_octave` giữ lớp nốt từ tên tệp và xác định quãng tám từ tự tương quan và khoảng cách giữa các đỉnh phổ. Quy tắc này chỉ dùng tệp nguồn và không dựa trên kết quả xếp hạng.

Ví dụ, `BKCtbss_SusNV_E1_v1_rr1.wav` có các đỉnh gần 164,7 Hz, 247,5 Hz và 329,6 Hz. Khoảng cách xấp xỉ 82,4 Hz phù hợp với nốt E2, dù riêng đỉnh mạnh nhất nằm ở một họa âm. Mẫu E2 của Iowa trên dây A cũng cho tần số cơ bản xấp xỉ 82,4 Hz.

## Truy vấn minh họa nhạc cụ ngoài danh mục

[Danh sách truy vấn ngoài danh mục](outside_catalogue.csv) ghi hai mẫu Harp ở thư mục cha và hai mẫu đàn tranh dùng riêng để minh họa. Kho có 0 bản Harp và 0 bản đàn tranh. Các mẫu này nằm ngoài hai tập 48 bản thu và ngoài mẫu số của chỉ số theo tên nhạc cụ.

Versilian Studios LLC phát hành cả bốn bản thu trong Versilian Community Sample Library dưới CC0 1.0. Mỗi đường dẫn nguồn trong CSV cố định theo phiên bản và đi kèm SHA-256. Hai mẫu đàn tranh lấy từ thư mục `Normal`, cùng mức `mf`. Tệp cục bộ giữ nguyên byte của tệp nguồn, chỉ đổi tên. [Thư viện gốc](https://versilian-studios.com/vcsl/), [giấy phép của thư viện](https://github.com/sgossner/VCSL/blob/c1ea7bcc3c7309650ab0da9d15c9cd1fbc4a4c7e/LICENSE), [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/).

`C#2` và `C#4` là nhãn từ tên tệp đàn tranh. Mẫu thứ nhất có các đỉnh phổ gần 139, 278 và 416 Hz. Mẫu thứ hai có các đỉnh gần 553, 1.106 và 1.661 Hz. Các nhãn này dùng để đối chiếu nguồn tệp. Phép minh họa chỉ xét cơ chế kích âm.

Chỉ số `Plucked@5` đếm số bản thu có `Excitation_Method = Plucked` trong năm hạng đầu, kể cả một bản pizzicato nếu metadata ghi `Plucked`. Cột `Family` đều có giá trị `Strings` cho 524 bản thu. Điểm cosine đo độ tương tự của hai vector đặc trưng. Các truy vấn từ hai nhạc cụ với bốn bản thu minh họa cách xếp hạng của hệ thống khi nhãn nhạc cụ vắng mặt trong kho.

| Truy vấn | Plucked@5 của report-86-v4 | Hạng 1 và cosine |
| --- | ---: | --- |
| Harp A2 | 4/5 | Guitar `GT_001` · 0,864563 |
| Harp A4 | 3/5 | Guitar `GT_074` · 0,609015 |
| Đàn tranh `C#2_mf_1.wav` | 2/5 | Banjo `BJ_028` · 0,648663 |
| Đàn tranh `C#4_mf_1.wav` | 2/5 | Violin `VN_022` · 0,574606 |

Ở cấu hình cũ `report-90-v3`, Harp A2 đạt 0/5 với cả năm hạng là Double Bass kéo vĩ. Harp A4 đạt 5/5 với cả năm hạng là Guitar gảy. Ở cấu hình hiện hành, API trả HTTP 200 cho cả bốn tệp và kết quả trùng thứ hạng, điểm cosine khi tính từ chỉ mục PostgreSQL. Tên tệp, SHA-256 và SHA-256 của tín hiệu mono PCM16 ở 22.050 Hz đều khác 524 bản thu tham chiếu. [Kết quả đầy đủ](outside_catalogue_results.json).

Chạy ứng dụng, sau đó thực thi đoạn PowerShell từ thư mục gốc để xem năm hạng và đếm số bản gảy.

```powershell
$folder = Resolve-Path 'test_audio/external'
Import-Csv -Encoding UTF8 (Join-Path $folder 'outside_catalogue.csv') | ForEach-Object {
  $path = Resolve-Path -LiteralPath (Join-Path $folder $_.path)
  $result = curl.exe -fsS -F "file=@$path" http://127.0.0.1:8000/api/search | ConvertFrom-Json
  $hits = @($result.results | Where-Object { $_.excitation_method -eq 'Plucked' }).Count
  "${path}  $($result.feature_version)  Plucked@5=$hits/5"
  $result.results | Format-Table rank, file_id, instrument, excitation_method, similarity
}
```
