"""调用 02_extract_doc.ps1，以只读方式提取旧版 .doc 全文。

为什么走 PowerShell / Word COM：
  * 本机两个 Python 解释器都没有 pywin32（win32com / pythoncom），无法直接用
    Python 驱动 Word COM；Word 本身已安装在
    C:/Program Files/Microsoft Office/Root/Office16/WINWORD.EXE。
  * PowerShell 的 New-Object -ComObject 使用 Windows 自带 COM 支持，
    不需要安装任何新库。

安全约束（脚本只做这些事）：
  * 由脚本自己 New-Object 新建 Word 实例，从不使用 GetActiveObject 附加到
    用户已打开的 Word。
  * 前后各取一次 WINWORD 进程 ID；只有出现「新进程」时才 Quit，
    即只关闭自己新建的实例，绝不影响用户已有文档。
  * 文档以只读方式打开，不加入最近使用列表，关闭时 wdDoNotSaveChanges，
    Word 不回写任何文件；宏被禁用。
  * 不读写任何密钥、不修改注册表或全局设置。

调用方式：把 .ps1 中 BEGIN-PARAMS/END-PARAMS 之间的 param 块替换为普通赋值，
整体经 -EncodedCommand（UTF-16LE base64）送入 powershell。这样不依赖
脚本文件执行策略，也不使用 -ExecutionPolicy 覆盖系统安全设置。
"""

import base64
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOC_PATH = ROOT / "1-赛题" / "CUMCM2026Problems" / "format2026.doc"
PS1 = ROOT / "2-解题" / "代码" / "02_extract_doc.ps1"
OUT_DIR = ROOT / "2-解题" / "资料"
OUT_TXT = OUT_DIR / "论文格式原文.txt"
OUT_META = OUT_DIR / "论文格式_提取元信息.json"
OUT_LOG = OUT_DIR / "论文格式_提取运行日志.txt"

BEGIN = "# BEGIN-PARAMS"
END = "# END-PARAMS"


def ps_single_quote(value: str) -> str:
    """PowerShell 单引号字符串字面量（单引号自身用两个单引号转义）。"""
    return "'" + value.replace("'", "''") + "'"


def build_script() -> str:
    raw = PS1.read_text(encoding="utf-8")
    if BEGIN not in raw or END not in raw:
        sys.exit(f"脚本缺少 {BEGIN} / {END} 标记: {PS1}")
    head, rest = raw.split(BEGIN, 1)
    _, tail = rest.split(END, 1)
    assignments = "\n".join(
        [
            f"$DocPath = {ps_single_quote(str(DOC_PATH))}",
            f"$OutPath = {ps_single_quote(str(OUT_TXT))}",
            f"$MetaPath = {ps_single_quote(str(OUT_META))}",
        ]
    )
    return head + assignments + "\n" + tail


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    for path in (DOC_PATH, PS1):
        if not path.exists():
            sys.exit(f"缺少输入文件: {path}")

    script = build_script()
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")

    cmd = [
        "powershell",
        "-NoProfile",
        "-NonInteractive",
        "-EncodedCommand",
        encoded,
    ]

    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )

    log_lines = [
        f"exit_code={proc.returncode}",
        f"source_doc={DOC_PATH}",
        "--- stdout ---",
        proc.stdout.strip(),
        "--- stderr ---",
        proc.stderr.strip(),
    ]
    OUT_LOG.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    print("\n".join(log_lines))

    if OUT_META.exists():
        meta = json.loads(OUT_META.read_text(encoding="utf-8-sig"))
        print(
            "meta: chars={0} tables={1} word_pids_before={2} new_word_pids={3} "
            "quit_own_instance={4} error={5}".format(
                meta.get("char_count"),
                meta.get("table_count"),
                meta.get("word_pids_before"),
                meta.get("new_word_pids"),
                meta.get("quit_our_own_instance"),
                meta.get("error"),
            )
        )
    print(f"txt={OUT_TXT} exists={OUT_TXT.exists()}")
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
