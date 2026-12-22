# Website Security

## Threat Model

### Attack Vectors
1. **Spam bot registrations**: Automated form submissions without Turnstile protection
2. **Email injection**: Malformed email addresses causing header injection
3. **SQL injection**: Attempts to manipulate D1 queries via form inputs
4. **Rate limiting bypass**: Excessive form submissions from single IP
5. **Duplicate spam**: Multiple registrations with same or similar emails
6. **Cross-site scripting (XSS)**: User-supplied data reflected in pages

### Trust Boundaries
- **Public → Form**: Untrusted input, must validate and sanitize
- **Form → API**: Verified only after Turnstile token validation
- **API → Database**: Parameterized queries only, never concatenate user input
- **API → Response**: Safe JSON, never leak internal errors

### Defensive Measures

#### 1. Turnstile Protection
- **Client-side**: Render Turnstile widget on waitlist form
- **Server-side**: Verify token with Cloudflare before processing
- **Fallback**: If Turnstile unavailable, show error and do not process
- **Secret management**: Turnstile secret stored in Worker environment, NOT in browser

#### 2. Input Validation
- **Email format**: RFC 5322 compliant regex validation
- **Length limits**: Email max 254 chars, name max 100 chars
- **Character whitelist**: Email ASCII only, name Unicode-safe
- **Normalization**: Lowercase storage, trim whitespace

#### 3. SQL Injection Prevention
- **All queries parameterized**: Use D1 prepared statements
- **Never concatenate**: User input never directly in SQL
- **Example safe query**:
  ```javascript
  // Safe: parameterized
  await db.prepare('INSERT INTO waitlist (email, normalized_email, name, interest, created_at, status) VALUES (?, ?, ?, ?, ?, ?)')
    .bind(email, normalizedEmail, name, interest, timestamp, 'pending');
  
  // Unsafe: string concatenation (NEVER DO THIS)
  `INSERT INTO waitlist email = '${email}'`
  ```

#### 4. Rate Limiting
- **Cloudflare edge rate limiting**: Default protection
- **Custom API limits**: Max 5 submissions per minute per IP
- **Header information**: `CF-RAY` included in logs for debugging

#### 5. Duplicate Prevention
- **Unique constraint**: `normalized_email` UNIQUE in D1
- **Idempotent submission**: Same email returns "already registered" rather than error
- **No re-captha**: Friendly message instead of "duplicate key violation"

#### 6. Error Handling
- **Safe responses**: Generic error messages to visitors
- **Internal logging**: Detailed errors logged server-side only
- **No stack traces**: Visitors never see internal error details
- **Database error handling**: Graceful failure on connection issues

#### 7. Environment Variable Security
- **Turnstile secret**: Only available to Cloudflare Workers, not exposed to browser
- **D1 binding**: Configured via Pages environment variables
- **No hardcoded credentials**: All secrets from environment
- **.env.example**: Provided without actual values

#### 8. HTTP Security Headers
- `Content-Security-Policy`: Restrict sources, inline styles allowed for dashboard compatibility
- `X-Content-Type-Options`: `nosniff`
- `X-Frame-Options`: `DENY` for external framing
- `Referrer-Policy`: `strict-origin-when-cross-origin`
- `Permissions-Policy`: Restrict features

#### 9. Privacy Protections
- **Minimal data collection**: Only email (normalized), optional name, optional interest
- **No tracking cookies**: No analytics beyond basic form interaction
- **Data retention**: Registrants can request deletion
- **Privacy policy**: Linked from footer, explains data practices

#### 10. Accessibility Security
- **Focus management**: Visible focus indicators, logical tab order
- **Screen reader support**: ARIA labels on form elements
- **Color contrast**: Minimum 4.5:1 contrast ratio for text
- **Keyboard operability**: All functionality available via keyboard

## Security Checklist

### Pre-Deployment
- [ ] Turnstile secret configured in Cloudflare Workers settings
- [ ] D1 database schema applied
- [ ] Rate limits tested (submissions/minute)
- [ ] Input validation tested (invalid emails, XSS payloads)
- [ ] Duplicate detection tested
- [ ] Error messages verified (safe, no internal info leakage)
- [ ] HTTP security headers present
- [ ] Privacy policy page created and linked
- [ ] SEO metadata verified
- [ ] Accessibility audit (WCAG 2.1 AA baseline)

### Post-Deployment
- [ ] Monitor form submission logs
- [ ] Check for spam patterns
- [ ] Verify Turnstile token validation
- [ ] Test duplicate submission prevention
- [ ] Test owner export functionality
- [ ] Review access logs for anomalies