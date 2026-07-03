#!/bin/bash
# P3: Setup daily 08:00 IST scan via macOS launchd.
# Run once: bash india/scripts/setup_autoloop.sh

set -e

PLIST_NAME="com.vcp-trading.india-daily-scan"
PLIST_PATH="$HOME/Library/LaunchAgents/${PLIST_NAME}.plist"
SCRIPT_PATH="/Users/shashank/VCP_Trading/india/scripts/daily_scan_runner.py"
LOG_DIR="/Users/shashank/VCP_Trading/india/logs"
PYTHON_PATH="$(which python3)"

mkdir -p "$LOG_DIR"

cat > "$PLIST_PATH" << EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>${PLIST_NAME}</string>

    <key>ProgramArguments</key>
    <array>
        <string>${PYTHON_PATH}</string>
        <string>${SCRIPT_PATH}</string>
    </array>

    <key>EnvironmentVariables</key>
    <dict>
        <key>ACCOUNT_SIZE</key>
        <string>500000</string>
        <key>RISK_PCT</key>
        <string>2.0</string>
    </dict>

    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key>
        <integer>2</integer>
        <key>Minute</key>
        <integer>30</integer>
    </dict>

    <key>StandardOutPath</key>
    <string>${LOG_DIR}/launchd_stdout.log</string>

    <key>StandardErrorPath</key>
    <string>${LOG_DIR}/launchd_stderr.log</string>

    <key>RunAtLoad</key>
    <false/>

    <key>WorkingDirectory</key>
    <string>/Users/shashank/VCP_Trading/india</string>
</dict>
</plist>
EOF

echo "Plist written: $PLIST_PATH"
echo "Note: StartCalendarInterval set to 02:30 UTC = 08:00 IST"
echo ""

# Unload if already loaded
launchctl unload "$PLIST_PATH" 2>/dev/null || true

# Load
launchctl load "$PLIST_PATH"
echo "Loaded: $PLIST_NAME"
echo ""

# Verify
if launchctl list | grep -q "$PLIST_NAME"; then
    echo "Status: ACTIVE"
    echo "Will run daily at 08:00 IST (02:30 UTC)."
else
    echo "Status: NOT FOUND — check plist syntax"
    exit 1
fi

echo ""
echo "To run manually now:"
echo "  python3 $SCRIPT_PATH"
echo ""
echo "To unload:"
echo "  launchctl unload $PLIST_PATH"
echo ""
echo "To change account size or risk, edit ACCOUNT_SIZE/RISK_PCT in:"
echo "  $PLIST_PATH"
echo "  Then: launchctl unload $PLIST_PATH && launchctl load $PLIST_PATH"
