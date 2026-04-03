#!/usr/bin/env python3
"""
Swing Trading Stock Screener
Scans the S&P 500 for high-probability swing trade setups every evening.

Signals detected:
  - RSI Bounce    : RSI dipped below 30 (oversold) and is now recovering
  - RSI Recovery  : RSI near oversold (<35) and rising
  - MACD Cross    : MACD line just crossed above signal line (momentum shift)
  - Volume Spike  : Today's volume is 1.5x the 20-day average
  - Golden Cross  : 50 EMA just crossed above 200 EMA (rare but powerful)

Usage:
  python screener.py              # Scan full S&P 500
  python screener.py --top 20    # Show only top 20 results
  python screener.py --ticker AAPL MSFT TSLA  # Scan specific tickers only
"""

import sys
import argparse
import warnings
import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

warnings.filterwarnings('ignore')


# ─────────────────────────────────────────────
#  DATA FETCHING
# ─────────────────────────────────────────────

def get_sp500_tickers():
    """Pull the current S&P 500 ticker list from Wikipedia."""
    try:
        url = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
        tables = pd.read_html(url)
        tickers = tables[0]['Symbol'].tolist()
        # yfinance uses hyphens, Wikipedia uses dots (e.g. BRK.B -> BRK-B)
        tickers = [t.replace('.', '-') for t in tickers]
        return tickers
    except Exception as e:
        print(f"  Error fetching S&P 500 list: {e}")
        return []


def download_data(ticker, days=365):
    """Download historical OHLCV data for a ticker."""
    end = datetime.today()
    start = end - timedelta(days=days)
    df = yf.download(ticker, start=start, end=end, progress=False, auto_adjust=True)
    return df


# ─────────────────────────────────────────────
#  INDICATORS
# ─────────────────────────────────────────────

def calc_rsi(close, period=14):
    """Relative Strength Index — measures overbought/oversold conditions."""
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(com=period - 1, min_periods=period).mean()
    avg_loss = loss.ewm(com=period - 1, min_periods=period).mean()
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def calc_macd(close, fast=12, slow=26, signal=9):
    """MACD — measures momentum direction changes."""
    ema_fast = close.ewm(span=fast).mean()
    ema_slow = close.ewm(span=slow).mean()
    macd = ema_fast - ema_slow
    signal_line = macd.ewm(span=signal).mean()
    return macd, signal_line


# ─────────────────────────────────────────────
#  SIGNAL DETECTION
# ─────────────────────────────────────────────

def analyze_stock(ticker):
    """
    Download data for a stock, calculate indicators,
    and check for swing trade signals.
    Returns a result dict if signals found, else None.
    """
    df = download_data(ticker)

    # Need enough data for 200 EMA to be meaningful
    if df.empty or len(df) < 60:
        return None

    close = df['Close'].squeeze()
    volume = df['Volume'].squeeze()

    # Calculate all indicators
    df['RSI'] = calc_rsi(close)
    df['EMA50'] = close.ewm(span=50).mean()
    df['EMA200'] = close.ewm(span=200).mean()
    df['MACD'], df['MACDSignal'] = calc_macd(close)
    df['VolAvg20'] = volume.rolling(20).mean()

    latest = df.iloc[-1]
    prev = df.iloc[-2]

    signals = []
    score = 0

    # ── Signal 1: RSI Oversold Bounce ──────────────────────────────
    # RSI dropped below 30 within the last 5 days, now recovering
    rsi_5d = df['RSI'].iloc[-5:]
    rsi_now = float(latest['RSI'])
    rsi_prev = float(prev['RSI'])

    if rsi_5d.min() < 30 and rsi_now > rsi_prev and rsi_now > 30:
        signals.append('RSI Bounce')
        score += 3
    elif rsi_5d.min() < 35 and rsi_now > rsi_prev:
        signals.append('RSI Recovery')
        score += 1

    # ── Signal 2: Uptrend filter (price above 200 EMA) ─────────────
    above_200 = float(latest['Close']) > float(latest['EMA200'])
    if above_200:
        score += 1  # not shown as a signal but boosts score

    # ── Signal 3: MACD Bullish Crossover ───────────────────────────
    # MACD crossed above signal line today
    macd_cross = (
        float(prev['MACD']) < float(prev['MACDSignal']) and
        float(latest['MACD']) > float(latest['MACDSignal'])
    )
    if macd_cross:
        signals.append('MACD Cross')
        score += 2

    # ── Signal 4: Volume Spike ──────────────────────────────────────
    # Today's volume is 1.5x the 20-day average (institutional interest)
    vol_spike = float(latest['Volume']) > float(latest['VolAvg20']) * 1.5
    if vol_spike:
        signals.append('Vol Spike')
        score += 1

    # ── Signal 5: Golden Cross ──────────────────────────────────────
    # 50 EMA just crossed above 200 EMA (rare long-term bullish signal)
    golden_cross = (
        float(prev['EMA50']) < float(prev['EMA200']) and
        float(latest['EMA50']) > float(latest['EMA200'])
    )
    if golden_cross:
        signals.append('Golden Cross')
        score += 3

    # Only return stocks that have at least one signal
    if not signals:
        return None

    # Calculate % from 52-week high/low
    high_52w = float(close.tail(252).max())
    low_52w = float(close.tail(252).min())
    price = float(latest['Close'])
    pct_from_high = round((price - high_52w) / high_52w * 100, 1)
    pct_from_low = round((price - low_52w) / low_52w * 100, 1)

    return {
        'Ticker':       ticker,
        'Price':        round(price, 2),
        'RSI':          round(rsi_now, 1),
        'Above 200EMA': '✅' if above_200 else '❌',
        '% from High':  f"{pct_from_high}%",
        '% from Low':   f"+{pct_from_low}%",
        'Signals':      ', '.join(signals),
        'Score':        score,
    }


# ─────────────────────────────────────────────
#  SCREENER RUNNER
# ─────────────────────────────────────────────

def run_screener(tickers, top_n=None):
    results = []
    errors = 0
    total = len(tickers)

    for i, ticker in enumerate(tickers):
        try:
            print(f"  Scanning {ticker:<6}  ({i+1}/{total})", end='\r')
            result = analyze_stock(ticker)
            if result:
                results.append(result)
        except Exception:
            errors += 1
            continue

    print(f"  {'':60}", end='\r')  # clear progress line

    if not results:
        return pd.DataFrame()

    df = pd.DataFrame(results).sort_values('Score', ascending=False)

    if top_n:
        df = df.head(top_n)

    return df


def print_results(df):
    if df.empty:
        print("\n  No setups found today. The market may be in a strong trend with")
        print("  few oversold or turning stocks. Try again tomorrow.\n")
        return

    print(f"\n{'='*80}")
    print(f"  {'TICKER':<8} {'PRICE':>8} {'RSI':>5} {'200EMA':>7} "
          f"{'FROM HIGH':>10} {'FROM LOW':>9} {'SCORE':>6}  SIGNALS")
    print(f"  {'-'*76}")

    for _, row in df.iterrows():
        print(
            f"  {row['Ticker']:<8} "
            f"${row['Price']:>7}  "
            f"{row['RSI']:>5}  "
            f"{row['Above 200EMA']:>6}  "
            f"{row['% from High']:>9}  "
            f"{row['% from Low']:>8}  "
            f"{row['Score']:>5}  "
            f"{row['Signals']}"
        )

    print(f"{'='*80}\n")


def print_guide():
    print("  📖 Signal Guide:")
    print("  ─────────────────────────────────────────────────────────")
    print("  RSI Bounce   ⭐⭐⭐  RSI hit oversold (<30) and is recovering")
    print("  RSI Recovery ⭐      RSI near oversold (<35) and rising")
    print("  MACD Cross   ⭐⭐    Momentum just turned bullish")
    print("  Vol Spike    ⭐      Unusual volume (1.5x 20-day average)")
    print("  Golden Cross ⭐⭐⭐  50 EMA crossed above 200 EMA")
    print()
    print("  Score = total signal strength. 4+ is a strong setup.")
    print("  Above 200EMA ✅ = stock is in a long-term uptrend (safer entries)")
    print("  % from High  = how far below the 52-week high (deeper = more room)")
    print("  % from Low   = how far above the 52-week low (higher = more momentum)")
    print()


# ─────────────────────────────────────────────
#  ENTRY POINT
# ─────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description='Swing Trading Stock Screener')
    parser.add_argument('--top', type=int, default=None,
                        help='Show only top N results (e.g. --top 20)')
    parser.add_argument('--ticker', nargs='+', default=None,
                        help='Scan specific tickers only (e.g. --ticker AAPL TSLA)')
    parser.add_argument('--alert', action='store_true',
                        help='Send results to your phone via SMS after scanning')
    args = parser.parse_args()

    print()
    print("  ┌─────────────────────────────────────────┐")
    print("  │   📈 Swing Trading Screener — S&P 500   │")
    print(f"  │   {datetime.today().strftime('%B %d, %Y'):^39}│")
    print("  └─────────────────────────────────────────┘")
    print()

    # Determine which tickers to scan
    if args.ticker:
        tickers = [t.upper() for t in args.ticker]
        print(f"  🎯 Scanning {len(tickers)} specified ticker(s)...\n")
    else:
        print("  📥 Fetching S&P 500 ticker list from Wikipedia...")
        tickers = get_sp500_tickers()
        if not tickers:
            print("  ❌ Could not fetch tickers. Check your internet connection.")
            sys.exit(1)
        print(f"  ✅ {len(tickers)} tickers loaded\n")
        print("  ⏳ Scanning all stocks (this takes ~3-5 minutes)...\n")

    # Run the scan
    results = run_screener(tickers, top_n=args.top)

    count = len(results)
    print(f"  ✅ Scan complete — {count} setup{'s' if count != 1 else ''} found\n")

    # Print results table
    print_results(results)

    # Save to CSV
    if not results.empty:
        filename = f"setups_{datetime.today().strftime('%Y-%m-%d')}.csv"
        results.to_csv(f"/Users/shai/Downloads/swing-screener/{filename}", index=False)
        print(f"  💾 Results saved to {filename}\n")

    # Send SMS alert if --alert flag was passed
    if args.alert:
        print("  📱 Sending text alert...")
        from alerts import send_text_alert
        send_text_alert(results)
        print()

    # Print the guide
    print_guide()


if __name__ == "__main__":
    main()
