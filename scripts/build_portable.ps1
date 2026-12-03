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
# Optional fixed-version WebView2 runtime, supplied as an already extracted folder.
if ($env:MOSSDL_FIXED_WEBVIEW2_DIR) {
  if (-not (Test-Path (Join-Path $env:MOSSDL_FIXED_WEBVIEW2_DIR "msedgewebview2.exe"))) { throw "Invalid fixed WebView2 runtime folder" }
  Copy-Item $env:MOSSDL_FIXED_WEBVIEW2_DIR (Join-Path $root "WebView2") -Recurse
}
foreach ($name in @("MossDL.exe","resources/transfer-engine/transfer-engine.exe","resources/transfer-core/transfer-core.exe","resources/archive-worker/archive-worker.exe","resources/native-host/mossdl-native-host.exe","_up_/plugins","settings.json")) {
  if (-not (Test-Path (Join-Path $root $name))) { throw "Missing $name" }
}
$zip = Join-Path (Get-Location) "MossDL-Portable-x64.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path "$root/*" -DestinationPath $zip -CompressionLevel Optimal
Write-Host "Built $zip"
