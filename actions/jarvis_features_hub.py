import importlib

FEATURE_MAP = {
    "cricket": "features.live_cricket_scores",
    "crypto": "features.crypto_live_price",
    "stocks": "features.check_current_stock_prices",
    "market": "features.market_analysis",
    "speed_test": "features.internet_speed_test",
    "flowstate": "features.flowstate",
    "iss": "features.tracks_international_space_station",
}

def run_feature(feature: str = "", **kwargs):
    key = (feature or "").strip().lower()
    mod_name = FEATURE_MAP.get(key)
    if not mod_name:
        return f"Unknown feature: {feature}. Available: {list(FEATURE_MAP.keys())}"
    mod = importlib.import_module(mod_name)
    return str(mod.execute(**kwargs))

TOOL = {
    "name": "jarvis_features_hub",
    "description": "Run Jarvis utility features: cricket, crypto, stocks, market, speed_test, flowstate, iss.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "feature": {"type": "STRING", "description": "cricket, crypto, stocks, market, speed_test, flowstate, or iss"},
            "query": {"type": "STRING", "description": "Optional symbol, team, or mode"},
        },
    },
    "handler": lambda **kw: run_feature(**kw),
}
