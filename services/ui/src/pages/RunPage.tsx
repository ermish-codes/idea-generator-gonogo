import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import type { TraceEvent, Verdict, VerdictLabel } from '../lib/types';
import { ApprovalModal, type ApprovalRequest } from '../components/ApprovalModal';
import { useToast } from '../contexts/ToastContext';

interface DonePayload {
  idea_id: string;
  version: number;
}

interface DiscoverSurvivor {
  idea_id: string;
  title: string;
  verdict: VerdictLabel;
  score: number;
  verdict_payload?: Verdict;
}

const PILL_CLASS: Record<VerdictLabel, string> = {
  GO: 'pill-go',
  PIVOT: 'pill-pivot',
  'NO-GO': 'pill-nogo',
  INSUFFICIENT_EVIDENCE: 'pill-insufficient',
};

export function RunPage() {
  const { id = '' } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { addToast } = useToast();
  const [steps, setSteps] = useState<TraceEvent[]>([]);
  const [survivors, setSurvivors] = useState<DiscoverSurvivor[] | null>(null);
  const [approvalReq, setApprovalReq] = useState<ApprovalRequest | null>(null);

  useEffect(() => {
    if (!id) return;
    const token = localStorage.getItem('token');
    const qs = token ? `?token=${encodeURIComponent(token)}` : '';
    const es = new EventSource(`/api/runs/${id}/events${qs}`);

    const handlePayload = (rawData: string) => {
      try {
        const parsed = JSON.parse(rawData) as {
          type?: string;
          payload?: DonePayload;
          result?: { idea_id?: string; version?: number; survivors?: DiscoverSurvivor[] };
          action?: string;
          cost?: number | string;
          reason?: string;
        } & Partial<TraceEvent>;

        if (parsed.type === 'done' && parsed.payload) {
          es.close();
          navigate(`/ideas/${parsed.payload.idea_id}/verdict/${parsed.payload.version}`);
          return;
        }
        if (parsed.type === 'run_completed' && parsed.result) {
          es.close();
          if (Array.isArray(parsed.result.survivors)) {
            setSurvivors(parsed.result.survivors);
            return;
          }
          if (parsed.result.idea_id) {
            navigate(
              `/ideas/${parsed.result.idea_id}/verdict/${parsed.result.version ?? 1}`,
            );
            return;
          }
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

    es.onmessage = (event: MessageEvent<string>) => {
      handlePayload(event.data);
    };

    const namedEvents = ['run_started', 'step_started', 'step_completed', 'approval_required', 'run_completed'];
    for (const evtName of namedEvents) {
      es.addEventListener(evtName, (event) => {
        handlePayload((event as MessageEvent<string>).data);
      });
    }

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

      {survivors && (
        <div className="flex flex-col gap-3 pt-3 border-t border-border-subtle">
          <h2 className="text-lg font-semibold text-text-primary">Discovered Ideas (Ranked)</h2>
          {survivors.length === 0 ? (
            <p className="text-sm text-text-secondary">No surviving ideas found.</p>
          ) : (
            <ul className="flex flex-col gap-3">
              {survivors.map((item) => {
                const verNum = item.verdict_payload?.version ?? 1;
                const shortReason =
                  item.verdict_payload?.scores?.[0]?.reason ??
                  (item.verdict_payload?.weakest_dimension
                    ? `Weakest dimension: ${item.verdict_payload.weakest_dimension}`
                    : `Verdict: ${item.verdict}`);
                return (
                  <li
                    key={item.idea_id}
                    className="bg-bg-elevated border border-border-subtle rounded-md p-3 flex flex-wrap items-center justify-between gap-3"
                  >
                    <div className="flex flex-col gap-1 max-w-xl">
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-semibold text-text-primary">
                          {item.title}
                        </span>
                        <span
                          className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${PILL_CLASS[item.verdict]}`}
                        >
                          {item.verdict}
                        </span>
                        <span className="text-xs tabular-nums score text-text-primary">
                          {item.score.toFixed(1)}
                        </span>
                      </div>
                      <p className="text-xs text-text-secondary">{shortReason}</p>
                    </div>
                    <Link
                      to={`/ideas/${item.idea_id}/verdict/${verNum}`}
                      className="btn btn-primary text-xs"
                    >
                      View Verdict
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      )}

      <ApprovalModal
        runId={id}
        request={approvalReq}
        onClose={() => setApprovalReq(null)}
      />
    </div>
  );
}
