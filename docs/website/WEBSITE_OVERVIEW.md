# ModelBridge Website Overview

## Purpose
The ModelBridge public website serves as the official public-facing presence for the ModelBridge platform. It communicates the product vision, explains the platform's purpose, and provides an early-access waitlist for interested visitors.

## Scope
- **Marketing Website**: Public landing page with product positioning, capabilities, architecture, and waitlist registration
- **Not part of the dashboard**: The marketing website is separate from the existing local dashboard (port 8766)
- **Early-access waitlist**: Visitors can register interest in ModelBridge

## Key Deliverables
1. Landing page with hero section, problem statement, solution overview, capabilities, and architecture
2. Functional waitlist backend with Turnstile protection
3. D1 database for waitlist registration storage
4. Cloudflare Pages deployment
5. Full documentation

## Pages
- `/` - Main landing page
- `/waitlist` - Waitlist registration page (or embedded form on landing)
- `/privacy` - Privacy policy
- `/terms` - Terms of service (if needed)

## Technology Stack
- **Frontend**: Static HTML/CSS/JavaScript or lightweight framework
- **Hosting**: Cloudflare Pages
- **Database**: Cloudflare D1
- **Spam Protection**: Cloudflare Turnstile
- **Build**: Vite or plain static build