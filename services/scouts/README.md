# M4 Scout Agents (`services/scouts`)

Collects public startup, product, and user-pain data from **Hacker News**, **GitHub**, and **Reddit**. Every outbound HTTP call goes exclusively through M5 (`POST /fetch`).

## Modes
- **On-demand HTTP**: `POST /scout` with `{source, query?, limit?}`
- **Scheduled CronJob CLI**: `python -m services.scouts.src.main --source hn --limit 50 --out /tmp/hn.jsonl`

## Run & Test
```bash
uvicorn services.scouts.src.main:app --host 0.0.0.0 --port 8004 --reload
pytest services/scouts -q
```
