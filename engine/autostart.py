from __future__ import annotations

import os
import hashlib
import json
import subprocess
import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "TransferManagerClipboardWatcher"
APP_VALUE_NAME = "TransferManager"


def _portable_task(enabled: bool | None, value_name: str) -> dict[str, object]:
    root = Path(os.environ["MOSSDL_PORTABLE_ROOT"]).resolve()
    exe = root / "MossDL.exe"
    suffix = hashlib.sha256(str(root).casefold().encode("utf-8")).hexdigest()[:16]
    name = f"MossDL-Portable-{value_name}-{suffix}"
    env = dict(os.environ, MOSSDL_TASK_NAME=name, MOSSDL_TASK_EXE=str(exe),
               MOSSDL_TASK_ROOT=str(root), MOSSDL_TASK_MODE="query" if enabled is None else "enable" if enabled else "disable")
    # Use the current interactive user, no admin elevation and no Run registry key.
    script = r"""
$ErrorActionPreference = 'Stop'
$name = $env:MOSSDL_TASK_NAME
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
if ($env:MOSSDL_TASK_MODE -eq 'enable') {
    $action = New-ScheduledTaskAction -Execute $env:MOSSDL_TASK_EXE -WorkingDirectory $env:MOSSDL_TASK_ROOT
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
} elseif ($env:MOSSDL_TASK_MODE -eq 'disable') {
    if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $name -Confirm:$false
    }
}
$task = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
@{enabled=($null -ne $task -and $task.State -ne 'Disabled'); supported=$true; command=$env:MOSSDL_TASK_EXE; task_name=$name} | ConvertTo-Json -Compress
"""
    # PowerShell and Task Scheduler need the actual Windows profile environment.
    # Run without loading a profile. No child is launched until explicitly enabled.
    ps = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    try:
        proc = subprocess.run([str(ps), "-NoProfile", "-NonInteractive", "-Command", script],
                              env=env, capture_output=True, text=True, timeout=30,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if proc.returncode:
            return {"enabled": False, "supported": True, "error": proc.stderr.strip(), "task_name": name}
        return json.loads(proc.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return {"enabled": False, "supported": True, "error": str(exc), "task_name": name}


def set_user_autostart(enabled: bool, *, command: str | None = None, data_dir: str | Path | None = None,
                       value_name: str = VALUE_NAME) -> dict[str, object]:
    """Register only the current user startup value, never a machine-wide entry."""
    if os.name != "nt":
        return {"enabled": False, "supported": False, "reason": "windows_only"}
    if os.environ.get("MOSSDL_PORTABLE_ROOT"):
        return _portable_task(enabled, value_name)
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as key:
        if enabled:
            if not command:
                root = str(Path(data_dir or Path.cwd()).resolve())
                command = f'"{sys.executable}" -m engine.service "{root}"'
            winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, value_name)
            except FileNotFoundError:
                pass
        try:
            current = winreg.QueryValueEx(key, value_name)[0]
        except FileNotFoundError:
            current = None
    return {"enabled": bool(current), "supported": True, "command": current}


def get_user_autostart(value_name: str = VALUE_NAME) -> dict[str, object]:
    if os.name != "nt":
        return {"enabled": False, "supported": False, "command": None}
    if os.environ.get("MOSSDL_PORTABLE_ROOT"):
        return _portable_task(None, value_name)
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_QUERY_VALUE) as key:
            command = winreg.QueryValueEx(key, value_name)[0]
    except FileNotFoundError:
        command = None
    return {"enabled": bool(command), "supported": True, "command": command}
