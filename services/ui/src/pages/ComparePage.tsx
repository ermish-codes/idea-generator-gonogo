import { useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import axios from 'axios';
import { api } from '../lib/api';
import type { IdeaHistoryItem, Verdict } from '../lib/types';
import { useToast } from '../contexts/ToastContext';

interface CompareSide {
  idea_id: string;
  verdict?: string;
  score?: number;
  dimensions?: Record<string, number>;
  scores?: Verdict['scores'];
}

interface CompareResponse {
  a: CompareSide;
  b: CompareSide;
  deltas?: Record<string, number>;
  winner?: string;
}

function extractDimensions(side: CompareSide): Record<string, number> {
  if (side.dimensions) return side.dimensions;
  const out: Record<string, number> = {};
  for (const s of side.scores ?? []) {
    out[s.dimension] = s.score;
  }
  return out;
}

export function ComparePage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const idA = searchParams.get('a') ?? '';
  const idB = searchParams.get('b') ?? '';
  const { addToast } = useToast();

  const ideasQuery = useQuery<IdeaHistoryItem[]>({
    queryKey: ['ideas'],
    queryFn: async () => {
      try {
        const resp = await api.get<IdeaHistoryItem[]>('/ideas');
        return resp.data;
      } catch {
        return [];
      }
    },
    retry: false,
  });

  const compareQuery = useQuery<CompareResponse | null>({
    queryKey: ['compare', idA, idB],
    enabled: Boolean(idA && idB),
    queryFn: async () => {
      try {
        const resp = await api.get<CompareResponse>('/compare', {
          params: { a: idA, b: idB },
        });
        return resp.data;
      } catch (err: unknown) {
        if (axios.isAxiosError(err) && err.response?.status === 501) {
          addToast('Compare endpoint not available yet (M3 in progress)', 'warning');
          return null;
        }
        throw err;
      }
    },
    retry: false,
  });

  const data = compareQuery.data;
  const historyItems = ideasQuery.data ?? [];

  const dimsA = data ? extractDimensions(data.a) : {};
  const dimsB = data ? extractDimensions(data.b) : {};
  const allDims = Array.from(new Set([...Object.keys(dimsA), ...Object.keys(dimsB)]));

  const labelForId = (ideaId: string): string => {
    const match = historyItems.find((i) => (i.idea_id ?? i.id) === ideaId);
    return match ? match.title : ideaId;
  };

  return (
    <div className="card flex flex-col gap-3 max-w-4xl">
      <h1 className="text-xl font-semibold text-text-primary">Compare Verdicts</h1>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <label className="flex flex-col gap-1 text-xs text-text-secondary">
          Idea A
          <select
            value={idA}
            onChange={(e) => setSearchParams({ a: e.target.value, b: idB })}
            className="bg-bg-elevated border border-border-subtle rounded-md px-3 py-1.5 text-sm text-text-primary"
          >
            <option value="">Select Idea A…</option>
            {historyItems.map((item) => {
              const itemId = item.idea_id ?? item.id ?? '';
              const vLabel = item.latest_verdict ?? item.verdict ?? '';
              const sVal = item.latest_score ?? item.score;
              return (
                <option key={itemId} value={itemId}>
                  {item.title} {vLabel ? `(${vLabel}${sVal != null ? ` ${sVal.toFixed(1)}` : ''})` : ''}
                </option>
              );
            })}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-xs text-text-secondary">
          Idea B
          <select
            value={idB}
            onChange={(e) => setSearchParams({ a: idA, b: e.target.value })}
            className="bg-bg-elevated border border-border-subtle rounded-md px-3 py-1.5 text-sm text-text-primary"
          >
            <option value="">Select Idea B…</option>
            {historyItems.map((item) => {
              const itemId = item.idea_id ?? item.id ?? '';
              const vLabel = item.latest_verdict ?? item.verdict ?? '';
              const sVal = item.latest_score ?? item.score;
              return (
                <option key={itemId} value={itemId}>
                  {item.title} {vLabel ? `(${vLabel}${sVal != null ? ` ${sVal.toFixed(1)}` : ''})` : ''}
                </option>
              );
            })}
          </select>
        </label>
      </div>

      {!idA || !idB ? (
        <p className="text-sm text-text-secondary">
          Select two ideas from the dropdowns above or provide <code>?a=X&amp;b=Y</code>.
        </p>
      ) : compareQuery.isLoading ? (
        <p className="text-sm text-text-secondary">Loading comparison…</p>
      ) : data && allDims.length > 0 ? (
        <div className="flex flex-col gap-3 pt-2 border-t border-border-subtle">
          {(data.a.verdict || data.winner) && (
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-text-secondary">
              <span>
                <strong>A:</strong> {labelForId(data.a.idea_id)} — {data.a.verdict ?? '—'}{' '}
                {data.a.score != null ? `(${data.a.score.toFixed(1)})` : ''}
              </span>
              <span>
                <strong>B:</strong> {labelForId(data.b.idea_id)} — {data.b.verdict ?? '—'}{' '}
                {data.b.score != null ? `(${data.b.score.toFixed(1)})` : ''}
              </span>
              {data.winner && (
                <span className="font-semibold text-text-primary">
                  Winner: {data.winner === 'tie' ? 'Tie' : data.winner.toUpperCase()}
                </span>
              )}
            </div>
          )}
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="border-b border-border-subtle text-xs text-text-muted">
                  <th className="py-2 pr-4">Dimension</th>
                  <th className="py-2 pr-4">A ({labelForId(data.a.idea_id)})</th>
                  <th className="py-2 pr-4">B ({labelForId(data.b.idea_id)})</th>
                  <th className="py-2">Delta (B − A)</th>
                </tr>
              </thead>
              <tbody>
                {allDims.map((dim) => {
                  const scoreA = dimsA[dim] ?? 0;
                  const scoreB = dimsB[dim] ?? 0;
                  const delta = data.deltas?.[dim] ?? scoreB - scoreA;
                  const deltaColor =
                    delta > 0
                      ? 'text-score-good'
                      : delta < 0
                        ? 'text-score-low'
                        : 'text-text-muted';
                  return (
                    <tr key={dim} className="border-b border-border-subtle">
                      <td className="py-2 pr-4 font-medium text-text-primary">{dim}</td>
                      <td className="py-2 pr-4 tabular-nums dimension-score">
                        {scoreA.toFixed(1)}
                      </td>
                      <td className="py-2 pr-4 tabular-nums dimension-score">
                        {scoreB.toFixed(1)}
                      </td>
                      <td className={`py-2 tabular-nums score font-medium ${deltaColor}`}>
                        {delta > 0 ? `+${delta.toFixed(1)}` : delta.toFixed(1)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <p className="text-sm text-text-secondary">No comparison data available.</p>
      )}
    </div>
  );
}
