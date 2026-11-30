import { useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import axios from 'axios';
import { api } from '../lib/api';
import type { Verdict } from '../lib/types';
import { useToast } from '../contexts/ToastContext';

export function ComparePage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const idA = searchParams.get('a') ?? '';
  const idB = searchParams.get('b') ?? '';
  const { addToast } = useToast();

  const compareQuery = useQuery<{ a: Verdict; b: Verdict } | null>({
    queryKey: ['compare', idA, idB],
    enabled: Boolean(idA && idB),
    queryFn: async () => {
      try {
        const resp = await api.get<{ a: Verdict; b: Verdict }>('/compare', {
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

  return (
    <div className="card flex flex-col gap-3 max-w-4xl">
      <h1 className="text-xl font-semibold text-text-primary">Compare Verdicts</h1>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <label className="flex flex-col gap-1 text-xs text-text-secondary">
          Idea A ID
          <input
            type="text"
            value={idA}
            onChange={(e) => setSearchParams({ a: e.target.value, b: idB })}
            placeholder="idea_1"
            className="bg-bg-elevated border border-border-subtle rounded-md px-3 py-1.5 text-sm text-text-primary"
          />
        </label>
        <label className="flex flex-col gap-1 text-xs text-text-secondary">
          Idea B ID
          <input
            type="text"
            value={idB}
            onChange={(e) => setSearchParams({ a: idA, b: e.target.value })}
            placeholder="idea_2"
            className="bg-bg-elevated border border-border-subtle rounded-md px-3 py-1.5 text-sm text-text-primary"
          />
        </label>
      </div>

      {!idA || !idB ? (
        <p className="text-sm text-text-secondary">
          Provide query parameters <code>?a=X&amp;b=Y</code> or enter two idea IDs above.
        </p>
      ) : compareQuery.isLoading ? (
        <p className="text-sm text-text-secondary">Loading comparison…</p>
      ) : data ? (
        <div className="overflow-x-auto pt-2 border-t border-border-subtle">
          <table className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b border-border-subtle text-xs text-text-muted">
                <th className="py-2 pr-4">Dimension</th>
                <th className="py-2 pr-4">A ({data.a.idea_id})</th>
                <th className="py-2 pr-4">B ({data.b.idea_id})</th>
                <th className="py-2">Delta (B − A)</th>
              </tr>
            </thead>
            <tbody>
              {data.a.scores.map((dimA) => {
                const dimB = data.b.scores.find((d) => d.dimension === dimA.dimension);
                const scoreB = dimB?.score ?? 0;
                const delta = scoreB - dimA.score;
                const deltaColor =
                  delta > 0
                    ? 'text-score-good'
                    : delta < 0
                      ? 'text-score-low'
                      : 'text-text-muted';
                return (
                  <tr key={dimA.dimension} className="border-b border-border-subtle">
                    <td className="py-2 pr-4 font-medium text-text-primary">{dimA.dimension}</td>
                    <td className="py-2 pr-4 tabular-nums dimension-score">
                      {dimA.score.toFixed(1)}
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
      ) : (
        <p className="text-sm text-text-secondary">No comparison data available.</p>
      )}
    </div>
  );
}
