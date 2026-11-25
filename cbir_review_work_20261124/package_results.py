import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

STAGE = Path(__file__).resolve().parent
ROOT = STAGE.parent
OUT = ROOT / "Goi_tai_lap_YC3_YC4.zip"
report = "Bao_cao_CSDL_nhac_cu_bo_day_YC3_YC4.docx"
inputs = [ROOT / name for name in (
    report, "README.md", "HUONG_DAN_CHAY.md", "requirements.txt", "setup.bat", "start.bat", ".env.example")]
inputs.extend(ROOT.glob("*.pdf"))
for pattern in ("app/*.py", "app/static/*", "sql/*.sql", "tests/*.py",
                "dataset/metadata.csv", "dataset/ERD.png", "dataset/*/*.mp3",
                "test_audio/*.wav", "test_audio/*.ogg", "test_audio/*.md", "test_audio/*.json",
                "test_audio/*.txt", "test_audio/external/*.csv", "test_audio/external/*.md",
                "test_audio/external/*.wav"):
    inputs.extend(ROOT.glob(pattern))
audio = json.loads((ROOT / "test_audio/ket_qua_truy_van.json").read_text(encoding="utf-8"))
assert sum(p.suffix == ".mp3" for p in inputs) == 524
assert sum(p.parent.name == "external" and p.suffix == ".wav" for p in inputs) == 48
assert all(p.is_file() for p in inputs) and len(inputs) == len(set(inputs))
guide = """# Tái lập thí nghiệm YC3–YC4 – Nhóm 09

Giải nén toàn bộ gói vào một thư mục rồi mở PowerShell tại thư mục đó. Gói gồm báo cáo lần 1 và lần 2, 524 MP3 tham chiếu, 48 WAV đánh giá ngoài kho, bốn tệp minh họa, mã nguồn và các kết quả đã đo.

## Kiểm tra số liệu từ âm thanh

Cài Python 3.11 và chạy các lệnh sau. Bước cài thư viện lần đầu cần kết nối Internet. Phép đo đọc toàn bộ âm thanh từ đĩa và chạy được khi web và PostgreSQL đang tắt.

```powershell
.\\setup.bat
.\\.venv\\Scripts\\python.exe -X utf8 -m tests.diagnose_preprocessing
```

Chương trình kiểm tra 1.680 vị trí Top 5 của bảy cấu hình trên 24 tệp validation và 24 tệp test. Nếu thứ hạng hoặc chỉ số lệch với bản đã lưu, chương trình dừng và báo tập cùng cấu hình gây lệch. Kết quả đối chứng hai cách tiền xử lý và hai số chiều nằm trong `test_audio/doi_chieu_tien_xu_ly.json`.

| Nội dung báo cáo | Tệp đối chiếu trong gói |
| --- | --- |
| Bảng 4.3, giá trị lưu trong PostgreSQL | `sql/kiem_tra_yc3.sql`, `app/features.py`, `test_audio/ket_qua_truy_van.json` |
| Hình 4.4, lượt lập chỉ mục | `test_audio/nhat_ky_lap_chi_muc.txt`, `test_audio/thoi_gian_lap_chi_muc.json` |
| Bảng 5.3–5.9, bốn tệp minh họa và đối chứng nội bộ | `test_audio/ket_qua_truy_van.json`, `test_audio/danh_gia_yc4.json` |
| Bảng 5.10, so sánh các cách xử lý khối thời gian | `test_audio/phan_tich_xep_hang.json` |
| Bảng 5.11–5.15, hai tập và ma trận nhầm lẫn | `test_audio/external/manifest.csv`, `test_audio/danh_gia_yc4.json` |
| Bảng 5.16–5.18, đối chứng tiền xử lý và thay đổi hạng đầu | `test_audio/doi_chieu_tien_xu_ly.json` |

Trong Bảng 5.18, kiểm tra mục `paired_preprocessing_90d.test`. Ví dụ, với Guitar, bốn tệp đổi từ sai sang đúng và một tệp vẫn đúng. Top-1 do đó tăng từ 1/6 lên 5/6. Mỗi tập chỉ có sáu truy vấn cho mỗi nhạc cụ.

## Chạy web và kiểm tra PostgreSQL

Làm theo [hướng dẫn chạy](HUONG_DAN_CHAY.md) để tạo CSDL. Sao chép `.env.example` thành `.env` và điền thông tin kết nối của máy đang dùng. Chạy `start.bat`, sau đó mở trang web tại `http://127.0.0.1:8000`. Trình diễn dùng bộ đặc trưng 90 chiều `report-90-v3`.

Khi web và CSDL đã sẵn sàng, các lệnh ở phần phụ lục báo cáo tái lập kết quả API, đánh giá có PostgreSQL và thời gian lập chỉ mục. Nguồn của kho âm thanh được ghi trong `dataset/metadata.csv`. Thông tin nguồn, người thu, giấy phép và quy ước ghi nốt của các truy vấn nằm trong [bốn tệp minh họa](test_audio/README.md) và [bộ 48 tệp](test_audio/external/README.md).
"""
staged = STAGE / OUT.name
with ZipFile(staged, "w", compression=ZIP_DEFLATED, compresslevel=6) as archive:
    archive.writestr("DOC_TRUOC.md", guide)
    for path in sorted(inputs):
        archive.write(path, path.relative_to(ROOT).as_posix())
with ZipFile(staged) as archive:
    assert archive.testzip() is None
    assert ".env" not in archive.namelist()
    assert archive.read(report) == (ROOT / report).read_bytes()
    assert all(archive.read(p.relative_to(ROOT).as_posix()) == p.read_bytes() for p in inputs)
staged.replace(OUT)
print(OUT.name, OUT.stat().st_size, len(inputs) + 1, "files")
