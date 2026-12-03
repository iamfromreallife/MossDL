"""Verify the frozen portable engine in a throwaway folder, including settings and real transfer."""
from __future__ import annotations
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from verify_packaged_engine import LineRpc, serve_fixture, verify_transfer

def main() -> None:
    root = Path(sys.argv[1]).resolve()
    # Copy the engine, helpers and plugins; no need to duplicate the large WebView2 runtime.
    with tempfile.TemporaryDirectory(prefix="mossdl-portable-test-") as scratch:
        portable = Path(scratch) / "folder with spaces"
        portable.mkdir()
        shutil.copytree(root / "resources", portable / "resources")
        shutil.copytree(root / "_up_" / "plugins", portable / "plugins")
        (portable / "portable.flag").write_text("MossDL", encoding="ascii")
        (portable / "settings.json").write_text("{}", encoding="ascii")
        env = dict(os.environ)
        env["TRANSFER_PLUGIN_DIRS"] = str(portable / "plugins")
        env["TRANSFER_CORE_PATH"] = str(portable / "resources/transfer-core/transfer-core.exe")
        env["ARCHIVE_WORKER_PATH"] = str(portable / "resources/archive-worker/archive-worker.exe")
        exe = portable / "resources/transfer-engine/transfer-engine.exe"
        served = portable / "fixture"
        served.mkdir()
        server, url, digest = serve_fixture(served)
        try:
            rpc = LineRpc([str(exe), str(portable)], env, portable, "portable")
            try:
                snapshot = rpc.call("ui_snapshot", timeout=60)
                assert snapshot.get("tasks") == [], snapshot
                destination = portable / "downloads"
                rpc.call("set_download_directory", {"directory": str(destination)})
                verify_transfer(rpc, url, digest, destination)
                settings = json.loads((portable / "settings.json").read_text(encoding="utf-8-sig"))
                assert settings["download_directory"] == "downloads", settings
                assert (portable / "downloads.sqlite3").is_file()
                assert (portable / "runtime/temp").is_dir()
            finally:
                rpc.close()
        finally:
            server.shutdown()
            server.server_close()
        # Verify paths are recalculated after relocation.
        moved = Path(scratch) / "moved folder"
        portable.rename(moved)
        env["TRANSFER_PLUGIN_DIRS"] = str(moved / "plugins")
        env["TRANSFER_CORE_PATH"] = str(moved / "resources/transfer-core/transfer-core.exe")
        env["ARCHIVE_WORKER_PATH"] = str(moved / "resources/archive-worker/archive-worker.exe")
        rpc = LineRpc([str(moved / "resources/transfer-engine/transfer-engine.exe"), str(moved)], env, moved, "moved")
        try:
            result = rpc.call("get_download_directory", timeout=60)
            # Windows may return an equivalent canonical path instead of the
            # spelling supplied by tempfile (e.g. short 8.3 profile aliases).
            expected = moved / "downloads"
            actual = Path(result["path"])
            assert result.get("valid") and actual.is_dir() and expected.is_dir(), result
            assert actual.samefile(expected), (
                f"Relocated download directory mismatch: actual={actual!s}, "
                f"expected={expected!s}, canonical actual={actual.resolve()!s}, "
                f"canonical expected={expected.resolve()!s}"
            )
            assert not portable.exists(), "Engine recreated the old portable folder"
            assert json.loads((moved / "settings.json").read_text(encoding="utf-8-sig"))["download_directory"] == "downloads"
            print(f"Relocated directory verified: {actual.resolve()}")
        finally:
            rpc.close()
    print("Portable frozen-engine, local transfer, JSON settings and relocated default download folder verified")

if __name__ == "__main__":
    main()
