# Wild Horse daily, run from a Windows computer. Use this if the download does not work from GitHub's servers.
# It fetches the prices with dukascopy-node, builds today's plays, and pushes the result so the web page updates.
# Run it from the repository folder:  powershell -ExecutionPolicy Bypass -File scripts\run_daily.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
New-Item -ItemType Directory -Force -Path data | Out-Null
$from = (Get-Date).ToUniversalTime().AddDays(-420).ToString("yyyy-MM-dd")
$to = (Get-Date).ToUniversalTime().AddDays(1).ToString("yyyy-MM-dd")
$markets = [ordered]@{ US500 = "usa500idxusd"; NAS100 = "usatechidxusd"; US30 = "usa30idxusd" }
Push-Location data
foreach ($name in $markets.Keys) {
  foreach ($side in "bid", "ask") {
    npx --yes dukascopy-node@1.52.0 -i $markets[$name] -from $from -to $to -t m15 -p $side -v -f csv -dir . -fn "${name}_M15_$side" -ch -r 3
  }
}
Pop-Location
python scripts\fetch_yield.py
python -m wildhorse_daily.run --data data
git add README.md TODAY.md docs today.json history tables log
git diff --cached --quiet
if ($LASTEXITCODE -ne 0) {
  git commit -m "Wild Horse plays, built on this computer"
  git push
}
