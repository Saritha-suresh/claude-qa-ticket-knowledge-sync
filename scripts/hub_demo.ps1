# Local, offline demo of the QA Knowledge Hub (synthetic fixtures, local Confluence sandbox).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$data = "demo-output\hub-demo"
if (Test-Path $data) { Remove-Item -Recurse -Force $data }
Write-Host "== 1. Preview (writes nothing) =="
python -m qa_hub preview --jira-json fixtures\jira\jira-before.json --data-dir $data
Write-Host "== 2. Publish without approval (refused) =="
python -m qa_hub publish --jira-json fixtures\jira\jira-before.json --data-dir $data
Write-Host "== 3. Approved publish =="
python -m qa_hub publish --jira-json fixtures\jira\jira-before.json --data-dir $data --approve
Write-Host "== 4. Rerun: unchanged =="
python -m qa_hub publish --jira-json fixtures\jira\jira-before.json --data-dir $data --approve
Write-Host "== 5. One ticket's verification changed: same card updated =="
python -m qa_hub publish --jira-json fixtures\jira\jira-after.json --data-dir $data --approve
Write-Host "== 6. History (read from SQLite) and static dashboard =="
python -m qa_hub history --data-dir $data
python -m qa_hub dashboard --data-dir $data --once "$data\dashboard.html"
Write-Host "Live dashboard: python -m qa_hub dashboard --data-dir $data  ->  http://127.0.0.1:8765/"
