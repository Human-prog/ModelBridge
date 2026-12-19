# Design System

ModelBridge has two distinct interfaces: a public site that explains the
project and a local dashboard used to operate it. Keep their visual worlds
separate while sharing product language and truthful claims.

## Public website

**Mode:** Persuade. Use the landscape-led compositions from the supplied
references, compact navigation, and direct links to verified project
information.

- Dark charcoal (`#1d1d1d`) and white are the primary surfaces; the waitlist
  hero keeps its distinct light treatment.
- Use the existing system sans-serif stack and clear, compact headings.
- Landing, waitlist, contact, and pricing are static pages in `site/`.
- Waitlist and contact forms are previews only; they do not send or store
  submissions. Commercial pricing is not published.
- Scenic backgrounds are decorative and layered over readable color gradients.
  Their image files are bundled locally in `site/assets/`, so the public pages
  do not rely on an external image host at runtime.

### Scenic image provenance

These images are from Unsplash and are bundled under the
[Unsplash License](https://unsplash.com/license). The listed IDs identify the
original CDN sources:

| Page or section | Local asset | Source |
| --- | --- | --- |
| Landing hero | `site/assets/alpine.jpg` | [1506905925346-21bda4d32df4](https://images.unsplash.com/photo-1506905925346-21bda4d32df4?auto=format&fit=crop&w=700&q=78) |
| Waitlist hero | `site/assets/valley.jpg` | [1506744038136-46273834b3fb](https://images.unsplash.com/photo-1506744038136-46273834b3fb?auto=format&fit=crop&w=700&q=78) |
| Contact hero | `site/assets/fern.jpg` | [1497250681960-ef046c08a56e](https://images.unsplash.com/photo-1497250681960-ef046c08a56e?auto=format&fit=crop&w=700&q=78) |
| Pricing hero | `site/assets/alpine.jpg` | [1506905925346-21bda4d32df4](https://images.unsplash.com/photo-1506905925346-21bda4d32df4?auto=format&fit=crop&w=700&q=78) |
| Landing landscape section | `site/assets/fern.jpg` | [1497250681960-ef046c08a56e](https://images.unsplash.com/photo-1497250681960-ef046c08a56e?auto=format&fit=crop&w=700&q=78) |

## Local dashboard

**Mode:** Operate. Keep the local runtime and its current state easy to scan;
never copy finance-specific sample figures from the visual reference.

- The overview uses a dark outer frame around a white work surface, compact
  left navigation, restrained borders, and small data labels.
- Blue (`#1769d2`) marks primary actions; green, amber, and red identify
  verified, pending, and unsupported states.
- Overview metrics and tables come from existing local API routes. API request
  and token counts are process-local; audit summaries omit prompt and
  completion content.
- Preserve the user's saved theme preference. Light is the default; existing
  Ink and Midnight themes remain available.
- The dashboard is self-contained and offline-capable. Keep its loopback-only
  boundary, routes, authentication behavior, and configuration transaction
  guards unchanged.

## Shared interaction rules

- Keep all content responsive and keyboard reachable, with visible focus.
- Represent loading, unavailable, and empty data honestly. Do not replace
  missing service data with illustrative business metrics.
- Keep external services out of dashboard operation. Public forms remain
  non-submitting until verified destinations exist.
