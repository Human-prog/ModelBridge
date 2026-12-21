//! REST connector implementation.
//!
//! Ported from Python `modelbridge.integration.rest_connector`.
//!
//! Connects ModelBridge to REST/JSON APIs using reqwest (blocking client,
//! since the connector trait methods are synchronous).
//! Type: ``ConnectorType::REST``.
//!
//! Capabilities are declared at construction time; each declared endpoint
//! becomes a ``ConnectorCapability`` with interface ``rest.<method>.<path>``
//! (for example ``rest.GET./users``). The connector never stores raw secrets:
//! credentials are referenced by ``credential_ref`` and resolved by the caller.
//!
//! Invoke supports:
//!   * ``method``/``path`` (from capability metadata, overridable via params)
//!   * ``body`` or ``json`` for request payloads
//!   * extra query parameters passed as top-level params (except reserved keys
//!     ``body``, ``json``, ``headers``, ``method``, ``path``)

use chrono::Utc;
use reqwest::header::{HeaderMap, HeaderValue};
use serde_json::Value;
use std::time::Instant;
use url::Url;

use crate::ConnectorAdapter;
use crate::error::ConnectorError;
use crate::models::{
    AuthScheme, CapabilityState, ConnectorCallResult, ConnectorCapability, ConnectorDescriptor,
    ConnectorHealth, ConnectorType,
};

const RESERVED_PARAMS: &[&str] = &["body", "json", "headers", "method", "path"];

/// REST connector for calling REST/JSON APIs.
///
/// Spawns no subprocess. All I/O goes through ``reqwest`` blocking client with
/// configurable timeouts. Health checks perform a GET against the base URL and
/// report reachability as contract data.
pub struct RESTConnector {
    connector_id: String,
    base_url: String,
    display_name: String,
    auth_scheme: AuthScheme,
    credential_ref: Option<String>,
    capabilities: Vec<ConnectorCapability>,
    timeout: std::time::Duration,
    headers: HeaderMap,
    client: reqwest::blocking::Client,
}

impl RESTConnector {
    /// Create a new REST connector.
    ///
    /// # Errors
    /// Returns `ConnectorError::Unreachable` if the base URL is invalid.
    pub fn new(
        connector_id: &str,
        base_url: &str,
        display_name: Option<&str>,
        auth_scheme: AuthScheme,
        credential_ref: Option<&str>,
        capabilities: Vec<ConnectorCapability>,
        timeout_secs: f64,
        headers: Option<&[(String, String)]>,
    ) -> Result<Self, ConnectorError> {
        let parsed = Url::parse(base_url)
            .map_err(|e| ConnectorError::Unreachable(format!("invalid base URL: {e}")))?;
        if parsed.scheme() != "http" && parsed.scheme() != "https" {
            return Err(ConnectorError::Unreachable(format!(
                "REST connector base_url must use http or https scheme, got: {}",
                parsed.scheme()
            )));
        }
        if parsed.host().is_none() {
            return Err(ConnectorError::Unreachable(format!(
                "REST connector base_url must include a host, got: {base_url}"
            )));
        }

        let client = reqwest::blocking::ClientBuilder::new()
            .timeout(std::time::Duration::from_secs_f64(timeout_secs))
            .build()
            .map_err(|e| {
                ConnectorError::Unreachable(format!("failed to create HTTP client: {e}"))
            })?;

        let base_url = base_url.trim_end_matches('/').to_string();

        let mut header_map = HeaderMap::new();
        if let Some(h) = headers {
            for (k, v) in h {
                if let (Ok(hn), Ok(hv)) = (
                    k.as_str().parse::<reqwest::header::HeaderName>(),
                    HeaderValue::from_str(v),
                ) {
                    header_map.insert(hn, hv);
                }
            }
        }

        Ok(Self {
            connector_id: connector_id.to_string(),
            base_url,
            display_name: display_name.unwrap_or(connector_id).to_string(),
            auth_scheme,
            credential_ref: credential_ref.map(|s| s.to_string()),
            capabilities,
            timeout: std::time::Duration::from_secs_f64(timeout_secs),
            headers: header_map,
            client,
        })
    }

    fn descriptor_value(&self) -> ConnectorDescriptor {
        ConnectorDescriptor {
            id: self.connector_id.clone(),
            name: self.display_name.clone(),
            r#type: self.connector_type(),
            version: "1.0.0".to_string(),
            state: CapabilityState::Unknown,
            capabilities: self.capabilities.clone(),
            auth_scheme: self.auth_scheme,
            base_url: Some(self.base_url.clone()),
            credential_ref: self.credential_ref.clone(),
            metadata: serde_json::json!({ "timeout": self.timeout.as_secs_f64() }),
            verified_at: None,
        }
    }
}

impl ConnectorAdapter for RESTConnector {
    fn connector_id(&self) -> &str {
        &self.connector_id
    }

    fn display_name(&self) -> &str {
        &self.display_name
    }

    fn connector_type(&self) -> crate::models::ConnectorType {
        ConnectorType::REST
    }

    fn descriptor(&self) -> crate::models::ConnectorDescriptor {
        self.descriptor_value()
    }

    fn health_check(&self) -> ConnectorHealth {
        let start = Instant::now();
        let result = self
            .client
            .get(&self.base_url)
            .headers(self.headers.clone())
            .timeout(std::time::Duration::from_secs(5))
            .send();

        match result {
            Ok(resp) => {
                let latency_ms = start.elapsed().as_secs_f64() * 1000.0;
                ConnectorHealth {
                    connector_id: self.connector_id.clone(),
                    reachable: true,
                    latency_ms: Some(latency_ms),
                    message: format!("REST endpoint reachable (HTTP {})", resp.status()),
                    checked_at: Utc::now().to_rfc3339(),
                }
            }
            Err(e) => {
                let latency_ms = start.elapsed().as_secs_f64() * 1000.0;
                ConnectorHealth {
                    connector_id: self.connector_id.clone(),
                    reachable: false,
                    latency_ms: Some(latency_ms),
                    message: format!("REST endpoint unreachable: {e}"),
                    checked_at: Utc::now().to_rfc3339(),
                }
            }
        }
    }

    fn list_capabilities(&self) -> Vec<ConnectorCapability> {
        self.capabilities.clone()
    }

    fn invoke(
        &self,
        capability_id: &str,
        params: Value,
    ) -> Result<ConnectorCallResult, crate::error::ConnectorError> {
        let start = Instant::now();
        let cap = self
            .capabilities
            .iter()
            .find(|c| c.id == capability_id)
            .ok_or_else(|| {
                ConnectorError::Unreachable(format!("unknown capability: {capability_id}"))
            })?;

        let method: String = params
            .get("method")
            .and_then(|v| v.as_str())
            .or_else(|| cap.metadata.get("method").and_then(|v| v.as_str()))
            .unwrap_or("GET")
            .to_string();

        let path: String = params
            .get("path")
            .and_then(|v| v.as_str())
            .or_else(|| cap.metadata.get("path").and_then(|v| v.as_str()))
            .unwrap_or("/")
            .to_string();

        let url = format!("{}{}", self.base_url, path);

        let query_params: Vec<(String, String)> = params
            .as_object()
            .map(|m| {
                m.iter()
                    .filter(|(k, _)| !RESERVED_PARAMS.contains(&k.as_str()))
                    .filter_map(|(k, v)| v.as_str().map(|v| (k.clone(), v.to_string())))
                    .collect()
            })
            .unwrap_or_default();

        let body = params
            .get("body")
            .and_then(|v| serde_json::to_string(v).ok())
            .map(|b| b.into_bytes());
        let body = body.or_else(|| {
            params
                .get("json")
                .and_then(|v| serde_json::to_string(v).ok())
                .map(|b| b.into_bytes())
        });

        let mut req_headers = self.headers.clone();
        if body.is_some() {
            req_headers.insert("Content-Type", HeaderValue::from_static("application/json"));
        }

        let mut request = self.client.request(
            method
                .parse::<reqwest::Method>()
                .map_err(|e| ConnectorError::Unreachable(format!("invalid HTTP method: {e}")))?,
            &url,
        );
        request = request.headers(req_headers.clone());
        if let Some(b) = body.clone() {
            request = request.body(b);
        }
        if !query_params.is_empty() {
            let mut parsed_url = Url::parse(&url).unwrap();
            parsed_url.query_pairs_mut().extend_pairs(query_params);
            let final_url = parsed_url.to_string();
            request = self.client.request(
                method.parse::<reqwest::Method>().map_err(|e| {
                    ConnectorError::Unreachable(format!("invalid HTTP method: {e}"))
                })?,
                &final_url,
            );
            request = request.headers(req_headers.clone());
            if let Some(b) = body.clone() {
                request = request.body(b);
            }
        }

        let result = request.timeout(self.timeout).send();

        match result {
            Ok(resp) => {
                let latency_ms = start.elapsed().as_secs_f64() * 1000.0;
                let status = resp.status();
                let text = resp.text().unwrap_or_else(|_| String::new());
                let parsed: Value = serde_json::from_str(&text).unwrap_or(Value::String(text));
                Ok(ConnectorCallResult {
                    capability_id: capability_id.to_string(),
                    ok: true,
                    result: Some(serde_json::json!({ "status": status.as_u16(), "body": parsed })),
                    latency_ms: Some(latency_ms),
                    ..Default::default()
                })
            }
            Err(e) => {
                let latency_ms = start.elapsed().as_secs_f64() * 1000.0;
                Ok(ConnectorCallResult {
                    capability_id: capability_id.to_string(),
                    ok: false,
                    result: None,
                    error: Some(format!("HTTP error: {e}")),
                    latency_ms: Some(latency_ms),
                    ..Default::default()
                })
            }
        }
    }

    fn shutdown(&self) {
        // REST connector holds no persistent resources beyond the client pool
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashSet;

    #[test]
    fn connector_creation() {
        let connector = RESTConnector::new(
            "test-rest",
            "http://example.com",
            Some("Test REST"),
            AuthScheme::None,
            None,
            vec![],
            10.0,
            None,
        )
        .unwrap();
        assert_eq!(connector.connector_id(), "test-rest");
        assert_eq!(connector.display_name(), "Test REST");
        assert_eq!(connector.connector_type(), ConnectorType::REST);
    }

    #[test]
    fn connector_invalid_url() {
        let result = RESTConnector::new(
            "bad",
            "not-a-url",
            None,
            AuthScheme::None,
            None,
            vec![],
            10.0,
            None,
        );
        assert!(result.is_err());
    }

    #[test]
    fn connector_capabilities() {
        let cap = ConnectorCapability {
            id: "cap-1".to_string(),
            name: "list users".to_string(),
            description: "List users".to_string(),
            interface: "rest.GET./users".to_string(),
            input_schema: serde_json::Value::Object(serde_json::Map::new()),
            output_schema: serde_json::Value::Object(serde_json::Map::new()),
            state: CapabilityState::Unknown,
            credential_ref: None,
            scopes: HashSet::new(),
            task_scope: HashSet::new(),
            metadata: serde_json::Value::Object(serde_json::Map::new()),
        };
        let connector = RESTConnector::new(
            "test-rest",
            "http://example.com",
            None,
            AuthScheme::None,
            None,
            vec![cap],
            10.0,
            None,
        )
        .unwrap();
        let caps = connector.list_capabilities();
        assert_eq!(caps.len(), 1);
        assert_eq!(caps[0].name, "list users");
    }
}
