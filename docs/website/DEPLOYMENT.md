# Deployment Guide

## Prerequisites

### Cloudflare Account Requirements
- Active Cloudflare account with Pages and Workers access
- D1 database enabled for the account
- Turnstile site key and secret registered
- Custom domain (optional, can use default `*.pages.dev`)

### Local Development Requirements
- Node.js 18+ (for Vite and D1 CLI)
- `npm` or `bun` package manager
- Wrangler3 (Cloudflare CLI) for D1 and Worker management
- Git for version control

### Environment Setup

1. **Create Cloudflare resources**:
   - Create D1 database: `wrangler d1 create modelbridge-waitlist`
   - Create Turnstile site: Cloudflare dashboard → Security → Turnstile
   - Note the Turnstile site key and secret

2. **Configure environment variables**:
   - Add to `.env` file or Cloudflare Pages dashboard
   - See `.env.example` for required variables

3. **Set up Workers binding**:
   - Configure D1 binding in `wrangler.jsonc`
   - Configure Turnstile secret binding

## Local Development

### 1. Clone Repository
```bash
git clone <repository-url>
cd modelbridge-website
```

### 2. Install Dependencies
```bash
npm install
# or
bun install
```

### 3. Environment Configuration
Create `.env` file:
```env
# D1 Database
D1_WAITLIST_DB=modelbridge-waitlist

# Turnstile (Worker only - never in browser)
TURNSTILE_SECRET=your-turnsecrete-here

# Application
VITE_APP_NAME=ModelBridge
VITE_APP_VERSION=0.1.0
```

### 4. Initialize D1 Database
```bash
# Using Wrangler
wrangler d1 execute modelbridge-waitlist --local --file=docs/website/sql/1-initial.sql
```

### 5. Start Development Server
```bash
npm run dev
# or
bun run dev
```

### 6. Local Testing
- Visit `http://localhost:3000` (or configured port)
- Test waitlist form validation
- Test Turnstile widget rendering (may require production domain)
- Test form submission with test Turnstile token

### Test Turnstile Local
```bash
# Get test token from Cloudflare docs
# Or use data-sitekey for development testing
```

## Deployment to Cloudflare Pages

### 1. Build the Site
```bash
npm run build
# or
bun run build
```

This generates the `dist/` directory with:
- `index.html` - HTML entry point
- `assets/` - CSS and JS files (hashed filenames)
- `404.html` - SPA fallback (if needed)

### 2. Deploy to Pages
```bash
# Using Wrangler
wrangler pages deploy dist/

# Or using Cloudflare dashboard
# - Go to Pages → Create project → Upload dist/
```

### 3. Configure D1 Binding
In Cloudflare Pages dashboard:
- Go to your project → Settings → Functions → Variables
- Add `D1_WAITLIST_DB` binding with your database name
- Or update `wrangler.jsonc` and re-deploy

### 4. Configure Turnstile
In Cloudflare Pages dashboard:
- Go to your project → Settings → Functions → Variables
- Add `TURNSTILE_SECRET` with your Turnstile secret key
- This is only accessible by the Worker, not the browser

### 5. Set Custom Domain (Optional)
- Go to Domain tab in Pages dashboard
- Add your custom domain
- Update DNS records at your domain registrar
- Enable HTTPS/SSL (automatic with Cloudflare)

## Database Migrations

### Creating a New Migration
```bash
# Create new migration file
wrangler d1 migrations create modelbridge-waitlist <migration-name>

# Apply migration
wrangler d1 execute modelbridge-waitlist --local --file=sql/<migration-name>.sql
```

### Running Migrations in Production
```bash
wrangler d1 execute modelbridge-waitlist --remote --migration=<migration-name>
```

## Rollback Procedure

### If Deployment Fails
1. **Rollback Pages**: Use Pages dashboard to preview preview deployment
2. **Restore D1**: From latest backup (Cloudflare automatic)
3. **Revert code**: `git revert` or rollback to previous commit

### Emergency Recovery
```bash
# List backups
wrangler d1 backup list modelbridge-waitlist

# Restore from backup
wrangler d1 backup restore modelbridge-waitlist <backup-id>
```

## Rollback Procedure

### If Deployment Fails
1. **Rollback Pages**: Use Pages dashboard to switch back to previous version
2. **Restore D1**: From latest backup (Cloudflare automatic daily backups)
3. **Revert code**: `git revert` or rollback to previous commit

### Emergency Recovery
```bash
# List backups
wrangler d1 backup list modelbridge-waitlist

# Restore from backup
wrangler d1 backup restore modelbridge-waitlist <backup-id>
```

## Environment Variable Reference

| Variable | Description | Required | Source |
|----------|-------------|----------|--------|
| `D1_WAITLIST_DB` | D1 database binding name | Yes | `wrangler d1 create` output |
| `TURNSTILE_SECRET` | Cloudflare Turnstile secret | Yes | Turnstile dashboard |
| `VITE_APP_NAME` | App name for frontend | No | Project convention |
| `VITE_APP_VERSION` | App version for frontend | No | Project convention |
| `CF_PAGES` | Internal: indicates Pages deployment | No | Automatic |

## Local Development Workflow

```bash
# 1. Start dev server
npm run dev

# 2. Test form locally
# - Visit http://localhost:3000
# - Submit waitlist form
# - Verify validation works
# - Note: Turnstile requires production domain

# 3. Check logs
# - Console output from Vite
# - Any API errors displayed

# 4. Make changes
# - Edit source files in src/
# - Changes hot-reloaded automatically

# 5. When ready to deploy
npm run build
wrangler pages deploy dist/
```

## Production Checklist

### Pre-Deployment
- [ ] Site built successfully (`npm run build`)
- [ ] D1 database initialized with schema
- [ ] Turnstile secret configured in Worker env
- [ ] Custom domain configured (if using)
- [ ] SSL/TLS active (automatic with Cloudflare)
- [ ] Privacy policy page exists at `/privacy`
- [ ] SEO metadata on all pages
- [ ] Accessibility review passed
- [ ] Rate limiting configured in Cloudflare dashboard
- [ ] Form validation tested with edge cases
- [ ] Duplicate submission tested
- [ ] Owner export tested (if applicable)

### Post-Deployment
- [ ] Site accessible at Pages URL
- [ ] Custom domain resolving (if applicable)
- [ ] HTTPS working
- [ ] Waitlist form functional
- [ ] Turnstile widget rendering
- [ ] Form submission creates database record
- [ ] Duplicate email returns correct message
- [ ] Invalid email returns validation error
- [ ] API returns correct JSON responses
- [ ] No console errors on page load
- [ ] Mobile layout correct
- [ ] Browser compatibility tested (Chrome, Firefox, Safari, Edge)

### Monitoring
- Monitor form submission logs in Cloudflare dashboard
- Check for spam patterns or abuse
- Track registration count over time
- Review any error reports from visitors