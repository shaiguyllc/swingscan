"""
alerts.py — Send swing trade setups to your phone via SMS (Twilio)
"""

from datetime import datetime


def send_text_alert(results_df):
    """
    Send a text message with today's top swing trade setups.
    Requires Twilio credentials in config.py.
    """
    try:
        from twilio.rest import Client
    except ImportError:
        print("  ⚠️  Twilio not installed. Run: pip3 install twilio")
        return False

    try:
        from config import (
            TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN,
            TWILIO_FROM_NUMBER, YOUR_PHONE_NUMBER,
            MIN_SCORE_TO_ALERT, MAX_STOCKS_IN_TEXT
        )
    except ImportError:
        print("  ⚠️  config.py not found.")
        return False

    # Check if credentials are still placeholders
    if "YOUR_" in TWILIO_ACCOUNT_SID or "XXXXXXXXXX" in YOUR_PHONE_NUMBER:
        print("  ⚠️  Twilio credentials not configured in config.py")
        print("      Open config.py and fill in your Twilio details.")
        return False

    if results_df is None or results_df.empty:
        print("  📵 No setups found — no text sent.")
        return False

    # Filter to strong setups only
    strong = results_df[results_df['Score'] >= MIN_SCORE_TO_ALERT].head(MAX_STOCKS_IN_TEXT)

    if strong.empty:
        print("  📵 No high-scoring setups today — no text sent.")
        return False

    # Build the SMS message
    date_str = datetime.today().strftime('%a %m/%d')
    lines = [f"📈 Swing Setups {date_str}"]
    lines.append(f"({len(strong)} setup{'s' if len(strong) != 1 else ''} found)\n")

    for _, row in strong.iterrows():
        # Format each stock compactly for SMS
        line = (
            f"{row['Ticker']}: ${row['Price']}"
            f" | RSI {row['RSI']}"
            f" | {row['Signals']}"
            f" | Score {row['Score']}"
        )
        lines.append(line)

    lines.append("\n✅ = above 200 EMA (uptrend)")
    lines.append("Score 4+ = strongest setups")

    message_body = "\n".join(lines)

    # Send via Twilio
    try:
        client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
        message = client.messages.create(
            body=message_body,
            from_=TWILIO_FROM_NUMBER,
            to=YOUR_PHONE_NUMBER
        )
        print(f"  ✅ Text sent to {YOUR_PHONE_NUMBER} (SID: {message.sid[:20]}...)")
        return True

    except Exception as e:
        print(f"  ❌ Failed to send text: {e}")
        return False


def test_alert():
    """Send a test text to confirm Twilio is set up correctly."""
    try:
        from twilio.rest import Client
        from config import (
            TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN,
            TWILIO_FROM_NUMBER, YOUR_PHONE_NUMBER
        )

        if "YOUR_" in TWILIO_ACCOUNT_SID:
            print("❌ Please fill in your Twilio credentials in config.py first.")
            return

        client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
        client.messages.create(
            body="✅ Swing Screener test — your alerts are working!",
            from_=TWILIO_FROM_NUMBER,
            to=YOUR_PHONE_NUMBER
        )
        print(f"✅ Test text sent to {YOUR_PHONE_NUMBER}")

    except Exception as e:
        print(f"❌ Test failed: {e}")


if __name__ == "__main__":
    test_alert()
