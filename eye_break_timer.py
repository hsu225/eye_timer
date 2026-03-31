#!/usr/bin/env python3
"""
Simple CLI timer that combines 20-20-20 eye breaks with hourly posture breaks.

Default schedule:
 - Micro break every 20 minutes for 20 seconds (look far, blink, relax focus).
 - Long break after 50 minutes for 10 minutes (stand, walk, stretch).

Adjust timings with CLI flags. Example for a 60/10 cycle:
    python eye_break_timer.py --focus 60 --long-break 10
"""

import argparse
import time
from typing import Optional

try:
    import winsound  # Windows beep
except ImportError:  # pragma: no cover - unlikely off Windows
    winsound = None


def beep(sound_on: bool) -> None:
    """Play a short notification sound if enabled."""
    if not sound_on:
        return
    if winsound:
        winsound.Beep(880, 180)
        winsound.Beep(660, 180)
    else:
        print("(ding!)")


def popup(title: str, message: str, enabled: bool) -> None:
    """Show a Windows message box when enabled."""
    if not enabled:
        return
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(0, message, title, 0x00000040)
    except Exception:
        # Fallback: at least print to console.
        print(f"[Popup wanted but failed] {title}: {message}")


def countdown(label: str, seconds: int, sound_on: bool) -> None:
    """Display a countdown for the break and signal start/end."""
    beep(sound_on)
    print(f"\n{label} — {seconds}s")
    for remaining in range(seconds, 0, -1):
        print(f"  Remaining: {remaining:>3}s", end="\r", flush=True)
        time.sleep(1)
    print(" " * 24, end="\r", flush=True)
    print(f"{label} done.\n")
    beep(sound_on)


def run_timer(
    focus_minutes: int,
    long_break_minutes: int,
    micro_every_minutes: int,
    micro_seconds: int,
    sound_on: bool,
    popup_on: bool,
) -> None:
    cycle = 1
    focus_seconds = focus_minutes * 60
    long_break_seconds = long_break_minutes * 60
    micro_every_seconds = micro_every_minutes * 60

    print(
        f"Starting eye & posture timer: focus {focus_minutes}m, "
        f"micro break every {micro_every_minutes}m for {micro_seconds}s, "
        f"long break {long_break_minutes}m.\n"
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

            # Live status line for the current cycle.
            print(
                f"Focus remaining: {remaining_focus:>4}s | "
                f"Next micro in: {remaining_micro:>4}s",
                end="\r",
                flush=True,
            )

            if now >= next_micro:
                # Clear status line before popup/countdown output.
                print(" " * 60, end="\r", flush=True)
                popup(
                    "Micro break",
                    "抬頭遠望 20 秒，放鬆眼睛並眨眼補水。",
                    popup_on,
                )
                countdown(
                    "Micro break — look far away / blink",
                    micro_seconds,
                    sound_on,
                )
                next_micro += micro_every_seconds

            if elapsed >= focus_seconds:
                print(" " * 60, end="\r", flush=True)
                break

            time.sleep(1)

        popup(
            "Long break",
            "起身走動、伸展 5–10 分鐘，放鬆肩頸與眼睛。",
            popup_on,
        )
        countdown(
            "Long break — stand, walk, stretch",
            long_break_seconds,
            sound_on,
        )
        cycle += 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Eye and posture break timer (20-20-20 + 50/10 or 60/10)."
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
        "--no-sound",
        action="store_true",
        help="Disable beep notifications.",
    )
    parser.add_argument(
        "--no-popup",
        action="store_true",
        help="不要彈出 Windows 訊息框提醒（預設會顯示）。",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    run_timer(
        focus_minutes=args.focus,
        long_break_minutes=args.long_break,
        micro_every_minutes=args.micro_every,
        micro_seconds=args.micro_len,
        sound_on=not args.no_sound,
        popup_on=not args.no_popup,
    )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nTimer stopped. Good job taking breaks!")
