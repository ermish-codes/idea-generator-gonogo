# M7 Niche and Trend Analyst (`services/analyst`)

Clusters Knowledge Base `IdeaCard`s into named niches, computes monthly launch/mention time series (`niche_stats`), classifies `rising` / `flat` / `saturated` trends, and outputs gap lists (`NicheGap[]`) feeding M8 and M9.

## Endpoints
- `POST /analyze` — run clustering & trend analysis and persist `niches` + `niche_stats`
- `GET /niches` — list tracked niches
- `GET /niches/{id}/stats` — monthly time series
- `GET /gaps` — ranked market gaps with `evidence_ids`
- `GET /health`, `GET /ready`, `GET /metrics`
