"""提取 A 题 PDF 全文，输出 UTF-8 文本。

产出：
  2-解题/资料/题目全文.txt         —— pypdf 逐页提取，带页码分隔标记（主文件）
  2-解题/资料/题目全文_布局版.txt  —— pdfplumber 保留版式提取，用于核对公式与上下标

可重复运行，不修改任何输入文件。
"""

import json
import sys
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[2]
PDF_PATH = ROOT / "1-赛题" / "CUMCM2026Problems" / "A题" / "A题.pdf"
OUT_DIR = ROOT / "2-解题" / "资料"
OUT_MAIN = OUT_DIR / "题目全文.txt"
OUT_LAYOUT = OUT_DIR / "题目全文_布局版.txt"
OUT_META = OUT_DIR / "题目全文_提取元信息.json"

OUT_DIR.mkdir(parents=True, exist_ok=True)

# ---------- 主提取：pypdf ----------
reader = PdfReader(str(PDF_PATH))
pages_main = []
page_info = []

for i, page in enumerate(reader.pages, start=1):
    text = page.extract_text() or ""
    pages_main.append(f"===== 第 {i} 页 =====\n{text.rstrip()}\n")
    box = page.mediabox
    page_info.append(
        {
            "page": i,
            "width_pt": round(float(box.width), 2),
            "height_pt": round(float(box.height), 2),
            "chars": len(text),
            "rotation": page.get("/Rotate", 0),
        }
    )

main_text = "\n".join(pages_main)
OUT_MAIN.write_text(main_text, encoding="utf-8")

# ---------- 版式提取：pdfplumber ----------
layout_ok = False
layout_error = None
try:
    import pdfplumber

    with pdfplumber.open(str(PDF_PATH)) as pdf:
        pages_layout = []
        for i, page in enumerate(pdf.pages, start=1):
            try:
                text = page.extract_text(layout=True) or ""
            except Exception as exc:  # noqa: BLE001
                text = f"[layout 提取失败: {type(exc).__name__}: {exc}]"
            pages_layout.append(f"===== 第 {i} 页 =====\n{text.rstrip()}\n")
    OUT_LAYOUT.write_text("\n".join(pages_layout), encoding="utf-8")
    layout_ok = True
except Exception as exc:  # noqa: BLE001
    layout_error = f"{type(exc).__name__}: {exc}"

meta = {
    "source_pdf": str(PDF_PATH),
    "page_count": len(reader.pages),
    "pdf_metadata": {
        k: str(v) for k, v in (reader.metadata or {}).items() if k != "/Producer"
    },
    "pages": page_info,
    "outputs": {
        "main": str(OUT_MAIN),
        "layout": str(OUT_LAYOUT) if layout_ok else None,
    },
    "layout_extraction_ok": layout_ok,
    "layout_error": layout_error,
    "total_chars_main": len(main_text),
}
OUT_META.write_text(
    json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)

print(f"页数={len(reader.pages)} 主文本字符数={len(main_text)} 布局版={layout_ok}")
print(f"输出: {OUT_MAIN}")
if layout_ok:
    print(f"输出: {OUT_LAYOUT}")
    print(f"字符数(布局版)={OUT_LAYOUT.stat().st_size}")
