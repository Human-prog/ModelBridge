//! Team service for ModelBridge business layer.

use serde::{Deserialize, Serialize};
use std::collections::HashMap;

/// A team within a business.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Team {
    pub id: String,
    pub business_id: String,
    pub name: String,
    pub owner_id: String,
    pub created_at: String,
    pub updated_at: String,
}

impl Team {
    pub fn new(business_id: &str, name: &str, owner_id: &str) -> Self {
        let now = chrono::Utc::now().to_rfc3339();
        Self {
            id: uuid::Uuid::new_v4().to_string(),
            business_id: business_id.to_string(),
            name: name.to_string(),
            owner_id: owner_id.to_string(),
            created_at: now.clone(),
            updated_at: now,
        }
    }
}

/// Team membership linking a principal to a team.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct TeamMembership {
    pub id: String,
    pub team_id: String,
    pub principal_id: String,
    pub role: String,
    pub created_at: String,
}

impl TeamMembership {
    pub fn new(team_id: &str, principal_id: &str, role: &str) -> Self {
        let now = chrono::Utc::now().to_rfc3339();
        Self {
            id: uuid::Uuid::new_v4().to_string(),
            team_id: team_id.to_string(),
            principal_id: principal_id.to_string(),
            role: role.to_string(),
            created_at: now,
        }
    }
}

/// Team service for managing teams and team memberships.
pub struct TeamService {
    teams: HashMap<String, Team>,
    memberships: HashMap<String, TeamMembership>,
    by_business: HashMap<String, Vec<String>>,
    by_team: HashMap<String, Vec<String>>,
}

impl TeamService {
    pub fn new() -> Self {
        Self {
            teams: HashMap::new(),
            memberships: HashMap::new(),
            by_business: HashMap::new(),
            by_team: HashMap::new(),
        }
    }

    pub fn create_team(&mut self, business_id: &str, name: &str, owner_id: &str) -> Team {
        let team = Team::new(business_id, name, owner_id);
        let id = team.id.clone();
        self.teams.insert(id.clone(), team.clone());
        self.by_business
            .entry(business_id.to_string())
            .or_default()
            .push(id);
        team
    }

    pub fn get_team(&self, id: &str) -> Option<&Team> {
        self.teams.get(id)
    }

    pub fn list_teams_for_business(&self, business_id: &str) -> Vec<&Team> {
        self.by_business
            .get(business_id)
            .map(|ids| ids.iter().filter_map(|id| self.teams.get(id)).collect())
            .unwrap_or_default()
    }

    pub fn add_team_member(
        &mut self,
        team_id: &str,
        principal_id: &str,
        role: &str,
    ) -> TeamMembership {
        let membership = TeamMembership::new(team_id, principal_id, role);
        let id = membership.id.clone();
        self.memberships.insert(id.clone(), membership.clone());
        self.by_team
            .entry(team_id.to_string())
            .or_default()
            .push(id);
        membership
    }

    pub fn list_team_members(&self, team_id: &str) -> Vec<&TeamMembership> {
        self.by_team
            .get(team_id)
            .map(|ids| {
                ids.iter()
                    .filter_map(|id| self.memberships.get(id))
                    .collect()
            })
            .unwrap_or_default()
    }

    pub fn transfer_ownership(&mut self, team_id: &str, new_owner_id: &str) -> bool {
        if let Some(team) = self.teams.get_mut(team_id) {
            team.owner_id = new_owner_id.to_string();
            team.updated_at = chrono::Utc::now().to_rfc3339();
            true
        } else {
            false
        }
    }
}

impl Default for TeamService {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn team_create_and_get() {
        let mut service = TeamService::new();
        let team = service.create_team("biz-1", "team-1", "owner-1");
        assert_eq!(team.name, "team-1");
        assert_eq!(team.business_id, "biz-1");
        assert_eq!(team.owner_id, "owner-1");

        let retrieved = service.get_team(&team.id).unwrap();
        assert_eq!(retrieved.id, team.id);
    }

    #[test]
    fn team_list_for_business() {
        let mut service = TeamService::new();
        service.create_team("biz-1", "t1", "owner-1");
        service.create_team("biz-1", "t2", "owner-1");
        service.create_team("biz-2", "t3", "owner-2");

        let biz1 = service.list_teams_for_business("biz-1");
        assert_eq!(biz1.len(), 2);

        let biz2 = service.list_teams_for_business("biz-2");
        assert_eq!(biz2.len(), 1);
    }

    #[test]
    fn team_add_and_list_members() {
        let mut service = TeamService::new();
        let team = service.create_team("biz-1", "team-1", "owner-1");
        let m1 = service.add_team_member(&team.id, "p1", "admin");
        let m2 = service.add_team_member(&team.id, "p2", "reader");

        let members = service.list_team_members(&team.id);
        assert_eq!(members.len(), 2);
        assert_eq!(m1.id, members[0].id);
        assert_eq!(m2.id, members[1].id);
    }

    #[test]
    fn team_transfer_ownership() {
        let mut service = TeamService::new();
        let team = service.create_team("biz-1", "team-1", "owner-1");
        assert!(service.transfer_ownership(&team.id, "new-owner"));
        let retrieved = service.get_team(&team.id).unwrap();
        assert_eq!(retrieved.owner_id, "new-owner");
    }

    #[test]
    fn team_transfer_nonexistent() {
        let mut service = TeamService::new();
        assert!(!service.transfer_ownership("nonexistent", "owner"));
    }

    #[test]
    fn team_default() {
        let _: TeamService = Default::default();
    }
}
