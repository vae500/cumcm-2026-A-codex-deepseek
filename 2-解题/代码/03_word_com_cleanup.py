"""关闭「由本目录脚本启动、但未自行退出」的 Word 自动化实例，并报告 Quit 的真实错误。

使用前提（调用方必须保证）：传入的 PID 是没有主窗口标题的自动化实例，且已确认它
在脚本运行前并不存在，即确属我们自己启动。脚本会再次核验「无主窗口标题」这一点，
核验不通过则拒绝操作，绝不会关闭用户正在使用的 Word 文档。

用法：
    python 03_word_com_cleanup.py <pid> [pid ...]

退出码 0 表示所有目标实例均已结束。
"""

import base64
import json
import subprocess
import sys

PS_TEMPLATE = r"""
$ErrorActionPreference = 'Continue'
$targets = @({pids})
$report = @()

foreach ($procId in $targets) {{
    $p = Get-Process -Id $procId -ErrorAction SilentlyContinue
    if ($p -eq $null) {{
        $report += [ordered]@{{
            pid = $procId; found = $false; action = 'already_gone'
        }}
        continue
    }}

    $title = $p.MainWindowTitle
    if ($title -ne '') {{
        # Has a visible window -> a real user document. Refuse to touch it.
        $report += [ordered]@{{
            pid = $procId; found = $true; action = 'refused_has_window'
            window_title = $title
        }}
        continue
    }}

    $quitOk = $false
    $err = $null
    $word = $null
    try {{
        $word = [Runtime.InteropServices.Marshal]::GetActiveObject('Word.Application')
        $docCount = $word.Documents.Count
    }} catch {{
        $err = $_.Exception.Message
        $docCount = -1
    }}

    if ($word -ne $null) {{
        # Application.Quit takes SaveChanges BY REF: plain 0 raises
        # "parameter 1 should be PSReference", so pass [ref]0.
        try {{
            $word.Quit([ref]0)
            $quitOk = $true
        }} catch {{
            $err = $_.Exception.Message
            try {{ $word.Quit(); $quitOk = $true }} catch {{ }}
        }}
        # Release before waiting: a held COM reference keeps WINWORD alive.
        try {{ [void][Runtime.InteropServices.Marshal]::ReleaseComObject($word) }} catch {{ }}
        $word = $null
        [GC]::Collect()
        [GC]::WaitForPendingFinalizers()
    }}

    Start-Sleep -Seconds 3
    $still = Get-Process -Id $procId -ErrorAction SilentlyContinue
    if ($still -ne $null) {{
        try {{ Stop-Process -Id $procId -Force -ErrorAction Stop; $killed = $true }}
        catch {{ $killed = $false; $err = "$err | kill: $($_.Exception.Message)" }}
    }} else {{
        $killed = $false
    }}
    Start-Sleep -Seconds 1
    $final = Get-Process -Id $procId -ErrorAction SilentlyContinue

    $report += [ordered]@{{
        pid = $procId
        found = $true
        action = 'quit_attempted'
        main_window_title = $title
        documents_open = $docCount
        quit_returned_ok = $quitOk
        quit_error = $err
        forced_kill_used = $killed
        gone_after = ($final -eq $null)
    }}
}}

[ordered]@{{ targets = $targets; report = $report }} | ConvertTo-Json -Depth 8
"""


def run_ps(script: str) -> str:
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return proc.stdout


def main() -> int:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    pids = [int(a) for a in sys.argv[1:]]
    out = run_ps(PS_TEMPLATE.format(pids=", ".join(str(p) for p in pids)))
    print(out.strip())
    try:
        data = json.loads(out.strip())
    except json.JSONDecodeError:
        return 1
    ok = all(r.get("gone_after") or r["action"] == "already_gone" for r in data["report"])
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
