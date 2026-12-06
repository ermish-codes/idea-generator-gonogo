import { useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import axios from 'axios';
import { api } from '../lib/api';
import type { Dimension, Verdict } from '../lib/types';
import { VerdictCard } from '../components/VerdictCard';
import { ChallengeModal } from '../components/ChallengeModal';
import { useToast } from '../contexts/ToastContext';

export function VerdictPage() {
  const { id = '', version = '1' } = useParams<{ id: string; version: string }>();
  const [challengeOpen, setChallengeOpen] = useState(false);
  const navigate = useNavigate();
  const { addToast } = useToast();

  const verdictQuery = useQuery<Verdict | null>({
    queryKey: ['verdict', id, version],
    queryFn: async () => {
      try {
        const resp = await api.get<
          Verdict | Array<Verdict | { version: number; payload?: Verdict }>
        >(`/ideas/${id}/versions`);
        if (Array.isArray(resp.data)) {
          const targetVer = Number.parseInt(version, 10);
          const match = resp.data.find((v) => v.version === targetVer) ?? resp.data[0];
          if (!match) return null;
          return 'payload' in match && match.payload ? match.payload : (match as Verdict);
        }
        return resp.data;
      } catch (err: unknown) {
        if (axios.isAxiosError(err) && err.response?.status === 501) {
          addToast('Verdict history endpoint not available yet (M3 in progress)', 'warning');
          return null;
        }
        throw err;
      }
    },
    retry: false,
  });

  const handleApplyWhatIf = async (dimension: Dimension, newScore: number) => {
    try {
      const resp = await api.post<Verdict>(`/ideas/${id}/whatif`, {
        dimension,
        new_score: newScore,
      });
      navigate(`/ideas/${id}/verdict/${resp.data.version}`);
    } catch (err: unknown) {
      if (axios.isAxiosError(err) && err.response?.status === 501) {
        addToast('What-if simulator not available yet (M3 in progress)', 'warning');
      } else {
        addToast('Failed to run what-if simulation', 'error');
      }
    }
  };

  if (verdictQuery.isLoading) {
    return (
      <div className="card">
        <p className="text-sm text-text-secondary">Loading verdict…</p>
      </div>
    );
  }

  if (!verdictQuery.data) {
    return (
      <div className="card">
        <p className="text-sm text-text-secondary">No verdict available for this idea yet.</p>
      </div>
    );
  }

  return (
    <div className="max-w-4xl">
      <VerdictCard
        verdict={verdictQuery.data}
        onChallengeClick={() => setChallengeOpen(true)}
        onApplyWhatIf={handleApplyWhatIf}
      />
      <ChallengeModal
        ideaId={id}
        isOpen={challengeOpen}
        onClose={() => setChallengeOpen(false)}
      />
    </div>
  );
}
