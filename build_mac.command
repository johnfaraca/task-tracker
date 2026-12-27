#!/bin/bash
# Optional: build a frozen application locally on your Mac.
set -eu
BASE="$(cd "$(dirname "$0")" && pwd -P)"
PYTHON="/Library/Frameworks/Python.framework/Versions/3.14/bin/python3.14"
if [ "$(uname -s)" != "Darwin" ]; then echo "Run this on macOS."; exit 1; fi
if [ ! -x "$PYTHON" ]; then echo "Install Python 3.14 from python.org first."; exit 1; fi
"$PYTHON" -c 'import tkinter' || { echo "Tkinter is unavailable in the official Python."; exit 1; }
BUILD="$(mktemp -d "$BASE/TaskTracker-build.XXXXXX")"
echo "Building in: $BUILD"
"$PYTHON" -m venv "$BUILD/venv"
"$BUILD/venv/bin/python" -m pip install 'pyinstaller==6.22.3'
cd "$BUILD"
"$BUILD/venv/bin/python" -m PyInstaller --onedir --windowed --icon "$BASE/TaskTracker.icns" --name "Task Tracker" --osx-bundle-identifier org.tasktracker.desktop --distpath "$BUILD/dist" --workpath "$BUILD/work" --specpath "$BUILD" "$BASE/app.py"
APP="$BUILD/dist/Task Tracker.app"
test -d "$APP"
echo "Built: $APP"
open -R "$APP"
echo "Drag the resulting Task Tracker.app to Applications. Your existing data folder is unchanged."
