#!/bin/bash
# ─────────────────────────────────────────────────────────────
#  run_daily.sh — Called automatically every weekday at 4:30 PM
#  Scans the S&P 500 and texts you the top swing setups
# ─────────────────────────────────────────────────────────────

SCRIPT_DIR="/Users/shai/Downloads/swing-screener"
LOG_FILE="$SCRIPT_DIR/logs/screener.log"
DATE=$(date '+%Y-%m-%d %H:%M')

# Create logs folder if it doesn't exist
mkdir -p "$SCRIPT_DIR/logs"

echo "" >> "$LOG_FILE"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" >> "$LOG_FILE"
echo "  Run started: $DATE" >> "$LOG_FILE"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" >> "$LOG_FILE"

# Step 1 — Run the screener (top 20 setups)
echo "  [1/2] Running screener..." >> "$LOG_FILE"
cd "$SCRIPT_DIR" && python3 screener.py --top 20 --alert >> "$LOG_FILE" 2>&1

# Step 2 — Run adversarial debate engine on the results
echo "  [2/2] Running debate engine..." >> "$LOG_FILE"
cd "$SCRIPT_DIR" && python3 debate.py --top 20 >> "$LOG_FILE" 2>&1

echo "  Run finished: $(date '+%Y-%m-%d %H:%M')" >> "$LOG_FILE"
