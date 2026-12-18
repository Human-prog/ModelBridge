# ModelBridge Website Architecture

## Frontend Architecture

### Technology Stack
- **Static HTML5** with semantic markup
- **CSS3** with custom properties (CSS variables) for theming
- **Vanilla JavaScript** for interactivity (no framework dependencies)
- **Responsive design** mobile-first approach
- **Accessible** components with proper ARIA labels

### Build Process
- Vite for development server and build optimization
- CSS minification and concatenation
- HTML minification
- Asset optimization (images, fonts)
- No runtime dependencies in production

### Directory Structure
```
docs/website/          # This documentation
site/                  # Generated/built site files
  index.html           # Main landing page
  waitlist.html        # Waitlist registration page
  styles.css           # All CSS with design tokens
  site.js              # Form handling and UI interactivity
  assets/              # Images, fonts, favicons
```

### Key Frontend Components
1. **Navigation** - Desktop and mobile responsive
2. **Hero Section** - Primary value proposition
3. **Problem Section** - Business fragmentation
4. **Solution Section** - ModelBridge capabilities
5. **Capabilities Grid** - Six capability areas
6. **Architecture Overview** - Text-based diagram
7. **Waitlist Form** - With Turnstile protection
8. **Footer** - Links and legal

## Backend Architecture

### Hosting
- **Cloudflare Pages** for static frontend hosting
- **Cloudflare Workers** for API endpoints
- **Cloudflare D1** for waitlist database

### API Endpoints
- **POST /api/waitlist** - Submit waitlist registration
  - Validate email format
  - Verify Turnstile token
  - Check for duplicate emails
  - Store in D1 database
  - Return JSON status

- **GET /api/status** - Dashboard-free status (no auth required)
  - Returns service health

### Database: D1 Schema

```sql
-- Waitlist registrations table
CREATE TABLE waitlist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL,
    normalized_email TEXT NOT NULL UNIQUE,
    name TEXT,
    interest TEXT,
    created_at INTEGER NOT NULL,
    status TEXT DEFAULT 'pending'
);

-- Index for lookups
CREATE INDEX idx_waitlist_email ON waitlist(normalized_email);
CREATE INDEX idx_waitlist_created ON waitlist(created_at);
```

### Migrations
- Initial schema creation (up.sql)
- No planned migrations for initial MVP
- Migration system: `npx drizzle-kong migrate`

### Environment Variables
```
D1_WAITLIST_DB - D1 binding for waitlist database
TURNSTILE_SECRET - Cloudflare Turnstile secret key (Worker only)
```

### Turnstile Integration
- **Server-side verification**: Turnstile token validated against Cloudflare
- **Client-side**: Turnstile widget rendered on waitlist form
- **Rate limiting**: Enforced at Cloudflare edge level
- **Input validation**: Email format, length limits, required fields

### Security Protections
- **Rate limiting**: Cloudflare default + custom limits on API endpoints
- **Input sanitization**: All user inputs validated and sanitized
- **Email normalization**: Stored as lowercase for duplicate detection
- **No CORS exposure**: API only accessible from same origin
- **SQL parameterization**: All queries use parameterized statements
- **Abuse protection**: Duplicate submission prevention, token rotation

### API Response Format
```json
// Success
{
  "success": true,
  "data": {
    "id": 1,
    "email": "user@example.com",
    "status": "pending"
  },
  "message": "You're on the list. Thanks for your interest in ModelBridge."
}

// Duplicate
{
  "success": false,
  "error": "duplicate_email",
  "message": "This email is already registered."
}

// Validation Error
{
  "success": false,
  "error": "validation",
  "message": "Please enter a valid email address."
}

// Turnstile Failure
{
  "success": false,
  "error": "turnstile",
  "message": "Security verification failed. Please try again."
}

// Server Error
{
  "success": false,
  "error": "server",
  "message": "We couldn't process your request. Please try again."
}
```

### Owner Administration
- **Export endpoint**: Secure owner-only access to registrations list
- **Authentication**: Bearer token via Authorization header
- **Export format**: CSV or JSON download
- **Never public dashboard**: Administrative functions remain owner-only

### Deployment Architecture
```
Cloudflare Pages
  └── Frontend Assets (HTML/CSS/JS)
      └── Served globally via CDN

Cloudflare Workers
  └── API Routes
      └── /api/waitlist, /api/status

Cloudflare D1
  └── waitlist database
      ├── email (unique constraint)
      ├── name (optional)
      ├── interest (optional)
      └── created_at (timestamp)
```

### Local Development
1. Clone repository
2. `npm install` or equivalent
3. Set up `.env` with D1 binding and Turnstile secret
4. `npm run dev` - starts local Vite dev server
5. `npm run d1:init` - initializes local D1 database
6. Test forms against local endpoints

### Production Checklist
- [ ] D1 database initialized with schema
- [ ] Turnstile secret configured in Worker settings
- [ ] Rate limits configured
- [ ] Custom domain (if applicable)
- [ ] SSL/TLS configured (automatic with Pages)
- [ ] Privacy policy page created
- [ ] SEO metadata implemented
- [ ] Accessibility audit passed
- [ ] Form validation tested
- [ ] Turnstile integration tested
- [ ] Duplicate submission prevention verified