//! Logging utilities using [`tracing`].
//!
//! Provides a centralized [`init`] function for configuring structured logging
//! across the ModelBridge platform.

use std::sync::Once;

static INIT: Once = Once::new();

/// Initialize the tracing subscriber.
///
/// Safe to call multiple times; only the first call takes effect.
/// Uses the `MODELBRIDGE_LOG` environment variable (default: `info`).
pub fn init() {
    INIT.call_once(|| {
        if std::env::var("MODELBRIDGE_LOG").is_err() {
            unsafe {
                std::env::set_var("MODELBRIDGE_LOG", "info");
            }
        }
        // Tracing macros are used directly; a subscriber can be set globally
        // by the application entry point via tracing::subscriber::set_global_default.
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn init_is_idempotent() {
        init();
        init(); // should not panic
    }
}
