"""Public service metadata, never a wallet/session authorization or price proof."""
import os
from .coingecko_provider import MARKET_ASSETS


def deployed_revision():
    value=os.getenv("RENDER_GIT_COMMIT", "")
    return value if len(value)==40 and all(c in "0123456789abcdef" for c in value) else None


def public_system_status():
    return {
        "mode":"PUBLIC_SERVICE_METADATA_ONLY",
        "app":"MiniNex", "backend_api_version":"0.8.6",
        "build_commit":deployed_revision(),
        "market_assets":list(MARKET_ASSETS),
        "paper":"SIMULATION_ONLY",
        "live":"OWNER_SCOPED_VERIFICATION_REQUIRED",
        "live_and_paper_funds_shared":False,
        "wallet_authorization_verified":False,
        "market_freshness_verified":False,
        "database_readiness_verified":False,
        "transaction_submitted_by_this_endpoint":False,
        "liveness_endpoint":"/health",
        "owner_history_endpoint":"/api/live/home-history",
    }
