Marketplace and Payment Safety Review
=====================================

MarketBridge Phase 3.1 — Task 6
Status: Review only. No transactions initiated, no credentials configured,
no payment providers connected.
Date: 2026-12-03

1. Executive Summary
--------------------

The marketplace plugin (`src/modelbridge/plugins/marketplace/`) contains real
Stripe payment integration code (`create_stripe_checkout_session`,
`handle_stripe_webhook`, a `buy` CLI command, and a `purchase` API endpoint).
However, the marketplace FastAPI app is NOT mounted in the main ModelBridge
server (`LocalAPIServer`), so none of these endpoints are served in the current
release. Stripe is also gated behind the `STRIPE_SECRET_KEY` environment
variable, which is unset by default.

Recommendation: Keep marketplace/payment functionality DISABLED for the initial
OSS release. Gate it behind an explicit opt-in flag, remove the hardcoded dev
secret, add authentication to all marketplace endpoints, and separate test/prod
configuration before any commercial use.

2. What Exists
---------------

2.1 Files
- `src/modelbridge/plugins/marketplace/api.py` — FastAPI app with payment endpoints
- `src/modelbridge/plugins/marketplace/cli.py` — CLI commands (list, buy, purchase, license)
- `src/modelbridge/plugins/marketplace/packages.py` — Plugin DB and encryption helpers
- `src/modelbridge/plugins/marketplace/__init__.py` — Package exports

2.2 Endpoints (defined but NOT mounted in main server)
- `GET /api/marketplace/plugins` — lists plugins with pricing (no auth)
- `POST /api/marketplace/purchase` — processes purchases (no auth)
- `GET /api/marketplace/trial-status` — trial status (no auth)
- `POST /api/marketplace/verify-license` — license verification (no auth)
- `POST /api/marketplace/stripe/checkout` — Stripe checkout session (if Stripe configured)
- `POST /api/marketplace/stripe/webhook` — Stripe webhook handler (if Stripe configured)

2.3 CLI commands
- `modelbridge marketplace list` — lists plugins via HTTP
- `modelbridge marketplace buy <plugin>` — prints Stripe checkout info (does NOT charge)
- `modelbridge marketplace purchase <plugin> [license_key]` — purchases via API
- `modelbridge marketplace license` — checks license status

3. Safety Findings
-------------------

Finding 1: Payment code is real but not executable in the default release.
- `create_stripe_checkout_session()` calls the live Stripe API
- Gated: `if not _STRIPE_AVAILABLE: raise RuntimeError(...)` — Stripe only
  initialized when `STRIPE_SECRET_KEY` env var is set
- The marketplace FastAPI `app` is never imported or mounted by `LocalAPIServer`
- The `buy` CLI command prints "Redirecting to Stripe checkout..." but does not
  actually create a checkout session or charge a card (stub UI layer)
  Result: No payment can be processed through `modelbridge serve` as shipped.

Finding 2: No authentication on marketplace endpoints.
- All six endpoints lack any auth dependency
- `list_plugins` returns pricing data to any caller
- `purchase_plugin` processes purchases with no authorization check
- If mounted, any process on localhost could trigger purchases

Finding 3: Hardcoded development JWT secret.
- `MARKETPLACE_JWT_SECRET` defaults to `"dev-marketplace-secret-change-in-production"`
- This is a hardcoded secret shipped in source code
- Used to sign/verify license JWTs

Finding 4: Test and production configuration are not separated.
- Same endpoints, same price_map ($29.90, $99.90), same DB for test and prod
- No `MODELBRIDGE_ENV` or `STRIPE_ENV`-based gating
- No separate test-mode flag for Stripe

Finding 5: No credentials or payment provider configured by default.
- `STRIPE_SECRET_KEY` and `STRIPE_PUBLIC_KEY` are unset by default
- No Stripe account connected
- No payment credentials stored locally

4. Accessibility Without Authorization
---------------------------------------

The marketplace endpoints are not served by the running server, so they are not
accessible at all in the default release. If a user manually mounts the
marketplace app, all endpoints are reachable without authentication on
`127.0.0.1:8765` (loopback only). The `buy` CLI command can be invoked by any
local user but does not complete a payment.

5. Commercial Boundary Recommendation
--------------------------------------

For the initial OSS release (0.6.0):

1. DISABLE marketplace/payment by default. Do not mount the marketplace FastAPI
   app in `LocalAPIServer`. Do not register `buy`/`purchase` CLI commands in
   the default CLI entry point.

2. If marketplace is included in a future release, gate it behind an explicit
   opt-in: `MODELBRIDGE_ENABLE_MARKETPLACE=1` environment variable or a
   `--enable-marketplace` CLI flag.

3. Remove the hardcoded `dev-marketplace-secret-change-in-production` default.
   Require `MODELBRIDGE_MARKETPLACE_SECRET` to be set explicitly.

4. Add authentication to all marketplace endpoints (require a valid session or
   API key before listing plugins or processing purchases).

5. Separate test and production configuration:
   - `STRIPE_SECRET_KEY_TEST` / `STRIPE_SECRET_KEY_LIVE`
   - `MODELBRIDGE_MARKETPLACE_ENV=test|prod`
   - Never use test keys in production or vice versa

6. Do not initiate transactions, store payment credentials, or connect payment
   providers in the OSS release. License verification (offline, local) is
   acceptable; payment processing is not.

6. References
-------------

- `src/modelbridge/plugins/marketplace/api.py` (lines 27, 46-53, 300-410)
- `src/modelbridge/plugins/marketplace/cli.py` (lines 165-203)
- `pyproject.toml` — `[project.optional-dependencies] marketplace`
- `SECURITY.md` — credential and cryptography policy