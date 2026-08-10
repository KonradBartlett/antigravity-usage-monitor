import time
import threading
import subprocess
import json
import os
import pystray
from pystray import MenuItem as item
from PIL import Image, ImageDraw, ImageFont
import sys

# Redirect stdout/stderr to prevent pythonw.exe from crashing due to null standard handles
_log_path = r"C:\Users\Konra\.gemini\antigravity-cli\brain\ff1ca90e-d2b4-4729-ae75-a1ea6faa4faa\gemini_tray.log"
sys.stdout = open(_log_path, "a")
sys.stderr = sys.stdout

# -----------------------------------------------------------------------------------------
# PREREQUISITES: 
# 1. pip install pystray pillow
# -----------------------------------------------------------------------------------------

AGY_SETTINGS_PATH = r"C:\Users\Konra\.gemini\antigravity-cli\settings.json"

# Model family detection: map settings model IDs to a usage group label
CLAUDE_GPT_KEYWORDS = ["claude", "gpt", "o1", "o3", "o4"]

def get_active_model_family():
    """
    Reads the agy settings.json to detect the currently selected model.
    Returns 'claude' if it's Claude/GPT, 'gemini' otherwise.
    """
    try:
        with open(AGY_SETTINGS_PATH, "r") as f:
            settings = json.load(f)
        model_id = str(settings.get("model", "")).lower()
        if any(kw in model_id for kw in CLAUDE_GPT_KEYWORDS):
            return "claude"
    except Exception:
        pass
    return "gemini"

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PYTHONW_PATH = r"C:\Python314\pythonw.exe"
FETCHER_PATH = os.path.join(SCRIPT_DIR, "usage_fetcher.py")
CACHE_PATH = os.path.join(SCRIPT_DIR, "usage_cache.json")

def fetch_all_usage():
    """
    Triggers usage_fetcher.py via pythonw.exe (no-console Python) which then
    calls agy.exe. Because pythonw.exe has no console, agy.exe cannot create
    a visible conhost window. Reads result from usage_cache.json.
    Returns a dict or None on error.
    """
    try:
        # Launch fetcher via pythonw (no-console) so agy.exe has no console to flash
        proc = subprocess.Popen(
            [PYTHONW_PATH, FETCHER_PATH],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        # Wait up to 25 seconds for it to finish
        proc.wait(timeout=25)

        # Read from cache file written by usage_fetcher.py
        with open(CACHE_PATH, "r") as f:
            data = json.load(f)

        if "error" in data:
            return None

        return data

    except Exception as e:
        print(f"fetch_all_usage error: {e}", flush=True)
        return None


def create_image(val):
    """
    Generates a 64x64 dynamic icon with a depleting circular progress bar.
    """
    if isinstance(val, str):
        text = val
        remaining = 1.0
    else:
        text = f"{val}%"
        remaining = max(0.0, min(val / 100.0, 1.0))

    render_size = 256
    image = Image.new('RGBA', (render_size, render_size), color=(0, 0, 0, 0))
    dc = ImageDraw.Draw(image)

    if remaining > 0.6:
        color = (0, 255, 150)   # Green (Healthy)
    elif remaining > 0.2:
        color = (255, 140, 0)   # Orange (Warning)
    else:
        color = (255, 50, 50)   # Red (Critical)

    bbox = [8, 8, render_size - 8, render_size - 8]
    dc.ellipse(bbox, fill=(60, 60, 60))

    if remaining >= 1.0:
        dc.ellipse(bbox, fill=color)
    elif remaining > 0 and isinstance(val, int):
        start_angle = -90
        end_angle = -90 + (360 * remaining)
        dc.pieslice(bbox, start_angle, end_angle, fill=color)

    image = image.resize((64, 64), resample=Image.Resampling.LANCZOS)
    return image


def _fmt_reset_short(iso_str):
    """Convert an ISO 8601 UTC timestamp to a short reset string like '4h27m'."""
    if not iso_str:
        return ""
    try:
        from datetime import datetime, timezone
        reset_dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        delta = reset_dt - now
        total_secs = int(delta.total_seconds())
        if total_secs <= 0:
            return "now"
        days = total_secs // 86400
        hours = (total_secs % 86400) // 3600
        mins = (total_secs % 3600) // 60
        if days > 0:
            return f"{days}d{hours}h"
        elif hours > 0:
            return f"{hours}h{mins}m"
        else:
            return f"{mins}m"
    except Exception:
        return ""


def build_title(all_usage, family):
    """Build the tray tooltip text showing the active model group first with short reset times."""
    if all_usage is None:
        return "Usage Error", "Err"

    active = all_usage[family]
    other_family = "claude" if family == "gemini" else "gemini"
    other = all_usage[other_family]

    active_label = "Claude" if family == "claude" else "Gemini"
    other_label  = "Claude" if other_family == "claude" else "Gemini"

    a5r = _fmt_reset_short(active.get("five_hour_reset", ""))
    awr = _fmt_reset_short(active.get("weekly_reset", ""))
    o5r = _fmt_reset_short(other.get("five_hour_reset", ""))
    owr = _fmt_reset_short(other.get("weekly_reset", ""))

    a5_str = f"5h:{active['five_hour']}%({a5r})" if a5r else f"5h:{active['five_hour']}%"
    aw_str = f"Wk:{active['weekly']}%({awr})" if awr else f"Wk:{active['weekly']}%"

    o5_str = f"5h:{other['five_hour']}%({o5r})" if o5r else f"5h:{other['five_hour']}%"
    ow_str = f"Wk:{other['weekly']}%({owr})" if owr else f"Wk:{other['weekly']}%"

    title = f"● {active_label}: {a5_str} | {aw_str}\n◌ {other_label}: {o5_str} | {ow_str}"

    if len(title) > 127:
        title = title[:124] + "..."

    return title, active["five_hour"]


NOTIFIED_THRESHOLDS = set()

def check_and_notify_usage(icon, all_usage, family):
    """Sends a Windows toast notification when usage reaches 0%, 20%, 80%, or 100%."""
    if not all_usage or not icon:
        return

    active_label = "Claude" if family == "claude" else "Gemini"
    active_data = all_usage.get(family, {})

    limits = [
        ("5-Hour", active_data.get("five_hour", 0)),
        ("Weekly", active_data.get("weekly", 0))
    ]

    for limit_name, val in limits:
        try:
            val_int = int(val)
        except (ValueError, TypeError):
            continue

        # Handle 0% reset notification
        zero_key = (family, limit_name, 0)
        if val_int == 0:
            if zero_key not in NOTIFIED_THRESHOLDS:
                NOTIFIED_THRESHOLDS.add(zero_key)
                msg = f"🎉 {active_label} {limit_name} usage has reset to 0%!"
                title = "Antigravity Usage Reset (0%)"
                try:
                    icon.notify(msg, title)
                except Exception as e:
                    print(f"Error sending notification: {e}")
        else:
            NOTIFIED_THRESHOLDS.discard(zero_key)

        # Handle 20%, 80%, 100% threshold notifications
        for t in [20, 80, 100]:
            state_key = (family, limit_name, t)
            if val_int >= t:
                if state_key not in NOTIFIED_THRESHOLDS:
                    NOTIFIED_THRESHOLDS.add(state_key)
                    msg = f"{active_label} {limit_name} usage has reached {val_int}%!"
                    title = f"Antigravity Usage Alert ({t}%)"
                    try:
                        icon.notify(msg, title)
                    except Exception as e:
                        print(f"Error sending notification: {e}")
            else:
                NOTIFIED_THRESHOLDS.discard(state_key)


def update_icon(icon):
    time.sleep(5)
    while True:
        all_usage = fetch_all_usage()
        family = get_active_model_family()
        title, icon_val = build_title(all_usage, family)
        icon.icon = create_image(icon_val)
        icon.title = title
        check_and_notify_usage(icon, all_usage, family)
        time.sleep(120)


def quit_app(icon, item):
    icon.stop()


def get_current_model():
    try:
        with open(AGY_SETTINGS_PATH, "r") as f:
            return json.load(f).get("model", "")
    except:
        return ""

def set_model(model_name):
    try:
        with open(AGY_SETTINGS_PATH, "r") as f:
            data = json.load(f)
        data["model"] = model_name
        with open(AGY_SETTINGS_PATH, "w") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        print(f"Error saving model: {e}")

def create_model_action(model_name):
    def action(icon, item):
        set_model(model_name)
        # Force a usage refresh
        all_usage = fetch_all_usage()
        family = get_active_model_family()
        title, icon_val = build_title(all_usage, family)
        icon.icon = create_image(icon_val)
        icon.title = title
        check_and_notify_usage(icon, all_usage, family)
    return action

def is_model_checked(model_name):
    def check(item):
        return get_current_model() == model_name
    return check

def get_dynamic_model_groups():
    """
    Returns a comprehensive list of all available model families and effort levels.
    Merges a complete catalog of known models with dynamic regex scanning of agy.exe.
    """
    # Comprehensive master catalog of all supported models
    catalog = [
        ("Gemini 3.1 Pro", [
            ("High", "Gemini 3.1 Pro (High)"),
            ("Low", "Gemini 3.1 Pro (Low)"),
        ]),
        ("Gemini 3.6 Flash", [
            ("High", "Gemini 3.6 Flash (High)"),
            ("Medium", "Gemini 3.6 Flash (Medium)"),
            ("Low", "Gemini 3.6 Flash (Low)"),
        ]),
        ("Gemini 3.5 Flash", [
            ("High", "Gemini 3.5 Flash (High)"),
            ("Medium", "Gemini 3.5 Flash (Medium)"),
            ("Low", "Gemini 3.5 Flash (Low)"),
        ]),
        ("Gemini 3.1 Flash Lite", [
            ("Default", "Gemini 3.1 Flash Lite"),
        ]),
        ("Gemini 2.5 Pro", [
            ("Default", "Gemini 2.5 Pro"),
        ]),
        ("Gemini 2.5 Flash", [
            ("Default", "Gemini 2.5 Flash"),
        ]),
        ("Claude Sonnet 4.6", [
            ("Thinking", "Claude Sonnet 4.6 (Thinking)"),
        ]),
        ("Claude 4.5 Sonnet", [
            ("Default", "Claude 4.5 Sonnet"),
        ]),
    ]

    # Convert catalog into a dict for easy merging
    groups_dict = {base: list(variants) for base, variants in catalog}

    # Also dynamically scan agy.exe to discover any brand new models added in updates
    agy_path = os.path.expandvars(r"%LOCALAPPDATA%\agy\bin\agy.exe")
    if os.path.exists(agy_path):
        try:
            with open(agy_path, "rb") as f:
                text = f.read().decode("latin1", errors="ignore")

            matches = set(re.findall(r'(?:Gemini|Claude|GPT|o1|o3|o4)[A-Za-z0-9. -]{2,30}\((?:High|Medium|Low|Thinking)\)', text))
            for m in sorted(matches):
                m = m.strip()
                if "(" in m and ")" in m:
                    base, effort = m.rsplit(" (", 1)
                    effort = effort.rstrip(")")
                    if base not in groups_dict:
                        groups_dict[base] = []
                    if (effort, m) not in groups_dict[base]:
                        groups_dict[base].append((effort, m))
        except Exception:
            pass

    return list(groups_dict.items())


def build_menu():
    """Dynamically builds the tray context menu on right-click."""
    model_groups = get_dynamic_model_groups()
    menu_items = []

    for base_name, variants in model_groups:
        if len(variants) == 1:
            label, full_name = variants[0]
            menu_items.append(
                item(base_name, create_model_action(full_name), checked=is_model_checked(full_name), radio=True)
            )
        else:
            sub_items = [
                item(label, create_model_action(full_name), checked=is_model_checked(full_name), radio=True)
                for label, full_name in variants
            ]
            menu_items.append(item(base_name, pystray.Menu(*sub_items)))

    menu_items.append(pystray.Menu.SEPARATOR)
    menu_items.append(item('Quit', quit_app))
    return menu_items


def main():
    all_usage = fetch_all_usage()
    family = get_active_model_family()
    title, icon_val = build_title(all_usage, family)

    icon_image = create_image(icon_val)

    # Pass generator function build_menu to pystray.Menu for dynamic updates on right-click
    menu = pystray.Menu(build_menu)

    icon = pystray.Icon("AGYUsage", icon_image, title, menu)
    threading.Thread(target=update_icon, args=(icon,), daemon=True).start()
    icon.run()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback
        with open(_log_path, "a") as f:
            f.write(traceback.format_exc())
