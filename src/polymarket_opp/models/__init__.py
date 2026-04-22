"""Model registry. Import models and register in ALL_MODELS."""
from __future__ import annotations

from .base import Model, ModelInputs, SIGNAL_COLUMNS
from .base_rate_fair_price import BaseRateFairPriceModel
from .momentum_continuation import MomentumContinuationModel
from .path_reversion import PathReversionModel
from .stale_extreme import StaleExtremeModel
from .volume_price_divergence import VolumePriceDivergenceModel


ALL_MODELS: list[type[Model]] = [
    BaseRateFairPriceModel,
    PathReversionModel,
    VolumePriceDivergenceModel,
    StaleExtremeModel,
    MomentumContinuationModel,
]


def load_all() -> list[Model]:
    return [cls() for cls in ALL_MODELS]


__all__ = [
    "Model",
    "ModelInputs",
    "SIGNAL_COLUMNS",
    "ALL_MODELS",
    "load_all",
    "BaseRateFairPriceModel",
    "PathReversionModel",
    "VolumePriceDivergenceModel",
    "StaleExtremeModel",
    "MomentumContinuationModel",
]
