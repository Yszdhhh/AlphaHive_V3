# Lab Research Menu — 2026-08-12

> Role: research scout (read sources + write report only).  
> Sources: `GRAVEYARD.md` · `QUANT_PRE_REGISTRY.md` · `EDGE_LEDGER.md` · `reports/external_intel/codex56sol_factor_mining_practice_20260809.md` · `config/factor_funnel.yaml` `closed_families` · personal quant lead (`docs/PERSONAL_QUANT_LEAD_20260812.md`) · binance full-history backfill (`reports/backfill_klines_218.md`).  
> Scope: **5–8 short tests** that are **not** closed-family / graveyard resurrections, fit **personal quant** (low frequency, capacity, not HFT), and can use **new Binance full-history 1h klines + funding**.  
> Discipline: Sandbox/S0 only unless a test is already pre-registered. Development history ≤2026-08-09 is contaminated for confirmatory claims; forward shadow remains final referee.

---

## 0. Constraints (hard)

| Class | Never retest as “new edge” |
|---|---|
| Graveyard | Phase-1 7× HARD_FAIL (`ls_divergence_*`, `vvc_coupling`, `lcs_susceptibility` CS, `funding_level`, `s0_combo`, `ls_div_from_panels`); mechanical direction timing; smart-money follow; carry/庄家-费率 **as directional** |
| Funnel `closed_families` | `single_feature_extreme` · `funding_family` · `meta_labeling` · `stablecoin_etf_netflow` · `cvd_slope` · `attention_sentiment` · `oi_quadrant` |
| Family ledger | FAM-001…004 S1 NO_GO; FAM-C1…C5 closed; s005 retired; s018 CS_MN 8h S0 red-line; s017 expand stopped (Owner A) |
| Personal fit | Event hours–days–weeks; ~$1k notionals; no sub-second / book HFT; no daily full-universe high-turnover CS machines |

**Allowed funding use:** measurement/semantics, sparse **market-neutral carry** (s014), risk annotate — **not** directional reverse or 8h CS_MN rebalance (s005/s018/FAM-C2).

**Data available now:** ~69 symbols full-history 1h klines (many to 2020) merged into `binance_free_db`; funding history + `funding_semantics`; wash_cvd event frames; newlisting/delisted pools.

---

## 1. Actionable test menu (7)

Each item: **mechanism (1 sentence)** · **data** · **pass/fail** · **hours**.

### T1 — s014 sparse market-neutral carry S0 (pre-registered)

| Field | Spec |
|---|---|
| **Mechanism** | When `|funding|` is extreme **and** a hedgeable spot–perp basis exists, personal size can harvest funding points without a price-direction bet (structural friction, not s005 reverse). |
| **Data** | Full Binance funding (decimal + capped flags) + matching spot/perp klines for hedge PnL; `harness/lib/funding_semantics.py`. Universe: mid/long-tail alts, exclude BTC/ETH main pool; **sparse** open only if expected funding > 2× round-trip friction. |
| **Pass** | Cost-after net > 0 over ≥2 time blocks; max inventory DD bounded; correlation with wash_cvd cash PnL < 0.3; **fail** if price leg systematically eats funding (s018 pattern) or edge needs 8h full-book rebalance. |
| **Hours** | **6–8** (align funding↔klines, sparse event log, cost table). |
| **Priority** | **#2 recommended** — only non-direction income line still open; do **not** mix with s018. |

### T2 — Washout geometry / pre-event build-up (new dimension, S0)

| Field | Spec |
|---|---|
| **Mechanism** | Slow multi-bar absorption before a wash_cvd event leaves cleaner rebound inventory than a single-bar V-spike (geometry ≠ closed FAM-003 “depth rank alone”). |
| **Data** | Full-history 1h klines: pre-event path (e.g. 6–24h drawdown duration, path efficiency = Σ\|r\|/\|net r\|, volume-time to trough) as continuous scores on wash_cvd events; max 2 pre-declared forms (`rank`, `log_ratio`). |
| **Pass** | Conditional Spearman IC on 24h/168h net ret with \|IC\|≥0.08 **or** high−low uplift ≥+0.75pp with CI not crossing 0 on ≥2 independent time blocks; residual vs `conf4h` + `vol_ratio` still positive; coverage ≥30%. **Fail** if only one form/window works, or collapses after residualization (pure restate of washout depth). |
| **Hours** | **8–10**. |
| **Priority** | **#1 recommended** — codex “new dimension” priority; pure klines; personal event frequency. |

### T3 — Event crowding / cascade density environment score (S0)

| Field | Spec |
|---|---|
| **Mechanism** | Isolated alt washouts rebound better than same-hour multi-symbol cascades (market-wide flush = global liquidity event, weaker mean-reversion). |
| **Data** | Full-universe 1h klines → count of concurrent washout/wash_cvd triggers in ±1–3h; continuous `crowd_z` per event. |
| **Pass** | Isolated (low crowd) − crowded (high crowd) Δ ≥ +0.75pp on 24h or 168h, CI not cross 0; direction stable across 2 blocks; residual vs E29 `local_shock` / breadth still incremental. **Fail** if collinear with E29/E05 only (report residual and stop). |
| **Hours** | **4–6**. |
| **Priority** | **#3 recommended** — cheap S0; uses full history breadth; env gate not new trigger spam. |

### T4 — s015 newlisting micro proxies × s009 (pre-registered)

| Field | Spec |
|---|---|
| **Mechanism** | In the first ~90d, thinner books and worse impact mean capacity-edge washouts pay more **net** after realistic friction than liquid majors. |
| **Data** | Newlisting klines + age from exchangeInfo; proxies only (no book required): 24h quote-volume percentile vs mature pool, range/volume impact proxy, optional funding-capped frequency in first 30d. Events = s009 (washout×4h confirm). |
| **Pass** | Low-liquidity / high-impact-proxy layer: 168h mean & median > s009 baseline, CI lower bound > 0 after **≥2×** friction, tail-trim still positive, not single-name driven. **Fail** if effect is stock-token pool only or dies at 2× cost. |
| **Hours** | **6–8**. |

### T5 — s009 pure-alt vs stock-token stratification (ops / forward hygiene)

| Field | Spec |
|---|---|
| **Mechanism** | Forward D-account weakness is partly **pool drift** (stock tokens ≠ 2022–23 alt new listings); pure-alt cohort is the capacity edge Owner A is accumulating. |
| **Data** | Full newlisting klines + asset-class tags (crypto alt vs equity/commodity token); s009 events + paper D backfill. |
| **Pass** | Pure-alt 168h still GO-class (CI not cross 0, median ≥0 after cost) **and** stock-token layer does not contaminate decision rules; publish dual series for forward blocks. **Fail** if pure-alt alone NO_GO → edge was regime/pool luck. |
| **Hours** | **3–4**. |
| **Note** | Supports Owner “A 为主” attention on s001/s009 forward; not a new alpha claim. |

### T6 — E29 `local_shock` residual vs retained modulators (S0/challenger prep)

| Field | Spec |
|---|---|
| **Mechanism** | Crypto-local de-leveraging orthogonal to equity VIX predicts stronger wash_cvd rebounds (already exploratory +1.74pp); must prove **incremental** before any 108 wiring. |
| **Data** | Existing local pressure features + full klines for event panel; residualize in-train only vs retained: `vol_ratio`, `conf4h`, `liq_short_z`, `breadth`, `fng_greed` (and note VIX vs VIX_SYNTH source split). |
| **Pass** | Residual high−low uplift ≥+0.5pp, CI not cross 0, ≥2 blocks same sign, coverage ≥30%. **Fail** if residual ≈0 (already in stack) or only VIX_SYNTH collinearity. **No** 108 config change without Owner. |
| **Hours** | **3–5**. |

### T7 — Post-confirm recovery-speed continuous score (entry quality, S0)

| Field | Spec |
|---|---|
| **Mechanism** | After wash_cvd + 4h confirm (E18), faster early recovery (path to +X% with limited MAE) marks higher-quality inventory rebuild — use for **size/rank**, not a new binary trigger. |
| **Data** | Full-history 1h klines on E18 confirm subset: e.g. hours-to-+2%, 12h MFE/MAE, signed recovery slope; forms `rank` / `capped_hinge` only. |
| **Pass** | Monotone Q1–Q5 response on 168h net; top tercile uplift ≥+0.75pp vs all confirms with CI not cross 0; survives cost 1×/2×; not just restating 4h return (partial out 4h ret). **Fail** if IC vanishes after controlling 4h ret or coverage <30%. |
| **Hours** | **5–7**. |
| **Note** | Does **not** retest CVD slope family (207 closed); uses price path only. |

---

## 2. Explicitly out of menu (this cycle)

| Item | Why out |
|---|---|
| s017 Unlock expand / historical_pass | Owner A: observe + stop expand |
| s018 CS_MN any rebalance cadence | S0 red-line; personal no inventory edge |
| s005 / funding reverse / funding×OI | `funding_family` + graveyard |
| FAM-001…004 re-forms | S1 NO_GO; reopen needs new data/mechanism only |
| DEX net-buy / CVD slope / attention×F&G | Closed or NO_GO (205–207, 211-f7) |
| Meta-label ML / single-feature extremes | closed_families |
| HFT / book maker / full CS daily turnover | personal quant red line |
| ahr999 / TA morphologies as main stack | knowledge-base S0 failed or anti-orthogonal |

---

## 3. Anti-patterns to never retest

| Anti-pattern | Why dead | Evidence anchors |
|---|---|---|
| Phase-1 7 factors re-skinned (z/rank/EWM swap) | Structure + OOS power ceiling, not “wrong transform” | `GRAVEYARD.md` §1 |
| Mechanical BTC/alt direction timing | Timing makes it worse; residual beta ≠ alpha | `GRAVEYARD.md` §2 |
| Smart-money / top-trader follow as long signal | Divergence filter flipped; np_z<-1 is **avoid**, not chase | 161; graveyard §4 |
| Funding **directional** reverse / reset long-short | Gross sometimes true; dies to turnover / tails / regime | s005 146–147; 112/114; FAM-C2 |
| Funding × OI four-quadrant crowding | No stable split; FL “wins” were tail-driven | 162; `oi_quadrant` closed |
| CS_MN 8h (or any high-freq) funding harvest | Fund +bps, price + cost −bps net | s018 S0; E31 |
| Stablecoin / ETF / CEX netflow as wash_cvd modulator | All closed; 140 not replicated on ETH single-venue | 128/139/140/210; FAM-C3 |
| Single-feature extreme operator spray (16 forms) | All failed gauntlet; only **compound** wash_cvd structure works | 153; FAM-C1 |
| CVD slope / “pressure decay” continuous | Information dominated by E18 4h confirm | 207; FAM-C4 |
| Attention residual × Fear&Greed | No marginal over F&G gate | 211 factor7; FAM-C5 |
| Meta-labeling classifiers on wash_cvd | AUC fail both targets | 177/178 closed |
| OI×price quadrant state machine | Underpowered / non-significant main contrast | 141 closed |
| “Deeper volume ratio binary” (>2.0, >2.5…) | Saturation already known; FAM-001 holdout failed | E03 + 214 |
| Equity high-beta washout category (s002+) | NVDA-only; extensions NO_GO | 144 extensions; E16 note |
| Crypto crash → gold/silver safe-haven long | Same-day **negative** excess | 145; s006 |
| Meme-only premium on washout | No independent layer | 149; s008 |
| Cross-section top-k rank on wash_cvd / s009 scores | T1/T2 failed; ranking hurt newcoin pool | 163/167 |
| ahr999 / deep Mayer as **bottom** enhancer for wash_cvd | Bottom worst; trend/overheat better (counter to folklore) | 164; knowledge_base ahr999 |
| Hard −10% stop on wash_cvd | Cuts V-recoveries; 4h confirm better tail control | 180 |
| Claiming development-history GO as confirmatory | Multi-test pollution; need forward shadow | codex56sol funnel; methodology |
| Funding unit 100× mistakes | Bit thrice (P0, exec_planner, carry) | `GRAVEYARD.md` §4 |

---

## 4. Suggested run order (this week)

```text
T2 washout geometry S0     →  if residual OK, freeze 1 form (challenger only)
T5 s009 pure-alt hygiene   →  fix forward narrative for Owner A
T3 event crowding S0       →  cheap env; check vs E29
T6 local_shock residual    →  only if T3 doesn’t already absorb it
T1 s014 sparse carry S0    →  non-direction income; unit-check funding first
T4 s015 micro              →  after pure-alt tag exists
T7 recovery-speed score    →  size layer on E18; last among S0
```

**Do not** burn formal quarterly S2 slots on any of the above until a single frozen family-spec exists and Owner signs pre-registration.

---

## 5. Top 3 recommended next tests

| Rank | ID | Why now |
|---|---|---|
| **1** | **T2 Washout geometry / pre-event build-up** | New mechanism dimension (codex), full klines just backfilled, personal event-scale, orthogonal to closed depth/volume families if residualized. |
| **2** | **T1 s014 sparse MN carry S0** | Only open non-direction income line; pre-registered; uses funding correctly (semantics); distinct from s005/s018. |
| **3** | **T3 Event crowding cascade density** | Fast S0 on full history; environment gate; capacity-neutral; clear fail if collinear with E29. |

---

## 6. File path

`G:\Quant test\AlphaHive_V3\reports\lab_research_menu_20260812.md`

*Scout note: no code, no config, no EDGE_LEDGER mutation in this task. Implementers must pre-declare forms before compute and log all S0 trials to family ledger.*
