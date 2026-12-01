POST /search   in: {query, filters:{source?,niche?,date_from?,date_to?}, top_k}
               out: {items: EvidenceItem[], scores: float[]}
GET  /coverage out: {total_cards, by_source, latest_fetched_at, stale_sources}
POST /score    in: {dimension, idea_text, evidence: EvidenceItem[], profile, rubric_version}
               out: DimensionScore | {"abstain": true, "reason": str}
POST /verdict  in: {idea_id, version, profile, scores: DimensionScore[], config}
               out: Verdict
POST /whatif   in: Verdict + {change: ...}
               out: Verdict (version+1)
POST /check    in: {claims: [{text, evidence_ids}], evidence: EvidenceItem[]}
               out: {claims: [{supported: bool, reason, used_ids: []}]}
POST /trace    in: TraceRecord
               out: {ok: true}
GET  /runs/{id}/trace   out: TraceRecord[]
POST /fetch    in: {url, source, purpose}
               out: {html, text, fetched_at, sanitised, status_code}
POST /scout    in: {source, query?, limit?}
               out: {cards: IdeaCard[], fetched, errors}
POST /analyze  in: {min_cluster_size?, n_clusters?}
               out: {niches: Niche[], gaps: NicheGap[]}
GET  /niches   out: Niche[]
GET  /gaps     out: NicheGap[]
