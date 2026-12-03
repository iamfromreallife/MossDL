$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
Set-Location (Split-Path $PSScriptRoot -Parent)
$env:MOSSDL_BUILD_PORTABLE = "1"
Remove-Item Env:MOSSDL_UPDATER_PUBKEY, Env:MOSSDL_UPDATE_URL -ErrorAction SilentlyContinue
npm ci
npm ci --prefix browser_extension
npm run build --prefix browser_extension
python -m pip install -r requirements.txt
python -m pip install pyinstaller yt-dlp patchright curl_cffi==0.16.2
npm run build
python scripts/build_engine.py
cargo build --manifest-path src-tauri/Cargo.toml --release --features custom-protocol --bin transfer-manager
$root = Join-Path (Get-Location) "portable-output"
if (Test-Path $root) { Remove-Item -Recurse -Force $root }
New-Item -ItemType Directory -Path $root | Out-Null
Copy-Item src-tauri/target/release/transfer-manager.exe (Join-Path $root "MossDL.exe")
Copy-Item src-tauri/resources (Join-Path $root "resources") -Recurse
New-Item -ItemType Directory (Join-Path $root "_up_") | Out-Null
Copy-Item engine, plugins, browser_extension, scripts (Join-Path $root "_up_") -Recurse
# Only ship runtime resources; omit node_modules and development files.
Remove-Item (Join-Path $root "_up_/browser_extension/node_modules") -Recurse -Force -ErrorAction SilentlyContinue
Set-Content (Join-Path $root "portable.flag") "MossDL portable" -Encoding ascii
Set-Content (Join-Path $root "settings.json") "{}" -Encoding ascii
Copy-Item LICENSE, THIRD_PARTY_NOTICES.md, PORTABLE.md $root
# Bundle the x64 Fixed Version runtime directly from Microsoft's public catalog.
if ($env:MOSSDL_FIXED_WEBVIEW2_DIR) {
  if (-not (Test-Path (Join-Path $env:MOSSDL_FIXED_WEBVIEW2_DIR "msedgewebview2.exe"))) { throw "Invalid fixed WebView2 runtime folder" }
  Copy-Item $env:MOSSDL_FIXED_WEBVIEW2_DIR (Join-Path $root "WebView2") -Recurse
} else {
  $catalog = Invoke-RestMethod "https://developer.microsoft.com/microsoft-edge/api/webview2"
  $latest = $catalog | Sort-Object { [version]$_.version } -Descending | Select-Object -First 1
  $url = ($latest.builds | Where-Object architecture -eq x64 | Select-Object -First 1).url
  if (-not $url -or ([Uri]$url).Scheme -ne "https" -or ([Uri]$url).Host -notlike "*.delivery.mp.microsoft.com") { throw "Unexpected Microsoft WebView2 download URL" }
  $work = Join-Path (Get-Location) ".build/webview2"
  if (Test-Path $work) { Remove-Item -Recurse -Force $work }
  New-Item -ItemType Directory -Force $work | Out-Null
  $cab = Join-Path $work "runtime.cab"
  curl.exe -fL --retry 3 $url -o $cab
  $expanded = Join-Path $work "expanded"
  New-Item -ItemType Directory $expanded | Out-Null
  expand.exe $cab "-F:*" $expanded
  $runtime = Get-ChildItem $expanded -Recurse -Filter msedgewebview2.exe | Select-Object -First 1
  if (-not $runtime) { throw "WebView2 runtime executable missing" }
  $signature = Get-AuthenticodeSignature $runtime.FullName
  if ($signature.Status -ne "Valid" -or $signature.SignerCertificate.Subject -notmatch "Microsoft") { throw "WebView2 executable failed signature validation" }
  Copy-Item $runtime.Directory.FullName (Join-Path $root "WebView2") -Recurse
}
if (-not (Test-Path (Join-Path $root "WebView2/msedgewebview2.exe"))) { throw "Missing bundled WebView2 runtime" }
python scripts/verify_portable.py $root
# The smoke tests use a copied, isolated folder; the distributed settings remain fresh.
foreach ($name in @("MossDL.exe","resources/transfer-engine/transfer-engine.exe","resources/transfer-core/transfer-core.exe","resources/archive-worker/archive-worker.exe","resources/native-host/mossdl-native-host.exe","_up_/plugins","settings.json")) {
  if (-not (Test-Path (Join-Path $root $name))) { throw "Missing $name" }
}
$zip = Join-Path (Get-Location) "MossDL-Portable-x64.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
# ZipFile includes dot-prefixed resources and does not rely on shell wildcard rules.
python -c "import shutil,sys; shutil.make_archive(sys.argv[1], 'zip', sys.argv[2])" (Join-Path (Get-Location) "MossDL-Portable-x64") $root
Write-Host "Built $zip"
