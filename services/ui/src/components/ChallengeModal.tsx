import { useState, type FormEvent } from 'react';
import axios from 'axios';
import { api } from '../lib/api';
import { useToast } from '../contexts/ToastContext';

interface ChallengeModalProps {
  ideaId: string;
  isOpen: boolean;
  onClose: () => void;
}

interface ChallengeResponse {
  status?: string;
  defended?: boolean;
  reason: string;
}

export function ChallengeModal({ ideaId, isOpen, onClose }: ChallengeModalProps) {
  const [claimText, setClaimText] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<ChallengeResponse | null>(null);
  const { addToast } = useToast();

  if (!isOpen) return null;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!claimText.trim()) return;
    setSubmitting(true);
    try {
      const resp = await api.post<ChallengeResponse>(`/ideas/${ideaId}/challenge`, {
        claim_text: claimText.trim(),
      });
      setResult(resp.data);
    } catch (err: unknown) {
      if (axios.isAxiosError(err) && err.response?.status === 501) {
        addToast('Critic not available yet (M12 in progress)', 'warning');
      } else {
        addToast('Failed to submit challenge', 'error');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Challenge Verdict Claim"
      className="fixed inset-0 z-40 flex items-center justify-center bg-bg-base/80 p-4"
    >
      <div className="card w-full max-w-md flex flex-col gap-3">
        <h2 className="text-lg font-semibold text-text-primary">Challenge a Claim</h2>

        {result ? (
          <div className="flex flex-col gap-3">
            <p className="text-sm text-text-secondary">
              {result.defended
                ? `Critic defended the claim: ${result.reason}`
                : `Claim removed: ${result.reason}`}
            </p>
            <button
              type="button"
              onClick={() => {
                setResult(null);
                setClaimText('');
                onClose();
              }}
              className="btn self-end"
            >
              Close
            </button>
          </div>
        ) : (
          <form onSubmit={(e) => void handleSubmit(e)} className="flex flex-col gap-3">
            <label className="flex flex-col gap-1.5 text-sm text-text-secondary">
              Which claim do you want to challenge?
              <input
                type="text"
                value={claimText}
                onChange={(e) => setClaimText(e.target.value)}
                placeholder="e.g. Competition is already saturated"
                className="bg-bg-elevated border border-border-subtle rounded-md px-3 py-2 text-sm text-text-primary"
              />
            </label>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={onClose} className="btn">
                Cancel
              </button>
              <button type="submit" disabled={submitting} className="btn btn-primary">
                {submitting ? 'Submitting…' : 'Submit Challenge'}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
