import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import axios from 'axios';
import { api } from '../lib/api';
import type { IdeaHistoryItem, VerdictLabel } from '../lib/types';
import { useToast } from '../contexts/ToastContext';

const PILL_CLASS: Record<VerdictLabel, string> = {
  GO: 'pill-go',
  PIVOT: 'pill-pivot',
  'NO-GO': 'pill-nogo',
  INSUFFICIENT_EVIDENCE: 'pill-insufficient',
};

export function HistoryPage() {
  const navigate = useNavigate();
  const { addToast } = useToast();

  const ideasQuery = useQuery<IdeaHistoryItem[]>({
    queryKey: ['ideas'],
    queryFn: async () => {
      try {
        const resp = await api.get<IdeaHistoryItem[]>('/ideas');
        return resp.data;
      } catch (err: unknown) {
        if (axios.isAxiosError(err) && err.response?.status === 501) {
          addToast('Ideas history not available yet (M3 in progress)', 'warning');
          return [];
        }
        throw err;
      }
    },
    retry: false,
  });

  const items = ideasQuery.data ?? [];

  return (
    <div className="card flex flex-col gap-3">
      <h1 className="text-xl font-semibold text-text-primary">Validation History</h1>

      {ideasQuery.isLoading ? (
        <p className="text-sm text-text-secondary">Loading ideas…</p>
      ) : items.length === 0 ? (
        <p className="text-sm text-text-secondary">No validated ideas yet.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-border-subtle text-xs text-text-muted">
                <th className="py-2 pr-4 font-medium">Title</th>
                <th className="py-2 pr-4 font-medium">Verdict</th>
                <th className="py-2 pr-4 font-medium">Score</th>
                <th className="py-2 font-medium">Created</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => {
                const ideaId = item.idea_id ?? item.id ?? '';
                const verdictLabel = item.latest_verdict ?? item.verdict ?? 'INSUFFICIENT_EVIDENCE';
                const scoreVal = item.latest_score ?? item.score ?? 0;
                const verNum = item.n_versions ?? item.version ?? 1;
                return (
                  <tr
                    key={ideaId}
                    onClick={() => navigate(`/ideas/${ideaId}/verdict/${verNum}`)}
                    className="border-b border-border-subtle hover:bg-bg-hover cursor-pointer text-sm"
                  >
                    <td className="py-2.5 pr-4 font-medium text-text-primary">{item.title}</td>
                    <td className="py-2.5 pr-4">
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${PILL_CLASS[verdictLabel]}`}
                      >
                        {verdictLabel}
                      </span>
                    </td>
                    <td className="py-2.5 pr-4 tabular-nums score text-text-primary">
                      {scoreVal.toFixed(1)}
                    </td>
                    <td className="py-2.5 tabular-nums timestamp text-text-muted text-xs">
                      {item.created_at}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
