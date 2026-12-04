"""
DEV-ONLY MOCK for M6 /search.
This is NOT the production knowledge base. The real M6 is in a separate
branch owned by the other team member. This mock exists so M3 orchestration
can be developed and tested locally without waiting for M6.
- Data source: fixtures/mock_cards.json (small hand-curated sample)
- Search: naive keyword overlap, no embeddings
- When real M6 is ready, swap M3's KB_SERVICE_URL env var — do not delete this mock, keep it for tests
"""
