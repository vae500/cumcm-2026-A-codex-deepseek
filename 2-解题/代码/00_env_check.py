"""环境检查：确认本机已有 Python 库，不安装任何新库。

只检查模块可用性与版本，不读取任何配置文件、环境变量或密钥。
输出 UTF-8 到 2-解题/环境检查/环境检查.json 与控制台。
"""

import importlib
import json
import platform
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # 项目根目录
OUT_DIR = ROOT / "2-解题" / "环境检查"
# 可选命令行参数作为输出文件名后缀，便于分别记录多个解释器
SUFFIX = sys.argv[1] if len(sys.argv) > 1 else ""
OUT_PATH = OUT_DIR / f"环境检查{SUFFIX}.json"

# 科学计算、表格、文档、PDF、Word COM 相关模块
MODULES = [
    "numpy",
    "scipy",
    "pandas",
    "openpyxl",
    "xlrd",
    "lxml",
    "docx",
    "PIL",
    "pypdf",
    "PyPDF2",
    "pdf2image",
    "fitz",           # PyMuPDF
    "pdfplumber",
    "win32com",
    "win32com.client",
    "pythoncom",
    "matplotlib",
    "sympy",
    "sklearn",
    "statsmodels",
    "cv2",
    "pdfminer",
    "openpyxl.utils",
]

results = {}
for name in MODULES:
    try:
        mod = importlib.import_module(name)
        version = getattr(mod, "__version__", None)
        if version is None:
            # 部分包版本在子模块
            for attr in ("VERSION", "version"):
                if hasattr(mod, attr):
                    version = str(getattr(mod, attr))
                    break
        results[name] = {"available": True, "version": version}
    except Exception as exc:  # noqa: BLE001
        results[name] = {"available": False, "error": f"{type(exc).__name__}: {exc}"}

report = {
    "interpreter": sys.executable,
    "python_version": sys.version,
    "platform": platform.platform(),
    "machine": platform.machine(),
    "prefix": sys.prefix,
    "modules": results,
}

OUT_DIR.mkdir(parents=True, exist_ok=True)
OUT_PATH.write_text(
    json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)

print(json.dumps(report, ensure_ascii=False, indent=2))
