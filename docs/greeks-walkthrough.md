# Options Greeks and Short-Strangle Payoff Walkthrough

This guide explains the options concepts behind the VolVantage dashboard and walks through the short-strangle payoff chart in the **Options Screener**.

> **Implementation note:** The current GitHub Pages dashboard displays a ranked short-strangle table, a net-delta diagnostic, and an interactive expiration P&L chart with spot and breakeven reference lines. The browser code does not currently render separate Gamma, Vega, or Theta panels, nor does it expose a browser-based Black–Scholes implied-volatility (IV) solver. The formulas below explain the underlying quantitative concepts; they should not be mistaken for controls or outputs that are already visible in the live UI.

## 1. Open the options screener

1. Open the [VolVantage live dashboard](https://givemehat.github.io/nifty-volatility-options-engine/).
2. Select **Options Screener**.
3. Choose an underlying, an expiry/DTE filter, and a minimum liquidity score.
4. Select a row in **Ranked Short-Strangle Setups**. The dashboard refreshes the selected setup's expiration payoff chart and position diagnostics.

The screener presents the put strike, call strike, collected credit, yield, net delta, mean IV, liquidity score, safety score, and rank score. The current browser implementation uses generated candidate data for this view; treat the displayed values as an educational/demo visualization, not a live executable quote.

## 2. Black–Scholes inputs and notation

For a European option, the Black–Scholes model uses:

| Symbol | Meaning |
| --- | --- |
| $S$ | Current underlying spot price |
| $K$ | Option strike price |
| $T$ | Time to expiry in years |
| $r$ | Continuously compounded risk-free interest rate |
| $q$ | Continuous dividend yield (zero in the basic no-dividend model) |
| $\sigma$ | Annualized volatility |
| $N(x)$ | Standard normal cumulative distribution function |
| $\phi(x)$ | Standard normal probability density function |

The standard intermediate values are:

$$
d_1 = \frac{\ln(S/K) + (r-q+\frac{1}{2}\sigma^2)T}{\sigma\sqrt{T}},
\qquad d_2=d_1-\sigma\sqrt{T}
$$

The theoretical European call and put prices are:

$$
C=S e^{-qT}N(d_1)-K e^{-rT}N(d_2)
$$

$$
P=K e^{-rT}N(-d_2)-S e^{-qT}N(-d_1)
$$

These are model estimates. Actual option prices can differ because of liquidity, transaction costs, exercise style, market microstructure, and changing market conditions.

## 3. The four principal Greeks

Greeks describe how an option's theoretical value responds to small changes in model inputs. They are local sensitivities, not guarantees about future P&L.

### Delta ($\Delta$): sensitivity to the underlying price

$$
\Delta_{call}=e^{-qT}N(d_1),\qquad
\Delta_{put}=e^{-qT}(N(d_1)-1)
$$

- Call delta is generally positive; put delta is generally negative.
- Delta approximates the option-price change for a one-unit change in spot, holding other inputs fixed.
- The dashboard's **Net Directional Delta** is a candidate-level diagnostic, not a full live recalculation of every Greek in the browser.

### Gamma ($\Gamma$): sensitivity of delta to spot

$$
\Gamma=\frac{e^{-qT}\phi(d_1)}{S\sigma\sqrt{T}}
$$

Gamma measures how quickly delta changes as the underlying moves. Long calls and puts have positive gamma in the standard Black–Scholes model. Gamma is typically largest near at-the-money strikes as expiry approaches.

### Vega ($\mathcal{V}$): sensitivity to implied volatility

$$
\mathcal{V}=S e^{-qT}\phi(d_1)\sqrt{T}
$$

This is the change in option value for a volatility change of **1.00** (100 percentage points). Divide by 100 for vega per one volatility percentage point. Long vanilla options generally have positive vega; higher implied volatility generally increases both call and put time value.

### Theta ($\Theta$): sensitivity to passage of time

For calendar-time decay per year, with $T$ measured in years:

$$
\Theta_{call}=
-\frac{S e^{-qT}\phi(d_1)\sigma}{2\sqrt{T}}
-rK e^{-rT}N(d_2)+qS e^{-qT}N(d_1)
$$

$$
\Theta_{put}=
-\frac{S e^{-qT}\phi(d_1)\sigma}{2\sqrt{T}}
+rK e^{-rT}N(-d_2)-qS e^{-qT}N(-d_1)
$$

Theta measures theoretical price change as time passes, all else equal. Long options often have negative theta; a short option position has the opposite sign for that option component. Check whether a platform reports annual or daily theta.

## 4. Implied volatility and the IV solver concept

Implied volatility is the volatility input that makes a pricing model's theoretical option value match an observed market premium. For market price $V_{market}$, solve:

$$
f(\sigma)=V_{BS}(S,K,T,r,q,\sigma)-V_{market}=0
$$

There is generally no simple algebraic rearrangement for $\sigma$. A numerical root-finding method is used. A robust implementation can bracket a valid volatility interval and use bisection; Newton–Raphson can converge faster when vega is well behaved, but needs safeguards.

A practical solver should validate inputs and no-arbitrage bounds, choose a sensible volatility bracket, iterate to a stated tolerance, and report failure clearly if no valid root is found.

**Dashboard status:** Mean IV appears in the screener table, but the current browser dashboard does not expose solver inputs, iteration controls, or a solver-result panel. Do not interpret the table's mean IV as a user-run IV solve.

## 5. How the short-strangle payoff chart works

A short strangle combines:
- one short out-of-the-money put at strike $K_P$;
- one short out-of-the-money call at strike $K_C$, where $K_P<K_C$;
- total premium credit $c$, received per underlying unit.

At expiry, P&L per unit is:

$$
P\&L(S_T)=c-\max(0,K_P-S_T)-\max(0,S_T-K_C)
$$

The two breakeven prices are:

$$
\text{Lower BE}=K_P-c,\qquad
\text{Upper BE}=K_C+c
$$

Between the strikes, both options expire worthless and maximum profit is the initial credit $c$. Below the lower breakeven, losses grow as the underlying falls. Above the upper breakeven, losses grow as it rises. Upside loss is theoretically unlimited in the standard short-call model; downside loss is substantial but bounded by the underlying reaching zero.

### Worked example

Assume a hypothetical short strangle:

| Input | Value |
| --- | ---: |
| Short put strike $K_P$ | ₹24,000 |
| Short call strike $K_C$ | ₹25,000 |
| Total credit $c$ | ₹160 |

Then:

$$
\text{Lower BE}=24{,}000-160=\text{₹23,840}
$$

$$
\text{Upper BE}=25{,}000+160=\text{₹25,160}
$$

At expiry:

| Underlying $S_T$ | P&L per unit |
| ---: | ---: |
| ₹23,500 | -₹340 |
| ₹23,840 | ₹0 |
| ₹24,500 | +₹160 |
| ₹25,160 | ₹0 |
| ₹25,500 | -₹340 |

Conceptual payoff shape (not a screenshot or scale-accurate rendering):

```text
P&L
 ^
 |                 ┌──────────────┐  Maximum profit = credit
 |                /                \
0+---------------●------------------●-----------------> Underlying at expiry
 |          Lower BE              Upper BE
 |       (put strike - credit) (call strike + credit)
 |             /                      \
```

## 6. Reading the interactive payoff chart

When a candidate is selected, the browser implementation:

1. Reads its spot, put strike, call strike, and total credit.
2. Calculates lower and upper breakevens using $K_P-c$ and $K_C+c$.
3. Builds 81 underlying-price samples from 90% to 110% of candidate spot.
4. Calculates expiry P&L at each sample using the short-strangle payoff equation.
5. Draws the P&L line with Plotly and adds horizontal zero-P&L, vertical spot, and vertical breakeven reference lines.
6. Updates breakeven badges and position diagnostics beside the chart.

**Visual cues:**
- The cyan curve is short-strangle expiration P&L.
- The horizontal dashed line marks zero P&L.
- The yellow dotted vertical line marks selected spot.
- The red dotted vertical lines and labels mark lower and upper breakevens.
- Above zero is profitable at expiry; below zero represents losses.

This is an **expiration payoff**, not a mark-to-market valuation before expiry. Before expiry, time value and changes in implied volatility can materially affect P&L.

## 7. Assumptions and limitations

- Black–Scholes formulas assume European exercise and idealized market conditions.
- The chart shows per-unit expiry P&L; it excludes brokerage, taxes, slippage, margin, and lot-size multiplication.
- The browser screener generates illustrative candidate values; it is not a live trading signal or order ticket.
- The displayed payoff does not reprice options using Black–Scholes at every chart point.
- Greeks change with spot, time, volatility, and rates. A Greek is a local sensitivity estimate.

This material is for educational purposes only and is not investment advice.

## 8. Source code pointers

- [`docs/index.html`](index.html) — screener controls, payoff chart container, and diagnostics markup.
- [`docs/app.js`](app.js) — `generateStockStrangles`, `updateOptionsView`, `selectStrangle`, and `renderStranglePayoff`.
- [`README.md`](../README.md) — project overview and mathematical module notes.

The payoff calculation and breakeven annotations are implemented in `renderStranglePayoff` in `docs/app.js`.
