# Antigravity AI Model Usage Monitor 📊🔔

A real-time Windows system tray application and notification engine for tracking AI model quota & usage across Gemini, Claude, and GPT models.

## Features
- **System Tray Icon**: Displays live usage percentage right in your taskbar system tray.
- **Threshold Toast Notifications**: Triggers native Windows notifications at **0%**, **20%**, **80%**, and **100%** quota usage thresholds.
- **Model Detection**: Automatically detects active models and quota limits from settings.
- **Flash-Free Execution**: Uses background fetchers (`usage_fetcher.py`) with `CREATE_NO_WINDOW` to prevent command prompt window flashes.

## Architecture
- `gemini_tray.py`: Main system tray loop (`pystray`), drawing engine, and threshold notification logic.
- `usage_fetcher.py`: Asynchronous CLI query runner and cache manager (`usage_cache.json`).

## Quick Start

### 1. Prerequisites
```powershell
pip install pystray pillow
```

### 2. Run Usage Monitor
```powershell
pythonw.exe gemini_tray.py
```
