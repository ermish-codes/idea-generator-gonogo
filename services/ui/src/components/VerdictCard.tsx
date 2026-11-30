import { useState } from 'react';
import type { Dimension, Verdict, VerdictLabel } from '../lib/types';

const DIMENSION_LABELS: Record<Dimension, string> = {
  demand_pain: 'Demand & Pain',
  competition: 'Competition',
  differentiation: 'Differentiation',
  feasibility: 'Feasibility',
  risk: 'Risk',
  learning: 'Learning',
};

const VERDICT_PILL_CLASS: Record<VerdictLabel, string> = {
  GO: 'pill-go',
  PIVOT: 'pill-pivot',
  'NO-GO': 'pill-nogo',
  INSUFFICIENT_EVIDENCE: 'pill-insufficient',
};

const VERDICT_DISPLAY: Record<VerdictLabel, string> = {
  GO: 'GO',
  PIVOT: 'PIVOT',
  'NO-GO': 'NO-GO',
  INSUFFICIENT_EVIDENCE: 'INSUFFICIENT EVIDENCE',
};

interface VerdictCardProps {
  verdict: Verdict;
  onChallengeClick?: () => void;
  onApplyWhatIf?: (dimension: Dimension, newScore: number) => Promise<void> | void;
}

export function VerdictCard({
  verdict,
  onChallengeClick,
  onApplyWhatIf,
}: VerdictCardProps) {
  const [expandedDims, setExpandedDims] = useState<Record<string, boolean>>({});
  const [showWhatIfForm, setShowWhatIfForm] = useState(false);
  const [whatIfDim, setWhatIfDim] = useState<Dimension>('competition');
  const [whatIfScore, setWhatIfScore] = useState<string>('3.0');
  const [applying, setApplying] = useState(false);

  const toggleEvidence = (dim: string) => {
    setExpandedDims((prev) => ({ ...prev, [dim]: !prev[dim] }));
  };

  const handleApply = async (dimension: Dimension, newScore: number) => {
    if (!onApplyWhatIf) return;
    setApplying(true);
    try {
      await onApplyWhatIf(dimension, newScore);
    } finally {
      setApplying(false);
    }
  };

  const parseWhatIfChange = (changeStr: string): { dim: Dimension; score: number } | null => {
    const match = changeStr.match(/raise\s+([a-z_]+)\s+from\s+[\d.]+\s+to\s+([\d.]+)/i);
    if (!match) return null;
    const dim = match[1] as Dimension;
    const score = Number.parseFloat(match[2]);
    if (Number.isNaN(score)) return null;
    return { dim, score };
  };

  const showWwmg =
    (verdict.verdict === 'PIVOT' || verdict.verdict === 'NO-GO') &&
    verdict.what_would_make_go.length > 0;

  return (
    <div className="card flex flex-col gap-3">
      {/* Header row */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-semibold text-text-primary">
          {verdict.title ?? `Idea ${verdict.idea_id}`}
        </h1>
        <div className="flex items-center gap-3">
          <span
            data-verdict={verdict.verdict}
            className={`rounded-full px-3 py-1 text-sm font-medium ${VERDICT_PILL_CLASS[verdict.verdict]}`}
          >
            {VERDICT_DISPLAY[verdict.verdict]}
          </span>
          <span
            className={`rounded-md px-2 py-0.5 text-xs font-medium border ${
              verdict.stability === 'STABLE'
                ? 'border-verdict-go text-verdict-go'
                : 'border-verdict-pivot text-verdict-pivot'
            }`}
          >
            {verdict.stability}
          </span>
        </div>
      </div>

      {/* Score row */}
      <div className="flex flex-wrap items-baseline gap-4">
        <div className="flex items-baseline gap-1.5">
          <span className="text-4xl font-bold tabular-nums overall-score text-text-primary">
            {verdict.score.toFixed(1)}
          </span>
          <span className="text-sm text-text-muted tabular-nums">/ 100</span>
        </div>
        <span className="text-sm text-text-secondary tabular-nums confidence-value">
          Confidence {verdict.confidence.toFixed(2)}
        </span>
      </div>

      {/* Gates row */}
      <div className="flex flex-wrap gap-2">
        {(Object.entries(verdict.gates) as Array<[string, 'pass' | 'fail']>).map(
          ([gateName, gateStatus]) => (
            <span
              key={gateName}
              className={`rounded-md px-2 py-1 text-xs font-medium ${
                gateStatus === 'pass' ? 'gate-pass' : 'gate-fail'
              }`}
            >
              {gateStatus === 'pass' ? '✓' : '✗'} {gateName}
            </span>
          ),
        )}
      </div>

      {/* Dimensions list */}
      <div className="flex flex-col gap-3 pt-2 border-t border-border-subtle">
        {verdict.scores.map((dim) => {
          const fillClass =
            dim.score >= 4
              ? 'fill-score-good'
              : dim.score >= 2.5
                ? 'fill-score-mid'
                : 'fill-score-low';
          const pct = Math.max(0, Math.min(100, (dim.score / 5) * 100));
          const isExpanded = Boolean(expandedDims[dim.dimension]);

          return (
            <div key={dim.dimension} className="flex flex-col gap-1.5">
              <div className="grid grid-cols-1 sm:grid-cols-12 items-center gap-3">
                <span className="sm:col-span-3 text-sm font-medium text-text-primary">
                  {DIMENSION_LABELS[dim.dimension] ?? dim.dimension}
                </span>
                <div className="sm:col-span-6">
                  <svg
                    width="100%"
                    height="6"
                    className="rounded-full bg-bg-hover overflow-hidden block"
                    aria-label={`${dim.dimension} score bar`}
                  >
                    <rect width={`${pct}%`} height="6" rx="3" className={fillClass} />
                  </svg>
                </div>
                <div className="sm:col-span-3 flex items-center justify-end gap-2">
                  <span className="text-sm font-medium tabular-nums dimension-score text-text-primary">
                    {dim.score.toFixed(1)}/5
                  </span>
                  <span className="text-xs text-text-muted tabular-nums">
                    conf {dim.confidence.toFixed(2)}
                  </span>
                </div>
              </div>

              <div className="pl-3 flex flex-col gap-1.5">
                <button
                  type="button"
                  onClick={() => toggleEvidence(dim.dimension)}
                  className="self-start text-xs text-accent-blue hover:underline"
                >
                  {isExpanded ? 'Hide evidence' : 'Show evidence'}
                </button>
                {isExpanded && (
                  <div className="text-xs text-text-secondary flex flex-col gap-1.5">
                    <p>{dim.reason}</p>
                    <div className="flex flex-wrap gap-1.5">
                      {dim.evidence_ids.map((evId) => (
                        <button
                          key={evId}
                          type="button"
                          disabled
                          className="rounded px-2 py-0.5 text-xs bg-bg-elevated border border-border-subtle text-text-muted cursor-not-allowed"
                        >
                          {evId}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {/* What-would-make-GO panel */}
      {showWwmg && (
        <div className="pt-2 border-t border-border-subtle flex flex-col gap-2">
          <h2 className="text-sm font-semibold text-text-primary">
            What would make this GO?
          </h2>
          <ul className="flex flex-col gap-2">
            {verdict.what_would_make_go.map((item) => {
              const parsed = parseWhatIfChange(item.change);
              return (
                <li
                  key={item.change}
                  className="flex flex-wrap items-center justify-between gap-2 text-xs text-text-secondary bg-bg-elevated border border-border-subtle rounded-md px-3 py-2"
                >
                  <span className="tabular-nums">
                    {item.change} → {item.new_score.toFixed(1)}, {item.new_verdict}
                  </span>
                  {parsed && onApplyWhatIf && (
                    <button
                      type="button"
                      disabled={applying}
                      onClick={() => void handleApply(parsed.dim, parsed.score)}
                      className="btn text-xs py-1 px-2"
                    >
                      Apply
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {/* Sensitivity footer */}
      <div className="pt-2 border-t border-border-subtle flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-text-muted tabular-nums">
          Sensitivity: {verdict.sensitivity.runs} runs, {verdict.sensitivity.flipped} flipped →{' '}
          {verdict.stability}
        </p>
        <div className="flex items-center gap-2">
          {onChallengeClick && (
            <button type="button" onClick={onChallengeClick} className="btn text-sm">
              Challenge
            </button>
          )}
          {onApplyWhatIf && (
            <button
              type="button"
              onClick={() => setShowWhatIfForm((prev) => !prev)}
              className="btn text-sm"
            >
              What if…
            </button>
          )}
        </div>
      </div>

      {/* Inline What-if form */}
      {showWhatIfForm && onApplyWhatIf && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const val = Number.parseFloat(whatIfScore);
            if (!Number.isNaN(val)) {
              void handleApply(whatIfDim, val);
            }
          }}
          className="pt-2 border-t border-border-subtle flex flex-wrap items-end gap-3"
        >
          <label className="flex flex-col gap-1 text-xs text-text-secondary">
            Dimension
            <select
              value={whatIfDim}
              onChange={(e) => setWhatIfDim(e.target.value as Dimension)}
              className="bg-bg-elevated border border-border-subtle rounded-md px-2 py-1.5 text-sm text-text-primary"
            >
              {(Object.keys(DIMENSION_LABELS) as Dimension[]).map((d) => (
                <option key={d} value={d}>
                  {DIMENSION_LABELS[d]}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-text-secondary">
            New score (0–5)
            <input
              type="number"
              min="0"
              max="5"
              step="0.5"
              value={whatIfScore}
              onChange={(e) => setWhatIfScore(e.target.value)}
              className="bg-bg-elevated border border-border-subtle rounded-md px-2 py-1.5 text-sm text-text-primary tabular-nums w-24"
            />
          </label>
          <button type="submit" disabled={applying} className="btn btn-primary text-sm">
            Simulate
          </button>
        </form>
      )}
    </div>
  );
}
