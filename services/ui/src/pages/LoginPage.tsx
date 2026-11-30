import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import axios from 'axios';
import { api } from '../lib/api';
import type { AuthResponse } from '../lib/types';
import { useAuth } from '../contexts/AuthContext';

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function LoginPage() {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const { login } = useAuth();
  const navigate = useNavigate();

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!EMAIL_RE.test(email.trim())) {
      setError('Please enter a valid email address');
      return;
    }
    if (password.length < 8) {
      setError('Password must be at least 8 characters');
      return;
    }

    setSubmitting(true);
    try {
      const resp = await api.post<AuthResponse>('/auth/login', {
        email: email.trim(),
        password,
      });
      login(resp.data.token, resp.data.user_id, resp.data.email);
      navigate('/profile');
    } catch (err: unknown) {
      if (axios.isAxiosError(err) && err.response?.status === 401) {
        setError('Invalid email or password');
      } else {
        setError('Login failed. Please try again.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-bg-base p-4">
      <div className="card w-full max-w-md flex flex-col gap-3">
        <h1 className="text-xl font-semibold text-text-primary">Sign in</h1>
        <form onSubmit={(e) => void handleSubmit(e)} noValidate className="flex flex-col gap-3">
          <label className="flex flex-col gap-1 text-sm text-text-secondary">
            Email
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="student@nu.edu.pk"
              className="bg-bg-elevated border border-border-subtle rounded-md px-3 py-2 text-sm text-text-primary"
            />
          </label>
          <label className="flex flex-col gap-1 text-sm text-text-secondary">
            Password
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="bg-bg-elevated border border-border-subtle rounded-md px-3 py-2 text-sm text-text-primary"
            />
          </label>

          {error && (
            <p role="alert" className="text-sm text-verdict-nogo">
              {error}
            </p>
          )}

          <button type="submit" disabled={submitting} className="btn btn-primary">
            {submitting ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
        <p className="text-xs text-text-muted">
          No account?{' '}
          <Link to="/register" className="text-accent-blue hover:underline">
            Register
          </Link>
        </p>
      </div>
    </div>
  );
}
