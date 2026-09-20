"""DOCX → PDF → 逐页 PNG 渲染（Windows / 已装 Word 环境）。

背景：技能自带的 render_docx.py 依赖 PATH 中的 LibreOffice(`soffice`)；
本机诊断结果为**未安装 LibreOffice**（Program Files、Program Files (x86)、
scoop 常见路径与 PATH 均未找到）。按任务预案改用已装 Word + 现成渲染能力：

    DOCX --(Word COM, 只读打开/另存 PDF)--> PDF --(pypdfium2)--> page-N.png

Word COM 安全约束（沿用 2-解题/代码/求解/02_extract_doc.ps1 的做法）：
  * 只 New-Object 新建 Word 实例，从不 GetActiveObject 附加到用户已开的 Word；
  * 前后各取一次 WINWORD 进程 ID，只有出现新进程时才 Quit，绝不关闭用户文档；
  * 文档以只读打开、不加最近使用列表、关闭时不保存；宏禁用；
  * 不读写任何密钥、不改注册表。

用法：
    python render_docx_win.py <docx> --output_dir <dir> [--emit_pdf]
"""

import argparse
import base64
import subprocess
import sys
from pathlib import Path

PS_BEGIN = "# BEGIN-PARAMS"
PS_END = "# END-PARAMS"


def ps_single_quote(v: str) -> str:
    return "'" + v.replace("'", "''") + "'"


def build_script(ps1: Path, docx: Path, pdf: Path) -> str:
    raw = ps1.read_text(encoding="utf-8")
    head, rest = raw.split(PS_BEGIN, 1)
    _, tail = rest.split(PS_END, 1)
    assigns = "\n".join([
        f"$DocPath = {ps_single_quote(str(docx))}",
        f"$PdfPath = {ps_single_quote(str(pdf))}",
    ])
    return head + assigns + "\n" + tail


def docx_to_pdf(docx: Path, pdf: Path, ps1: Path) -> tuple[bool, str]:
    script = build_script(ps1, docx, pdf)
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    ok = proc.returncode == 0 and pdf.exists() and pdf.stat().st_size > 0
    return ok, (proc.stdout or "").strip() + "\n" + (proc.stderr or "").strip()


def pdf_to_pngs(pdf: Path, out_dir: Path, dpi: int = 110) -> list[Path]:
    import pypdfium2 as pdfium
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(str(pdf))
    paths = []
    scale = dpi / 72.0
    for i in range(len(doc)):
        page = doc[i]
        img = page.render(scale=scale).to_pil()
        p = out_dir / f"page-{i + 1}.png"
        img.save(p)
        paths.append(p)
    doc.close()
    return paths


def main() -> int:
    ap = argparse.ArgumentParser(description="DOCX 渲染为逐页 PNG（Word + pypdfium2）")
    ap.add_argument("docx")
    ap.add_argument("--output_dir", required=True)
    ap.add_argument("--emit_pdf", action="store_true")
    ap.add_argument("--dpi", type=int, default=110)
    ap.add_argument("--ps1", default=str(Path(__file__).with_suffix(".ps1")))
    args = ap.parse_args()

    docx = Path(args.docx).resolve()
    out_dir = Path(args.output_dir).resolve()
    if not docx.exists():
        print(f"[错误] 找不到 DOCX：{docx}")
        return 1
    out_dir.mkdir(parents=True, exist_ok=True)

    pdf = out_dir / (docx.stem + ".pdf")
    ok, log = docx_to_pdf(docx, pdf, Path(args.ps1))
    print("[Word→PDF]", "成功" if ok else "失败")
    if log:
        print(log[:1500])
    if not ok:
        return 1

    pages = pdf_to_pngs(pdf, out_dir, args.dpi)
    print(f"[PDF→PNG] 共 {len(pages)} 页 -> {out_dir}")
    for p in pages:
        print("   ", p.name)
    if not args.emit_pdf:
        # 未要求 PDF 时删除中间产物，只保留逐页 PNG
        pdf.unlink(missing_ok=True)
        print("（已删除中间 PDF，仅保留 PNG）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
