"""Shared market data, feature, strategy, and execution logic for backtests and live sessions."""

from .engine import ChunkResult, Engine, MarketChunk
from .execution import ExecutionConfig, Simulator
from .features import FeatureConfig, FeatureFrame, FeatureSpec, Unit
from .market import PRODUCTS, BookEvents, Product, SessionCalendar, Trades
from .pipeline import Pipeline, StageFeatures
from .product_specs import ADDITIONAL_PRODUCTS
from .strategies import BiasPullback, Bracket, Strategy, make_strategy

PRODUCTS.update(ADDITIONAL_PRODUCTS)

__all__ = [
    "PRODUCTS",
    "BiasPullback",
    "BookEvents",
    "Bracket",
    "ChunkResult",
    "Engine",
    "ExecutionConfig",
    "FeatureConfig",
    "FeatureFrame",
    "FeatureSpec",
    "MarketChunk",
    "Pipeline",
    "Product",
    "SessionCalendar",
    "Simulator",
    "StageFeatures",
    "Strategy",
    "Trades",
    "Unit",
    "make_strategy",
]
