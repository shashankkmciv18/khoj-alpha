# India Macro Regime Methodology

## Purpose

Regime detection answers: "What *type* of market are we in?" — not just whether it's up or down. The same VCP breakout in a Broadening regime has 3x the follow-through odds versus a Contraction regime.

## The 7 Cross-Asset Signals

| Signal | Proxy | Bullish Reading |
|--------|-------|-----------------|
| Bank vs Market | Bank Nifty / Nifty 50 (20d) | Banks outperforming → credit expansion, risk-on |
| IT vs Market | IT Nifty / Nifty 50 (20d) | Tech outperforming → global growth appetite |
| Metal vs Market | Metal Nifty / Nifty 50 (20d) | Metals outperforming → inflation/commodity cycle |
| Defensive Rotation | FMCG / Nifty 50 (20d) | FMCG leading = warning; FMCG lagging = risk-on |
| Gold vs Equity | Gold / Nifty 50 (20d) | Gold leading = flight to safety |
| INR Strength | 1/USDINR (20d) | Strengthening INR = FII inflows, favorable |
| India VIX | Spot level | <13 calm, <17 normal, >22 fear regime |

## The 5 Regimes

**Broadening**: The best regime. Banks AND IT both leading the market while VIX is low. Money is flowing into both growth and cyclicals — broad participation. Historical example: India markets Nov 2023–Sep 2024 (post-election rally).

**Inflationary**: Metals and commodities running hard, gold outperforming. PSU, energy, and infrastructure stocks work. IT and FMCG lag. Historical: 2021-22 commodity supercycle. 2024 PSU/infra rally.

**Contraction**: VIX above 20 or defensives + gold both rising. Institutional selling. Historical: Mar 2020 COVID crash, Oct 2021 correction, Jan-Jun 2022 rate-hike selloff.

**Concentration**: Only IT leading while banks and cyclicals lag. Often driven by global tech sentiment (US NASDAQ). Narrow and fragile. Historical: Mid-2023 IT-led moves.

**Transitional**: Mixed signals. No clear leader. Often seen at market turning points (tops and bottoms). Reduce size, wait for clarity.

## Integration

Run regime first each morning. Feed `screening_gate` and `vcp_sector_filter` into your breadth check and VCP screener. A "HOLD" gate from regime detection should override any breadth signal.
