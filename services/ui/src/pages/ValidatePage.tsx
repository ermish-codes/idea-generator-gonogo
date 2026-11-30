import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import axios from 'axios';
import { api } from '../lib/api';
import { useToast } from '../contexts/ToastContext';

const EXAMPLES = [
  {
    id: 'go',
    label: 'Strong GO-worthy: Offline-first lab rubric grader',
    text: 'An offline-first CLI and VS Code extension that grades student Python/C++ lab submissions against deterministic unit tests and rubrics, exporting Canvas-ready CSVs.',
  },
  {
    id: 'borderline',
    label: 'Borderline: AI study planner for university exams',
    text: 'A spaced-repetition exam study planner that parses course syllabi PDFs and builds weekly study blocks synced with Google Calendar.',
  },
  {
    id: 'thin',
    label: 'Thin evidence: Decentralized campus laundry tracker',
    text: 'A blockchain-based smart laundry machine availability tracker for university dorms with token rewards.',
  },
];

export function ValidatePage() {
  const [ideaText, setIdeaText] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const navigate = useNavigate();
  const { addToast } = useToast();

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!ideaText.trim()) return;
    setSubmitting(true);
    try {
      const resp = await api.post<{ run_id: string }>('/validate', {
        idea_text: ideaText.trim(),
      });
      navigate(`/runs/${resp.data.run_id}`);
    } catch (err: unknown) {
      if (axios.isAxiosError(err) && err.response?.status === 501) {
        addToast('Validation engine not available yet (M3 in progress)', 'error');
      } else {
        addToast('Failed to start validation', 'error');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="card flex flex-col gap-3 max-w-3xl">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-semibold text-text-primary">Validate an Idea</h1>
        <select
          aria-label="Load example"
          defaultValue=""
          onChange={(e) => {
            const found = EXAMPLES.find((ex) => ex.id === e.target.value);
            if (found) setIdeaText(found.text);
          }}
          className="bg-bg-elevated border border-border-subtle rounded-md px-3 py-1.5 text-sm text-text-primary"
        >
          <option value="" disabled>
            Load example…
          </option>
          {EXAMPLES.map((ex) => (
            <option key={ex.id} value={ex.id}>
              {ex.label}
            </option>
          ))}
        </select>
      </div>

      <form onSubmit={(e) => void handleSubmit(e)} className="flex flex-col gap-3">
        <textarea
          rows={6}
          value={ideaText}
          onChange={(e) => setIdeaText(e.target.value)}
          placeholder="Describe your product or project idea, target users, and key problem…"
          className="bg-bg-elevated border border-border-subtle rounded-md p-3 text-sm text-text-primary"
        />
        <div className="flex justify-end">
          <button type="submit" disabled={submitting} className="btn btn-primary">
            {submitting ? 'Validating…' : 'Get verdict'}
          </button>
        </div>
      </form>
    </div>
  );
}
