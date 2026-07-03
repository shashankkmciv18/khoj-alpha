# India Market Breadth Methodology

## What Breadth Measures

Breadth quantifies how many stocks participate in a market move — not just whether the index is up. A Nifty 50 rally driven by 5 large-caps is fundamentally weaker than one where 400 of 500 stocks are rising.

## The 6 Components

| Component | Weight | What It Catches |
|-----------|--------|-----------------|
| **Breadth Level** | 20 pts | Absolute % of stocks in uptrend (above 200MA) |
| **Breadth Trend** | 15 pts | Whether participation is improving or decaying |
| **MA Stack** | 20 pts | Short-term health — % above 50MA |
| **Hi-Lo Ratio** | 20 pts | Leadership quality — are new highs outpacing new lows? |
| **Nifty Divergence** | 15 pts | Is the index move confirmed by broad participation? |
| **Short-term Momentum** | 10 pts | Immediate pulse — % above 20MA |

## Score Interpretation

- **80-100**: Strong bull market. Broad participation. All setups valid.
- **65-79**: Healthy. Selective deployment. High-quality setups only.
- **50-64**: Mixed. Half position sizes. Textbook VCPs (90+ score) only.
- **35-49**: Weakening. Defensive posture. Raise cash.
- **0-34**: Bear conditions. No new longs. Capital preservation.

## Critical Warning Signs

**Breadth Divergence**: Index making new highs but Hi-Lo ratio falling, or % above 200MA declining — this precedes most major corrections by 4-8 weeks. Exit aggressively.

**Cascade failure**: Score drops from >65 to <35 in under 10 sessions — often signals institutional selling. Don't try to catch falling knives.

## How to Use With Other Tools

1. Run `macro-regime-detector-india` first — regime tells you *what kind* of market.
2. Run this breadth analyzer — score tells you *how much* capital to deploy.
3. Only run `vcp-screener-india` if `regime_gate != "HOLD"` AND `vcp_screening_allowed == True`.

Breadth score < 35 overrides any bullish regime signal.
