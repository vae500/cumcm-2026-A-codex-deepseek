# Read-only full-text extraction of a legacy .doc file via Word COM.
#
# Safety rules (do not change):
#   * A NEW Word.Application instance is created here. This script never calls
#     GetActiveObject, so it never attaches to a user-owned Word instance.
#   * WINWORD process IDs are snapshotted before and after. The instance is
#     Quit() only when a NEW pid appeared, i.e. only when this script actually
#     spawned one. If no new pid appeared (COM attached to a pre-existing user
#     instance), Quit() is NOT called, so the user's Word is never closed.
#   * The document is opened ReadOnly, without adding to recent files, and is
#     closed with wdDoNotSaveChanges. Nothing on disk is written by Word.
#   * Macros are disabled (msoAutomationSecurityForceDisable).
#
# This file is intentionally pure ASCII; non-ASCII paths are passed in as
# arguments so that no script-encoding assumptions are needed.

# The block between the BEGIN-PARAMS / END-PARAMS sentinels declares the inputs
# so this file can also be run directly:
#   powershell -NoProfile -File 02_extract_doc.ps1 -DocPath <in> -OutPath <out> -MetaPath <meta>
# The Python driver (02_extract_doc.py) replaces that block with plain
# assignments and feeds the whole script through -EncodedCommand instead, which
# keeps working regardless of the machine's script-file execution policy.

# BEGIN-PARAMS
param(
    [Parameter(Mandatory = $true)][string]$DocPath,
    [Parameter(Mandatory = $true)][string]$OutPath,
    [Parameter(Mandatory = $true)][string]$MetaPath
)
# END-PARAMS

$ErrorActionPreference = 'Stop'

function Get-WordPids {
    return @(Get-Process -Name WINWORD -ErrorAction SilentlyContinue |
             Select-Object -ExpandProperty Id)
}

function Write-Utf8NoBom {
    param([string]$Path, [string]$Content)
    $enc = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $Content, $enc)
}

# Word control characters -> plain text:
#   CR (0x0D)        -> LF        VT (0x0B) line break -> LF
#   BEL (0x07) cell end -> TAB    (keeps table cells on one line)
function ConvertFrom-WordText {
    param([string]$Text)
    if ($null -eq $Text) { return '' }
    $s = $Text -replace "`r`n", "`n"
    $s = $s -replace "`r", "`n"
    $s = $s -replace "`v", "`n"
    $s = $s -replace "`a", "`t"
    return $s
}

$before = Get-WordPids

$word = $null
$doc = $null
$text = $null
$tables = @()
$err = $null
$protectedViewUsed = $false
$quitDone = $false

try {
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0
    try { $word.AutomationSecurity = 3 } catch { }   # msoAutomationSecurityForceDisable

    # Open(FileName, ConfirmConversions, ReadOnly, AddToRecentFiles)
    $doc = $word.Documents.Open($DocPath, $false, $true, $false)

    # If Word forced Protected View, take the document out of it (read-only).
    try {
        if ($word.ProtectedViewWindows.Count -gt 0) {
            $protectedViewUsed = $true
            for ($i = $word.ProtectedViewWindows.Count; $i -ge 1; $i--) {
                $pv = $word.ProtectedViewWindows.Item($i)
                $doc = $pv.Edit()
                $pv.Close()
            }
        }
    } catch {
        # Leave $doc as-is; Protected View state is recorded in the meta file.
    }

    $text = $doc.Content.Text

    $tblCount = $doc.Tables.Count
    for ($i = 1; $i -le $tblCount; $i++) {
        $t = $doc.Tables.Item($i)
        $rows = @()
        for ($r = 1; $r -le $t.Rows.Count; $r++) {
            $cells = @()
            for ($c = 1; $c -le $t.Columns.Count; $c++) {
                try { $cells += (ConvertFrom-WordText ([string]$t.Cell($r, $c).Range.Text)) }
                catch { $cells += '' }
            }
            $rows += , $cells
        }
        $tables += , $rows
    }
} catch {
    $err = $_.Exception.Message
} finally {
    if ($doc -ne $null) {
        try {
            $doc.Close(0)   # wdDoNotSaveChanges
            [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($doc)
        } catch { }
    }
}

$after = Get-WordPids
$newPids = @($after | Where-Object { $before -notcontains $_ })

$quitErrors = @()
if ($word -ne $null) {
    if ($newPids.Count -gt 0) {
        # This script spawned the instance -> safe to quit it.
        # Word's Application.Quit takes SaveChanges as a BY-REF parameter, so
        # late-bound COM in PowerShell needs [ref]; passing a plain 0 raises
        # "parameter 1 should be PSReference". Retry: Word can also transiently
        # reject calls (RPC_E_CALL_REJECTED) while busy.
        for ($attempt = 1; $attempt -le 3; $attempt++) {
            try {
                $word.Quit([ref]0)   # wdDoNotSaveChanges
                $quitDone = $true
                break
            } catch {
                $quitErrors += ("attempt {0} [ref]: {1}" -f $attempt, $_.Exception.Message)
            }
            try {
                $word.Quit()         # DisplayAlerts=0, no open documents
                $quitDone = $true
                break
            } catch {
                $quitErrors += ("attempt {0} no-arg: {1}" -f $attempt, $_.Exception.Message)
                Start-Sleep -Milliseconds 800
            }
        }
    }
    # else: attached to a pre-existing user instance -> never quit.
    #
    # Release our reference before waiting: a held COM reference keeps the
    # WINWORD process alive even after Quit() has returned successfully.
    try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) } catch { }
    $word = $null
}
[GC]::Collect()
[GC]::WaitForPendingFinalizers()

# Word's shutdown is asynchronous: the process can outlive a successful Quit()
# by several seconds. Poll before declaring any instance still running, so the
# reported value is accurate rather than a premature alarm.
$stillRunning = @($newPids)
for ($wait = 1; $wait -le 20; $wait++) {
    $alive = @()
    foreach ($procId in $stillRunning) {
        if (Get-Process -Id $procId -ErrorAction SilentlyContinue) { $alive += $procId }
    }
    $stillRunning = @($alive)
    if ($stillRunning.Count -eq 0) { break }
    Start-Sleep -Seconds 1
}

$norm = ConvertFrom-WordText $text

if ($OutPath) {
    Write-Utf8NoBom -Path $OutPath -Content $norm
}

$meta = [ordered]@{
    source_doc            = $DocPath
    output_txt            = $OutPath
    word_pids_before      = @($before)
    word_pids_after       = @($after)
    new_word_pids         = @($newPids)
    quit_our_own_instance = $quitDone
    quit_errors           = @($quitErrors)
    word_pids_still_running = @($stillRunning)
    protected_view_used   = $protectedViewUsed
    char_count            = $norm.Length
    line_count            = ($norm -split "`n").Count
    table_count           = @($tables).Count
    tables                = $tables
    error                 = $err
    read_only             = $true
    saved_by_word         = $false
}

Write-Utf8NoBom -Path $MetaPath -Content ($meta | ConvertTo-Json -Depth 8)

Write-Output ("OK err={0} chars={1} tables={2} newpids={3} quit={4} still={5}" -f `
    $err, $norm.Length, @($tables).Count, ($newPids -join ','), $quitDone,
    ($stillRunning -join ','))
