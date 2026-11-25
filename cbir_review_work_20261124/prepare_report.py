import json
from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, Twips
from docx.table import Table
from docx.text.paragraph import Paragraph


STAGE = Path(__file__).resolve().parent
ROOT = STAGE.parent
NAME = "Bao_cao_CSDL_nhac_cu_bo_day_YC3_YC4.docx"
base = STAGE / "original.docx"
if not base.exists():
    base.write_bytes((ROOT / NAME).read_bytes())
doc = Document(base)


def child(parent, name):
    tag = qn("w:" + name)
    found = parent.find(tag)
    if found is None:
        found = OxmlElement("w:" + name)
        parent.append(found)
    return found


def compact_table(table, widths, alignments=None):
    assert len(widths) == len(table.columns)
    table.autofit = False
    props = table._tbl.tblPr
    pref = props.find(qn("w:tblW"))
    pref.set(qn("w:type"), "dxa")
    pref.set(qn("w:w"), str(sum(widths)))
    margins = props.find(qn("w:tblCellMar"))
    if margins is None:
        margins = OxmlElement("w:tblCellMar")
        props.insert_element_before(margins, "w:tblLook", "w:tblCaption", "w:tblDescription")
    for side in ("left", "right"):
        part = child(margins, side)
        part.set(qn("w:w"), "55")
        part.set(qn("w:type"), "dxa")
    for col, width in zip(table.columns, widths, strict=True):
        col.width = Twips(width)
    for row in table.rows:
        for j, (cell, width) in enumerate(zip(row.cells, widths, strict=True)):
            cell.width = Twips(width)
            own = cell._tc.tcPr.find(qn("w:tcMar"))
            if own is not None:
                for side in ("left", "right"):
                    margin = child(own, side)
                    margin.set(qn("w:w"), "55")
                    margin.set(qn("w:type"), "dxa")
            if alignments and j in alignments:
                for p in cell.paragraphs:
                    p.alignment = alignments[j]


def paragraph_start(prefix):
    matches = [p for p in doc.paragraphs if p.text.startswith(prefix)]
    assert len(matches) == 1, (prefix, len(matches))
    return matches[0]


def set_text(p, value):
    runs = p.runs
    assert runs
    runs[0].text = value
    for run in runs[1:]:
        p._p.remove(run._r)


def clone_after(anchor, sample, text):
    elem = deepcopy(sample._p)
    anchor.addnext(elem)
    p = Paragraph(elem, doc._body)
    set_text(p, text)
    return p


center = WD_ALIGN_PARAGRAPH.CENTER
right = WD_ALIGN_PARAGRAPH.RIGHT
left = WD_ALIGN_PARAGRAPH.LEFT
tables = doc.tables
assert len(tables) == 23
compact_table(tables[7], [4050, 1770, 1620, 1000, 1020])
compact_table(tables[8], [1850, 1435, 1435, 1265, 1140, 1150, 1190],
              {j: right for j in range(1, 7)})
for t in tables[10:14]:
    compact_table(t, [810, 1190, 1600, 1420, 665, 2440, 1330],
                  {0: center, 1: left, 2: left, 3: left, 4: center, 5: left, 6: right})
for t in tables[19:21]:
    compact_table(t, [1675, 980, 960, 1150, 975, 1400, 1110, 1200],
                  {j: center for j in range(1, 8)})

pair = json.loads((STAGE / "doi_chieu_tien_xu_ly.json").read_text(encoding="utf-8"))[
    "paired_preprocessing_90d"]["test"]
caption = clone_after(paragraph_start("Violin A4 chuyển")._p, paragraph_start("Bảng 5.17."),
                      "Bảng 5.18. Cùng 24 truy vấn test trước và sau ba bước tiền xử lý (90 chiều).")
caption.paragraph_format.keep_with_next = True
caption.paragraph_format.space_before = Pt(4)
body = deepcopy(tables[21]._tbl)
caption._p.addnext(body)
new_table = Table(body, doc._body)
new_table.add_row()
for cell, title in zip(new_table.rows[0].cells,
                       ["Nhạc cụ", "Top-1 gốc", "Top-1 sau", "Sai → đúng", "Đúng → sai", "P@5 gốc → sau"],
                       strict=True):
    set_text(cell.paragraphs[0], title)

for i, (label, data) in enumerate([*pair["by_instrument"].items(), ("Toàn tập", pair["total"])], start=1):
    n = sum(data[k] for k in ("correct_both", "became_correct", "became_incorrect", "incorrect_both"))
    before = data["correct_both"] + data["became_incorrect"]
    after = data["correct_both"] + data["became_correct"]
    values = [label, f"{before}/{n}", f"{after}/{n}", str(data["became_correct"]),
              str(data["became_incorrect"]), f"{data['top5_before']}/{5*n} → {data['top5_after']}/{5*n}"]
    if i == len(new_table.rows) - 1:
        total_row = deepcopy(new_table.rows[2]._tr)
        old_row = new_table.rows[i]._tr
        old_row.getparent().replace(old_row, total_row)
    for cell, value in zip(new_table.rows[i].cells, values, strict=True):
        p = cell.paragraphs[0]
        set_text(p, value)
        p.runs[0].bold = label == "Toàn tập"
compact_table(new_table, [1690, 1300, 1300, 1380, 1380, 2410],
              {0: left, 1: center, 2: center, 3: center, 4: center, 5: center})
for row in new_table.rows:
    for cell in row.cells:
        for p in cell.paragraphs:
            p.paragraph_format.keep_with_next = False

explain = clone_after(body, paragraph_start("Trên test, chỉ bỏ"),
                      "Trong 24 tệp, 11 tệp chuyển từ sai sang đúng ở hạng đầu và 2 tệp đổi ngược lại. "
                      "Guitar tăng từ 1/6 lên 5/6. Double Bass vẫn đạt 4/6 vì một tệp được sửa đúng "
                      "và một tệp trở thành sai. [13]")
explain.paragraph_format.space_before = Pt(3)

set_text(paragraph_start("Để dựng lại số liệu từ các tệp MP3 và WAV"),
         "Lệnh sau trích lại đặc trưng từ MP3 và WAV khi PostgreSQL đang tắt. Chương trình đối chiếu "
         "1.680 vị trí Top 5, tính lại các Bảng 5.16–5.18 và ghi kết quả vào "
         "test_audio/doi_chieu_tien_xu_ly.json. Bảng 5.18 lấy từ paired_preprocessing_90d.test.")
set_text(paragraph_start("[13] tests/diagnose_preprocessing.py"),
         "[13] tests/diagnose_preprocessing.py và test_audio/doi_chieu_tien_xu_ly.json. "
         "Đối chứng 90/86 chiều từ tệp âm thanh, z-score trước và sau tiền xử lý, "
         "và thay đổi hạng đầu trên từng cặp truy vấn.")

# Keep all other parts of the original package, including figure binaries and the TOC field.
with ZipFile(base) as src, ZipFile(STAGE / NAME, "w") as out:
    for item in src.infolist():
        out.writestr(item, doc.part.blob if item.filename == "word/document.xml" else src.read(item))
print(STAGE / NAME)
