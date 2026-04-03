# ─────────────────────────────────────────────────────────────
#  config.py — Fill in your credentials before running
# ─────────────────────────────────────────────────────────────
#
#  SETUP STEPS:
#  1. Go to twilio.com → sign up free (you get ~$15 credit, enough for
#     thousands of texts)
#  2. From your Twilio Console, copy your Account SID and Auth Token
#  3. Click "Get a Trial Number" to get your free Twilio phone number
#  4. Replace the placeholders below with your real values
#  5. Set YOUR_PHONE_NUMBER to your actual mobile number (with country code)
#
# ─────────────────────────────────────────────────────────────

# ── Twilio Credentials ───────────────────────────────────────
TWILIO_ACCOUNT_SID  = "YOUR_ACCOUNT_SID"        # e.g. "ACxxxxxxxxxxxxx"
TWILIO_AUTH_TOKEN   = "YOUR_AUTH_TOKEN"          # e.g. "abc123..."
TWILIO_FROM_NUMBER  = "+1XXXXXXXXXX"             # Your Twilio number
YOUR_PHONE_NUMBER   = "+1XXXXXXXXXX"             # Your personal mobile number

# ── Alert Settings ───────────────────────────────────────────
MIN_SCORE_TO_ALERT  = 2     # Only text you setups with score >= this
MAX_STOCKS_IN_TEXT  = 8     # Max stocks per text (keeps message readable)

# ── Screener Settings ────────────────────────────────────────
RSI_OVERSOLD        = 30    # RSI threshold for "oversold" (standard = 30)
RSI_NEAR_OVERSOLD   = 35    # RSI threshold for "near oversold"
VOLUME_SPIKE_MULT   = 1.5   # Volume must be this many times the 20-day avg

# ── Backtest Settings ────────────────────────────────────────
BACKTEST_HOLD_DAYS  = 10    # How many days to hold after signal fires
BACKTEST_YEARS      = 2     # How many years of history to backtest
