#!/usr/bin/env python3
"""
Simple CLI timer that combines 20-20-20 eye breaks with hourly posture breaks.

Default schedule:
 - Micro break every 20 minutes for 20 seconds (look far, blink, relax focus).
 - Long break after 50 minutes for 10 minutes (stand, walk, stretch).

Reminder channels can be combined:
 - console: print reminders and countdowns in the terminal
 - sound: play short beeps
 - toast: show a non-blocking Windows toast notification
 - popup: show a blocking Windows message box

Settings can live in a JSON file (default: eye_break_timer.json next to this
script, or --config PATH). Command-line flags override the file, e.g.:
  {"focus": 45, "long_break": 5, "micro_every": 20, "micro_len": 20,
   "sound": true, "toast": true, "popup": false, "console": true}
"""

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path

try:
    import winsound  # Windows beep
except ImportError:  # pragma: no cover - unlikely off Windows
    winsound = None


@dataclass(frozen=True)
class ReminderConfig:
    sound: bool
    popup: bool
    toast: bool
    console: bool


STARTUP_FILE_NAME = "EyeBreakTimer.cmd"
LINUX_SERVICE_NAME = "eye-break-timer.service"
# Toasts from an unregistered app ID are silently dropped; borrow PowerShell's registered one.
TOAST_APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
DEFAULT_CONFIG_PATH = Path(__file__).resolve().with_name("eye_break_timer.json")
CONFIG_KEYS = ("focus", "long_break", "micro_every", "micro_len", "sound", "popup", "toast", "console")


def is_windows() -> bool:
    return sys.platform.startswith("win")


def is_linux() -> bool:
    return sys.platform.startswith("linux")


def windows_startup_file_path() -> Path:
    """Return the current user's Windows Startup file path for this timer."""
    appdata = os.environ.get("APPDATA")
    if not appdata:
        raise RuntimeError("Cannot locate %APPDATA% for Startup folder.")

    startup_dir = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    return startup_dir / STARTUP_FILE_NAME


def linux_service_file_path() -> Path:
    """Return the Linux user-level systemd service file path."""
    return Path.home() / ".config" / "systemd" / "user" / LINUX_SERVICE_NAME


def resolve_pythonw() -> str:
    """Prefer pythonw.exe so the timer can run without a visible terminal."""
    exe_path = Path(sys.executable)
    if exe_path.name.lower() == "python.exe":
        candidate = exe_path.with_name("pythonw.exe")
        if candidate.exists():
            return str(candidate)
    return str(exe_path)


def resolve_python() -> str:
    """Return the active Python executable path."""
    return str(Path(sys.executable).resolve())


def run_systemctl_user(*args: str) -> None:
    """Run systemctl --user with consistent error handling."""
    try:
        subprocess.run(
            ["systemctl", "--user", *args],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("systemctl is not available on this Linux system.") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "").strip()
        if not detail:
            detail = f"exit code {exc.returncode}"
        raise RuntimeError(f"systemctl --user {' '.join(args)} failed: {detail}") from exc


def install_windows_startup_task(config_args: list[str]) -> Path:
    """Create a Startup .cmd file so the timer starts automatically after login."""
    startup_path = windows_startup_file_path()
    startup_path.parent.mkdir(parents=True, exist_ok=True)

    script_path = Path(__file__).resolve()
    python_exe = resolve_pythonw()
    command = f'"{python_exe}" "{script_path}"' + "".join(f' "{arg}"' for arg in config_args)

    content = "\n".join(
        [
            "@echo off",
            "REM Auto-started by EyeBreakTimer.",
            command,
            "",
        ]
    )
    startup_path.write_text(content, encoding="utf-8")
    return startup_path


def remove_windows_startup_task() -> Path:
    """Remove the Startup .cmd file if it exists."""
    startup_path = windows_startup_file_path()
    if startup_path.exists():
        startup_path.unlink()
    return startup_path


def install_linux_startup_task(config_args: list[str]) -> Path:
    """Install and enable a user-level systemd service on Linux."""
    service_path = linux_service_file_path()
    service_path.parent.mkdir(parents=True, exist_ok=True)

    script_path = Path(__file__).resolve()
    python_exe = resolve_python()
    args = [python_exe, str(script_path), *config_args]
    exec_start = " ".join(shlex.quote(part) for part in args)

    content = "\n".join(
        [
            "[Unit]",
            "Description=Eye break timer (CLI)",
            "After=default.target",
            "",
            "[Service]",
            "Type=simple",
            f"ExecStart={exec_start}",
            "Restart=always",
            "RestartSec=5",
            "",
            "[Install]",
            "WantedBy=default.target",
            "",
        ]
    )
    service_path.write_text(content, encoding="utf-8")
    run_systemctl_user("daemon-reload")
    run_systemctl_user("enable", "--now", LINUX_SERVICE_NAME)
    return service_path


def remove_linux_startup_task() -> Path:
    """Disable and remove the Linux user-level systemd service."""
    service_path = linux_service_file_path()
    try:
        run_systemctl_user("disable", "--now", LINUX_SERVICE_NAME)
    except RuntimeError:
        pass
    if service_path.exists():
        service_path.unlink()
    try:
        run_systemctl_user("daemon-reload")
    except RuntimeError:
        pass
    return service_path


def install_startup_task(config_args: list[str]) -> Path:
    if is_windows():
        return install_windows_startup_task(config_args)
    if is_linux():
        return install_linux_startup_task(config_args)
    raise RuntimeError("Startup installation is supported only on Windows and Linux.")


def remove_startup_task() -> Path:
    if is_windows():
        return remove_windows_startup_task()
    if is_linux():
        return remove_linux_startup_task()
    raise RuntimeError("Startup removal is supported only on Windows and Linux.")


def beep(sound_on: bool, urgent: bool = False) -> None:
    """Play a short notification sound if enabled."""
    if not sound_on:
        return

    if winsound:
        pattern = [(880, 180), (660, 180)]
        if urgent:
            pattern = [(1046, 220), (880, 220), (1046, 220)]
        for frequency, duration in pattern:
            winsound.Beep(frequency, duration)
        return

    marker = "(ding! ding! ding!)" if urgent else "(ding!)"
    print(marker)


def console_notice(title: str, message: str, enabled: bool) -> None:
    """Print reminder text in the terminal when enabled."""
    if not enabled:
        return
    print(f"\n[{title}] {message}")


def popup(title: str, message: str, enabled: bool) -> None:
    """Show a blocking Windows message box when enabled."""
    if not enabled or not is_windows():
        return

    try:
        import ctypes

        info_icon = 0x00000040
        set_foreground = 0x00010000
        topmost = 0x00040000
        flags = info_icon | set_foreground | topmost
        ctypes.windll.user32.MessageBoxW(0, message, title, flags)
    except Exception:
        print(f"[Popup wanted but failed] {title}: {message}")


def toast(title: str, message: str, enabled: bool) -> None:
    """Show a non-blocking Windows toast notification when enabled."""
    if not enabled or not is_windows():
        return

    escaped_title = title.replace("'", "''")
    escaped_message = message.replace("'", "''")
    script = f"""
    [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
    [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null
    $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
    $xml.LoadXml("<toast><visual><binding template='ToastGeneric'><text>{escaped_title}</text><text>{escaped_message}</text></binding></visual></toast>")
    $toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
    $notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{TOAST_APP_ID}')
    $notifier.Show($toast)
    """

    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except Exception:
        print(f"[Toast wanted but failed] {title}: {message}")


def notify(title: str, message: str, reminder: ReminderConfig, urgent: bool = False) -> None:
    """Send a reminder through the configured channels."""
    console_notice(title, message, reminder.console)
    beep(reminder.sound, urgent=urgent)
    toast(title, message, reminder.toast)
    popup(title, message, reminder.popup)


def normalize_reminder_for_platform(reminder: ReminderConfig) -> ReminderConfig:
    """Disable unsupported channels on non-Windows platforms."""
    if is_windows():
        return reminder

    if reminder.toast:
        print("Toast notifications are Windows-only; disabling toast on this platform.")
    if reminder.popup:
        print("Popup notifications are Windows-only; disabling popup on this platform.")
    return replace(reminder, toast=False, popup=False)


def countdown(label: str, seconds: int, reminder: ReminderConfig) -> None:
    """Display a countdown for the break and signal start/end."""
    print(f"\n{label} - {seconds}s")
    for remaining in range(seconds, 0, -1):
        if reminder.console:
            print(f"  Remaining: {remaining:>3}s", end="\r", flush=True)
        time.sleep(1)
    if reminder.console:
        print(" " * 24, end="\r", flush=True)
        print(f"{label} done.\n")
    beep(reminder.sound)


def run_timer(
    focus_minutes: int,
    long_break_minutes: int,
    micro_every_minutes: int,
    micro_seconds: int,
    reminder: ReminderConfig,
) -> None:
    cycle = 1
    focus_seconds = focus_minutes * 60
    long_break_seconds = long_break_minutes * 60
    micro_every_seconds = micro_every_minutes * 60

    print(
        f"Starting eye & posture timer: focus {focus_minutes}m, "
        f"micro break every {micro_every_minutes}m for {micro_seconds}s, "
        f"long break {long_break_minutes}m.\n"
        f"Channels: console={reminder.console}, sound={reminder.sound}, "
        f"toast={reminder.toast}, popup={reminder.popup}\n"
        "Press Ctrl+C to stop.\n"
    )

    while True:
        focus_start = time.time()
        next_micro = focus_start + micro_every_seconds
        print(f"Cycle {cycle}: focus block {focus_minutes} minutes.")

        while True:
            now = time.time()
            elapsed = now - focus_start
            remaining_focus = int(max(0, focus_seconds - elapsed))
            remaining_micro = int(max(0, next_micro - now))

            if reminder.console:
                print(
                    f"Focus remaining: {remaining_focus:>4}s | "
                    f"Next micro in: {remaining_micro:>4}s",
                    end="\r",
                    flush=True,
                )

            # A micro break due at/after the end of focus is covered by the long break.
            if now >= next_micro and next_micro < focus_start + focus_seconds:
                if reminder.console:
                    print(" " * 60, end="\r", flush=True)
                notify(
                    "Micro break",
                    f"Look far away, blink, and relax your focus for {micro_seconds} seconds.",
                    reminder,
                )
                countdown(
                    "Micro break - look far away / blink",
                    micro_seconds,
                    reminder,
                )
                next_micro += micro_every_seconds

            if elapsed >= focus_seconds:
                if reminder.console:
                    print(" " * 60, end="\r", flush=True)
                break

            time.sleep(1)

        notify(
            "Long break",
            "Stand up, walk around, and stretch for your long break.",
            reminder,
            urgent=True,
        )
        countdown(
            "Long break - stand, walk, stretch",
            long_break_seconds,
            reminder,
        )
        cycle += 1


def apply_config(parser: argparse.ArgumentParser, path: Path) -> None:
    """Use values from a JSON config file as argparse defaults."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        parser.error(f"Cannot read config {path}: {exc}")
    if not isinstance(data, dict):
        parser.error(f"Config {path} must be a JSON object.")
    for key, value in data.items():
        if key not in CONFIG_KEYS or type(value) is not type(parser.get_default(key)):
            parser.error(
                f"Invalid config entry {key!r}: {value!r} in {path}. "
                f"Allowed keys: {', '.join(CONFIG_KEYS)}."
            )
    parser.set_defaults(**data)


def parse_args() -> argparse.Namespace:
    default_toast = is_windows()
    startup_help = (
        "Install this timer into Windows Startup for the current user. "
        "It will auto-run after login without requiring a terminal."
    )
    if is_linux():
        startup_help = (
            "Install this timer as a Linux user-level systemd service and "
            "enable auto-start for your user session."
        )

    parser = argparse.ArgumentParser(
        description=(
            "Eye and posture break timer. Reminder channels are composable; "
            "popup is blocking, while toast/sound/console are non-blocking."
        )
    )
    parser.add_argument(
        "--focus",
        type=int,
        default=50,
        help="Focus block length in minutes (default: 50).",
    )
    parser.add_argument(
        "--long-break",
        type=int,
        default=10,
        help="Long break length in minutes (default: 10).",
    )
    parser.add_argument(
        "--micro-every",
        type=int,
        default=20,
        help="Micro break interval in minutes (default: 20).",
    )
    parser.add_argument(
        "--micro-len",
        type=int,
        default=20,
        help="Micro break length in seconds (default: 20).",
    )
    parser.add_argument(
        "--sound",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=(
            "Play reminder beeps. Non-blocking and can be combined with popup, "
            "toast, or console output. Default: on."
        ),
    )
    parser.add_argument(
        "--popup",
        action=argparse.BooleanOptionalAction,
        default=False,
        help=(
            "Show a Windows message box reminder. Blocking: the timer waits "
            "until the popup is dismissed. Default: off."
        ),
    )
    parser.add_argument(
        "--toast",
        action=argparse.BooleanOptionalAction,
        default=default_toast,
        help=(
            "Show a Windows toast notification. Non-blocking and can be combined "
            f"with sound or console reminders. Default: {'on' if default_toast else 'off'}."
        ),
    )
    parser.add_argument(
        "--console",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=(
            "Print reminder messages and countdowns in the terminal. "
            "Non-blocking. Default: on."
        ),
    )
    parser.add_argument(
        "--config",
        type=Path,
        help=f"JSON settings file; command-line flags override it (default: {DEFAULT_CONFIG_PATH}).",
    )
    parser.add_argument(
        "--install-startup",
        action="store_true",
        help=startup_help,
    )
    parser.add_argument(
        "--remove-startup",
        action="store_true",
        help="Remove the timer's startup entry (Windows Startup or Linux user service).",
    )
    args = parser.parse_args()
    if args.config or DEFAULT_CONFIG_PATH.exists():
        apply_config(parser, args.config or DEFAULT_CONFIG_PATH)
        args = parser.parse_args()

    for name in ("focus", "long_break", "micro_every", "micro_len"):
        if getattr(args, name) < 1:
            parser.error(f"--{name.replace('_', '-')} must be at least 1 (got {getattr(args, name)}).")

    if args.install_startup and args.remove_startup:
        parser.error("Use only one of --install-startup or --remove-startup.")

    if args.install_startup or args.remove_startup:
        return args

    if not any((args.sound, args.popup, args.toast, args.console)):
        parser.error(
            "At least one reminder channel must be enabled. "
            "Use one of --sound, --popup, --toast, or --console."
        )

    return args


def main() -> None:
    args = parse_args()

    if args.install_startup:
        # Forward --config only when given; otherwise the default file is optional at login.
        config_args = ["--config", str(args.config.resolve())] if args.config else []
        path = install_startup_task(config_args)
        print(f"Startup entry installed: {path}")
        return

    if args.remove_startup:
        path = remove_startup_task()
        print(f"Startup entry removed (if present): {path}")
        return

    reminder = ReminderConfig(
        sound=args.sound,
        popup=args.popup,
        toast=args.toast,
        console=args.console,
    )
    reminder = normalize_reminder_for_platform(reminder)
    run_timer(
        focus_minutes=args.focus,
        long_break_minutes=args.long_break,
        micro_every_minutes=args.micro_every,
        micro_seconds=args.micro_len,
        reminder=reminder,
    )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nTimer stopped. Good job taking breaks!")
