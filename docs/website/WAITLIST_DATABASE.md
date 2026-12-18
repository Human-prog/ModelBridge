# Waitlist Database Design

## Overview
Minimal waitlist registration database using Cloudflare D1. Stores only essential information for early-access notifications.

## Schema

### Table: `waitlist`

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | INTEGER | PRIMARY KEY, AUTOINCREMENT | Unique registration identifier |
| `email` | TEXT | NOT NULL | Raw email address (for display) |
| `normalized_email` | TEXT | NOT NULL, UNIQUE | Lowercase email for duplicate detection |
| `name` | TEXT | NULLABLE | Optional user name |
| `interest` | TEXT | NULLABLE | Optional primary interest category |
| `created_at` | INTEGER | NOT NULL | Unix timestamp (seconds) |
| `status` | TEXT | DEFAULT 'pending' | Registration status |

### SQL Schema

```sql
CREATE TABLE waitlist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL,
    normalized_email TEXT NOT NULL UNIQUE,
    name TEXT,
    interest TEXT,
    created_at INTEGER NOT NULL,
    status TEXT DEFAULT 'pending'
);

-- Indexes for common queries
CREATE INDEX idx_waitlist_normalized_email ON waitlist(normalized_email);
CREATE INDEX idx_waitlist_created_at ON waitlist(created_at);
CREATE INDEX idx_waitlist_status ON waitlist(status);
```

## Normalization

- **Email normalized to lowercase** before storage and duplicate checking
- **Example**: "User@Example.COM" → "user@example.com"
- **Purpose**: Ensures consistent duplicate detection regardless of input casing

## Indexes

| Index | Purpose |
|-------|---------|
| `idx_waitlist_normalized_email` | Fast duplicate email detection |
| `idx_waitlist_created_at` | Chronological ordering (newest first) |
| `idx_waitlist_status` | Filter by registration status |

## Query Patterns

### Insert New Registration
```sql
INSERT INTO waitlist (email, normalized_email, name, interest, created_at, status)
VALUES (?, LOWER(?), ?, ?, CAST(strftime('%s', 'now') AS INTEGER), 'pending');
```

### Check for Duplicate
```sql
SELECT id, email FROM waitlist WHERE normalized_email = LOWER(?);
```

### Get All Registrations (Owner Export)
```sql
SELECT id, email, name, interest, created_at, status 
FROM waitlist 
ORDER BY created_at DESC;
```

### Count by Interest
```sql
SELECT interest, COUNT(*) as count 
FROM waitlist 
WHERE interest IS NOT NULL 
GROUP BY interest 
ORDER BY count DESC;
```

## ORM Considerations

If using Drizzle ORM or similar:

```typescript
import { sql, pgTable, text, integer } from 'drizzle-orm/pg-core';

// Definition
export const waitlist = sql/*sql*/`
  CREATE TABLE waitlist (
    id SERIAL PRIMARY KEY,
    email TEXT NOT NULL,
    normalized_email TEXT NOT NULL UNIQUE,
    name TEXT,
    interest TEXT,
    created_at INTEGER NOT NULL,
    status TEXT DEFAULT 'pending'
  )
`;
```

## Migration Strategy

### Initial Migration (1.sql)
```sql
CREATE TABLE waitlist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL,
    normalized_email TEXT NOT NULL UNIQUE,
    name TEXT,
    interest TEXT,
    created_at INTEGER NOT NULL,
    status TEXT DEFAULT 'pending'
);

CREATE INDEX idx_waitlist_normalized_email ON waitlist(normalized_email);
CREATE INDEX idx_waitlist_created_at ON waitlist(created_at);
```

### Subsequent Migrations
- No migrations planned for initial MVP
- Add columns as needed with careful consideration of data loss
- Test migrations on staging before production deployment

## Backup & Recovery

- **D1 automatic backups**: Cloudflare handles database backups
- **Manual export**: Owner can export all registrations via API
- **Recovery**: Re-import from exported data if needed
- **Point-in-time recovery**: Available through Cloudflare dashboard

## Access Control

- **Write access**: Only via API endpoint (`POST /api/waitlist`)
- **Read access**: Owner-only export endpoint (Bearer token authentication)
- **No public read**: Visitors cannot query the database directly
- **All SQL parameterized**: Prevents injection attacks

## Compliance

- **GDPR**: Email stored for legitimate interest (product notifications)
- **CCPA**: California residents can request deletion
- **Data retention**: Indefinite while service is active; registrants can request deletion
- **Minimum viable data**: Only fields necessary for waitlist functionality stored