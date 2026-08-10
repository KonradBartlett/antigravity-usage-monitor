"""
usage_fetcher.py - Helper that runs agy.exe -p /usage silently and writes
the result to usage_cache.json. Called by gemini_tray.py via pythonw.exe
to avoid spawning agy.exe as a subprocess of a pythonw process (which causes
conhost.exe to briefly flash on screen even with CREATE_NO_WINDOW).

By running this as pythonw.exe -> usage_fetcher.py -> agy.exe, the conhost
is spawned by a pythonw.exe process which has no console, and Windows will
not display a console window for the child.
"""
import subprocess
import json
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
AGY_PATH = os.path.expandvars(r"%LOCALAPPDATA%\agy\bin\agy.exe")
CACHE_PATH = os.path.join(SCRIPT_DIR, "usage_cache.json")

def main():
    try:
        DETACHED_PROCESS = 0x00000008
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW | subprocess.STARTF_USESTDHANDLES
        startupinfo.wShowWindow = 0  # SW_HIDE

        result = subprocess.run(
            [AGY_PATH, "-p", "/usage"],
            capture_output=True,
            text=True,
            timeout=20,
            startupinfo=startupinfo,
            stdin=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW | DETACHED_PROCESS
        )

        usage = {
            "gemini": {"five_hour": 100, "weekly": 100, "five_hour_reset": "", "weekly_reset": ""},
            "claude":  {"five_hour": 100, "weekly": 100, "five_hour_reset": "", "weekly_reset": ""},
        }

        for line in result.stdout.splitlines():
            parts = line.split('\t')
            if len(parts) < 3:
                continue
            group_raw = parts[0].strip()
            limit_type = parts[1].strip()
            pct_str = parts[2].replace('%', '').strip()
            reset_at = parts[3].strip() if len(parts) >= 4 else ""
            if not pct_str.isdigit():
                continue
            pct = int(pct_str)

            if "Gemini" in group_raw:
                bucket = "gemini"
            elif "Claude" in group_raw or "GPT" in group_raw:
                bucket = "claude"
            else:
                continue

            if "Five Hour" in limit_type:
                usage[bucket]["five_hour"] = pct
                usage[bucket]["five_hour_reset"] = reset_at
            elif "Weekly" in limit_type:
                usage[bucket]["weekly"] = pct
                usage[bucket]["weekly_reset"] = reset_at

        with open(CACHE_PATH, "w") as f:
            json.dump(usage, f)

    except Exception as e:
        # Write error to cache so tray can display it
        try:
            with open(CACHE_PATH, "w") as f:
                json.dump({"error": str(e)}, f)
        except Exception:
            pass

if __name__ == "__main__":
    main()
