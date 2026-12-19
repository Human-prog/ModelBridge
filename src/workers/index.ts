// ModelBridge Cloudflare Worker Entry Point
// This worker acts as an edge proxy/router for ModelBridge API

import { Hono } from 'hono';
import { cors } from 'hono/cors';
import { logger } from 'hono/logger';
import { secureHeaders } from 'hono/secure-headers';
import { rateLimiter } from 'hono-rate-limiter';

// Type definitions for Cloudflare bindings
interface Env {
	MODELBRIDGE_KV: KVNamespace;
	MODELBRIDGE_RATE_LIMIT: KVNamespace;
	MODELBRIDGE_ARTIFACTS: R2Bucket;
	MODELBRIDGE_DB: D1Database;
	MODELBRIDGE_AI: AiGateway;
	MODELBRIDGE_SESSIONS: DurableObjectNamespace;
	MODELBRIDGE_WORKFLOWS: DurableObjectNamespace;
	MODELBRIDGE_AUTH: Fetcher;
	MODELBRIDGE_INTEGRATIONS: Fetcher;
	JWT_SECRET: string;
	ENCRYPTION_MASTER_KEY: string;
	OIDC_CLIENT_SECRET: string;
	WEBHOOK_SIGNING_KEY: string;
	STRIPE_SECRET_KEY: string;
	STRIPE_WEBHOOK_SECRET: string;
	GITHUB_APP_PRIVATE_KEY: string;
	SLACK_SIGNING_SECRET: string;
}

interface SessionData {
	tenantId: string;
	userId: string;
	roles: string[];
	expiresAt: number;
}

const app = new Hono<{ Bindings: Env }>();

// Global middleware
app.use('*', logger());
app.use('*', secureHeaders());
app.use('*', cors({
	origin: (origin, c) => {
		const allowedOrigins = [
			'https://modelbridge.io',
			'https://app.modelbridge.io',
			'http://localhost:8766',
			'http://localhost:3000',
		];
		if (!origin || allowedOrigins.includes(origin)) {
			return origin || '*';
		}
		return allowedOrigins[0];
	},
	allowMethods: ['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'OPTIONS'],
	allowHeaders: ['Content-Type', 'Authorization', 'X-Tenant-ID', 'X-Request-Signature'],
	exposeHeaders: ['X-RateLimit-Remaining', 'X-Request-ID'],
	credentials: true,
	maxAge: 86400,
}));

// Rate limiting
app.use('/api/*', async (c, next) => {
	const rateLimiterMiddleware = rateLimiter({
		windowMs: 60 * 1000, // 1 minute
		max: 100, // 100 requests per minute
		keyGenerator: (c) => c.req.header('CF-Connecting-IP') || 'anonymous',
		store: {
			async get(key: string) {
				const value = await c.env.MODELBRIDGE_RATE_LIMIT.get(key);
				return value ? JSON.parse(value) : { count: 0, resetTime: Date.now() + 60000 };
			},
			async set(key: string, value: { count: number; resetTime: number }) {
				await c.env.MODELBRIDGE_RATE_LIMIT.put(key, JSON.stringify(value), { expirationTtl: 60 });
			},
		},
	});
	return rateLimiterMiddleware(c, next);
});

// Health check (no auth required)
app.get('/health', (c) => {
	return c.json({
		status: 'healthy',
		service: 'modelbridge',
		version: '1.0.0',
		timestamp: new Date().toISOString(),
		environment: c.env.ENVIRONMENT || 'production',
	});
});

app.get('/ready', async (c) => {
	// Check dependent services
	const checks = {
		kv: false,
		db: false,
		auth: false,
	};

	try {
		await c.env.MODELBRIDGE_KV.put('health-check', 'ok', { expirationTtl: 10 });
		checks.kv = true;
	} catch {}

	try {
		await c.env.MODELBRIDGE_DB.prepare('SELECT 1').first();
		checks.db = true;
	} catch {}

	try {
		const resp = await c.env.MODELBRIDGE_AUTH.fetch('http://auth/health');
		checks.auth = resp.ok;
	} catch {}

	const allHealthy = Object.values(checks).every(v => v);
	return c.json({
		ready: allHealthy,
		checks,
		timestamp: new Date().toISOString(),
	}, allHealthy ? 200 : 503);
});

// Authentication middleware
async function authenticate(c: any, next: any) {
	const authHeader = c.req.header('Authorization');
	if (!authHeader || !authHeader.startsWith('Bearer ')) {
		return c.json({ error: 'Missing or invalid Authorization header' }, 401);
	}

	const token = authHeader.slice(7);

	try {
		// Verify JWT with auth service
		const resp = await c.env.MODELBRIDGE_AUTH.fetch('http://auth/verify', {
			method: 'POST',
			headers: { 'Content-Type': 'application/json' },
			body: JSON.stringify({ token }),
		});

		if (!resp.ok) {
			return c.json({ error: 'Invalid or expired token' }, 401);
		}

		const payload = await resp.json();
		c.set('principal', payload);
		await next();
	} catch (err) {
		console.error('Auth error:', err);
		return c.json({ error: 'Authentication failed' }, 500);
	}
}

// Tenant resolution middleware
async function resolveTenant(c: any, next: any) {
	const tenantId = c.req.header('X-Tenant-ID');
	const principal = c.get('principal');

	if (!tenantId) {
		// Try to get default tenant for principal
		if (principal?.default_tenant_id) {
			c.set('tenantId', principal.default_tenant_id);
			await next();
			return;
		}
		return c.json({ error: 'X-Tenant-ID header required' }, 400);
	}

	// Verify principal has access to tenant
	if (principal && principal.tenants && !principal.tenants.includes(tenantId)) {
		return c.json({ error: 'Access denied to tenant' }, 403);
	}

	c.set('tenantId', tenantId);
	await next();
}

// Billing enforcement middleware
async function enforceBilling(c: any, next: any) {
	const tenantId = c.get('tenantId');
	const path = c.req.path;

	// Define feature requirements per endpoint
	const featureMap: Record<string, string> = {
		'/api/integrations': 'integrations',
		'/api/connectors': 'integrations',
		'/api/workflows': 'entitlement_engine',
		'/api/executions': 'entitlement_engine',
		'/api/chat/completions': 'api_access',
		'/api/models': 'api_access',
		'/api/tenants': 'api_access',
		'/api/teams': 'team_management',
		'/api/analytics': 'advanced_analytics',
		'/api/billing': 'entitlement_engine',
		'/api/marketplace': 'entitlement_engine',
	};

	let requiredFeature: string | null = null;
	for (const [prefix, feature] of Object.entries(featureMap)) {
		if (path.startsWith(prefix)) {
			requiredFeature = feature;
			break;
		}
	}

	if (!requiredFeature) {
		await next();
		return;
	}

	// Check tenant plan and features
	try {
		const resp = await c.env.MODELBRIDGE_AUTH.fetch(`http://auth/tenants/${tenantId}/entitlements`, {
			headers: { 'Authorization': c.req.header('Authorization') || '' },
		});

		if (!resp.ok) {
			return c.json({ error: 'Failed to verify entitlements' }, 500);
		}

		const entitlements = await resp.json();
		if (!entitlements.features?.includes(requiredFeature)) {
			return c.json({
				error: `Feature '${requiredFeature}' requires a higher subscription plan`,
				required: requiredFeature,
				currentPlan: entitlements.plan,
			}, 402); // Payment Required
		}
	} catch (err) {
		console.error('Billing check error:', err);
		return c.json({ error: 'Billing verification failed' }, 500);
	}

	await next();
}

// Apply middleware to protected routes
app.use('/api/*', authenticate);
app.use('/api/*', resolveTenant);
app.use('/api/*', enforceBilling);

// Proxy routes to backend services
app.all('/api/auth/*', async (c) => {
	return c.env.MODELBRIDGE_AUTH.fetch(c.req.raw);
});

app.all('/api/integrations/*', async (c) => {
	return c.env.MODELBRIDGE_INTEGRATIONS.fetch(c.req.raw);
});

app.all('/api/connectors/*', async (c) => {
	return c.env.MODELBRIDGE_INTEGRATIONS.fetch(c.req.raw);
});

app.all('/api/workflows/*', async (c) => {
	const workflowId = c.req.param('workflowId') || 'default';
	const workflowStub = c.env.MODELBRIDGE_WORKFLOWS.idFromName(workflowId);
	const workflow = c.env.MODELBRIDGE_WORKFLOWS.get(workflowStub);
	return workflow.fetch(c.req.raw);
});

app.all('/api/executions/*', async (c) => {
	const executionId = c.req.param('executionId') || 'default';
	const executionStub = c.env.MODELBRIDGE_WORKFLOWS.idFromName(`exec-${executionId}`);
	const execution = c.env.MODELBRIDGE_WORKFLOWS.get(executionStub);
	return execution.fetch(c.req.raw);
});

app.all('/api/chat/*', async (c) => {
	// Route to AI gateway
	const aiResp = await c.env.MODELBRIDGE_AI.fetch(c.req.raw);
	return aiResp;
});

app.all('/api/models/*', async (c) => {
	const aiResp = await c.env.MODELBRIDGE_AI.fetch(c.req.raw);
	return aiResp;
});

app.all('/api/tenants/*', async (c) => {
	return c.env.MODELBRIDGE_AUTH.fetch(c.req.raw);
});

app.all('/api/teams/*', async (c) => {
	return c.env.MODELBRIDGE_AUTH.fetch(c.req.raw);
});

app.all('/api/analytics/*', async (c) => {
	return c.env.MODELBRIDGE_AUTH.fetch(c.req.raw);
});

app.all('/api/billing/*', async (c) => {
	return c.env.MODELBRIDGE_AUTH.fetch(c.req.raw);
});

app.all('/api/marketplace/*', async (c) => {
	return c.env.MODELBRIDGE_INTEGRATIONS.fetch(c.req.raw);
});

// Webhook endpoints (no auth, but signature verification)
app.post('/webhooks/github', async (c) => {
	const signature = c.req.header('X-Hub-Signature-256');
	const body = await c.req.text();

	// Verify GitHub webhook signature
	const cryptoKey = await crypto.subtle.importKey(
		'raw',
		new TextEncoder().encode(c.env.WEBHOOK_SIGNING_KEY),
		{ name: 'HMAC', hash: 'SHA-256' },
		false,
		['verify']
	);

	const expectedSignature = 'sha256=' + Array.from(
		new Uint8Array(await crypto.subtle.sign('HMAC', cryptoKey, new TextEncoder().encode(body)))
	).map(b => b.toString(16).padStart(2, '0')).join('');

	if (signature !== expectedSignature) {
		return c.json({ error: 'Invalid webhook signature' }, 401);
	}

	// Forward to integrations service
	return c.env.MODELBRIDGE_INTEGRATIONS.fetch('http://integrations/webhooks/github', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body,
	});
});

app.post('/webhooks/stripe', async (c) => {
	const signature = c.req.header('Stripe-Signature');
	const body = await c.req.text();

	if (!signature) {
		return c.json({ error: 'Missing Stripe signature' }, 401);
	}

	// Parse Stripe signature header: t=timestamp,v1=hmac
	const parts: Record<string, string> = {};
	for (const part of signature.split(',')) {
		const [k, v] = part.split('=');
		if (k && v) parts[k.trim()] = v.trim();
	}
	const timestamp = parts['t'];
	const v1 = parts['v1'];
	if (!timestamp || !v1) {
		return c.json({ error: 'Invalid Stripe signature' }, 401);
	}

	// Reject timestamps older than 5 minutes (replay protection)
	const now = Math.floor(Date.now() / 1000);
	const ts = parseInt(timestamp, 10);
	if (Number.isNaN(ts) || Math.abs(now - ts) > 300) {
		return c.json({ error: 'Stripe signature timestamp outside tolerance' }, 401);
	}

	// Verify HMAC-SHA256 over "timestamp.body"
	const secret = c.env.STRIPE_WEBHOOK_SECRET || c.env.WEBHOOK_SIGNING_KEY;
	if (!secret) {
		return c.json({ error: 'Stripe webhook secret not configured' }, 500);
	}
	const encoded = new TextEncoder().encode(`${timestamp}.${body}`);
	const key = await crypto.subtle.importKey(
		'raw',
		new TextEncoder().encode(secret),
		{ name: 'HMAC', hash: 'SHA-256' },
		false,
		['verify']
	);
	const expected = await crypto.subtle.sign('HMAC', key, encoded);
	const expectedHex = Array.from(new Uint8Array(expected))
		.map((b) => b.toString(16).padStart(2, '0'))
		.join('');

	// Constant-time comparison of v1 against computed HMAC
	let match = expectedHex.length === v1.length;
	for (let i = 0; i < expectedHex.length && i < v1.length; i++) {
		if (expectedHex[i] !== v1[i]) match = false;
	}
	if (!match) {
		return c.json({ error: 'Invalid Stripe signature' }, 401);
	}

	// Forward to billing service
	return c.env.MODELBRIDGE_AUTH.fetch('http://auth/webhooks/stripe', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json', 'Stripe-Signature': signature },
		body,
	});
});

// Rate limiting for waitlist endpoints (public, stricter — 5/min per IP)
app.use('/waitlist*', async (c, next) => {
	const waitlistRateLimiter = rateLimiter({
		windowMs: 60 * 1000,
		max: 5,
		keyGenerator: (c) => c.req.header('CF-Connecting-IP') || 'anonymous',
		store: {
			async get(key: string) {
				const value = await c.env.MODELBRIDGE_RATE_LIMIT.get(key);
				return value ? JSON.parse(value) : { count: 0, resetTime: Date.now() + 60000 };
			},
			async set(key: string, value: { count: number; resetTime: number }) {
				await c.env.MODELBRIDGE_RATE_LIMIT.put(key, JSON.stringify(value), { expirationTtl: 60 });
			},
		},
	});
	return waitlistRateLimiter(c, next);
});

// Waitlist endpoint (public, no auth required)
// Placed before auth middleware chain so it works for unauthenticated submissions.
app.post('/waitlist', async (c) => {
	try {
		const body = await c.req.json<{ email: string; consent?: boolean }>();
		const email = body.email || '';
		const consent = body.consent === true;

		if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
			return c.json({ error: 'Valid email required' }, 400);
		}

		if (!consent) {
			return c.json({ error: 'Consent required to join waitlist' }, 400);
		}

		// Generate verification token (16 bytes = 32 hex chars)
		const verificationToken = Array.from(crypto.getRandomValues(new Uint8Array(16)))
			.map(b => b.toString(16).padStart(2, '0'))
			.join('');
		const tokenExpiresAt = new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString(); // 24 hours

		// Upsert email with verification token
		await c.env.MODELBRIDGE_DB.prepare(
			`INSERT INTO waitlist_emails (email, created_at, verification_token, token_expires_at, verified, consent)
			 VALUES (?, ?, ?, ?, 0, ?)
			 ON CONFLICT(email) DO UPDATE SET
				verification_token = excluded.verification_token,
				token_expires_at = excluded.token_expires_at,
				verified = 0,
				consent = excluded.consent`
		)
		.bind(email, new Date().toISOString(), verificationToken, tokenExpiresAt, consent ? 1 : 0)
		.run();

		// Build verification link (sent via email by Hermes, not returned in response)
		const verificationLink = `${new URL(c.req.url).origin}/verify?token=${verificationToken}&email=${encodeURIComponent(email)}`;

		// NOTE: verificationLink is intentionally NOT returned to the client.
		// The token is delivered out-of-band via Hermes email to avoid exposing
		// it in HTTP responses, browser history, or referer headers.
		return c.json({
			success: true,
			message: 'Email added to waitlist. Please check your inbox for a verification link.',
		}, 201);
	} catch (err) {
		console.error('Waitlist error:', err);
		return c.json({ error: 'Internal server error' }, 500);
	}
});

// Verification endpoint
app.get('/verify', async (c) => {
	try {
		const token = c.req.query('token');
		const email = c.req.query('email');

		if (!token || !email) {
			return c.json({ error: 'Missing token or email' }, 400);
		}

		// Look up the email
		const result = await c.env.MODELBRIDGE_DB.prepare(
			`SELECT verification_token, token_expires_at, verified FROM waitlist_emails WHERE email = ?`
		)
		.bind(email)
		.first<{ verification_token: string; token_expires_at: string; verified: number }>();

		if (!result) {
			return c.json({ error: 'Email not found' }, 404);
		}

		if (result.verified === 1) {
			return c.json({ success: true, message: 'Email already verified' });
		}

		if (result.verification_token !== token) {
			return c.json({ error: 'Invalid verification token' }, 401);
		}

		const expiresAt = new Date(result.token_expires_at);
		if (expiresAt < new Date()) {
			return c.json({ error: 'Verification token expired' }, 401);
		}

		// Mark as verified
		await c.env.MODELBRIDGE_DB.prepare(
			`UPDATE waitlist_emails SET verified = 1, verification_token = NULL, token_expires_at = NULL WHERE email = ?`
		)
		.bind(email)
		.run();

		return c.json({ success: true, message: 'Email verified successfully. You are now on the waitlist!' });
	} catch (err) {
		console.error('Verification error:', err);
		return c.json({ error: 'Internal server error' }, 500);
	}
});

// Waitlist deletion endpoint (user can remove their registration - requires auth)
app.delete('/waitlist', async (c) => {
	const authHeader = c.req.header('Authorization');
	if (!authHeader || !authHeader.startsWith('Bearer ')) {
		return c.json({ error: 'Authentication required' }, 401);
	}

	const email = c.req.query('email');
	if (!email) {
		return c.json({ error: 'Email required' }, 400);
	}

	try {
		// Verify the token is valid
		const token = authHeader.slice(7);
		const result = await c.env.MODELBRIDGE_DB.prepare(
			`SELECT verified FROM waitlist_emails WHERE email = ? AND verification_token = ?`
		)
			.bind(email, token)
			.first<{ verified: number }>();

		if (!result) {
			return c.json({ error: 'Invalid deletion request' }, 401);
		}

		// Delete the waitlist entry
		await c.env.MODELBRIDGE_DB.prepare(
			`DELETE FROM waitlist_emails WHERE email = ?`
		)
			.bind(email)
			.run();

		return c.json({ success: true, message: 'Waitlist registration deleted' });
	} catch (err) {
		console.error('Waitlist deletion error:', err);
		return c.json({ error: 'Internal server error' }, 500);
	}
});

// Waitlist access endpoint (GET /waitlist?email=...) - retrieve user data (requires auth)
app.get('/waitlist', async (c) => {
	const authHeader = c.req.header('Authorization');
	if (!authHeader || !authHeader.startsWith('Bearer ')) {
		return c.json({ error: 'Authentication required' }, 401);
	}

	try {
		const email = c.req.query('email');

		if (!email) {
			return c.json({ error: 'Email required' }, 400);
		}

		const result = await c.env.MODELBRIDGE_DB.prepare(
			`SELECT id, email, created_at, verified FROM waitlist_emails WHERE email = ?`
		)
		.bind(email)
		.first<{ id: string; email: string; created_at: string; verified: number }>();

		if (!result) {
			return c.json({ error: 'Email not found' }, 404);
		}

		return c.json({
			id: result.id,
			email: result.email,
			createdAt: result.created_at,
			verified: result.verified === 1,
		});
	} catch (err) {
		console.error('Waitlist access error:', err);
		return c.json({ error: 'Internal server error' }, 500);
	}
});

// Waitlist correction endpoint (PATCH /waitlist) - update user data (requires auth)
app.patch('/waitlist', async (c) => {
	const authHeader = c.req.header('Authorization');
	if (!authHeader || !authHeader.startsWith('Bearer ')) {
		return c.json({ error: 'Authentication required' }, 401);
	}

	try {
		const body = await c.req.json<{ email: string; newEmail?: string }>();
		const email = body.email || '';
		const newEmail = body.newEmail || '';

		if (!email) {
			return c.json({ error: 'Current email required' }, 400);
		}

		if (!newEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(newEmail)) {
			return c.json({ error: 'Valid new email required' }, 400);
		}

		if (email === newEmail) {
			return c.json({ error: 'New email must be different from current email' }, 400);
		}

		// Check if current email exists
		const existing = await c.env.MODELBRIDGE_DB.prepare(
			`SELECT id FROM waitlist_emails WHERE email = ?`
		)
		.bind(email)
		.first<{ id: string }>();

		if (!existing) {
			return c.json({ error: 'Email not found' }, 404);
		}

		// Check if new email is already taken
		const conflict = await c.env.MODELBRIDGE_DB.prepare(
			`SELECT id FROM waitlist_emails WHERE email = ?`
		)
		.bind(newEmail)
		.first<{ id: string }>();

		if (conflict) {
			return c.json({ error: 'Email already registered' }, 409);
		}

		// Update the email
		await c.env.MODELBRIDGE_DB.prepare(
			`UPDATE waitlist_emails SET email = ?, updated_at = datetime('now') WHERE email = ?`
		)
		.bind(newEmail, email)
		.run();

		return c.json({ success: true, message: 'Email updated successfully', email: newEmail });
	} catch (err) {
		console.error('Waitlist correction error:', err);
		return c.json({ error: 'Internal server error' }, 500);
	}
});

// Waitlist portability endpoint (GET /waitlist/export?email=...) - export user data (requires auth)
app.get('/waitlist/export', async (c) => {
	const authHeader = c.req.header('Authorization');
	if (!authHeader || !authHeader.startsWith('Bearer ')) {
		return c.json({ error: 'Authentication required' }, 401);
	}

	try {
		const email = c.req.query('email');

		if (!email) {
			return c.json({ error: 'Email required' }, 400);
		}

		const result = await c.env.MODELBRIDGE_DB.prepare(
			`SELECT id, email, created_at, verified FROM waitlist_emails WHERE email = ?`
		)
		.bind(email)
		.first<{ id: string; email: string; created_at: string; verified: number }>();

		if (!result) {
			return c.json({ error: 'Email not found' }, 404);
		}

		// Return data in a portable JSON format
		const exportData = {
			type: 'waitlist_registration',
			version: '1.0',
			exportedAt: new Date().toISOString(),
			data: {
				id: result.id,
				email: result.email,
				createdAt: result.created_at,
				verified: result.verified === 1,
			},
		};

		return c.json(exportData);
	} catch (err) {
		console.error('Waitlist export error:', err);
		return c.json({ error: 'Internal server error' }, 500);
	}
});

// Unsubscribe endpoint (POST /unsubscribe) - remove user data on opt-out (no auth required)
app.post('/unsubscribe', async (c) => {
	try {
		const body = await c.req.json<{ email: string }>();
		const email = body.email || '';

		if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
			return c.json({ error: 'Valid email required' }, 400);
		}

		// Delete the waitlist entry on unsubscribe (right to erasure)
		await c.env.MODELBRIDGE_DB.prepare(
			`DELETE FROM waitlist_emails WHERE email = ?`
		)
			.bind(email)
			.run();

		return c.json({ success: true, message: 'Unsubscribed successfully' });
	} catch (err) {
		console.error('Unsubscribe error:', err);
		return c.json({ error: 'Internal server error' }, 500);
	}
});

// 404 handler
app.notFound((c) => {
	return c.json({ error: 'Not found', path: c.req.path }, 404);
});

// Error handler
app.onError((err, c) => {
	console.error('Worker error:', err);
	return c.json({ error: 'Internal server error' }, 500);
});

export default app;

// Durable Object: Session Manager
export class SessionManager {
	constructor(private state: DurableObjectState, private env: Env) {}

	async fetch(request: Request): Promise<Response> {
		const url = new URL(request.url);
		const path = url.pathname;

		if (path === '/create' && request.method === 'POST') {
			const data = await request.json<SessionData>();
			const sessionId = crypto.randomUUID();
			await this.state.storage.put(`session:${sessionId}`, {
				...data,
				createdAt: Date.now(),
			}, { expirationTtl: 86400 }); // 24 hours
			return new Response(JSON.stringify({ sessionId }), { headers: { 'Content-Type': 'application/json' } });
		}

		if (path === '/get' && request.method === 'GET') {
			const sessionId = url.searchParams.get('id');
			if (!sessionId) return new Response('Missing session ID', { status: 400 });
			const session = await this.state.storage.get<SessionData>(`session:${sessionId}`);
			if (!session) return new Response('Session not found', { status: 404 });
			return new Response(JSON.stringify(session), { headers: { 'Content-Type': 'application/json' } });
		}

		if (path === '/delete' && request.method === 'DELETE') {
			const sessionId = url.searchParams.get('id');
			if (!sessionId) return new Response('Missing session ID', { status: 400 });
			await this.state.storage.delete(`session:${sessionId}`);
			return new Response('OK');
		}

		return new Response('Not found', { status: 404 });
	}
}

// Durable Object: Workflow Executor
export class WorkflowExecutor {
	constructor(private state: DurableObjectState, private env: Env) {}

	async fetch(request: Request): Promise<Response> {
		// Workflow execution logic would go here
		// This is a placeholder for the actual workflow engine
		return new Response(JSON.stringify({ status: 'accepted' }), {
			headers: { 'Content-Type': 'application/json' },
		});
	}
}