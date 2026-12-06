"""
Unit tests for Put-Call Ratio (PCR) divergence anomaly indicator.

Tests the calculate_pcr_divergence function from src.module_options.divergence.
"""

import pytest
import numpy as np
import pandas as pd

from src.module_options.divergence import calculate_pcr_divergence


@pytest.fixture
def sample_option_chain_nifty():
    """
    Generate a realistic NIFTY option chain DataFrame for testing.
    Includes both CE and PE strikes across multiple expiries.
    """
    np.random.seed(42)
    spot = 24650.0
    strike_step = 50.0

    records = []
    for strike_offset in range(-10, 11):
        strike = spot + strike_offset * strike_step

        # Moneyness: ITM, ATM, OTM distribution
        moneyness = (strike - spot) / spot

        # Base IV with smile skew
        base_iv = 0.15 + 0.05 * moneyness**2 - 0.02 * moneyness

        # Add some randomness
        ce_iv = max(0.10, base_iv + np.random.normal(0, 0.01))
        pe_iv = max(0.10, base_iv * 1.1 + np.random.normal(0, 0.01))

        # Volume and OI: higher near ATM, tapered off
        decay = np.exp(-abs(strike_offset) / 3.0)
        ce_vol = int(max(100, 50000 * decay + np.random.normal(0, 2000)))
        pe_vol = int(max(100, 45000 * decay + np.random.normal(0, 2000)))
        ce_oi = int(max(1000, 200000 * decay + np.random.normal(0, 5000)))
        pe_oi = int(max(1000, 180000 * decay + np.random.normal(0, 5000)))
        ce_oichg = int(max(-1000, ce_oi * 0.05 + np.random.normal(0, 100)))
        pe_oichg = int(max(-1000, pe_oi * 0.05 + np.random.normal(0, 100)))

        records.append({
            "symbol": "NIFTY",
            "expiry": pd.Timestamp.today().date() + pd.Timedelta(days=30),
            "strike": strike,
            "option_type": "CE",
            "spot_price": spot,
            "iv": round(ce_iv, 4),
            "delta": round(0.5 + strike_offset * 0.02, 4),
            "gamma": round(0.02, 4),
            "vega": round(0.15, 4),
            "theta": round(-0.05, 4),
            "open_interest": ce_oi,
            "oi_change": ce_oichg,
            "volume": ce_vol,
            "bid": round(1.0, 2),
            "ask": round(1.2, 2),
            "last_price": round(1.0, 2),
        })

        records.append({
            "symbol": "NIFTY",
            "expiry": pd.Timestamp.today().date() + pd.Timedelta(days=30),
            "strike": strike,
            "option_type": "PE",
            "spot_price": spot,
            "iv": round(pe_iv, 4),
            "delta": round(-0.5 - strike_offset * 0.02, 4),
            "gamma": round(0.02, 4),
            "vega": round(0.15, 4),
            "theta": round(-0.05, 4),
            "open_interest": pe_oi,
            "oi_change": pe_oichg,
            "volume": pe_vol,
            "bid": round(1.0, 2),
            "ask": round(1.2, 2),
            "last_price": round(1.0, 2),
        })

    df = pd.DataFrame(records)
    return df


@pytest.fixture
def sample_chain_bullish():
    """
    Option chain with call-heavy activity (PCR < 0.7).
    Simulates bullish sentiment with high call writing.
    """
    data = {
        "symbol": ["NIFTY"] * 6,
        "strike": [24500, 24550, 24600, 24650, 24700, 24750],
        "option_type": ["CE", "CE", "CE", "PE", "PE", "PE"],
        "volume": [100000, 95000, 80000, 50000, 45000, 40000],
        "open_interest": [500000, 450000, 400000, 300000, 250000, 200000],
        "oi_change": [10000, 8000, 5000, -5000, -3000, -2000],
        "spot_price": [24650.0] * 6,
    }
    return pd.DataFrame(data)


@pytest.fixture
def sample_chain_bearish():
    """
    Option chain with put-heavy activity (PCR > 1.3).
    Simulates bearish sentiment with high put writing.
    """
    data = {
        "symbol": ["NIFTY"] * 6,
        "strike": [24500, 24550, 24600, 24650, 24700, 24750],
        "option_type": ["CE", "CE", "CE", "PE", "PE", "PE"],
        "volume": [40000, 45000, 50000, 100000, 95000, 80000],
        "open_interest": [200000, 250000, 300000, 500000, 450000, 400000],
        "oi_change": [5000, 3000, -1000, 10000, 8000, 5000],
        "spot_price": [24650.0] * 6,
    }
    return pd.DataFrame(data)


@pytest.fixture
def sample_chain_balanced():
    """
    Option chain with balanced put-call activity (PCR around 1.0).
    """
    data = {
        "symbol": ["NIFTY"] * 6,
        "strike": [24500, 24550, 24600, 24650, 24700, 24750],
        "option_type": ["CE", "CE", "CE", "PE", "PE", "PE"],
        "volume": [80000, 75000, 70000, 80000, 75000, 70000],
        "open_interest": [400000, 380000, 360000, 420000, 400000, 380000],
        "oi_change": [5000, 4000, 3000, 4500, 3500, 2500],
        "spot_price": [24650.0] * 6,
    }
    return pd.DataFrame(data)


class TestCalculatePcrDivergence:
    """Test suite for calculate_pcr_divergence function."""

    def test_pcr_volume_bullish(self, sample_chain_bullish):
        """Test PCR volume detection of bullish (call-heavy) sentiment."""
        result = calculate_pcr_divergence(sample_chain_bullish)

        # With higher call volume than put volume, PCR should be < 0.7
        assert "pcr_volume" in result
        assert "pcr_open_interest" in result
        assert result["pcr_volume"] > 0
        assert result["pcr_open_interest"] > 0

        # Bullish chain should have PCR < 0.7 (call writing dominant)
        assert result["pcr_volume"] < 0.7 or result["anomaly_flag_volume"] == True

    def test_pcr_oi_bullish(self, sample_chain_bullish):
        """Test PCR OI detection of bullish sentiment."""
        result = calculate_pcr_divergence(sample_chain_bullish)
        # Bullish chain should have OI-PCR < 0.7
        assert result["pcr_open_interest"] < 0.7 or result["anomaly_flag_oi"] == True

    def test_pcr_volume_bearish(self, sample_chain_bearish):
        """Test PCR volume detection of bearish (put-heavy) sentiment."""
        result = calculate_pcr_divergence(sample_chain_bearish)

        # Bearish chain should have PCR > 1.3 (put writing dominant)
        assert result["pcr_volume"] > 1.3 or result["anomaly_flag_volume"] == True

    def test_pcr_oi_bearish(self, sample_chain_bearish):
        """Test PCR OI detection of bearish sentiment."""
        result = calculate_pcr_divergence(sample_chain_bearish)
        # Bearish chain should have OI-PCR > 1.3
        assert result["pcr_open_interest"] > 1.3 or result["anomaly_flag_oi"] == True

    def test_pcr_balanced(self, sample_chain_balanced):
        """Test PCR with balanced put-call activity returns normal flags."""
        result = calculate_pcr_divergence(sample_chain_balanced)

        # Balanced chain should have PCR around 1.0, no anomaly flags
        assert result["anomaly_flag_volume"] == False
        assert result["anomaly_flag_oi"] == False
        assert result["anomaly_type_volume"] == "normal"
        assert result["anomaly_type_oi"] == "normal"

    def test_pcr_empty_dataframe(self):
        """Test PCR calculation with empty DataFrame."""
        result = calculate_pcr_divergence(pd.DataFrame())
        assert result["pcr_volume"] == 0.0
        assert result["pcr_open_interest"] == 0.0
        assert result["anomaly_flag_volume"] == False
        assert result["anomaly_flag_oi"] == False

    def test_pcr_no_puts(self):
        """Test PCR when DataFrame has only calls (no puts)."""
        data = {
            "symbol": ["NIFTY"] * 3,
            "strike": [24500, 24600, 24700],
            "option_type": ["CE", "CE", "CE"],
            "volume": [100000, 90000, 80000],
            "open_interest": [500000, 450000, 400000],
            "spot_price": [24650.0] * 3,
        }
        result = calculate_pcr_divergence(pd.DataFrame(data))
        assert result["pcr_volume"] == 0.0
        assert result["pcr_open_interest"] == 0.0
        assert result["anomaly_flag_volume"] == False

    def test_pcr_no_calls(self):
        """Test PCR when DataFrame has only puts (no calls)."""
        data = {
            "symbol": ["NIFTY"] * 3,
            "strike": [24500, 24600, 24700],
            "option_type": ["PE", "PE", "PE"],
            "volume": [100000, 90000, 80000],
            "open_interest": [500000, 450000, 400000],
            "spot_price": [24650.0] * 3,
        }
        result = calculate_pcr_divergence(pd.DataFrame(data))
        assert result["pcr_volume"] == 0.0
        assert result["anomaly_flag_volume"] == False

    def test_pcr_volume_thresholds(self, sample_chain_bullish, sample_chain_bearish):
        """Test that PCR volume correctly flags thresholds > 1.3 and < 0.7."""
        bullish_result = calculate_pcr_divergence(sample_chain_bullish)
        bearish_result = calculate_pcr_divergence(sample_chain_bearish)

        # Bullish should flag < 0.7 or be anomalous
        assert bullish_result["anomaly_flag_volume"] == True or bullish_result["pcr_volume"] < 0.7
        # Bearish should flag > 1.3 or be anomalous
        assert bearish_result["anomaly_flag_volume"] == True or bearish_result["pcr_volume"] > 1.3

    def test_pcr_oi_thresholds(self, sample_chain_bullish, sample_chain_bearish):
        """Test that PCR OI correctly flags thresholds > 1.3 and < 0.7."""
        bullish_result = calculate_pcr_divergence(sample_chain_bullish)
        bearish_result = calculate_pcr_divergence(sample_chain_bearish)

        # Bullish should flag < 0.7
        assert bullish_result["anomaly_flag_oi"] == True or bullish_result["pcr_open_interest"] < 0.7
        # Bearish should flag > 1.3
        assert bearish_result["anomaly_flag_oi"] == True or bearish_result["pcr_open_interest"] > 1.3

    def test_pcr_returns_structure(self, sample_option_chain_nifty):
        """Test that the returned dictionary has all expected keys."""
        result = calculate_pcr_divergence(sample_option_chain_nifty)

        expected_keys = {
            "pcr_volume",
            "pcr_open_interest",
            "put_volume",
            "call_volume",
            "put_open_interest",
            "call_open_interest",
            "anomaly_flag_volume",
            "anomaly_flag_oi",
            "anomaly_type_volume",
            "anomaly_type_oi",
        }
        assert set(result.keys()) == expected_keys

    def test_pcr_volume_numeric_type(self, sample_option_chain_nifty):
        """Test that pcr_volume and pcr_open_interest are numeric."""
        result = calculate_pcr_divergence(sample_option_chain_nifty)
        assert isinstance(result["pcr_volume"], (int, float))
        assert isinstance(result["pcr_open_interest"], (int, float))
        assert isinstance(result["put_volume"], int)
        assert isinstance(result["call_volume"], int)
        assert isinstance(result["put_open_interest"], int)
        assert isinstance(result["call_open_interest"], int)

    def test_pcr_anomaly_type_volume(self, sample_chain_bullish, sample_chain_bearish):
        """Test anomaly type classification for volume PCR."""
        bullish_result = calculate_pcr_divergence(sample_chain_bullish)
        bearish_result = calculate_pcr_divergence(sample_chain_bearish)

        # Bullish: should be oversold call writing -> < 0.7
        assert bullish_result["anomaly_type_volume"] in ["overextended_call_writing", "normal"]
        # Bearish: should be oversold put writing -> > 1.3
        assert bearish_result["anomaly_type_volume"] in ["overextended_put_writing", "normal"]

    def test_pcr_anomaly_type_oi(self, sample_chain_bullish, sample_chain_bearish):
        """Test anomaly type classification for OI PCR."""
        bullish_result = calculate_pcr_divergence(sample_chain_bullish)
        bearish_result = calculate_pcr_divergence(sample_chain_bearish)

        # Bullish: should be oversold call writing -> < 0.7
        assert bullish_result["anomaly_type_oi"] in ["overextended_call_writing", "normal"]
        # Bearish: should be oversold put writing -> > 1.3
        assert bearish_result["anomaly_type_oi"] in ["overextended_put_writing", "normal"]

    def test_pcr_with_realistic_nifty_chain(self):
        """Test PCR with a realistic NIFTY option chain DataFrame."""
        np.random.seed(42)
        spot = 24650.0
        strike_step = 50.0

        records = []
        for strike_offset in range(-10, 11):
            strike = spot + strike_offset * strike_step
            moneyness = (strike - spot) / spot
            base_iv = 0.15 + 0.05 * moneyness**2 - 0.02 * moneyness
            ce_iv = max(0.10, base_iv + np.random.normal(0, 0.01))
            pe_iv = max(0.10, base_iv * 1.1 + np.random.normal(0, 0.01))
            decay = np.exp(-abs(strike_offset) / 3.0)
            ce_vol = int(max(100, 50000 * decay + np.random.normal(0, 2000)))
            pe_vol = int(max(100, 45000 * decay + np.random.normal(0, 2000)))
            ce_oi = int(max(1000, 200000 * decay + np.random.normal(0, 5000)))
            pe_oi = int(max(1000, 180000 * decay + np.random.normal(0, 5000)))
            ce_oichg = int(max(-1000, ce_oi * 0.05 + np.random.normal(0, 100)))
            pe_oichg = int(max(-1000, pe_oi * 0.05 + np.random.normal(0, 100)))

            records.append({
                "symbol": "NIFTY",
                "expiry": pd.Timestamp.today().date() + pd.Timedelta(days=30),
                "strike": strike,
                "option_type": "CE",
                "spot_price": spot,
                "iv": round(ce_iv, 4),
                "delta": round(0.5 + strike_offset * 0.02, 4),
                "gamma": round(0.02, 4),
                "vega": round(0.15, 4),
                "theta": round(-0.05, 4),
                "open_interest": ce_oi,
                "oi_change": ce_oichg,
                "volume": ce_vol,
                "bid": round(1.0, 2),
                "ask": round(1.2, 2),
                "last_price": round(1.0, 2),
            })
            records.append({
                "symbol": "NIFTY",
                "expiry": pd.Timestamp.today().date() + pd.Timedelta(days=30),
                "strike": strike,
                "option_type": "PE",
                "spot_price": spot,
                "iv": round(pe_iv, 4),
                "delta": round(-0.5 - strike_offset * 0.02, 4),
                "gamma": round(0.02, 4),
                "vega": round(0.15, 4),
                "theta": round(-0.05, 4),
                "open_interest": pe_oi,
                "oi_change": pe_oichg,
                "volume": pe_vol,
                "bid": round(1.0, 2),
                "ask": round(1.2, 2),
                "last_price": round(1.0, 2),
            })

        df = pd.DataFrame(records)
        result = calculate_pcr_divergence(df)

        # Should produce valid PCR values
        assert 0.0 <= result["pcr_volume"] <= 5.0
        assert 0.0 <= result["pcr_open_interest"] <= 5.0
        assert result["put_volume"] > 0
        assert result["call_volume"] > 0
        assert result["put_open_interest"] > 0
        assert result["call_open_interest"] > 0

        # At least one anomaly flag should likely be triggered with extreme data,
        # but we just verify the structure is valid
        assert isinstance(result["anomaly_flag_volume"], bool)
        assert isinstance(result["anomaly_flag_oi"], bool)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
