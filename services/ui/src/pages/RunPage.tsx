import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import type { TraceEvent } from '../lib/types';
import { ApprovalModal, type ApprovalRequest } from '../components/ApprovalModal';
import { useToast } from '../contexts/ToastContext';

interface DonePayload {
  idea_id: string;
  version: number;
}

export function RunPage() {
  const { id = '' } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { addToast } = useToast();
  const [steps, setSteps] = useState<TraceEvent[]>([]);
  const [approvalReq, setApprovalReq] = useState<ApprovalRequest | null>(null);

  useEffect(() => {
    if (!id) return;
    const es = new EventSource(`/api/runs/${id}/events`);

    es.onmessage = (event: MessageEvent<string>) => {
      try {
        const parsed = JSON.parse(event.data) as {
          type?: string;
          payload?: DonePayload;
          action?: string;
          cost?: number | string;
          reason?: string;
        } & Partial<TraceEvent>;

        if (parsed.type === 'done' && parsed.payload) {
          es.close();
          navigate(`/ideas/${parsed.payload.idea_id}/verdict/${parsed.payload.version}`);
          return;
        }
        if (parsed.type === 'approval_required' && parsed.action) {
          setApprovalReq({
            action: parsed.action,
            cost: parsed.cost ?? '$0.00',
            reason: parsed.reason ?? 'Approval required to proceed.',
          });
          return;
        }
        if (parsed.agent && parsed.kind) {
          setSteps((prev) => [...prev, parsed as TraceEvent]);
        }
      } catch {
        addToast('Malformed stream event received', 'warning');
      }
    };

    es.onerror = () => {
      addToast('Run event stream disconnected', 'warning');
      es.close();
    };

    return () => {
      es.close();
    };
  }, [id, navigate, addToast]);

  return (
    <div className="card flex flex-col gap-3 max-w-3xl">
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-xl font-semibold text-text-primary">
          Validation Run <span className="tabular-nums text-text-secondary">#{id}</span>
        </h1>
      </div>

      {steps.length === 0 ? (
        <p className="text-sm text-text-secondary">Waiting for agent steps…</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {steps.map((step) => (
            <li
              key={`${step.step_id}-${step.ts}`}
              className="bg-bg-elevated border border-border-subtle rounded-md px-3 py-2 flex flex-wrap items-center justify-between gap-3"
            >
              <div className="flex items-center gap-3">
                <span className="text-sm font-medium text-text-primary">{step.agent}</span>
                <span className="rounded px-2 py-0.5 text-xs bg-bg-hover text-text-secondary">
                  {step.kind}
                </span>
              </div>
              <div className="flex items-center gap-3 text-xs text-text-muted tabular-nums">
                <span>
                  {step.tokens_in + step.tokens_out} tok / ${step.cost_usd.toFixed(4)}
                </span>
                <span className="timestamp">{step.ts}</span>
              </div>
            </li>
          ))}
        </ul>
      )}

      <ApprovalModal
        runId={id}
        request={approvalReq}
        onClose={() => setApprovalReq(null)}
      />
    </div>
  );
}
