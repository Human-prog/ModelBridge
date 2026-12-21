//! Transaction management for ModelBridge core.
//!
//! Ported from Python `modelbridge.core.transactions`.

use async_trait::async_trait;
use chrono::Utc;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use uuid::Uuid;

/// Result type for transaction operations.
pub type TransactionResult<T> = Result<T, TransactionError>;

/// Transaction error type.
#[derive(Debug, thiserror::Error)]
pub enum TransactionError {
    #[error("transaction not found: {0}")]
    NotFound(String),
    #[error("transaction already committed or rolled back")]
    AlreadyFinalized,
    #[error("validation error: {0}")]
    Validation(String),
}

/// Operation types for transactions.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum OperationType {
    Create,
    Read,
    Update,
    Delete,
}

impl std::fmt::Display for OperationType {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            OperationType::Create => write!(f, "create"),
            OperationType::Read => write!(f, "read"),
            OperationType::Update => write!(f, "update"),
            OperationType::Delete => write!(f, "delete"),
        }
    }
}

/// An operation within a transaction.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Operation {
    pub id: String,
    pub r#type: OperationType,
    pub target: String,
    pub payload: serde_json::Value,
}

impl Operation {
    pub fn new(r#type: OperationType, target: &str, payload: serde_json::Value) -> Self {
        Self {
            id: Uuid::new_v4().to_string(),
            r#type,
            target: target.to_string(),
            payload,
        }
    }
}

/// Transaction status.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum TransactionStatus {
    Pending,
    Committed,
    RolledBack,
}

/// A transaction containing multiple operations.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Transaction {
    pub id: String,
    pub operations: Vec<Operation>,
    pub status: TransactionStatus,
    pub created_at: String,
    pub completed_at: Option<String>,
}

impl Transaction {
    pub fn new() -> Self {
        Self {
            id: Uuid::new_v4().to_string(),
            operations: Vec::new(),
            status: TransactionStatus::Pending,
            created_at: Utc::now().to_rfc3339(),
            completed_at: None,
        }
    }

    pub fn add_operation(&mut self, op: Operation) {
        self.operations.push(op);
    }

    pub fn operation_count(&self) -> usize {
        self.operations.len()
    }
}

/// Transaction manager trait.
#[async_trait::async_trait]
pub trait TransactionManager: Send + Sync {
    /// Begin a new transaction.
    async fn begin(&self) -> TransactionResult<String>;

    /// Add an operation to a transaction.
    async fn add_operation(&self, transaction_id: &str, op: Operation) -> TransactionResult<()>;

    /// Commit a transaction.
    async fn commit(&self, transaction_id: &str) -> TransactionResult<()>;

    /// Roll back a transaction.
    async fn rollback(&self, transaction_id: &str) -> TransactionResult<()>;

    /// Get a transaction by ID.
    async fn get_transaction(&self, transaction_id: &str) -> TransactionResult<Transaction>;
}

/// Default in-memory transaction manager implementation.
pub struct DefaultTransactionManager {
    transactions: tokio::sync::RwLock<HashMap<String, Transaction>>,
}

impl DefaultTransactionManager {
    pub fn new() -> Self {
        Self {
            transactions: tokio::sync::RwLock::new(HashMap::new()),
        }
    }
}

impl Default for DefaultTransactionManager {
    fn default() -> Self {
        Self::new()
    }
}

#[async_trait::async_trait]
impl TransactionManager for DefaultTransactionManager {
    async fn begin(&self) -> TransactionResult<String> {
        let tx = Transaction::new();
        let id = tx.id.clone();
        self.transactions.write().await.insert(id.clone(), tx);
        Ok(id)
    }

    async fn add_operation(&self, transaction_id: &str, op: Operation) -> TransactionResult<()> {
        let mut txs = self.transactions.write().await;
        let tx = txs
            .get_mut(transaction_id)
            .ok_or_else(|| TransactionError::NotFound(transaction_id.to_string()))?;
        if tx.status != TransactionStatus::Pending {
            return Err(TransactionError::AlreadyFinalized);
        }
        tx.add_operation(op);
        Ok(())
    }

    async fn commit(&self, transaction_id: &str) -> TransactionResult<()> {
        let mut txs = self.transactions.write().await;
        let tx = txs
            .get_mut(transaction_id)
            .ok_or_else(|| TransactionError::NotFound(transaction_id.to_string()))?;
        if tx.status != TransactionStatus::Pending {
            return Err(TransactionError::AlreadyFinalized);
        }
        tx.status = TransactionStatus::Committed;
        tx.completed_at = Some(Utc::now().to_rfc3339());
        Ok(())
    }

    async fn rollback(&self, transaction_id: &str) -> TransactionResult<()> {
        let mut txs = self.transactions.write().await;
        let tx = txs
            .get_mut(transaction_id)
            .ok_or_else(|| TransactionError::NotFound(transaction_id.to_string()))?;
        if tx.status != TransactionStatus::Pending {
            return Err(TransactionError::AlreadyFinalized);
        }
        tx.status = TransactionStatus::RolledBack;
        tx.completed_at = Some(Utc::now().to_rfc3339());
        Ok(())
    }

    async fn get_transaction(&self, transaction_id: &str) -> TransactionResult<Transaction> {
        let txs = self.transactions.read().await;
        txs.get(transaction_id)
            .cloned()
            .ok_or_else(|| TransactionError::NotFound(transaction_id.to_string()))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn transaction_begin_and_get() {
        let manager = DefaultTransactionManager::new();
        let tx_id = manager.begin().await.unwrap();
        let tx = manager.get_transaction(&tx_id).await.unwrap();
        assert_eq!(tx.id, tx_id);
        assert_eq!(tx.status, TransactionStatus::Pending);
    }

    #[tokio::test]
    async fn transaction_add_operation() {
        let manager = DefaultTransactionManager::new();
        let tx_id = manager.begin().await.unwrap();
        let op = Operation::new(
            OperationType::Create,
            "test-target",
            serde_json::json!({"key": "value"}),
        );
        manager.add_operation(&tx_id, op).await.unwrap();
        let tx = manager.get_transaction(&tx_id).await.unwrap();
        assert_eq!(tx.operation_count(), 1);
    }

    #[tokio::test]
    async fn transaction_commit() {
        let manager = DefaultTransactionManager::new();
        let tx_id = manager.begin().await.unwrap();
        manager.commit(&tx_id).await.unwrap();
        let tx = manager.get_transaction(&tx_id).await.unwrap();
        assert_eq!(tx.status, TransactionStatus::Committed);
    }

    #[tokio::test]
    async fn transaction_rollback() {
        let manager = DefaultTransactionManager::new();
        let tx_id = manager.begin().await.unwrap();
        manager.rollback(&tx_id).await.unwrap();
        let tx = manager.get_transaction(&tx_id).await.unwrap();
        assert_eq!(tx.status, TransactionStatus::RolledBack);
    }

    #[tokio::test]
    async fn transaction_commit_twice_fails() {
        let manager = DefaultTransactionManager::new();
        let tx_id = manager.begin().await.unwrap();
        manager.commit(&tx_id).await.unwrap();
        let result = manager.commit(&tx_id).await;
        assert!(result.is_err());
    }

    #[tokio::test]
    async fn transaction_not_found() {
        let manager = DefaultTransactionManager::new();
        let result = manager.get_transaction("nonexistent").await;
        assert!(result.is_err());
    }

    #[tokio::test]
    async fn transaction_add_after_commit_fails() {
        let manager = DefaultTransactionManager::new();
        let tx_id = manager.begin().await.unwrap();
        manager.commit(&tx_id).await.unwrap();
        let op = Operation::new(OperationType::Create, "target", serde_json::json!({}));
        let result = manager.add_operation(&tx_id, op).await;
        assert!(result.is_err());
    }
}
