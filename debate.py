#!/usr/bin/env python3
"""
SwingScan Debate Engine
Adversarial multi-agent analysis layer on top of screener.py output.

For each stock in the screener results, spawns parallel bull and bear agents
that search the web for current evidence, then a synthesizer agent weighs
both sides and outputs an adjusted conviction score.

Usage:
  python debate.py                    # Debates latest setups CSV
  python debate.py --file setups_2026-03-30.csv
  python debate.py --top 5            # Only debate top N stocks
  python debate.py --agents 3         # Bull/bear agents each (default 3)
"""

import asyncio
import argparse
import json
import os
import glob
import sys
from datetime import datetime
from pathlib import Path

import anthropic
import pandas as pd

# Auto-load .env from same directory as this script
_env = Path(__file__).parent / ".env"
if _env.exists():
    for _line in _env.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith('#') and '=' in _line:
            _k, _v = _line.split('=', 1)
            os.environ.setdefault(_k.strip(), _v.strip())

# ─────────────────────────────────────────────
#  CONFIG
# ─────────────────────────────────────────────

AGENT_MODEL = "claude-haiku-4-5-20251001"  # fast + cheap per agent
SYNTH_MODEL = "claude-sonnet-4-6"           # smarter for final synthesis
SCREENER_DIR = Path(__file__).parent

# ─────────────────────────────────────────────
#  AGENT PROMPTS
# ─────────────────────────────────────────────

BEAR_PROMPTS = [
    """You are a skeptical bear-case analyst. Stock: {ticker} | Price: ${price} | RSI: {rsi} | {pct_from_high} from 52w high.
Search for the top reason NOT to buy {ticker} right now.
Focus on: recent earnings misses, guidance cuts, analyst downgrades, legal or regulatory issues.
Only use news from the last 7 days. Return ONLY valid JSON:
{{"argument": "...", "severity": "low|medium|high", "source": "publication or URL"}}""",

    """You are a macro risk analyst. Stock: {ticker} | Signals: {signals}.
Search for macro or sector headwinds that could hurt {ticker} in the next 1-3 months.
Look for: Fed policy shifts, sector rotation, geopolitical risks, competitive threats.
Only use news from the last 7 days. Return ONLY valid JSON:
{{"argument": "...", "severity": "low|medium|high", "source": "publication or URL"}}""",

    """You are a technical risk analyst. Stock: {ticker} | RSI: {rsi} | {pct_from_high} from 52w high.
Search for evidence that {ticker}'s recent decline may continue rather than reverse.
Look for: distribution patterns, insider selling, institutional exits, failed support levels.
Only use news from the last 7 days. Return ONLY valid JSON:
{{"argument": "...", "severity": "low|medium|high", "source": "publication or URL"}}""",
]

BULL_PROMPTS = [
    """You are a bullish fundamental analyst. Stock: {ticker} | Price: ${price} | RSI: {rsi} (oversold).
Search for the strongest reason to BUY {ticker} right now.
Focus on: earnings beats, guidance raises, analyst upgrades, strong fundamentals.
Only use news from the last 7 days. Return ONLY valid JSON:
{{"argument": "...", "confidence": "low|medium|high", "source": "publication or URL"}}""",

    """You are a catalyst hunter. Stock: {ticker} | Signals detected: {signals}.
Search for upcoming catalysts or positive events that could drive {ticker} higher.
Look for: product launches, contract wins, buybacks, insider buying, partnerships.
Only use news from the last 7 days. Return ONLY valid JSON:
{{"argument": "...", "confidence": "low|medium|high", "source": "publication or URL"}}""",

    """You are an institutional flow analyst. Stock: {ticker} | {pct_from_low} above 52w low.
Search for evidence of smart money accumulating {ticker} at current levels.
Look for: 13F filings, unusual options activity, fund disclosures, short interest changes.
Only use news from the last 7 days. Return ONLY valid JSON:
{{"argument": "...", "confidence": "low|medium|high", "source": "publication or URL"}}""",
]

SYNTH_PROMPT = """You are a senior portfolio manager making a final BUY/HOLD/SKIP decision.

Stock: {ticker} | Price: ${price} | RSI: {rsi} | Technical Score: {score}
Signals: {signals} | {pct_from_high} from 52w high | {pct_from_low} above 52w low

BEAR CASE (reasons to avoid):
{bear_args}

BULL CASE (reasons to buy):
{bull_args}

Weigh both sides carefully. Return ONLY valid JSON (no markdown, no extra text):
{{
  "verdict": "BUY or HOLD or SKIP",
  "bull_confidence": 0.0,
  "bear_confidence": 0.0,
  "net_conviction": 0.0,
  "key_risk": "single most important risk in one sentence",
  "key_catalyst": "single most important catalyst in one sentence",
  "adjusted_score": {score},
  "reasoning": "2-3 sentence summary of your decision"
}}

Rules:
- net_conviction = bull_confidence - bear_confidence (range -1.0 to +1.0)
- adjusted_score = original {score} ± up to 2 points based on fundamental evidence
- BUY if net_conviction > 0.2, SKIP if < -0.2, otherwise HOLD"""


# ─────────────────────────────────────────────
#  AGENT RUNNER
# ─────────────────────────────────────────────

async def run_agent(client: anthropic.Anthropic, prompt: str, stock: dict) -> dict:
    """Run a single bull or bear agent with web search enabled."""
    filled = prompt.format(
        ticker=stock['Ticker'],
        price=stock['Price'],
        rsi=stock['RSI'],
        signals=stock['Signals'],
        pct_from_high=stock['% from High'],
        pct_from_low=stock['% from Low'],
    )

    try:
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(None, lambda: client.messages.create(
            model=AGENT_MODEL,
            max_tokens=400,
            tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": 2}],
            messages=[{"role": "user", "content": filled}],
        ))

        # Extract text blocks from response
        text = ""
        for block in response.content:
            if hasattr(block, 'text'):
                text += block.text

        # Parse JSON from response
        start = text.find('{')
        end = text.rfind('}') + 1
        if start >= 0 and end > start:
            return json.loads(text[start:end])

        return {"argument": text[:300], "severity": "medium", "confidence": "medium", "source": "web"}

    except json.JSONDecodeError:
        return {"argument": text[:300], "severity": "medium", "confidence": "medium", "source": "web"}
    except Exception as e:
        return {"argument": f"Agent unavailable: {str(e)[:120]}", "severity": "low", "confidence": "low", "source": "error"}


async def run_synthesizer(client: anthropic.Anthropic, stock: dict,
                          bear_results: list, bull_results: list) -> dict:
    """Synthesizer agent — reads all arguments and outputs final conviction score."""
    bear_text = "\n".join(
        f"  [{i+1}] {r.get('argument', 'N/A')} "
        f"(severity: {r.get('severity', '?')}) — {r.get('source', '')}"
        for i, r in enumerate(bear_results)
    )
    bull_text = "\n".join(
        f"  [{i+1}] {r.get('argument', 'N/A')} "
        f"(confidence: {r.get('confidence', '?')}) — {r.get('source', '')}"
        for i, r in enumerate(bull_results)
    )

    prompt = SYNTH_PROMPT.format(
        ticker=stock['Ticker'],
        price=stock['Price'],
        rsi=stock['RSI'],
        score=stock['Score'],
        signals=stock['Signals'],
        pct_from_high=stock['% from High'],
        pct_from_low=stock['% from Low'],
        bear_args=bear_text,
        bull_args=bull_text,
    )

    try:
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(None, lambda: client.messages.create(
            model=SYNTH_MODEL,
            max_tokens=700,
            messages=[{"role": "user", "content": prompt}],
        ))

        text = response.content[0].text
        start = text.find('{')
        end = text.rfind('}') + 1
        if start >= 0 and end > start:
            result = json.loads(text[start:end])
            result['ticker'] = stock['Ticker']
            return result

    except Exception as e:
        print(f"    ⚠️  Synthesizer error for {stock['Ticker']}: {e}")

    # Fallback
    return {
        "ticker": stock['Ticker'],
        "verdict": "HOLD",
        "bull_confidence": 0.5,
        "bear_confidence": 0.5,
        "net_conviction": 0.0,
        "key_risk": "Synthesis unavailable",
        "key_catalyst": "Synthesis unavailable",
        "adjusted_score": stock['Score'],
        "reasoning": "Could not synthesize — original score kept",
    }


async def debate_stock(client: anthropic.Anthropic, stock: dict, n_agents: int = 3) -> dict:
    """Run full bull vs bear debate for one stock."""
    ticker = stock['Ticker']
    print(f"  🥊 {ticker}  RSI {stock['RSI']} | Score {stock['Score']} | {stock['Signals']}")

    # All bull + bear agents fire in parallel
    bear_tasks = [run_agent(client, BEAR_PROMPTS[i % len(BEAR_PROMPTS)], stock) for i in range(n_agents)]
    bull_tasks = [run_agent(client, BULL_PROMPTS[i % len(BULL_PROMPTS)], stock) for i in range(n_agents)]
    all_results = await asyncio.gather(*bear_tasks, *bull_tasks)

    bear_results = list(all_results[:n_agents])
    bull_results = list(all_results[n_agents:])

    print(f"     {n_agents} bear + {n_agents} bull agents done — synthesizing...")
    result = await run_synthesizer(client, stock, bear_results, bull_results)

    verdict_emoji = {"BUY": "🟢", "HOLD": "🟡", "SKIP": "🔴"}.get(result.get('verdict', ''), '⚪')
    conv = result.get('net_conviction', 0)
    adj = result.get('adjusted_score', stock['Score'])
    print(f"     {verdict_emoji} {result.get('verdict','?')}  conviction: {conv:+.2f}  adj_score: {adj}")
    print(f"     Risk:     {str(result.get('key_risk',''))[:75]}")
    print(f"     Catalyst: {str(result.get('key_catalyst',''))[:75]}\n")

    return result


# ─────────────────────────────────────────────
#  MAIN
# ─────────────────────────────────────────────

async def main_async(args):
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("\n  ❌ ANTHROPIC_API_KEY not set.")
        print("  Add it to your shell: export ANTHROPIC_API_KEY=sk-ant-...\n")
        sys.exit(1)

    client = anthropic.Anthropic(api_key=api_key)

    # Find CSV
    if args.file:
        csv_path = Path(args.file)
    else:
        csvs = sorted(glob.glob(str(SCREENER_DIR / "setups_*.csv")), reverse=True)
        if not csvs:
            print("\n  ❌ No setups_*.csv found. Run screener.py first.\n")
            sys.exit(1)
        csv_path = Path(csvs[0])

    print(f"\n  ┌─────────────────────────────────────────────┐")
    print(f"  │   🧠 SwingScan Debate Engine                 │")
    print(f"  │   {datetime.today().strftime('%B %d, %Y'):^43}│")
    print(f"  └─────────────────────────────────────────────┘\n")
    print(f"  📂 Input:  {csv_path.name}")

    df = pd.read_csv(csv_path)
    if df.empty:
        print("  ❌ CSV is empty.\n")
        sys.exit(1)

    if args.top:
        df = df.head(args.top)

    stocks = df.to_dict('records')
    total_agents = len(stocks) * args.agents * 2 + len(stocks)
    print(f"  📊 Stocks: {len(stocks)}  |  Agents/stock: {args.agents}× bull + {args.agents}× bear + 1 synthesizer")
    print(f"  🤖 Total API calls: ~{total_agents}  |  Est. cost: ~${total_agents * 0.001:.2f}")
    print(f"  ⏱  Est. time: ~{len(stocks) * 15}-{len(stocks) * 30}s\n")

    # Debate stocks one at a time (agents within each stock are parallel)
    debate_results = []
    for stock in stocks:
        result = await debate_stock(client, stock, n_agents=args.agents)
        debate_results.append(result)

    # Merge conviction data back into dataframe
    debate_df = pd.DataFrame(debate_results).rename(columns={'ticker': 'Ticker'})
    keep_cols = ['Ticker', 'verdict', 'bull_confidence', 'bear_confidence',
                 'net_conviction', 'key_risk', 'key_catalyst', 'adjusted_score', 'reasoning']
    merged = df.merge(debate_df[keep_cols], on='Ticker', how='left')
    merged = merged.rename(columns={
        'verdict':          'Verdict',
        'bull_confidence':  'Bull',
        'bear_confidence':  'Bear',
        'net_conviction':   'Net_Conviction',
        'key_risk':         'Key_Risk',
        'key_catalyst':     'Key_Catalyst',
        'adjusted_score':   'Adj_Score',
        'reasoning':        'Reasoning',
    })
    merged = merged.sort_values('Adj_Score', ascending=False)

    # Save
    date_str = datetime.today().strftime('%Y-%m-%d')
    out_path = SCREENER_DIR / f"debate_{date_str}.csv"
    merged.to_csv(out_path, index=False)

    # Final summary table
    print(f"{'='*72}")
    print(f"  FINAL RANKINGS AFTER DEBATE  ({date_str})")
    print(f"{'='*72}")
    print(f"  {'':2} {'TICKER':<7} {'VERDICT':<5} {'CONVICTION':>10} {'ADJ':>5}  CATALYST")
    print(f"  {'-'*68}")
    for rank, (_, row) in enumerate(merged.iterrows(), 1):
        emoji = {"BUY": "🟢", "HOLD": "🟡", "SKIP": "🔴"}.get(str(row.get('Verdict', '')), '⚪')
        conv  = float(row.get('Net_Conviction', 0))
        adj   = float(row.get('Adj_Score', 0))
        cat   = str(row.get('Key_Catalyst', ''))[:45]
        print(f"  {rank:<2} {row['Ticker']:<7} {emoji} {str(row.get('Verdict','?')):<4} {conv:>+10.2f} {adj:>5.1f}  {cat}")

    print(f"\n  💾 Saved to: {out_path.name}\n")


def main():
    parser = argparse.ArgumentParser(description='SwingScan Adversarial Debate Engine')
    parser.add_argument('--file',   type=str, default=None, help='Specific CSV to debate (default: latest)')
    parser.add_argument('--top',    type=int, default=None, help='Debate only top N stocks')
    parser.add_argument('--agents', type=int, default=3,    help='Bull/bear agents per stock (default 3)')
    args = parser.parse_args()
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
