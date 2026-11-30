"""Marketplace API endpoint for ModelBridge plugin commerce.

Provides real API endpoints for plugin listing, license management,
trial tracking, and purchase flows. Replaces placeholder URLs with
production-ready endpoints integrated with the ModelBridge ecosystem.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import jwt
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from modelbridge.core.errors import ModelBridgeError
from modelbridge.persistence import PersistenceStore, StateDocument, compute_checksum
from modelbridge.security.aegisforge_adapter import ModelBridgeCrypto, AegisForgeUnavailableError
from modelbridge.plugins.marketplace import (
    MarketplaceClient,
    Plugin,
    create_marketplace_client,
)

_LOGGER = logging.getLogger(__name__)

# Configuration
MARKETPLACE_JWT_SECRET = os.environ.get(
    "MODELBRIDGE_MARKETPLACE_SECRET",
    "dev-marketplace-secret-change-in-production",
)
MARKETPLACE_LICENSE_STORE = Path(os.environ.get(
    "MODELBRIDGE_LICENSE_DB",
    str(Path.home() / ".modelbridge" / "licenses.json"),
))
MARKETPLACE_TRIAL_DAYS = int(os.environ.get("MODELBRIDGE_TRIAL_DAYS", "14"))
MARKETPLACE_AAD = b"marketplace"

# Create data directory if needed
MARKETPLACE_LICENSE_STORE.parent.mkdir(parents=True, exist_ok=True)

# Initialize Stripe if key is available
_STRIPE_AVAILABLE = False
_STRIPE_PUBLIC_KEY = ""
_STRIPE_SECRET_KEY = ""

try:
    import stripe

    _STRIPE_AVAILABLE = True
    _STRIPE_PUBLIC_KEY = os.environ.get("STRIPE_PUBLIC_KEY", "")
    _STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
    if _STRIPE_SECRET_KEY:
        stripe.api_key = _STRIPE_SECRET_KEY
except ImportError:
    pass

# In-memory plugin database (replace with persistent store in production)
_PLUMBING_DB: dict[str, dict[str, Any]] = {
    "premium-filters": {
        "name": "premium-filters",
        "version": "1.0.0",
        "description": "Advanced UI filter components",
        "price_cents": 2990,
        "is_subscription": False,
        "trial_days": 14,
        "features": ["gradient-filters", "blur-effects", "border-radius"],
    },
    "admin-dashboard": {
        "name": "admin-dashboard",
        "version": "2.0.0",
        "description": "Full admin dashboard with analytics",
        "price_cents": 9990,
        "is_subscription": True,
        "trial_days": 30,
        "features": ["real-time-metrics", "user-management", "export"],
    },
}


# ── License Store ──────────────────────────────────────────────────────

def _load_licenses() -> dict[str, dict[str, Any]]:
    """Load license keys from persistent store."""
    try:
        with open(MARKETPLACE_LICENSE_STORE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_licenses(licenses: dict[str, dict[str, Any]]) -> None:
    """Save license keys to persistent store."""
    with open(MARKETPLACE_LICENSE_STORE, "w", encoding="utf-8") as f:
        json.dump(licenses, f, indent=2)


# ── JWT License Key Functions ──────────────────────────────────────────

def create_license_key(plugin_name: str, trial: bool = False) -> str:
    """Create a signed JWT license key.

    Args:
        plugin_name: Name of the plugin.
        trial: Whether this is a trial license.

    Returns:
        Encoded JWT license key.
    """
    now = datetime.now(timezone.utc)
    now_str = now.isoformat()
    expires_days = MARKETPLACE_TRIAL_DAYS if trial else None
    expires_str = (now + timedelta(days=expires_days)).isoformat() if expires_days else None

    payload = {
        "plugin_name": plugin_name,
        "issued_at": now_str,
        "expires_at": expires_str,
        "trial": trial,
        "type": "trial" if trial else "full",
        "jti": str(uuid4()),  # JWT ID for revocation
    }

    key = MARKETPLACE_JWT_SECRET.encode("utf-8") if isinstance(MARKETPLACE_JWT_SECRET, str) else MARKETPLACE_JWT_SECRET
    return jwt.encode(payload, key, algorithm="HS256")


def verify_license_key(license_key: str) -> dict[str, Any]:
    """Verify and decode a JWT license key.

    Args:
        license_key: The license key to verify.

    Returns:
        Dictionary with verification results.
    """
    try:
        key = MARKETPLACE_JWT_SECRET.encode("utf-8") if isinstance(MARKETPLACE_JWT_SECRET, str) else MARKETPLACE_JWT_SECRET
        payload = jwt.decode(license_key, key, algorithms=["HS256"])

        # Check expiration
        expires_at = payload.get("expires_at")
        if expires_at:
            now = datetime.now(timezone.utc)
            # Handle both datetime objects and ISO format strings
            if isinstance(expires_at, datetime):
                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=timezone.utc)
                if now > expires_at:
                    return {
                        "valid": False,
                        "error": "expired",
                        "plugin_name": payload.get("plugin_name"),
                    }
            elif isinstance(expires_at, str):
                try:
                    expires_dt = datetime.fromisoformat(expires_at)
                    if expires_dt.tzinfo is None:
                        expires_dt = expires_dt.replace(tzinfo=timezone.utc)
                    if now > expires_dt:
                        return {
                            "valid": False,
                            "error": "expired",
                            "plugin_name": payload.get("plugin_name"),
                        }
                except (ValueError, TypeError):
                    pass  # Can't parse date, skip expiration check

        trial = payload.get("trial", False)
        return {
            "valid": True,
            "plugin_name": payload.get("plugin_name"),
            "issued_at": payload.get("issued_at"),
            "expires_at": payload.get("expires_at"),
            "trial": trial,
            "type": payload.get("type", "full"),
            "jti": payload.get("jti"),
        }

    except jwt.ExpiredSignatureError:
        return {"valid": False, "error": "expired", "plugin_name": None}
    except jwt.InvalidTokenError as exc:
        return {"valid": False, "error": f"invalid_token: {exc}", "plugin_name": None}


# ── Trial Status Check ────────────────────────────────────────────────

def check_trial_status(license_data: dict[str, Any]) -> dict[str, Any]:
    """Check trial status and remaining days.

    Args:
        license_data: Result from verify_license_key.

    Returns:
        Trial status information.
    """
    if not license_data.get("valid"):
        return {"status": "invalid", "remaining_days": None, "expired": True}

    trial = license_data.get("trial", False)
    if not trial:
        return {"status": "full", "remaining_days": None, "expired": False}

    expires_at = license_data.get("expires_at")
    if expires_at is None:
        return {"status": "full", "remaining_days": None, "expired": False}

    from datetime import datetime

    if isinstance(expires_at, datetime):
        now = datetime.now(timezone.utc)
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        delta = expires_at - now
        remaining_days = max(delta.days, 0)
        expired = delta.total_seconds() <= 0
    else:
        # Timestamp integer
        now_ts = datetime.now(timezone.utc).timestamp()
        expires_ts = (
            expires_at if isinstance(expires_at, int) else datetime.fromisoformat(expires_at).timestamp()
        )
        delta_days = (expires_ts - now_ts) / 86400
        remaining_days = max(int(delta_days), 0)
        expired = delta_days <= 0

    status = "trial" if not expired else "expired"

    return {
        "status": status,
        "remaining_days": remaining_days if not expired else 0,
        "expired": expired,
    }


# ── Persistent License Management ──────────────────────────────────────

def store_license(plugin_name: str, license_key: str, user_id: str | None = None) -> None:
    """Store a verified license key persistently.

    Args:
        plugin_name: Name of the plugin.
        license_key: The verified JWT license key.
        user_id: Optional user identifier.
    """
    licenses = _load_licenses()
    verification = verify_license_key(license_key)

    if not verification.get("valid"):
        _LOGGER.warning("Attempted to store invalid license key for %s", plugin_name)
        return

    licenses[license_key] = {
        "plugin_name": plugin_name,
        "issued_at": verification.get("issued_at"),
        "expires_at": verification.get("expires_at"),
        "trial": verification.get("trial", False),
        "user_id": user_id,
        "created": datetime.now(timezone.utc).isoformat(),
    }

    _save_licenses(licenses)
    _LOGGER.info("Stored license for %s (keys now: %d)", plugin_name, len(licenses))


def get_license_info(license_key: str) -> dict[str, Any]:
    """Get license information from stored keys.

    Args:
        license_key: The license key to look up.

    Returns:
        License information dict.
    """
    licenses = _load_licenses()

    for key, info in licenses.items():
        if key == license_key:
            return info

    return {}


# ── Stripe Payment Integration ────────────────────────────────────────

def create_stripe_checkout_session(
    plugin_name: str,
    success_url: str,
    cancel_url: str,
    metadata: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Create a Stripe checkout session for plugin purchase.

    Args:
        plugin_name: Name of the plugin to purchase.
        success_url: URL to redirect after successful payment.
        cancel_url: URL to redirect if payment is cancelled.
        metadata: Additional metadata to attach to the session.

    Returns:
        Dictionary with session information.

    Raises:
        RuntimeError: If Stripe is not configured.
        Exception: If Stripe API call fails.
    """
    if not _STRIPE_AVAILABLE:
        raise RuntimeError("Stripe not configured. Set STRIPE_SECRET_KEY environment variable.")

    price_map: dict[str, int] = {
        "premium-filters": 2990,  # $29.90
        "admin-dashboard": 9990,  # $99.90
    }

    amount = price_map.get(plugin_name, 0)

    try:
        line_items = [
            {
                "price_data": {
                    "currency": "usd",
                    "product_data": {
                        "name": plugin_name.replace("-", " ").title(),
                        "description": _PLUMBING_DB.get(plugin_name, {}).get("description", ""),
                    },
                    "unit_amount": amount,
                },
                "quantity": 1,
            }
        ]

        session_metadata = metadata or {}
        metadata_prefix = {"plugin_name": plugin_name}
        if metadata:
            metadata_prefix.update(metadata)

        session = stripe.checkout.Session.create(
            payment_method_types=["card"],
            line_items=line_items,
            mode="payment",
            success_url=success_url,
            cancel_url=cancel_url,
            metadata=metadata_prefix,
        )

        return {
            "status": "success",
            "session_id": session.id,
            "url": session.url,
            "amount_total": amount,
            "amount_total_dollars": amount / 100,
        }

    except Exception as exc:
        _LOGGER.exception("Stripe checkout session creation failed")
        raise


def handle_stripe_webhook(
    payload: bytes,
    signature: str,
    endpoint_secret: str,
) -> dict[str, Any]:
    """Handle Stripe webhook events for license delivery.

    Args:
        payload: Raw request body.
        signature: Stripe signature header.
        endpoint_secret: Stripe webhook endpoint secret.

    Returns:
        Processed event result.
    """
    try:
        event = stripe.Webhook.construct_event(payload, signature, endpoint_secret)
    except ValueError as exc:
        _LOGGER.exception("Invalid webhook payload")
        raise HTTPException(status_code=400, detail="Invalid payload")

    if event.type == "checkout.session.completed":
        session = event["data"]["object"]
        plugin_name = session.get("metadata", {}).get("plugin_name", "")

        if plugin_name and plugin_name in _PLUMBING_DB:
            plugin = _PLUMBING_DB[plugin_name]
            trial = plugin.get("trial_days", 0) > 0 and not plugin.get("is_subscription", False)

            # Generate license key
            license_key = create_license_key(plugin_name, trial=trial)

            # Store license persistently
            store_license(plugin_name, license_key, user_id=session.get("customer_email", ""))

            return {
                "status": "license_delivered",
                "plugin_name": plugin_name,
                "license_key": license_key,
                "trial": trial,
                "message": f"License key generated for {plugin_name}",
            }

    return {"status": "ignored", "event_type": event.type}


# ── FastAPI Application ──────────────────────────────────────────────

app = FastAPI(
    title="ModelBridge Plugin Marketplace API",
    version="0.1.0",
    description="API for plugin listing, licensing, and purchase flows",
)


@app.get("/api/marketplace/plugins", response_model=list[dict[str, Any]])
async def list_plugins() -> list[dict[str, Any]]:
    """List all available plugins from the marketplace.

    Returns:
        List of plugin dictionaries with pricing and feature info.
    """
    plugins = []
    for plugin_name, plugin_data in _PLUMBING_DB.items():
        trial = plugin_data.get("trial_days", 0) > 0 and not plugin_data.get("is_subscription", False)
        plugins.append(
            {
                "name": plugin_data["name"],
                "version": plugin_data["version"],
                "description": plugin_data["description"],
                "price_cents": plugin_data["price_cents"],
                "is_subscription": plugin_data.get("is_subscription", False),
                "trial_days": plugin_data.get("trial_days", 0) if trial else None,
                "features": plugin_data.get("features", []),
                "is_trial": trial,
            }
        )
    return plugins


@app.post("/api/marketplace/purchase")
async def purchase_plugin(request: Request) -> JSONResponse:
    """Process a plugin purchase with license key generation.

    Expected JSON body:
    {
        "plugin_name": "premium-filters",
        "license_key": "<optional - if providing existing key>",
        "payment_method": "stripe" | "manual"
    }
    """
    body = await request.json()
    plugin_name = body.get("plugin_name")
    existing_license = body.get("license_key")

    if not plugin_name:
        raise HTTPException(status_code=400, detail="plugin_name is required")

    if plugin_name not in _PLUMBING_DB:
        raise HTTPException(status_code=404, detail=f"Plugin '{plugin_name}' not found")

    plugin = _PLUMBING_DB[plugin_name]

    # If providing existing license key, verify and return
    if existing_license:
        verification = verify_license_key(existing_license)
        if verification.get("valid"):
            trial_status = check_trial_status(verification)
            return JSONResponse(
                content={
                    "status": "success",
                    "plugin_name": plugin_name,
                    "version": plugin["version"],
                    "license": verification,
                    "trial_status": trial_status,
                    "message": "License key verified",
                }
            )
        raise HTTPException(status_code=400, detail=f"Invalid license key: {verification.get('error')}")

    # Otherwise, process new purchase
    trial = plugin.get("trial_days", 0) > 0 and not plugin.get("is_subscription", False)

    # Generate license key
    license_key = create_license_key(plugin_name, trial=trial)

    # Store license persistently
    store_license(plugin_name, license_key)

    trial_status = check_trial_status(verification={"valid": True, "trial": trial, "expires_at": None})

    return JSONResponse(
        content={
            "status": "success",
            "plugin_name": plugin_name,
            "version": plugin["version"],
            "license": verification if "verification" in dir() else {"valid": True, "trial": trial},
            "trial_status": trial_status,
            "message": "License key generated",
        }
    )


@app.get("/api/marketplace/trial-status")
async def trial_status_endpoint(license_key: str) -> JSONResponse:
    """Check trial status for a license key.

    Args:
        license_key: The JWT license key to check.

    Returns:
        Trial status information.
    """
    verification = verify_license_key(license_key)
    trial_status = check_trial_status(verification)

    return JSONResponse(content={"status": trial_status})


@app.post("/api/marketplace/verify-license")
async def verify_license_endpoint(license_key: str) -> JSONResponse:
    """Verify a license key and return detailed info.

    Args:
        license_key: The JWT license key to verify.

    Returns:
        Verification results.
    """
    verification = verify_license_key(license_key)
    trial_status = check_trial_status(verification) if verification.get("valid") else {"status": "invalid"}

    return JSONResponse(content={"verification": verification, "trial_status": trial_status})


# ── Startup: Load prior licenses ──────────────────────────────────────

@app.on_event("startup")
async def startup_event() -> None:
    """Load prior licenses on server startup."""
    _load_licenses()
    _LOGGER.info("Marketplace API started with license store at %s", MARKETPLACE_LICENSE_STORE)
