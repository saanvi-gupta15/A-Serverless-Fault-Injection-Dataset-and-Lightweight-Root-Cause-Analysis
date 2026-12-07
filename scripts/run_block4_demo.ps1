# Reproducible, bounded local simulation: up to 3 seeds x (healthy + six faults).
# No AWS resources, package installation, overwrite, or automatic cleanup.
param([int[]]$Seeds = @(11, 23, 37))
$ErrorActionPreference = 'Stop'
if ($Seeds.Count -lt 1 -or $Seeds.Count -gt 3 -or @($Seeds | Select-Object -Unique).Count -ne $Seeds.Count) {
    throw 'Supply one to three distinct integer seeds.'
}
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "Approved Python environment not found: $python"
}
Set-Location -LiteralPath $projectRoot
$env:TEMP = Join-Path $projectRoot '.tmp'
$env:TMP = $env:TEMP
$env:PYTHONDONTWRITEBYTECODE = '1'

# Batch allowance: 8 MiB DB growth + 8 MiB outputs, including small case files.
# Each workload/export/evaluation also performs its own storage preflight.
& $python -c 'from serverless_rca.storage import preflight_run; preflight_run(database_growth=8*1024*1024, output_growth=8*1024*1024)'
if ($LASTEXITCODE -ne 0) { throw 'Batch storage preflight failed before any run.' }

$caseArgs = [System.Collections.Generic.List[string]]::new()
$faults = @('throttling', 'timeout', 'cold-start-storm', 'downstream-5xx', 'iam-denial', 'poison-message')
foreach ($seed in $Seeds) {
    foreach ($scenario in @('healthy') + $faults) {
        $workloadArgs = @('-m', 'serverless_rca', 'workload', '--count', '2', '--concurrency', '1', '--seed', [string]$seed)
        if ($scenario -ne 'healthy') { $workloadArgs += @('--fault', $scenario) }
        $summaryLine = & $python @workloadArgs
        if ($LASTEXITCODE -ne 0) { throw "Workload failed: seed=$seed scenario=$scenario" }
        $summaryPath = ($summaryLine | Select-Object -Last 1) -replace '^Workload complete\. Summary: ', ''
        $caseId = (Get-Content -LiteralPath $summaryPath -Raw | ConvertFrom-Json).experiment_id
        & $python -m serverless_rca dataset --experiment-id $caseId | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Dataset export failed: $caseId" }
        $caseArgs.Add('--case-id')
        $caseArgs.Add($caseId)
        Write-Output "$seed`t$scenario`t$caseId"
    }
}
& $python -m serverless_rca evaluate @caseArgs
if ($LASTEXITCODE -ne 0) { throw 'Evaluation failed; inspect retained outputs.' }
