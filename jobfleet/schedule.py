"""`jobfleet schedule` -- let the OS run the loop, instead of leaving a terminal open.

Windows Task Scheduler, launchd, or cron depending on the platform. Opt-in only:
nothing here is installed by the installer, and `--remove` takes it back out.

The kill switch still wins. A scheduled run that starts while `~/.jobfleet/STOP`
exists exits immediately without spending anything, so `jobfleet stop` is enough
to pause a schedule without touching the schedule itself.
"""
from __future__ import annotations

import os
import platform
import subprocess
import sys
from pathlib import Path

TASK = "JobFleet"


def _cmd(profile: str) -> str:
    exe = Path(sys.executable)
    launcher = exe.parent / ("jobfleet.exe" if os.name == "nt" else "jobfleet")
    base = f'"{launcher}"' if launcher.exists() else f'"{exe}" -m jobfleet.cli'
    return f"{base} run" + (f" --profile {profile}" if profile else "")


def install(hours: int = 6, profile: str = "") -> str:
    system = platform.system()
    if system == "Windows":
        return _windows(hours, profile)
    if system == "Darwin":
        return _launchd(hours, profile)
    return _cron(hours, profile)


def remove() -> str:
    system = platform.system()
    if system == "Windows":
        subprocess.run(["schtasks", "/delete", "/tn", TASK, "/f"], capture_output=True)
        return "removed the Windows scheduled task"
    if system == "Darwin":
        plist = Path.home() / "Library" / "LaunchAgents" / "com.jobfleet.run.plist"
        subprocess.run(["launchctl", "unload", str(plist)], capture_output=True)
        plist.unlink(missing_ok=True)
        return "removed the launchd agent"
    return _cron_remove()


def _windows(hours: int, profile: str) -> str:
    result = subprocess.run(
        ["schtasks", "/create", "/tn", TASK, "/tr", _cmd(profile),
         "/sc", "hourly", "/mo", str(hours), "/f"],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        return f"could not create the task: {result.stderr.strip() or result.stdout.strip()}"
    return f"scheduled every {hours}h via Task Scheduler (task name: {TASK})"


def _launchd(hours: int, profile: str) -> str:
    plist_dir = Path.home() / "Library" / "LaunchAgents"
    plist_dir.mkdir(parents=True, exist_ok=True)
    plist = plist_dir / "com.jobfleet.run.plist"
    args = "".join(f"\n      <string>{a}</string>" for a in _cmd(profile).replace('"', "").split())
    plist.write_text(
        f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.jobfleet.run</string>
  <key>ProgramArguments</key><array>{args}
  </array>
  <key>StartInterval</key><integer>{hours * 3600}</integer>
  <key>StandardOutPath</key><string>{Path.home()}/.jobfleet/schedule.log</string>
  <key>StandardErrorPath</key><string>{Path.home()}/.jobfleet/schedule.log</string>
</dict></plist>
""",
        encoding="utf-8",
    )
    subprocess.run(["launchctl", "unload", str(plist)], capture_output=True)
    result = subprocess.run(["launchctl", "load", str(plist)], capture_output=True, text=True)
    if result.returncode != 0:
        return f"wrote {plist} but launchctl load failed: {result.stderr.strip()}"
    return f"scheduled every {hours}h via launchd ({plist})"


def _crontab() -> str:
    got = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
    return got.stdout if got.returncode == 0 else ""


def _cron(hours: int, profile: str) -> str:
    lines = [ln for ln in _crontab().splitlines() if "jobfleet" not in ln]
    log = Path.home() / ".jobfleet" / "schedule.log"
    lines.append(f"0 */{hours} * * * {_cmd(profile)} >> {log} 2>&1  # jobfleet")
    result = subprocess.run(["crontab", "-"], input="\n".join(lines) + "\n",
                            capture_output=True, text=True)
    if result.returncode != 0:
        return f"could not write crontab: {result.stderr.strip()}"
    return f"scheduled every {hours}h via cron"


def _cron_remove() -> str:
    lines = [ln for ln in _crontab().splitlines() if "jobfleet" not in ln]
    subprocess.run(["crontab", "-"], input="\n".join(lines) + "\n", capture_output=True, text=True)
    return "removed the cron entry"


def status() -> str:
    system = platform.system()
    if system == "Windows":
        got = subprocess.run(["schtasks", "/query", "/tn", TASK], capture_output=True, text=True)
        return "scheduled" if got.returncode == 0 else "not scheduled"
    if system == "Darwin":
        plist = Path.home() / "Library" / "LaunchAgents" / "com.jobfleet.run.plist"
        return "scheduled" if plist.exists() else "not scheduled"
    return "scheduled" if "jobfleet" in _crontab() else "not scheduled"
