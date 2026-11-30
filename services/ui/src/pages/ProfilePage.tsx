import { useEffect, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import axios from 'axios';
import { api } from '../lib/api';
import type { ComputeTier, GoalType, StudentProfile } from '../lib/types';
import { TagInput } from '../components/TagInput';
import { useToast } from '../contexts/ToastContext';

interface ProfileFormState {
  skills: string[];
  hours_per_week: number;
  weeks_available: number;
  team_size: number;
  compute: ComputeTier;
  goal: GoalType;
  interests: string[];
}

export function ProfilePage() {
  const queryClient = useQueryClient();
  const { addToast } = useToast();

  const [form, setForm] = useState<ProfileFormState>({
    skills: [],
    hours_per_week: 10,
    weeks_available: 12,
    team_size: 1,
    compute: 'laptop',
    goal: 'portfolio',
    interests: [],
  });
  const [version, setVersion] = useState<number | null>(null);

  const profileQuery = useQuery<StudentProfile | null>({
    queryKey: ['profile'],
    queryFn: async () => {
      try {
        const resp = await api.get<StudentProfile>('/profile');
        return resp.data;
      } catch (err: unknown) {
        if (axios.isAxiosError(err) && err.response?.status === 404) {
          return null;
        }
        throw err;
      }
    },
    retry: false,
  });

  useEffect(() => {
    if (profileQuery.data) {
      setForm({
        skills: profileQuery.data.skills,
        hours_per_week: profileQuery.data.hours_per_week,
        weeks_available: profileQuery.data.weeks_available,
        team_size: profileQuery.data.team_size,
        compute: profileQuery.data.compute,
        goal: profileQuery.data.goal,
        interests: profileQuery.data.interests,
      });
      setVersion(profileQuery.data.version ?? 1);
    }
  }, [profileQuery.data]);

  const saveMutation = useMutation({
    mutationFn: async (payload: ProfileFormState) => {
      const resp = await api.put<StudentProfile>('/profile', payload);
      return resp.data;
    },
    onSuccess: (updated) => {
      queryClient.setQueryData(['profile'], updated);
      setVersion(updated.version ?? 1);
      addToast('Profile saved', 'info');
    },
    onError: () => {
      addToast('Failed to save profile', 'error');
    },
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    saveMutation.mutate(form);
  };

  return (
    <div className="card flex flex-col gap-3 max-w-2xl">
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-xl font-semibold text-text-primary">Student Profile</h1>
        {version !== null && (
          <span className="rounded-md bg-bg-elevated border border-border-subtle px-2 py-0.5 text-xs font-medium tabular-nums text-text-secondary">
            v{version}
          </span>
        )}
      </div>

      <form onSubmit={handleSubmit} className="flex flex-col gap-3">
        <TagInput
          label="Skills"
          tags={form.skills}
          onChange={(skills) => setForm((prev) => ({ ...prev, skills }))}
          placeholder="e.g. python, react"
        />

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <label className="flex flex-col gap-1 text-sm text-text-secondary">
            Hours / week
            <input
              type="number"
              min={1}
              value={form.hours_per_week}
              onChange={(e) =>
                setForm((prev) => ({ ...prev, hours_per_week: Number(e.target.value) }))
              }
              className="bg-bg-elevated border border-border-subtle rounded-md px-3 py-1.5 text-sm text-text-primary tabular-nums"
            />
          </label>
          <label className="flex flex-col gap-1 text-sm text-text-secondary">
            Weeks available
            <input
              type="number"
              min={1}
              value={form.weeks_available}
              onChange={(e) =>
                setForm((prev) => ({ ...prev, weeks_available: Number(e.target.value) }))
              }
              className="bg-bg-elevated border border-border-subtle rounded-md px-3 py-1.5 text-sm text-text-primary tabular-nums"
            />
          </label>
          <label className="flex flex-col gap-1 text-sm text-text-secondary">
            Team size
            <input
              type="number"
              min={1}
              value={form.team_size}
              onChange={(e) =>
                setForm((prev) => ({ ...prev, team_size: Number(e.target.value) }))
              }
              className="bg-bg-elevated border border-border-subtle rounded-md px-3 py-1.5 text-sm text-text-primary tabular-nums"
            />
          </label>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <label className="flex flex-col gap-1 text-sm text-text-secondary">
            Compute
            <select
              value={form.compute}
              onChange={(e) =>
                setForm((prev) => ({ ...prev, compute: e.target.value as ComputeTier }))
              }
              className="bg-bg-elevated border border-border-subtle rounded-md px-3 py-1.5 text-sm text-text-primary"
            >
              <option value="laptop">laptop</option>
              <option value="free_gpu">free_gpu</option>
              <option value="paid">paid</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm text-text-secondary">
            Goal
            <select
              value={form.goal}
              onChange={(e) =>
                setForm((prev) => ({ ...prev, goal: e.target.value as GoalType }))
              }
              className="bg-bg-elevated border border-border-subtle rounded-md px-3 py-1.5 text-sm text-text-primary"
            >
              <option value="startup">startup</option>
              <option value="portfolio">portfolio</option>
              <option value="course_project">course_project</option>
            </select>
          </label>
        </div>

        <TagInput
          label="Interests"
          tags={form.interests}
          onChange={(interests) => setForm((prev) => ({ ...prev, interests }))}
          placeholder="e.g. devtools, edtech"
        />

        <div className="flex justify-end pt-2">
          <button
            type="submit"
            disabled={saveMutation.isPending}
            className="btn btn-primary"
          >
            {saveMutation.isPending ? 'Saving…' : 'Save Profile'}
          </button>
        </div>
      </form>
    </div>
  );
}
