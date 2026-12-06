"""
Intraday Open Interest (OI) Divergence Metric and Anomaly Detector.
Tracks asymmetric OI buildup relative to underlying spot price movement.
"""

import pandas as pd
from typing import Dict, Any
from datetime import datetime


def compute_oi_divergence(
    df_chain: pd.DataFrame,
    spot_return_pct: float = 0.25,
    anomaly_threshold: float = 20.0
) -> pd.DataFrame:
    """
    Compute OI Divergence metric across all strikes in an option chain.

    Formula:
    Divergence = OI_Change_Pct - (Directional_Sign * Spot_Return_Pct * Sensitivity)
    Flags strikes with unusual institutional accumulation / writing.
    """
    if df_chain.empty:
        return pd.DataFrame()

    df = df_chain.copy()

    records = []
    for _, row in df.iterrows():
        oi = float(row.get("open_interest", 1))
        oi_change = float(row.get("oi_change", 0))
        strike = float(row.get("strike", 0))
        opt_type = str(row.get("option_type", "CE")).upper()
        spot_price = float(row.get("spot_price", 0))
        symbol = str(row.get("symbol", "NIFTY"))

        # Base OI before change
        base_oi = max(1000.0, oi - oi_change)
        oi_change_pct = (oi_change / base_oi) * 100.0

        # Expected direction of writing:
        # CE writing surges when market is bearish / resistance forms (-1 sign)
        # PE writing surges when market is bullish / support forms (+1 sign)
        sign = 1.0 if opt_type in ["PE", "PUT"] else -1.0

        # Divergence metric: positive indicates anomalous accumulation against price trend
        divergence = oi_change_pct - (sign * spot_return_pct * 3.0)

        flag_anomaly = abs(divergence) >= anomaly_threshold and abs(oi_change) > 10000

        records.append({
            "symbol": symbol,
            "strike": strike,
            "option_type": opt_type,
            "spot_price": spot_price,
            "spot_return_pct": round(spot_return_pct, 2),
            "oi_change_pct": round(oi_change_pct, 2),
            "divergence_metric": round(divergence, 2),
            "flag_anomaly": bool(flag_anomaly),
            "recorded_at": datetime.now(),
        })

    return pd.DataFrame(records)


def calculate_pcr_divergence(options_df: pd.DataFrame) -> Dict[str, Any]:
    """
    Compute Put-Call Ratio (PCR) divergence anomaly indicator.

    PCR by volume = Put Volume / Call Volume
    PCR by open interest = Put Open Interest / Call Open Interest

    In options market microstructure, the PCR by open interest (OI) serves
    as a key contrarian sentiment indicator. When PCR sharply diverges from
    underlying spot returns, it signals institutional writing imbalances.

    Anomaly flags:
    - PCR > 1.3: Unusual put writing (potential bearish extreme)
    - PCR < 0.7: Unusual call writing (potential bullish extreme)

    Parameters
    ----------
    options_df : pd.DataFrame
        Option chain DataFrame with columns: option_type, volume, open_interest,
        oi_change, spot_price. Typically parsed from NSE option chain data.

    Returns
    -------
    Dict[str, Any]
        Dictionary containing PCR metrics and anomaly flags:
        - pcr_volume: Volume-weighted PCR (float)
        - pcr_open_interest: Open-interest-weighted PCR (float)
        - put_volume: Total put volume (int)
        - call_volume: Total call volume (int)
        - put_open_interest: Total put open interest (int)
        - call_open_interest: Total call open interest (int)
        - anomaly_flag_volume: Anomaly flag for volume-based PCR (bool)
        - anomaly_flag_oi: Anomaly flag for OI-based PCR (bool)
        - anomaly_type_volume: Description of volume-based anomaly (str)
        - anomaly_type_oi: Description of OI-based anomaly (str)
    """
    if options_df.empty:
        return {
            "pcr_volume": 0.0,
            "pcr_open_interest": 0.0,
            "put_volume": 0,
            "call_volume": 0,
            "put_open_interest": 0,
            "call_open_interest": 0,
            "anomaly_flag_volume": False,
            "anomaly_flag_oi": False,
            "anomaly_type_volume": "normal",
            "anomaly_type_oi": "normal",
        }

    # Separate puts and calls
    puts = options_df[options_df["option_type"] == "PE"]
    calls = options_df[options_df["option_type"] == "CE"]

    if puts.empty or calls.empty:
        return {
            "pcr_volume": 0.0,
            "pcr_open_interest": 0.0,
            "put_volume": int(puts["volume"].sum()) if not puts.empty else 0,
            "call_volume": int(calls["volume"].sum()) if not calls.empty else 0,
            "put_open_interest": int(puts["open_interest"].sum()) if not puts.empty else 0,
            "call_open_interest": int(calls["open_interest"].sum()) if not calls.empty else 0,
            "anomaly_flag_volume": False,
            "anomaly_flag_oi": False,
            "anomaly_type_volume": "normal",
            "anomaly_type_oi": "normal",
        }

    # PCR by volume: Put Volume / Call Volume
    put_vol = float(puts["volume"].sum())
    call_vol = float(calls["volume"].sum())
    pcr_volume = put_vol / call_vol if call_vol > 0 else 0.0

    # PCR by open interest: Put Open Interest / Call Open Interest
    put_oi = float(puts["open_interest"].sum())
    call_oi = float(calls["open_interest"].sum())
    pcr_oi = put_oi / call_oi if call_oi > 0 else 0.0

    # Anomaly flags based on thresholds
    anomaly_flag_volume = pcr_volume > 1.3 or pcr_volume < 0.7
    anomaly_flag_oi = pcr_oi > 1.3 or pcr_oi < 0.7

    # Determine anomaly type
    if pcr_volume > 1.3:
        anomaly_type_volume = "overextended_put_writing"
    elif pcr_volume < 0.7:
        anomaly_type_volume = "overextended_call_writing"
    else:
        anomaly_type_volume = "normal"

    if pcr_oi > 1.3:
        anomaly_type_oi = "overextended_put_writing"
    elif pcr_oi < 0.7:
        anomaly_type_oi = "overextended_call_writing"
    else:
        anomaly_type_oi = "normal"

    return {
        "pcr_volume": round(pcr_volume, 4),
        "pcr_open_interest": round(pcr_oi, 4),
        "put_volume": int(put_vol),
        "call_volume": int(call_vol),
        "put_open_interest": int(put_oi),
        "call_open_interest": int(call_oi),
        "anomaly_flag_volume": bool(anomaly_flag_volume),
        "anomaly_flag_oi": bool(anomaly_flag_oi),
        "anomaly_type_volume": anomaly_type_volume,
        "anomaly_type_oi": anomaly_type_oi,
    }
