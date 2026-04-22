"""Model ABC + shared utilities.

Each analytical lens is a subclass of `Model`. The contract is deliberately
minimal: a model receives price_history + markets (and optionally trades /
events once those ingests land) and returns a signals dataframe that the
backtest harness consumes.

No look-ahead: for each market, signals must only be computable from data
available at the signal_ts. Concretely, when a model computes a feature for
time t, it must only look at observations with timestamp <= t. The base
class exposes `rolling_up_to(...)` as a safe way to enforce this.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


SIGNAL_COLUMNS: tuple[str, ...] = ("market_id", "signal_ts", "side", "confidence", "rationale")


@dataclass
class ModelInputs:
    price_history: pd.DataFrame  # market_id, timestamp, yes_price, (+volume cols)
    markets: pd.DataFrame        # market_id, category, closed_at, ...
    trades: pd.DataFrame | None = None
    events: pd.DataFrame | None = None


class Model(ABC):
    name: str = ""
    version: str = "0.1"

    @abstractmethod
    def describe(self) -> dict[str, Any]:
        """Return {name, theory, params}. Used in report generation."""

    @abstractmethod
    def generate_signals(self, inputs: ModelInputs) -> pd.DataFrame:
        """Return DataFrame with columns SIGNAL_COLUMNS.

        Implementations MUST:
          - Only use data with timestamp <= signal_ts per market.
          - Populate `rationale` with a small json-serializable dict explaining
            the trigger (feature values, thresholds, etc.).
          - Not raise on empty inputs: return an empty frame with the right schema.
        """

    # ---- helpers -----------------------------------------------------------

    @staticmethod
    def empty_signals() -> pd.DataFrame:
        return pd.DataFrame({c: pd.Series(dtype="object") for c in SIGNAL_COLUMNS})

    @staticmethod
    def validate_signals(signals: pd.DataFrame) -> None:
        missing = set(SIGNAL_COLUMNS) - set(signals.columns)
        if missing:
            raise ValueError(f"model returned signals missing columns: {missing}")
        if not signals.empty and not set(signals["side"]).issubset({"YES", "NO"}):
            raise ValueError("signals.side must be in {YES, NO}")
