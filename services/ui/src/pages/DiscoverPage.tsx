import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import axios from 'axios';
import { api } from '../lib/api';
import { useToast } from '../contexts/ToastContext';

interface DiscoveredIdea {
  title: string;
  summary: string;
}

export function DiscoverPage() {
  const [niche, setNiche] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [results, setResults] = useState<DiscoveredIdea[]>([]);
  const navigate = useNavigate();
  const { addToast } = useToast();

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!niche.trim()) return;
    setSubmitting(true);
    try {
      const resp = await api.post<{ run_id?: string; ideas?: DiscoveredIdea[] }>('/discover', {
        niche: niche.trim(),
      });
      if (resp.data.run_id) {
        navigate(`/runs/${resp.data.run_id}`);
        return;
      }
      setResults(resp.data.ideas ?? []);
    } catch (err: unknown) {
      if (axios.isAxiosError(err) && err.response?.status === 501) {
        addToast('Idea discovery not available yet (M3 in progress)', 'error');
      } else {
        addToast('Discovery request failed', 'error');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="card flex flex-col gap-3 max-w-3xl">
      <h1 className="text-xl font-semibold text-text-primary">Discover Ideas</h1>
      <form onSubmit={(e) => void handleSubmit(e)} className="flex flex-wrap gap-3">
        <input
          type="text"
          value={niche}
          onChange={(e) => setNiche(e.target.value)}
          placeholder="Enter a domain or niche (e.g. university lab tools)"
          className="flex-1 min-w-60 bg-bg-elevated border border-border-subtle rounded-md px-3 py-2 text-sm text-text-primary"
        />
        <button type="submit" disabled={submitting} className="btn btn-primary">
          {submitting ? 'Discovering…' : 'Discover'}
        </button>
      </form>

      {results.length > 0 && (
        <ul className="flex flex-col gap-3 pt-2 border-t border-border-subtle">
          {results.map((idea) => (
            <li
              key={idea.title}
              className="bg-bg-elevated border border-border-subtle rounded-md p-3"
            >
              <h2 className="text-sm font-semibold text-text-primary">{idea.title}</h2>
              <p className="text-xs text-text-secondary mt-1">{idea.summary}</p>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
