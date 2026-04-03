#!/bin/bash
# ─────────────────────────────────────────────────────────────
#  setup_schedule.sh — Install the daily screener cron job
#  Runs the screener every weekday at 4:30 PM (after market close)
#
#  Usage:
#    bash setup_schedule.sh          # Install the cron job
#    bash setup_schedule.sh --remove # Remove the cron job
# ─────────────────────────────────────────────────────────────

SCRIPT_DIR="/Users/shai/Downloads/swing-screener"
RUN_SCRIPT="$SCRIPT_DIR/run_daily.sh"
CRON_COMMENT="# SwingScreener"

# Make sure run_daily.sh is executable
chmod +x "$RUN_SCRIPT"

if [ "$1" == "--remove" ]; then
    echo "🗑  Removing swing screener cron job..."
    crontab -l 2>/dev/null | grep -v "$CRON_COMMENT" | crontab -
    echo "✅ Cron job removed."
    exit 0
fi

echo ""
echo "  ┌─────────────────────────────────────────────┐"
echo "  │   ⏰ Swing Screener — Schedule Setup         │"
echo "  └─────────────────────────────────────────────┘"
echo ""
echo "  This will schedule the screener to run automatically"
echo "  every weekday (Mon–Fri) at 4:30 PM local time."
echo ""
echo "  After each run, you'll get a text with that day's"
echo "  top swing trade setups."
echo ""

# Check if cron job already exists
if crontab -l 2>/dev/null | grep -q "SwingScreener"; then
    echo "  ⚠️  A swing screener cron job already exists."
    echo "  Run with --remove first to reset it."
    echo ""
    echo "  Current schedule:"
    crontab -l | grep -A1 "SwingScreener"
    exit 0
fi

# Add cron job: 4:30 PM Monday–Friday
# Format: minute hour day month weekday command
NEW_CRON="30 16 * * 1-5 $RUN_SCRIPT $CRON_COMMENT"

# Install it
(crontab -l 2>/dev/null; echo "$NEW_CRON") | crontab -

echo "  ✅ Cron job installed!"
echo ""
echo "  Schedule: Every weekday at 4:30 PM"
echo "  Script:   $RUN_SCRIPT"
echo "  Log file: $SCRIPT_DIR/logs/screener.log"
echo ""
echo "  To check your cron jobs:  crontab -l"
echo "  To remove this schedule:  bash setup_schedule.sh --remove"
echo "  To view logs:             cat $SCRIPT_DIR/logs/screener.log"
echo ""
echo "  ⚠️  Make sure your Mac is on and awake at 4:30 PM."
echo "  (Cron jobs don't run if the machine is asleep or off)"
echo ""
