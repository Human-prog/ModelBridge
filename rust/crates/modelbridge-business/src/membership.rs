//! Membership service for ModelBridge business layer.

use serde::{Deserialize, Serialize};
use std::collections::HashMap;

/// A member of a business or project.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Member {
    pub id: String,
    pub principal_id: String,
    pub role: String,
    pub created_at: String,
}

impl Member {
    pub fn new(principal_id: &str, role: &str) -> Self {
        let now = chrono::Utc::now().to_rfc3339();
        Self {
            id: uuid::Uuid::new_v4().to_string(),
            principal_id: principal_id.to_string(),
            role: role.to_string(),
            created_at: now,
        }
    }
}

/// Membership service for managing members.
pub struct MembershipService {
    members: HashMap<String, Member>,
    by_entity: HashMap<String, Vec<String>>,
}

impl MembershipService {
    pub fn new() -> Self {
        Self {
            members: HashMap::new(),
            by_entity: HashMap::new(),
        }
    }

    pub fn add_member(&mut self, entity_id: &str, principal_id: &str, role: &str) -> Member {
        let member = Member::new(principal_id, role);
        let id = member.id.clone();
        self.members.insert(id.clone(), member.clone());
        self.by_entity
            .entry(entity_id.to_string())
            .or_default()
            .push(id);
        member
    }

    pub fn get(&self, id: &str) -> Option<&Member> {
        self.members.get(id)
    }

    pub fn list_for_entity(&self, entity_id: &str) -> Vec<&Member> {
        self.by_entity
            .get(entity_id)
            .map(|ids| ids.iter().filter_map(|id| self.members.get(id)).collect())
            .unwrap_or_default()
    }

    pub fn remove_member(&mut self, id: &str) -> bool {
        if let Some(member) = self.members.remove(id) {
            if let Some(ids) = self.by_entity.get_mut(&member.principal_id) {
                ids.retain(|pid| pid != id);
            }
            true
        } else {
            false
        }
    }
}

impl Default for MembershipService {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn membership_add_and_get() {
        let mut service = MembershipService::new();
        let member = service.add_member("biz-1", "principal-1", "admin");
        assert_eq!(member.principal_id, "principal-1");
        assert_eq!(member.role, "admin");

        let retrieved = service.get(&member.id).unwrap();
        assert_eq!(retrieved.id, member.id);
    }

    #[test]
    fn membership_list_for_entity() {
        let mut service = MembershipService::new();
        service.add_member("biz-1", "p1", "admin");
        service.add_member("biz-1", "p2", "reader");
        service.add_member("biz-2", "p3", "admin");

        let biz1 = service.list_for_entity("biz-1");
        assert_eq!(biz1.len(), 2);

        let biz2 = service.list_for_entity("biz-2");
        assert_eq!(biz2.len(), 1);
    }

    #[test]
    fn membership_remove() {
        let mut service = MembershipService::new();
        let member = service.add_member("biz-1", "principal-1", "admin");
        assert!(service.remove_member(&member.id));
        assert!(service.get(&member.id).is_none());
    }

    #[test]
    fn membership_default() {
        let _: MembershipService = Default::default();
    }
}
