# Bộ truy vấn ngoài kho cho YC4

[Manifest](manifest.csv) ghi 48 bản thu đơn nốt từ các nguồn ngoài kho Philharmonia. Bốn tệp minh họa ở thư mục `test_audio/` không được tính vào bộ này. Mỗi tập có 6 bản Violin, 6 Cello, 6 Double Bass và 6 Guitar. Với Violin, Cello và Double Bass, mỗi loại có 3 bản kéo vĩ và 3 bản gảy pizzicato. Cả 6 bản Guitar trong mỗi tập là nốt gảy.

| Tập | Số tệp | Thư viện và loại nhạc cụ |
| --- | ---: | --- |
| `validation` | 24 | VSCO 2 Community Edition cho Violin và Double Bass. Karoryfer x bigcat Cello cho Cello. Karoryfer Shinyguitar cho Guitar. |
| `test` | 24 | University of Iowa Musical Instrument Samples cho Violin, Cello và Double Bass. FreePats Spanish Classical Guitar cho Guitar. |

Hai tập dùng các thư viện và nhóm thu khác nhau, với cùng danh sách cao độ và cơ chế kích âm theo từng loại nhạc cụ. Việc chia theo nguồn được cố định trước khi chọn cấu hình truy vấn. `source_group` ghi nhóm bản thu theo nhạc cụ trong từng thư viện. Số bản thu trong cùng một nhóm không tương đương số nhạc công độc lập. Bộ này chỉ đo bốn loại đã có trong kho. Các truy vấn Harp ở thư mục cha minh họa riêng trường hợp ngoài danh mục.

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
