"""
Realized Variance and Volatility computation from intraday high-frequency log returns.
Implements Realized Variance (RV), Realized Volatility, Bipower Variation (BV), and Jump Decomposition.
"""

import numpy as np
import pandas as pd

# Barndorff-Nielsen and Shephard (2004) constant mu_1 = sqrt(2/pi)
MU_1_INV_SQ = np.pi / 2.0  # approximately 1.5707963


def compute_daily_realized_volatility(df_intraday: pd.DataFrame) -> pd.DataFrame:
    """
    Compute daily realized variance metrics from intraday OHLCV bars.

    Returns DataFrame with columns:
    [symbol, date, rv_daily, rv_annualized, bv_daily, jump_component, close_price]
    """
    if df_intraday.empty:
        return pd.DataFrame()

    df = df_intraday.copy()

    # Ensure datetime parsing
    if "datetime" in df.columns:
        df["datetime"] = pd.to_datetime(df["datetime"])
        df["date"] = df["datetime"].dt.date
    elif "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"]).dt.date
    else:
        raise ValueError("Intraday data must contain 'datetime' or 'date' column.")

    symbol = df["symbol"].iloc[0] if "symbol" in df.columns else "UNKNOWN"
    df = df.sort_values("datetime" if "datetime" in df.columns else "date")

    daily_results = []
    for day, group in df.groupby("date"):
        if len(group) < 3:
            continue

        prices = group["close"].values.astype(float)

        valid_mask = (
            np.isfinite(prices[:-1])
            & np.isfinite(prices[1:])
            & (prices[:-1] > 0)
            & (prices[1:] > 0)
        )

        if not np.any(valid_mask):
            continue

        # Preserve return positions so BV never bridges missing observations.
        log_returns = np.full(len(prices) - 1, np.nan, dtype=float)
        log_returns[valid_mask] = np.log(prices[1:][valid_mask]) - np.log(
            prices[:-1][valid_mask]
        )

        valid_returns = log_returns[np.isfinite(log_returns)]

        if len(valid_returns) < 2:
            continue

        # 1. Realized Variance: sum of squared valid log returns.
        rv_daily = float(np.sum(valid_returns**2))

        # 2. Bipower Variation: use only genuinely adjacent valid returns.
        abs_ret = np.abs(log_returns)
        adjacent_valid = np.isfinite(abs_ret[:-1]) & np.isfinite(abs_ret[1:])
        bv_daily = float(
            MU_1_INV_SQ
            * np.sum(abs_ret[:-1][adjacent_valid] * abs_ret[1:][adjacent_valid])
        )

        # 3. Jump Component.
        jump_comp = max(0.0, rv_daily - bv_daily)

        # 4. Annualized Realized Volatility.
        rv_ann = float(np.sqrt(rv_daily * 252.0))

        # Use the latest valid positive closing price.
        valid_prices = prices[np.isfinite(prices) & (prices > 0)]
        last_close = float(valid_prices[-1])

        daily_results.append(
            {
                "symbol": symbol,
                "date": day,
                "rv_daily": rv_daily,
                "rv_annualized": rv_ann,
                "bv_daily": bv_daily,
                "jump_component": jump_comp,
                "close_price": last_close,
            }
        )

    res_df = pd.DataFrame(daily_results)
    if not res_df.empty:
        res_df = res_df.sort_values("date").reset_index(drop=True)
    return res_df


def compute_realized_volatility_universe(
    intraday_dict: dict[str, pd.DataFrame],
) -> dict[str, pd.DataFrame]:
    """
    Compute daily realized volatility series for all symbols in the universe dictionary.
    """
    rv_dict = {}
    for symbol, df_intraday in intraday_dict.items():
        rv_df = compute_daily_realized_volatility(df_intraday)
        if not rv_df.empty:
            rv_dict[symbol] = rv_df
    return rv_dict
