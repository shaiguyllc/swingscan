#!/usr/bin/env python3
"""
backtest.py — Test how well the RSI Bounce signal performed historically.

How it works:
  1. Downloads 2 years of daily data for a set of stocks
  2. Scans each day in history for RSI Bounce signals
  3. Simulates buying at the close on signal day
  4. Simulates selling at the close after HOLD_DAYS
  5. Reports win rate, avg return, best/worst trades

Usage:
  python3 backtest.py                         # Backtest 30 large-cap stocks
  python3 backtest.py --hold 5                # Hold 5 days instead of 10
  python3 backtest.py --ticker AAPL MSFT TSLA # Backtest specific stocks
  python3 backtest.py --years 3               # Use 3 years of history
"""

import argparse
import warnings
import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

warnings.filterwarnings('ignore')

# Default watchlist — 30 well-known large caps for a quick backtest
DEFAULT_TICKERS = [
    'AAPL', 'MSFT', 'NVDA', 'AMZN', 'GOOG', 'META', 'TSLA', 'JPM',
    'V', 'UNH', 'XOM', 'JNJ', 'WMT', 'MA', 'PG', 'HD', 'CVX', 'MRK',
    'ABBV', 'BAC', 'KO', 'PEP', 'COST', 'AVGO', 'TMO', 'ORCL', 'CRM',
    'ACN', 'MCD', 'NFLX'
]


# ── Indicators ──────────────────────────────────────────────────────────────

def calc_rsi(close, period=14):
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(com=period - 1, min_periods=period).mean()
    avg_loss = loss.ewm(com=period - 1, min_periods=period).mean()
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def calc_macd(close, fast=12, slow=26, signal=9):
    macd = close.ewm(span=fast).mean() - close.ewm(span=slow).mean()
    return macd, macd.ewm(span=signal).mean()


# ── Signal Detection (same logic as screener.py) ────────────────────────────

def find_signals_in_history(df, rsi_threshold=30):
    """
    Scan every day in a historical DataFrame and record signal dates.
    Returns a list of (date, entry_price) tuples.
    """
    close = df['Close'].squeeze()
    volume = df['Volume'].squeeze()

    df = df.copy()
    df['RSI'] = calc_rsi(close)
    df['EMA200'] = close.ewm(span=200).mean()
    df['MACD'], df['MACDSig'] = calc_macd(close)
    df['VolAvg20'] = volume.rolling(20).mean()

    signals = []

    # We need at least 205 days of data before we can generate reliable signals
    start_idx = 210

    for i in range(start_idx, len(df)):
        window = df.iloc[i - 5:i]   # 5-day lookback
        latest = df.iloc[i]
        prev = df.iloc[i - 1]

        rsi_now = float(latest['RSI'])
        rsi_prev = float(prev['RSI'])

        # RSI Bounce: dipped below threshold, now recovering
        if window['RSI'].min() < rsi_threshold and rsi_now > rsi_prev and rsi_now > rsi_threshold:
            entry_price = float(latest['Close'])
            signals.append({
                'date': df.index[i],
                'entry_price': entry_price,
                'rsi_at_signal': round(rsi_now, 1),
            })

    return signals


# ── Trade Simulation ─────────────────────────────────────────────────────────

def simulate_trades(ticker, hold_days=10, years=2, rsi_threshold=30):
    """
    Run a full backtest for a single ticker.
    Returns a DataFrame of trades with entry/exit prices and returns.
    """
    end = datetime.today()
    start = end - timedelta(days=365 * years + 60)  # extra buffer for indicators

    df = yf.download(ticker, start=start, end=end, progress=False, auto_adjust=True)

    if df.empty or len(df) < 250:
        return pd.DataFrame()

    signal_list = find_signals_in_history(df, rsi_threshold)

    if not signal_list:
        return pd.DataFrame()

    close = df['Close'].squeeze()
    trades = []

    for sig in signal_list:
        entry_date = sig['date']
        entry_price = sig['entry_price']

        # Find exit date (hold_days trading days later)
        entry_loc = df.index.get_loc(entry_date)
        exit_loc = entry_loc + hold_days

        if exit_loc >= len(df):
            continue  # Not enough future data

        exit_date = df.index[exit_loc]
        exit_price = float(close.iloc[exit_loc])

        pct_return = (exit_price - entry_price) / entry_price * 100

        trades.append({
            'Ticker':       ticker,
            'Entry Date':   entry_date.strftime('%Y-%m-%d'),
            'Exit Date':    exit_date.strftime('%Y-%m-%d'),
            'Entry Price':  round(entry_price, 2),
            'Exit Price':   round(exit_price, 2),
            'Return %':     round(pct_return, 2),
            'Win':          pct_return > 0,
            'RSI at Signal': sig['rsi_at_signal'],
        })

    return pd.DataFrame(trades)


# ── Stats ────────────────────────────────────────────────────────────────────

def print_stats(all_trades_df, hold_days):
    if all_trades_df.empty:
        print("\n  No trades found in backtest period.")
        return

    total  = len(all_trades_df)
    wins   = all_trades_df['Win'].sum()
    losses = total - wins
    win_rate = wins / total * 100

    avg_return  = all_trades_df['Return %'].mean()
    avg_win     = all_trades_df[all_trades_df['Win']]['Return %'].mean()
    avg_loss    = all_trades_df[~all_trades_df['Win']]['Return %'].mean()
    best_trade  = all_trades_df.loc[all_trades_df['Return %'].idxmax()]
    worst_trade = all_trades_df.loc[all_trades_df['Return %'].idxmin()]

    # Expectancy = (win rate × avg win) + (loss rate × avg loss)
    loss_rate = 1 - (win_rate / 100)
    expectancy = (win_rate / 100 * avg_win) + (loss_rate * avg_loss)

    print(f"\n{'='*60}")
    print(f"  📊 BACKTEST RESULTS — RSI Bounce → Hold {hold_days} Days")
    print(f"{'='*60}")
    print(f"  Total Trades   : {total}")
    print(f"  Wins           : {wins}  ({win_rate:.1f}%)")
    print(f"  Losses         : {losses}  ({100 - win_rate:.1f}%)")
    print(f"  ─────────────────────────────────────────")
    print(f"  Avg Return     : {avg_return:+.2f}%")
    print(f"  Avg Win        : {avg_win:+.2f}%")
    print(f"  Avg Loss       : {avg_loss:+.2f}%")
    print(f"  Expectancy     : {expectancy:+.2f}% per trade")
    print(f"  ─────────────────────────────────────────")
    print(f"  Best Trade     : {best_trade['Ticker']} on {best_trade['Entry Date']} → {best_trade['Return %']:+.2f}%")
    print(f"  Worst Trade    : {worst_trade['Ticker']} on {worst_trade['Entry Date']} → {worst_trade['Return %']:+.2f}%")
    print(f"{'='*60}\n")

    # Per-ticker breakdown
    print(f"  {'TICKER':<8} {'TRADES':>7} {'WIN RATE':>9} {'AVG RETURN':>11} {'BEST':>8} {'WORST':>8}")
    print(f"  {'-'*56}")

    ticker_stats = all_trades_df.groupby('Ticker').apply(lambda x: pd.Series({
        'Trades':     len(x),
        'Win Rate':   f"{x['Win'].mean()*100:.0f}%",
        'Avg Return': f"{x['Return %'].mean():+.2f}%",
        'Best':       f"{x['Return %'].max():+.2f}%",
        'Worst':      f"{x['Return %'].min():+.2f}%",
    })).reset_index()

    for _, row in ticker_stats.iterrows():
        print(f"  {row['Ticker']:<8} {row['Trades']:>7} {row['Win Rate']:>9} "
              f"{row['Avg Return']:>11} {row['Best']:>8} {row['Worst']:>8}")

    print()

    # Interpretation
    print("  📖 How to Read This:")
    print(f"  Expectancy of {expectancy:+.2f}% means on average each trade")
    if expectancy > 0:
        print(f"  returns {expectancy:.2f}% profit over {hold_days} trading days. ✅ Edge exists.")
    else:
        print(f"  loses money. ❌ Signal needs refinement.")

    print()
    if win_rate >= 55:
        print(f"  Win rate of {win_rate:.1f}% is solid for swing trading. ✅")
    elif win_rate >= 45:
        print(f"  Win rate of {win_rate:.1f}% is average — the avg win must outpace avg loss.")
    else:
        print(f"  Win rate of {win_rate:.1f}% is low — consider adding filters (e.g. above 200 EMA only).")
    print()


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description='Backtest the RSI Bounce signal')
    parser.add_argument('--hold',   type=int,    default=10,   help='Days to hold (default: 10)')
    parser.add_argument('--years',  type=int,    default=2,    help='Years of history (default: 2)')
    parser.add_argument('--rsi',    type=int,    default=30,   help='RSI oversold threshold (default: 30)')
    parser.add_argument('--ticker', nargs='+',   default=None, help='Specific tickers to backtest')
    args = parser.parse_args()

    tickers = [t.upper() for t in args.ticker] if args.ticker else DEFAULT_TICKERS

    print()
    print("  ┌─────────────────────────────────────────────┐")
    print("  │   🔬 RSI Bounce Backtester                  │")
    print(f"  │   {len(tickers)} stocks  |  Hold {args.hold} days  |  {args.years} years history  │")
    print("  └─────────────────────────────────────────────┘")
    print()
    print(f"  Scanning history for RSI < {args.rsi} bounce signals...\n")

    all_trades = []

    for i, ticker in enumerate(tickers):
        print(f"  Backtesting {ticker:<6} ({i+1}/{len(tickers)})", end='\r')
        try:
            trades = simulate_trades(ticker, hold_days=args.hold,
                                     years=args.years, rsi_threshold=args.rsi)
            if not trades.empty:
                all_trades.append(trades)
        except Exception:
            continue

    print(f"  {'':50}", end='\r')

    if not all_trades:
        print("  No trades found. Try a longer time period (--years 3).")
        return

    all_df = pd.concat(all_trades, ignore_index=True)
    all_df = all_df.sort_values('Entry Date')

    print_stats(all_df, args.hold)

    # Save full trade log
    filename = f"backtest_{args.hold}d_{datetime.today().strftime('%Y-%m-%d')}.csv"
    all_df.to_csv(f"/Users/shai/Downloads/swing-screener/{filename}", index=False)
    print(f"  💾 Full trade log saved to {filename}\n")


if __name__ == "__main__":
    main()
