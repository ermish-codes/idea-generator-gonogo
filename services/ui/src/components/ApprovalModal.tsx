import { useState } from 'react';
import axios from 'axios';
import { api } from '../lib/api';
import { useToast } from '../contexts/ToastContext';

export interface ApprovalRequest {
  action: string;
  cost: number | string;
  reason: string;
}

interface ApprovalModalProps {
  runId: string;
  request: ApprovalRequest | null;
  onClose: () => void;
}

export function ApprovalModal({ runId, request, onClose }: ApprovalModalProps) {
  const [submitting, setSubmitting] = useState(false);
  const { addToast } = useToast();

  if (!request) return null;

  const formattedCost =
    typeof request.cost === 'number' ? `$${request.cost.toFixed(2)}` : request.cost;

  const decide = async (decision: 'approved' | 'declined') => {
    setSubmitting(true);
    try {
      await api.post(`/runs/${runId}/approve`, {
        action: request.action,
        decision,
      });
      onClose();
    } catch (err: unknown) {
      if (axios.isAxiosError(err) && err.response?.status === 501) {
        addToast('Approval endpoint not available yet (M3 in progress)', 'warning');
      } else {
        addToast('Failed to send approval decision', 'error');
      }
      onClose();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Approval Required"
      className="fixed inset-0 z-40 flex items-center justify-center bg-bg-base/80 p-4"
    >
      <div className="card w-full max-w-md flex flex-col gap-3">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-lg font-semibold text-text-primary">Approval Required</h2>
          <span className="text-sm font-semibold tabular-nums text-verdict-pivot">
            {formattedCost}
          </span>
        </div>
        <p className="text-sm font-medium text-text-primary">{request.action}</p>
        <p className="text-sm text-text-secondary">{request.reason}</p>
        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            disabled={submitting}
            onClick={() => void decide('declined')}
            className="btn"
          >
            Decline
          </button>
          <button
            type="button"
            disabled={submitting}
            onClick={() => void decide('approved')}
            className="btn btn-primary"
          >
            Approve
          </button>
        </div>
      </div>
    </div>
  );
}
