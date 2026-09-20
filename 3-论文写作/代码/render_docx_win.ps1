# Export a DOCX to PDF using Word COM, in a read-only, isolated way.
#
# Safety rules (do not change):
#   * This script creates its OWN Word.Application instance. It never calls
#     GetActiveObject, so it never attaches to a user-owned Word instance.
#   * WINWORD process IDs are snapshotted before and after. Quit() is called
#     only when a NEW pid appeared, i.e. only for the instance this script
#     spawned. The user's Word is never closed.
#   * The document is opened ReadOnly, not added to recent files, and closed
#     with wdDoNotSaveChanges. Word does not write to the source file.
#   * Macros are disabled (msoAutomationSecurityForceDisable).
#
# Pure ASCII on purpose: non-ASCII paths are passed in as arguments, so no
# script-encoding assumptions are needed.

# BEGIN-PARAMS
param(
    [Parameter(Mandatory = $true)][string]$DocPath,
    [Parameter(Mandatory = $true)][string]$PdfPath
)
# END-PARAMS

$ErrorActionPreference = 'Stop'

function Get-WordPids {
    return @(Get-Process -Name WINWORD -ErrorAction SilentlyContinue |
             Select-Object -ExpandProperty Id)
}

$before = Get-WordPids
$word = $null
$doc = $null
$err = $null
$quitDone = $false
$newPids = @()

try {
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0
    try { $word.AutomationSecurity = 3 } catch { }

    # Open(FileName, ConfirmConversions, ReadOnly, AddToRecentFiles)
    $doc = $word.Documents.Open($DocPath, $false, $true, $false)

    # wdExportFormatPDF = 17
    try {
        $doc.ExportAsFixedFormat($PdfPath, 17)
    } catch {
        # Fallback: SaveAs2 with explicit by-ref format argument
        $doc.SaveAs([ref]$PdfPath, [ref]17)
    }
} catch {
    $err = $_.Exception.Message
} finally {
    if ($doc -ne $null) {
        try {
            $doc.Close(0)
            [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($doc)
        } catch { }
    }
}

$after = Get-WordPids
$newPids = @($after | Where-Object { $before -notcontains $_ })

if ($word -ne $null) {
    if ($newPids.Count -gt 0) {
        # We spawned this instance -> safe to quit it.
        # Word's Application.Quit takes SaveChanges BY REF, hence [ref]0.
        for ($attempt = 1; $attempt -le 3; $attempt++) {
            try { $word.Quit([ref]0); $quitDone = $true; break } catch { }
            try { $word.Quit(); $quitDone = $true; break } catch { }
            Start-Sleep -Milliseconds 800
        }
    }
    try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) } catch { }
    $word = $null
}
[GC]::Collect()
[GC]::WaitForPendingFinalizers()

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

Write-Output ("OK err={0} pdf_exists={1} newpids={2} quit={3} still={4}" -f `
    $err, (Test-Path $PdfPath), ($newPids -join ','), $quitDone, ($stillRunning -join ','))
