#!/usr/bin/env python3
"""
ModelBridge Data Migration Script

This script migrates data from the legacy JSON storage format to the new SQL database schema.
It reads from ~/.modelbridge/ and populates the new SQLite database at the specified path.
"""

import json
import sqlite3
import sys
from pathlib import Path
from typing import Any


def get_json_data_dir() -> Path:
    """Get the path to the ModelBridge JSON storage directory."""
    home_dir = Path.home()
    data_dir = home_dir / ".modelbridge" / "storage"
    return data_dir


def read_json_collection(collection_name: str) -> dict[str, Any]:
    """Read a collection from the JSON storage."""
    data_dir = get_json_data_dir()
    collection_path = data_dir / f"{collection_name}.json"

    if not collection_path.exists():
        return {}

    try:
        with open(collection_path) as f:
            data = json.load(f)
            # The data is stored as a StateDocument with version, data, and checksum
            # We need to extract the actual data
            if isinstance(data, dict) and "data" in data:
                return data["data"]
            return data
    except Exception as e:
        print(f"Error reading {collection_path}: {e}", file=sys.stderr)
        return {}


def transform_account(account_data: dict[str, Any]) -> tuple:
    """Transform account data from JSON to tuple for SQL insertion."""
    return (
        account_data.get("id", ""),
        account_data.get("email", ""),
        account_data.get("password_hash", ""),
        account_data.get("is_verified", 0),
        account_data.get("created_at", ""),
        account_data.get("updated_at", ""),
    )


def transform_session(session_data: dict[str, Any]) -> tuple:
    """Transform session data from JSON to tuple for SQL insertion."""
    return (
        session_data.get("jti", ""),
        session_data.get("account_id", ""),
        session_data.get("email", ""),
        session_data.get("expires_at", ""),
        session_data.get("revoked", 0),
        session_data.get("created_at", ""),
        session_data.get("revoked_at", ""),
    )


def transform_tenant(tenant_data: dict[str, Any]) -> tuple:
    """Transform tenant data from JSON to tuple for SQL insertion."""
    return (
        tenant_data.get("id", ""),
        tenant_data.get("slug", ""),
        tenant_data.get("name", ""),
        tenant_data.get("plan", "free"),
        tenant_data.get("status", "active"),
        tenant_data.get("created_at", ""),
        tenant_data.get("updated_at", ""),
    )


def transform_audit_log(audit_data: dict[str, Any]) -> tuple:
    """Transform audit log data from JSON to tuple for SQL insertion."""
    return (
        audit_data.get("id", ""),
        audit_data.get("actor_id", ""),
        audit_data.get("action", ""),
        audit_data.get("target", ""),
        audit_data.get("details", ""),
        audit_data.get("created_at", ""),
    )


def transform_profile(profile_data: dict[str, Any]) -> tuple:
    """Transform profile data from JSON to tuple for SQL insertion."""
    return (
        profile_data.get("id", ""),
        profile_data.get("name", ""),
        profile_data.get("profile_id", ""),
        profile_data.get("provider_id", ""),
        profile_data.get("model_id", ""),
        profile_data.get("platform_id", ""),
        profile_data.get("endpoint", ""),
        profile_data.get("credential_ref", ""),
        ",".join(
            profile_data.get("required_capabilities", [])
        ),  # Convert list to comma-separated string
        profile_data.get("created_at", ""),
        profile_data.get("updated_at", ""),
        profile_data.get("schema_version", 1),
    )


def transform_waitlist_email(waitlist_data: dict[str, Any]) -> tuple:
    """Transform waitlist email data from JSON to tuple for SQL insertion."""
    return (
        waitlist_data.get("id", ""),
        waitlist_data.get("email", ""),
        waitlist_data.get("created_at", ""),
        waitlist_data.get("verified", 0),
        waitlist_data.get("verification_token", ""),
        waitlist_data.get("token_expires_at", ""),
    )


def transform_organization(org_data: dict[str, Any]) -> tuple:
    """Transform organization data from JSON to tuple for SQL insertion."""
    return (
        org_data.get("id", ""),
        org_data.get("name", ""),
        org_data.get("owner_id", ""),
        org_data.get("status", "active"),
        org_data.get("created_at", ""),
        org_data.get("updated_at", ""),
    )


def transform_business(business_data: dict[str, Any]) -> tuple:
    """Transform business data from JSON to tuple for SQL insertion."""
    return (
        business_data.get("id", ""),
        business_data.get("name", ""),
        business_data.get("organization_id", ""),
        business_data.get("instructions", ""),
        business_data.get("status", "active"),
        business_data.get("created_at", ""),
        business_data.get("updated_at", ""),
    )


def transform_project(project_data: dict[str, Any]) -> tuple:
    """Transform project data from JSON to tuple for SQL insertion."""
    return (
        project_data.get("id", ""),
        project_data.get("name", ""),
        project_data.get("business_id", ""),
        project_data.get("tenant_id", ""),
        project_data.get("workspace_id", ""),
        project_data.get("stage", "plan"),
        project_data.get("description", ""),
        project_data.get("context_access_policy", ""),
        project_data.get("status", "active"),
        project_data.get("created_at", ""),
        project_data.get("updated_at", ""),
    )


def transform_agent(agent_data: dict[str, Any]) -> tuple:
    """Transform agent data from JSON to tuple for SQL insertion."""
    return (
        agent_data.get("id", ""),
        agent_data.get("name", ""),
        agent_data.get("agent_type", ""),
        agent_data.get("project_id", ""),
        agent_data.get("owner_id", ""),
        agent_data.get("status", "created"),
        agent_data.get("created_at", ""),
        agent_data.get("updated_at", ""),
    )


def transform_workflow(workflow_data: dict[str, Any]) -> tuple:
    """Transform workflow data from JSON to tuple for SQL insertion."""
    return (
        workflow_data.get("id", ""),
        workflow_data.get("name", ""),
        workflow_data.get("project_id", ""),
        workflow_data.get("status", "draft"),
        workflow_data.get("created_at", ""),
        workflow_data.get("updated_at", ""),
    )


def transform_workspace(workspace_data: dict[str, Any]) -> tuple:
    """Transform workspace data from JSON to tuple for SQL insertion."""
    return (
        workspace_data.get("id", ""),
        workspace_data.get("name", ""),
        workspace_data.get("description", ""),
        workspace_data.get("owner_id", ""),
        workspace_data.get("member_count", 1),
        workspace_data.get("created_at", ""),
    )


def transform_membership(membership_data: dict[str, Any]) -> tuple:
    """Transform membership data from JSON to tuple for SQL insertion."""
    return (
        membership_data.get("id", ""),
        membership_data.get("workspace_id", ""),
        membership_data.get("user_id", ""),
        membership_data.get("role", "member"),
        membership_data.get("joined_at", ""),
    )


def transform_team(team_data: dict[str, Any]) -> tuple:
    """Transform team data from JSON to tuple for SQL insertion."""
    return (
        team_data.get("id", ""),
        team_data.get("workspace_id", ""),
        team_data.get("name", ""),
        team_data.get("description", ""),
        team_data.get("owner_id", ""),
        team_data.get("member_count", 1),
        team_data.get("created_at", ""),
    )


def transform_team_membership(team_membership_data: dict[str, Any]) -> tuple:
    """Transform team membership data from JSON to tuple for SQL insertion."""
    return (
        team_membership_data.get("id", ""),
        team_membership_data.get("team_id", ""),
        team_membership_data.get("user_id", ""),
        team_membership_data.get("role", "member"),
        team_membership_data.get("joined_at", ""),
    )


def migrate_data(db_path: str):
    """Migrate all data from JSON storage to the new SQL database."""
    print("Starting data migration...")

    # Connect to the database
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Create tables if they don't exist (schema from Rust code)
    cursor.executescript("""
    CREATE TABLE IF NOT EXISTS accounts (
        id TEXT PRIMARY KEY,
        email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        is_verified INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS sessions (
        jti TEXT PRIMARY KEY,
        account_id TEXT NOT NULL,
        email TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        revoked INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        revoked_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS tenants (
        id TEXT PRIMARY KEY,
        slug TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        plan TEXT NOT NULL DEFAULT 'free',
        status TEXT NOT NULL DEFAULT 'active',
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS audit_log (
        id TEXT PRIMARY KEY,
        actor_id TEXT,
        action TEXT NOT NULL,
        target TEXT,
        details TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS profiles (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL UNIQUE,
        profile_id TEXT NOT NULL UNIQUE,
        provider_id TEXT NOT NULL,
        model_id TEXT NOT NULL,
        platform_id TEXT NOT NULL,
        endpoint TEXT,
        credential_ref TEXT,
        required_capabilities TEXT NOT NULL DEFAULT '[]',
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now')),
        schema_version INTEGER NOT NULL DEFAULT 1
    );

    CREATE TABLE IF NOT EXISTS waitlist_emails (
        id TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
        email TEXT NOT NULL UNIQUE,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        verified INTEGER NOT NULL DEFAULT 0,
        verification_token TEXT,
        token_expires_at TEXT
    );

    CREATE TABLE IF NOT EXISTS organizations (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        owner_id TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'active',
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS businesses (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        organization_id TEXT NOT NULL,
        instructions TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'active',
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now')),
        FOREIGN KEY (organization_id) REFERENCES organizations(id)
    );

    CREATE TABLE IF NOT EXISTS projects (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        business_id TEXT NOT NULL DEFAULT '',
        tenant_id TEXT,
        workspace_id TEXT NOT NULL DEFAULT '',
        stage TEXT NOT NULL DEFAULT 'plan',
        description TEXT NOT NULL DEFAULT '',
        context_access_policy TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'active',
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS agents (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        agent_type TEXT NOT NULL,
        project_id TEXT,
        owner_id TEXT,
        status TEXT NOT NULL DEFAULT 'created',
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS workflows (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        project_id TEXT,
        status TEXT NOT NULL DEFAULT 'draft',
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS workspaces (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        owner_id TEXT NOT NULL,
        member_count INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS memberships (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'member',
        joined_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS teams (
        id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL,
        name TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        owner_id TEXT NOT NULL,
        member_count INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        FOREIGN KEY (workspace_id) REFERENCES workspaces(id)
    );

    CREATE TABLE IF NOT EXISTS team_memberships (
        id TEXT PRIMARY KEY,
        team_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'member',
        joined_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    """)

    # Migrate accounts
    print("Migrating accounts...")
    accounts = read_json_collection("accounts")
    for _account_id, account_data in accounts.items():
        account = transform_account(account_data)
        cursor.execute(
            """
            INSERT INTO accounts (id, email, password_hash, is_verified, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """,
            account,
        )
    print(f"Migrated {len(accounts)} accounts")

    # Migrate sessions
    print("Migrating sessions...")
    sessions = read_json_collection("sessions")
    for _session_id, session_data in sessions.items():
        session = transform_session(session_data)
        cursor.execute(
            """
            INSERT INTO sessions (jti, account_id, email, expires_at, revoked, created_at, revoked_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
            session,
        )
    print(f"Migrated {len(sessions)} sessions")

    # Migrate tenants
    print("Migrating tenants...")
    tenants = read_json_collection("tenants")
    for _tenant_id, tenant_data in tenants.items():
        tenant = transform_tenant(tenant_data)
        cursor.execute(
            """
            INSERT INTO tenants (id, slug, name, plan, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
            tenant,
        )
    print(f"Migrated {len(tenants)} tenants")

    # Migrate audit logs
    print("Migrating audit logs...")
    audit_logs = read_json_collection("audit_log")
    for _audit_id, audit_data in audit_logs.items():
        audit = transform_audit_log(audit_data)
        cursor.execute(
            """
            INSERT INTO audit_log (id, actor_id, action, target, details, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """,
            audit,
        )
    print(f"Migrated {len(audit_logs)} audit logs")

    # Migrate profiles
    print("Migrating profiles...")
    profiles = read_json_collection("profiles")
    for _profile_id, profile_data in profiles.items():
        profile = transform_profile(profile_data)
        cursor.execute(
            """
            INSERT INTO profiles (id, name, profile_id, provider_id, model_id, platform_id,
                                endpoint, credential_ref, required_capabilities, created_at, updated_at, schema_version)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
            profile,
        )
    print(f"Migrated {len(profiles)} profiles")

    # Migrate waitlist emails
    print("Migrating waitlist emails...")
    waitlist_emails = read_json_collection("waitlist_emails")
    for _email_id, email_data in waitlist_emails.items():
        waitlist = transform_waitlist_email(email_data)
        cursor.execute(
            """
            INSERT INTO waitlist_emails (id, email, created_at, verified, verification_token, token_expires_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """,
            waitlist,
        )
    print(f"Migrated {len(waitlist_emails)} waitlist emails")

    # Migrate organizations
    print("Migrating organizations...")
    organizations = read_json_collection("organizations")
    for _org_id, org_data in organizations.items():
        org = transform_organization(org_data)
        cursor.execute(
            """
            INSERT INTO organizations (id, name, owner_id, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """,
            org,
        )
    print(f"Migrated {len(organizations)} organizations")

    # Migrate businesses
    print("Migrating businesses...")
    businesses = read_json_collection("businesses")
    for _business_id, business_data in businesses.items():
        business = transform_business(business_data)
        cursor.execute(
            """
            INSERT INTO businesses (id, name, organization_id, instructions, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
            business,
        )
    print(f"Migrated {len(businesses)} businesses")

    # Migrate projects
    print("Migrating projects...")
    projects = read_json_collection("projects")
    for _project_id, project_data in projects.items():
        project = transform_project(project_data)
        cursor.execute(
            """
            INSERT INTO projects (id, name, business_id, tenant_id, workspace_id, stage, description,
                                context_access_policy, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
            project,
        )
    print(f"Migrated {len(projects)} projects")

    # Migrate agents
    print("Migrating agents...")
    agents = read_json_collection("agents")
    for _agent_id, agent_data in agents.items():
        agent = transform_agent(agent_data)
        cursor.execute(
            """
            INSERT INTO agents (id, name, agent_type, project_id, owner_id, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
            agent,
        )
    print(f"Migrated {len(agents)} agents")

    # Migrate workflows
    print("Migrating workflows...")
    workflows = read_json_collection("workflows")
    for _workflow_id, workflow_data in workflows.items():
        workflow = transform_workflow(workflow_data)
        cursor.execute(
            """
            INSERT INTO workflows (id, name, project_id, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """,
            workflow,
        )
    print(f"Migrated {len(workflows)} workflows")

    # Migrate workspaces
    print("Migrating workspaces...")
    workspaces = read_json_collection("workspaces")
    for _workspace_id, workspace_data in workspaces.items():
        workspace = transform_workspace(workspace_data)
        cursor.execute(
            """
            INSERT INTO workspaces (id, name, description, owner_id, member_count, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """,
            workspace,
        )
    print(f"Migrated {len(workspaces)} workspaces")

    # Migrate memberships
    print("Migrating memberships...")
    memberships = read_json_collection("memberships")
    for _membership_id, membership_data in memberships.items():
        membership = transform_membership(membership_data)
        cursor.execute(
            """
            INSERT INTO memberships (id, workspace_id, user_id, role, joined_at)
            VALUES (?, ?, ?, ?, ?)
        """,
            membership,
        )
    print(f"Migrated {len(memberships)} memberships")

    # Migrate teams
    print("Migrating teams...")
    teams = read_json_collection("teams")
    for _team_id, team_data in teams.items():
        team = transform_team(team_data)
        cursor.execute(
            """
            INSERT INTO teams (id, workspace_id, name, description, owner_id, member_count, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
            team,
        )
    print(f"Migrated {len(teams)} teams")

    # Migrate team memberships
    print("Migrating team memberships...")
    team_memberships = read_json_collection("team_memberships")
    for _team_mem_id, team_mem_data in team_memberships.items():
        team_mem = transform_team_membership(team_mem_data)
        cursor.execute(
            """
            INSERT INTO team_memberships (id, team_id, user_id, role, joined_at)
            VALUES (?, ?, ?, ?, ?)
        """,
            team_mem,
        )
    print(f"Migrated {len(team_memberships)} team memberships")

    conn.commit()
    conn.close()
    print("Data migration completed successfully!")


async def main():
    """Main function to run the migration."""
    if len(sys.argv) != 2:
        print("Usage: python migration.py <database_path>")
        sys.exit(1)

    db_path = sys.argv[1]
    print(f"Connecting to database at {db_path}")

    # Run migration
    migrate_data(db_path)

    print("Database migration completed successfully!")


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
