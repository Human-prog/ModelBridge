"""Commercial marketplace API for ModelBridge plugin commerce.

Provides production-ready endpoints for plugin listing, license issuance,
verification, revocation, Stripe checkout with webhook-gated license
delivery, and entitlement enforcement on premium plugin downloads.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

import jwt
from fastapi import FastAPI, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse

_LOGGER = logging.getLogger(__name__)

_JWT_SECRET = os.environ.get("MODELBRIDGE_MARKETPLACE_SECRET")
_MIN_JWT_SECRET_BYTES = 32
if not _JWT_SECRET:
    _LOGGER.warning(
        "MODELBRIDGE_MARKETPLACE_SECRET is not set; license verification "
        "will be unavailable until it is configured"
    )
elif len(_JWT_SECRET.encode("utf-8")) < _MIN_JWT_SECRET_BYTES:
    raise RuntimeError(
        f"MODELBRIDGE_MARKETPLACE_SECRET must be at least {_MIN_JWT_SECRET_BYTES} bytes "
        f"(got {len(_JWT_SECRET.encode('utf-8'))})"
    )

_STORE_LOCK = threading.RLock()

STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
STRIPE_PUBLIC_KEY = os.environ.get("STRIPE_PUBLIC_KEY", "")
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")

try:
    import stripe

    if STRIPE_SECRET_KEY:
        stripe.api_key = STRIPE_SECRET_KEY
    _STRIPE_AVAILABLE = True
except ImportError:  # pragma: no cover - stripe is an optional dependency
    stripe = None  # type: ignore[assignment]
    _STRIPE_AVAILABLE = False


def _stripe_configured() -> bool:
    return _STRIPE_AVAILABLE and bool(STRIPE_SECRET_KEY)


LICENSE_DB_PATH = Path(
    os.environ.get(
        "MODELBRIDGE_LICENSE_DB",
        str(Path.home() / ".modelbridge" / "licenses.json"),
    )
)
MARKETPLACE_DIR = Path(
    os.environ.get(
        "MODELBRIDGE_MARKETPLACE_DIR",
        str(LICENSE_DB_PATH.parent),
    )
)
PENDING_PURCHASES_PATH = MARKETPLACE_DIR / "pending_purchases.json"

LICENSE_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
MARKETPLACE_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_TRIAL_DAYS = int(os.environ.get("MODELBRIDGE_TRIAL_DAYS", "14"))
PERPETUAL_TTL_DAYS = 3650


class MarketplaceConfigError(RuntimeError):
    """Raised when the marketplace is not configured (e.g. missing JWT secret)."""


def _require_jwt_configured() -> None:
    if not _JWT_SECRET:
        raise MarketplaceConfigError(
            "MODELBRIDGE_MARKETPLACE_SECRET is not set; marketplace is unavailable"
        )


def _iso_now() -> str:
    return datetime.now(UTC).isoformat()


def _parse_instant(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    try:
        parsed = datetime.fromisoformat(str(value))
    except (ValueError, TypeError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


_SUBSCRIPTION_PLUGINS = {"admin-dashboard", "plumbing-pro"}


def _catalog() -> dict[str, dict[str, Any]]:
    try:
        from modelbridge.plugins.marketplace.packages import (
            _PLUMBING_DB,
            PREMIUM_PLUGINS,
        )
    except Exception:
        PREMIUM_PLUGINS = {}
        _PLUMBING_DB = {}

    catalog: dict[str, dict[str, Any]] = {}
    for name, meta in PREMIUM_PLUGINS.items():
        catalog[name] = {
            **meta,
            "price_cents": int(meta.get("price_cents", 0) or 0),
            "is_subscription": bool(meta.get("is_subscription", False)),
            "trial_days": int(meta.get("trial_days", 0) or 0),
        }
    for name, meta in _PLUMBING_DB.items():
        catalog[name] = {
            **meta,
            "price_cents": int(meta.get("price_cents", 0) or 0),
            "is_subscription": bool(meta.get("is_subscription", False)),
            "trial_days": int(meta.get("trial_days", 0) or 0),
        }
    return catalog


def _load_licenses() -> dict[str, dict[str, Any]]:
    try:
        with open(LICENSE_DB_PATH, encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    licenses = data.get("licenses", data) if isinstance(data, dict) else {}
    return licenses if isinstance(licenses, dict) else {}


def _save_licenses(licenses: dict[str, dict[str, Any]]) -> None:
    tmp_path = LICENSE_DB_PATH.with_suffix(".json.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump({"licenses": licenses}, f, indent=2)
        f.write("\n")
    os.replace(tmp_path, LICENSE_DB_PATH)


def _load_pending() -> dict[str, dict[str, Any]]:
    try:
        with open(PENDING_PURCHASES_PATH, encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_pending(pending: dict[str, dict[str, Any]]) -> None:
    tmp_path = PENDING_PURCHASES_PATH.with_suffix(".json.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(pending, f, indent=2)
        f.write("\n")
    os.replace(tmp_path, PENDING_PURCHASES_PATH)


def create_license_key(
    user_id: str,
    plugin_name: str,
    *,
    trial: bool = False,
    license_type: str | None = None,
    expires_at: datetime | None = None,
    checkout_session: str | None = None,
    amount_cents: int | None = None,
    currency: str | None = None,
) -> str:
    _require_jwt_configured()

    catalog = _catalog()
    if plugin_name not in catalog:
        raise ValueError(f"Unknown plugin: {plugin_name}")

    now = datetime.now(UTC)
    if license_type is None:
        license_type = "trial" if trial else "perpetual"

    if expires_at is None:
        plugin = catalog[plugin_name]
        if license_type == "trial":
            days = plugin.get("trial_days", 0) or DEFAULT_TRIAL_DAYS
            expires_at = now + timedelta(days=days)
        elif license_type == "subscription":
            expires_at = now + timedelta(days=30)
        else:
            expires_at = now + timedelta(days=PERPETUAL_TTL_DAYS)

    jti = uuid4().hex
    payload = {
        "jti": jti,
        "sub": user_id,
        "plugin": plugin_name,
        "typ": license_type,
        "trial": bool(trial),
        "iat": int(datetime.now(UTC).timestamp()),
        "exp": expires_at,
    }
    token = jwt.encode(payload, cast(str, _JWT_SECRET), algorithm="HS256")

    entry = {
        "key": token,
        "jti": jti,
        "user_id": user_id,
        "plugin_name": plugin_name,
        "type": license_type,
        "trial": bool(trial),
        "issued_at": _iso_now(),
        "expires_at": expires_at.isoformat(),
        "revoked": False,
        "revoked_at": None,
        "checkout_session": checkout_session,
        "amount_cents": amount_cents,
        "currency": currency,
    }
    with _STORE_LOCK:
        licenses = _load_licenses()
        licenses[token] = entry
        _save_licenses(licenses)
    _LOGGER.info(
        "Issued %s license for %s -> %s (jti=%s)",
        license_type,
        plugin_name,
        user_id,
        jti,
    )
    return token


def verify_license_key(license_key: str, plugin_name: str | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "valid": False,
        "jti": None,
        "user_id": None,
        "plugin_name": None,
        "type": None,
        "trial": False,
        "expires_at": None,
        "error": None,
    }

    if not _JWT_SECRET:
        result["error"] = "marketplace not configured"
        return result

    try:
        payload = jwt.decode(license_key, _JWT_SECRET, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        result["error"] = "expired"
        return result
    except jwt.InvalidTokenError as exc:
        result["error"] = f"invalid_token: {exc}"
        return result

    exp = _parse_instant(payload.get("exp"))
    if exp is not None and datetime.now(UTC) > exp:
        result["error"] = "expired"
        return result

    licenses = _load_licenses()
    entry = licenses.get(license_key)
    if entry is None:
        result["error"] = "license not found"
        return result
    if entry.get("revoked"):
        result["error"] = "revoked"
        return result

    if plugin_name is not None and entry.get("plugin_name") != plugin_name:
        result["error"] = "plugin mismatch"
        return result

    result.update(
        {
            "valid": True,
            "jti": entry.get("jti") or payload.get("jti"),
            "user_id": entry.get("user_id") or payload.get("sub"),
            "plugin_name": entry.get("plugin_name") or payload.get("plugin"),
            "type": entry.get("type") or payload.get("typ"),
            "trial": bool(entry.get("trial", payload.get("trial", False))),
            "expires_at": entry.get("expires_at") or (exp.isoformat() if exp else None),
        }
    )
    return result


def revoke_license(license_key: str) -> bool:
    if not _JWT_SECRET:
        return False
    with _STORE_LOCK:
        licenses = _load_licenses()
        entry = licenses.get(license_key)
        if entry is None:
            try:
                payload = jwt.decode(license_key, _JWT_SECRET, algorithms=["HS256"])
                jti = payload.get("jti")
                if jti:
                    for key, ent in licenses.items():
                        if ent.get("jti") == jti:
                            entry = ent
                            license_key = key
                            break
            except jwt.InvalidTokenError:
                return False
            if entry is None:
                return False
        entry["revoked"] = True
        entry["revoked_at"] = _iso_now()
        _save_licenses(licenses)
    _LOGGER.info("Revoked license for %s (jti=%s)", entry.get("plugin_name"), entry.get("jti"))
    return True


def store_license(plugin_name: str, license_key: str, user_id: str | None = None) -> None:
    _require_jwt_configured()
    verification = verify_license_key(license_key)
    if not verification.get("valid"):
        _LOGGER.warning("Attempted to store invalid license key for %s", plugin_name)
        return
    with _STORE_LOCK:
        licenses = _load_licenses()
        licenses[license_key] = {
            "key": license_key,
            "jti": verification.get("jti"),
            "user_id": user_id,
            "plugin_name": plugin_name,
            "type": verification.get("type", "full"),
            "trial": bool(verification.get("trial", False)),
            "issued_at": verification.get("issued_at"),
            "expires_at": verification.get("expires_at"),
            "revoked": False,
            "revoked_at": None,
            "checkout_session": None,
            "amount_cents": None,
            "currency": None,
            # F-17: Provenance — record when and how the license was stored.
            "created_at": _iso_now(),
            "source": "api",
        }
        _save_licenses(licenses)


def get_license_info(license_key: str) -> dict[str, Any]:
    return _load_licenses().get(license_key, {})


def create_checkout_session(
    plugin_name: str,
    customer_email: str,
    success_url: str,
    cancel_url: str,
) -> dict[str, Any]:
    if not _stripe_configured():
        raise RuntimeError("Stripe is not configured")

    catalog = _catalog()
    if plugin_name not in catalog:
        raise ValueError(f"Unknown plugin: {plugin_name}")
    plugin = catalog[plugin_name]
    amount = int(plugin.get("price_cents", 0) or 0)
    if amount <= 0:
        raise ValueError(f"Plugin '{plugin_name}' has no purchase price")

    mode = "subscription" if plugin.get("is_subscription") else "payment"

    try:
        session = stripe.checkout.Session.create(
            mode=mode,
            line_items=[
                {
                    "price_data": {
                        "currency": "usd",
                        "unit_amount": amount,
                        "product_data": {
                            "name": plugin_name.replace("-", " ").title(),
                            "description": plugin.get("description", ""),
                        },
                    },
                    "quantity": 1,
                }
            ],
            customer_email=customer_email,
            success_url=success_url,
            cancel_url=cancel_url,
            metadata={
                "plugin_name": plugin_name,
                "customer_email": customer_email,
            },
        )
    except Exception:
        _LOGGER.exception("Stripe checkout session creation failed for %s", plugin_name)
        raise

    pending = {
        session.id: {
            "checkout_session_id": session.id,
            "plugin_name": plugin_name,
            "customer_email": customer_email,
            "amount_cents": amount,
            "currency": "usd",
            "mode": mode,
            "status": "pending",
            "created_at": _iso_now(),
            "fulfilled_at": None,
        }
    }
    pending_store = _load_pending()
    pending_store.update(pending)
    _save_pending(pending_store)

    return {
        "status": "pending",
        "session_id": session.id,
        "checkout_url": session.url,
        "amount_cents": amount,
        "currency": "usd",
        "mode": mode,
    }


def issue_license_for_session(
    checkout_session_id: str,
) -> dict[str, Any] | None:
    if not _JWT_SECRET:
        return None
    pending_store = _load_pending()
    pending = pending_store.get(checkout_session_id)
    if pending is None:
        return None
    if pending.get("status") == "fulfilled":
        for key, ent in _load_licenses().items():
            if ent.get("checkout_session") == checkout_session_id:
                return {"status": "already_fulfilled", "license_key": key}
        return {"status": "already_fulfilled", "license_key": None}

    if not _stripe_configured():
        return None
    try:
        session = stripe.checkout.Session.retrieve(checkout_session_id)
    except Exception:
        _LOGGER.exception("Failed to retrieve Stripe session %s", checkout_session_id)
        return None

    if (
        session.get("payment_status")
        if hasattr(session, "get")
        else getattr(session, "payment_status", None)
    ) != "paid":
        return None

    plugin_name = pending["plugin_name"]
    catalog = _catalog()
    plugin = catalog.get(plugin_name, {})
    mode = pending.get("mode", "payment")
    license_type = "subscription" if mode == "subscription" else "perpetual"
    trial = bool(mode == "payment" and plugin.get("trial_days", 0) > 0)

    # F-04: Reconcile Stripe charged amount with pending amount before issuing.
    session_amount = getattr(session, "amount_total", None) if session else None
    pending_amount = pending.get("amount_cents")
    if (
        session_amount is not None
        and pending_amount is not None
        and int(session_amount) != int(pending_amount)
    ):
        _LOGGER.warning(
            "Stripe amount %s does not match pending amount %s for session %s",
            session_amount,
            pending_amount,
            checkout_session_id,
        )
        return None

    license_key = create_license_key(
        user_id=pending["customer_email"],
        plugin_name=plugin_name,
        trial=trial,
        license_type=license_type,
        checkout_session=checkout_session_id,
        amount_cents=pending.get("amount_cents"),
        currency=pending.get("currency", "usd"),
    )

    pending["status"] = "fulfilled"
    pending["fulfilled_at"] = _iso_now()
    _save_pending(pending_store)
    return {
        "status": "fulfilled",
        "plugin_name": plugin_name,
        "license_key": license_key,
        "trial": trial,
        "type": license_type,
    }


def handle_stripe_webhook(
    payload: bytes,
    signature: str,
    endpoint_secret: str,
) -> dict[str, Any]:
    if not endpoint_secret:
        raise MarketplaceConfigError("STRIPE_WEBHOOK_SECRET is not configured")

    if stripe is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Stripe library unavailable",
        )

    try:
        event = stripe.Webhook.construct_event(payload, signature, endpoint_secret)
    except ValueError as exc:
        _LOGGER.exception("Invalid webhook payload")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid payload"
        ) from exc
    except stripe.error.SignatureVerificationError as exc:
        _LOGGER.exception("Invalid webhook signature")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid signature"
        ) from exc

    event_type = getattr(event, "type", None)
    if event_type is None and isinstance(event, dict):
        event_type = event.get("type")

    if event_type == "checkout.session.completed":
        data = getattr(event, "data", None)
        if data is None and isinstance(event, dict):
            data = event.get("data", {})
        session = getattr(data, "object", None)
        if session is None and isinstance(data, dict):
            session = data.get("object", {})
        session_id = getattr(session, "id", None)
        if session_id is None and isinstance(session, dict):
            session_id = session.get("id")
        result = issue_license_for_session(session_id) if session_id else None
        if result is None:
            return {
                "status": "ignored",
                "event_type": event_type,
                "reason": "no pending purchase or unpaid",
            }
        if result.get("status") == "already_fulfilled":
            return {
                "status": "already_fulfilled",
                "event_type": event_type,
                "license_key": result.get("license_key"),
            }
        return {
            "status": "license_delivered",
            "plugin_name": result.get("plugin_name"),
            "license_key": result.get("license_key"),
            "trial": result.get("trial"),
            "type": result.get("type"),
        }

    return {"status": "ignored", "event_type": event_type}


app = FastAPI(
    title="ModelBridge Plugin Marketplace API",
    version="1.0.0",
    description="Plugin listing, licensing, and purchase flows with Stripe.",
)


def _authorization_token(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header (expected: Bearer <license_key>)",
        )
    return authorization.split(" ", 1)[1].strip()


def require_license(plugin_name: str) -> Callable[[str | None], dict[str, Any]]:
    def dependency(authorization: str | None = None) -> dict[str, Any]:
        _require_jwt_configured()
        token = _authorization_token(authorization)
        # F-05: Bind the JWT bearer to the license — decode caller identity first.
        try:
            caller_payload = jwt.decode(token, cast(str, _JWT_SECRET), algorithms=["HS256"])
        except jwt.InvalidTokenError:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="invalid caller token"
            ) from None
        caller_sub = caller_payload.get("sub")
        result = verify_license_key(token, plugin_name=plugin_name)
        if not result["valid"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=result["error"] or "invalid license",
            )
        # F-05: Ensure the caller owns the license they are accessing.
        if result.get("user_id") and caller_sub and result["user_id"] != caller_sub:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="not authorized to access this license",
            )
        return result

    return dependency


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "jwt_configured": bool(_JWT_SECRET),
        "jwt_secret_adequate": bool(
            _JWT_SECRET and len(_JWT_SECRET.encode("utf-8")) >= _MIN_JWT_SECRET_BYTES
        ),
        "stripe_configured": _stripe_configured(),
        "webhook_configured": bool(STRIPE_WEBHOOK_SECRET),
        "license_store": str(LICENSE_DB_PATH),
    }


@app.get("/api/marketplace/plugins", response_model=list[dict[str, Any]])
def list_plugins() -> list[dict[str, Any]]:
    out = []
    for name, plugin in _catalog().items():
        trial = bool(plugin.get("trial_days", 0) > 0 and not plugin.get("is_subscription"))
        out.append(
            {
                "name": name,
                "version": plugin["version"],
                "description": plugin.get("description", ""),
                "category": plugin.get("category", "unknown"),
                "price_cents": int(plugin.get("price_cents", 0) or 0),
                "is_subscription": bool(plugin.get("is_subscription", False)),
                "trial_days": int(plugin.get("trial_days", 0) or 0) if trial else None,
                "features": plugin.get("features", []),
                "is_trial": trial,
            }
        )
    return out


@app.get("/api/marketplace/plugins/{plugin_name}/metadata")
def plugin_metadata(plugin_name: str) -> dict[str, Any]:
    try:
        from modelbridge.plugins.marketplace.packages import get_plugin_metadata

        metadata = get_plugin_metadata(plugin_name)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Plugin '{plugin_name}' not found",
        ) from exc
    catalog_entry = _catalog().get(plugin_name, {})
    return {
        **metadata,
        "price_cents": int(catalog_entry.get("price_cents", 0) or 0),
        "is_subscription": bool(catalog_entry.get("is_subscription", False)),
        "trial_days": int(catalog_entry.get("trial_days", 0) or 0),
    }


@app.post("/api/marketplace/purchase")
def purchase_plugin(
    body: dict[str, Any],
    authorization: str | None = Header(None),
) -> JSONResponse:
    _require_jwt_configured()
    token = _authorization_token(authorization)
    # Validate the caller's JWT token before issuing any license.
    try:
        caller_payload = jwt.decode(token, cast(str, _JWT_SECRET), algorithms=["HS256"])
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="invalid caller token"
        ) from None
    caller_sub = caller_payload.get("sub")
    if not caller_sub:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="token missing subject")

    plugin_name = body.get("plugin_name")
    success_url = body.get("success_url", "http://127.0.0.1:8765/marketplace/success")
    cancel_url = body.get("cancel_url", "http://127.0.0.1:8765/marketplace/cancel")

    if not plugin_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="plugin_name is required"
        )

    catalog = _catalog()
    if plugin_name not in catalog:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Plugin '{plugin_name}' not found",
        )

    plugin = catalog[plugin_name]
    amount = int(plugin.get("price_cents", 0) or 0)

    if amount <= 0:
        license_type = "subscription" if plugin.get("is_subscription") else "perpetual"
        trial = bool(plugin.get("trial_days", 0) > 0 and not plugin.get("is_subscription"))
        # Bind the license to the authenticated caller, not an arbitrary email.
        license_key = create_license_key(
            user_id=caller_sub,
            plugin_name=plugin_name,
            trial=trial,
            license_type=license_type,
        )
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "status": "issued",
                "plugin_name": plugin_name,
                "license_key": license_key,
                "type": license_type,
                "trial": trial,
                "message": "License issued (free plugin)",
            },
        )

    if not _stripe_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Stripe is not configured",
        )
    try:
        result = create_checkout_session(
            plugin_name=plugin_name,
            customer_email=caller_sub,
            success_url=success_url,
            cancel_url=cancel_url,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return JSONResponse(status_code=status.HTTP_200_OK, content=result)


@app.post("/api/marketplace/stripe-webhook")
async def stripe_webhook(request: Request) -> JSONResponse:
    _require_jwt_configured()
    if not STRIPE_WEBHOOK_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="STRIPE_WEBHOOK_SECRET is not configured",
        )
    signature = request.headers.get("stripe-signature", "")
    body = await request.body()
    result = handle_stripe_webhook(body, signature, STRIPE_WEBHOOK_SECRET)
    return JSONResponse(status_code=status.HTTP_200_OK, content=result)


@app.post("/api/marketplace/license/verify")
def verify_license_endpoint(body: dict[str, Any]) -> JSONResponse:
    _require_jwt_configured()
    license_key = body.get("license_key")
    if not license_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="license_key is required"
        )
    result = verify_license_key(license_key, plugin_name=body.get("plugin_name"))
    return JSONResponse(content=result)


@app.post("/api/marketplace/license/revoke")
def revoke_license_endpoint(
    body: dict[str, Any], authorization: str | None = Header(None)
) -> JSONResponse:
    _require_jwt_configured()
    token = _authorization_token(authorization)
    payload = jwt.decode(token, cast(str, _JWT_SECRET), algorithms=["HS256"])
    caller_sub = payload.get("sub")
    license_key = body.get("license_key")
    if not license_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="license_key is required"
        )
    with _STORE_LOCK:
        licenses = _load_licenses()
        entry = licenses.get(license_key)
        if entry is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="license not found")
        if entry.get("user_id") != caller_sub:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="not authorized to revoke this license",
            )
    revoked = revoke_license(license_key)
    return JSONResponse(content={"revoked": revoked})


@app.post("/api/marketplace/verify-license")
def verify_license_endpoint_post(body: dict[str, Any]) -> JSONResponse:
    _require_jwt_configured()
    license_key = body.get("license_key")
    if not license_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="license_key is required"
        )
    result = verify_license_key(license_key, plugin_name=body.get("plugin_name"))
    return JSONResponse(content=result)


@app.post("/api/marketplace/trial-status")
def trial_status_endpoint(body: dict[str, Any]) -> JSONResponse:
    _require_jwt_configured()
    license_key = body.get("license_key")
    if not license_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="license_key is required"
        )
    verification = verify_license_key(license_key)
    if not verification.get("valid"):
        return JSONResponse(content={"status": "invalid", "error": verification.get("error")})
    trial = bool(verification.get("trial"))
    expires = _parse_instant(verification.get("expires_at"))
    if not trial or expires is None:
        return JSONResponse(content={"status": "full", "remaining_days": None, "expired": False})
    remaining = (expires - datetime.now(UTC)).total_seconds() / 86400
    expired = remaining <= 0
    return JSONResponse(
        content={
            "status": "expired" if expired else "trial",
            "remaining_days": max(int(remaining), 0),
            "expired": expired,
        }
    )


@app.get("/api/marketplace/plugins/{plugin_name}/download")
def download_plugin(
    plugin_name: str,
    authorization: str | None = Header(None),
) -> JSONResponse:
    catalog_entry = _catalog().get(plugin_name)
    if catalog_entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Plugin '{plugin_name}' not found",
        )

    amount = int(catalog_entry.get("price_cents", 0) or 0)
    is_subscription = bool(catalog_entry.get("is_subscription", False))

    if amount <= 0 and not is_subscription:
        return JSONResponse(
            content={
                "name": plugin_name,
                "download_url": f"/api/marketplace/plugins/{plugin_name}/download",
                "encrypted": False,
                "license_required": False,
            }
        )

    _require_jwt_configured()
    token = _authorization_token(authorization)
    result = verify_license_key(token, plugin_name=plugin_name)
    if not result["valid"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=result["error"] or "invalid license",
        )
    return JSONResponse(
        content={
            "name": plugin_name,
            "download_url": f"/api/marketplace/plugins/{plugin_name}/download",
            "encrypted": True,
            "license_required": True,
            "license_valid": True,
            "user_id": result.get("user_id"),
            "type": result.get("type"),
            "trial": result.get("trial"),
        }
    )


def _validate_jwt_secret() -> None:
    if _JWT_SECRET:
        n_bytes = len(_JWT_SECRET.encode("utf-8"))
        if n_bytes < _MIN_JWT_SECRET_BYTES:
            raise MarketplaceConfigError(
                "MODELBRIDGE_MARKETPLACE_SECRET is "
                f"{n_bytes} bytes; HS256 requires at least "
                f"{_MIN_JWT_SECRET_BYTES} bytes (RFC 7518 §3.2)"
            )


@app.on_event("startup")
def startup_event() -> None:
    _load_licenses()
    _validate_jwt_secret()
    _LOGGER.info("Marketplace API started; license store at %s", LICENSE_DB_PATH)
    _LOGGER.info("Billing store at %s", MARKETPLACE_DIR)


from modelbridge.plugins.marketplace import billing as _billing  # noqa: E402

app.include_router(_billing.router)
