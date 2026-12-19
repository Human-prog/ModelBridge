//! Authentication module for ModelBridge.
//!
//! Provides identity management, session handling, JWT tokens, TOTP 2FA,
//! password hashing, and constant-time comparisons — all ported from the
//! Python `modelbridge.auth` service with equivalent security guarantees.
//!
//! # Design principles
//!
//! - **Fail-closed**: invalid or missing credentials resolve to `None`.
//! - **No plaintext secrets**: tokens are stored as SHA-256 hashes.
//! - **Single-use tokens**: verification and reset tokens are consumed.
//! - **Session revocation**: sessions are persisted keyed by `jti`.
//! - **TOTP replay protection**: persistent per-principal counter state.
//! - **mTLS fail-closed**: no bearer fallback when client cert is required.

pub mod jwt;
pub mod password;
pub mod principal;
pub mod session;
pub mod totp;

pub use jwt::{JwtClaims, JwtManager};
pub use principal::Principal;
pub use session::SessionManager;
pub use totp::{TotpManager, TotpState};
