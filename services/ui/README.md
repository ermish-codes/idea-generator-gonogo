# Idea Generator Web UI (M1)

React 18 + TypeScript + Tailwind CSS frontend for the CS4032 Idea Validator project.

## Running Locally

From `services/ui/`:

```bash
npm install
npm run dev      # dev server on http://localhost:5173 (proxies /api -> http://localhost:8000)
npm run build    # TypeScript check + production bundle in dist/
npm test         # Vitest + React Testing Library suite
npx tsc --noEmit # Strict TypeScript check
```

## Screens

- `/login` — Email/password login (`POST /api/auth/login`)
- `/register` — Account registration with password confirmation (`POST /api/auth/register`)
- `/profile` — Versioned student profile editor (`GET/PUT /api/profile`)
- `/validate` — Idea submission with example loader (`POST /api/validate`, handles 501 gracefully)
- `/runs/:id` — Live SSE agent progress & approval modal (`/api/runs/:id/events`)
- `/ideas/:id/verdict/:version` — VerdictCard with 6 dimensions, 4 gates, sensitivity, challenge, and what-if
- `/ideas` — Validation history table
- `/discover` — Niche idea discovery (`POST /api/discover`, handles 501 gracefully)
- `/compare?a=X&b=Y` — Side-by-side verdict dimension comparison

## Screenshots

- Verdict card screenshot goes in `docs/screenshots/08-verdict-card.png`.
