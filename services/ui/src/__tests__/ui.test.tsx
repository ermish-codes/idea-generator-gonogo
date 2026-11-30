import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import MockAdapter from 'axios-mock-adapter';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { AppRoutes } from '../App';
import { ApprovalModal } from '../components/ApprovalModal';
import { ChallengeModal } from '../components/ChallengeModal';
import { VerdictCard } from '../components/VerdictCard';
import { AuthProvider } from '../contexts/AuthContext';
import { ToastProvider } from '../contexts/ToastContext';
import { api } from '../lib/api';
import { verdictFixture } from './verdictFixture';

function renderApp(initialEntries: string[]) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <ToastProvider>
          <MemoryRouter initialEntries={initialEntries}>
            <AppRoutes />
          </MemoryRouter>
        </ToastProvider>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

describe('M1 Web UI', () => {
  let mock: MockAdapter;

  beforeEach(() => {
    localStorage.clear();
    mock = new MockAdapter(api);
  });

  afterEach(() => {
    mock.restore();
  });

  it('test_login_form_validates_email_format', async () => {
    const user = userEvent.setup();
    renderApp(['/login']);

    await user.type(screen.getByLabelText(/email/i), 'not-an-email');
    await user.type(screen.getByLabelText(/password/i), 'password123');
    await user.click(screen.getByRole('button', { name: /sign in/i }));

    expect(screen.getByRole('alert')).toHaveTextContent(/valid email/i);
  });

  it('test_login_submits_and_stores_token_in_localStorage', async () => {
    const user = userEvent.setup();
    mock.onPost('/auth/login').reply(200, {
      user_id: 'u_1',
      email: 'alice@nu.edu.pk',
      token: 'jwt-abc',
    });
    mock.onGet('/profile').reply(404);

    renderApp(['/login']);
    await user.type(screen.getByLabelText(/email/i), 'alice@nu.edu.pk');
    await user.type(screen.getByLabelText(/password/i), 'password123');
    await user.click(screen.getByRole('button', { name: /sign in/i }));

    await waitFor(() => {
      expect(localStorage.getItem('token')).toBe('jwt-abc');
      expect(localStorage.getItem('user_id')).toBe('u_1');
      expect(localStorage.getItem('email')).toBe('alice@nu.edu.pk');
    });
  });

  it('test_login_shows_error_on_401', async () => {
    const user = userEvent.setup();
    mock.onPost('/auth/login').reply(401, { detail: 'Invalid email or password' });

    renderApp(['/login']);
    await user.type(screen.getByLabelText(/email/i), 'alice@nu.edu.pk');
    await user.type(screen.getByLabelText(/password/i), 'wrongpass1');
    await user.click(screen.getByRole('button', { name: /sign in/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/invalid email or password/i);
  });

  it('test_register_shows_password_mismatch_error', async () => {
    const user = userEvent.setup();
    renderApp(['/register']);

    await user.type(screen.getByLabelText(/email/i), 'bob@nu.edu.pk');
    await user.type(screen.getByLabelText(/^password$/i), 'password123');
    await user.type(screen.getByLabelText(/confirm password/i), 'different123');
    await user.click(screen.getByRole('button', { name: /register/i }));

    expect(screen.getByRole('alert')).toHaveTextContent(/passwords do not match/i);
  });

  it('test_profile_loads_and_displays_all_fields', async () => {
    localStorage.setItem('token', 'jwt-123');
    localStorage.setItem('user_id', 'u_1');
    localStorage.setItem('email', 'alice@nu.edu.pk');

    mock.onGet('/profile').reply(200, {
      user_id: 'u_1',
      skills: ['python', 'fastapi'],
      hours_per_week: 15,
      weeks_available: 12,
      team_size: 2,
      compute: 'laptop',
      goal: 'portfolio',
      interests: ['devtools'],
      version: 3,
    });

    renderApp(['/profile']);

    expect(await screen.findByText('v3')).toBeInTheDocument();
    expect(screen.getByText('python')).toBeInTheDocument();
    expect(screen.getByText('fastapi')).toBeInTheDocument();
    expect(screen.getByText('devtools')).toBeInTheDocument();
    expect(screen.getByLabelText(/hours \/ week/i)).toHaveValue(15);
    expect(screen.getByLabelText(/weeks available/i)).toHaveValue(12);
    expect(screen.getByLabelText(/team size/i)).toHaveValue(2);
  });

  it('test_profile_put_sends_correct_payload', async () => {
    const user = userEvent.setup();
    localStorage.setItem('token', 'jwt-123');
    localStorage.setItem('user_id', 'u_1');
    localStorage.setItem('email', 'alice@nu.edu.pk');

    mock.onGet('/profile').reply(404);
    mock.onPut('/profile').reply((config) => {
      const body = JSON.parse(config.data as string) as Record<string, unknown>;
      return [200, { ...body, user_id: 'u_1', version: 1 }];
    });

    renderApp(['/profile']);
    await user.click(await screen.findByRole('button', { name: /save profile/i }));

    await waitFor(() => {
      expect(mock.history.put.length).toBe(1);
      const sent = JSON.parse(mock.history.put[0].data as string) as Record<string, unknown>;
      expect(sent).toMatchObject({
        hours_per_week: 10,
        weeks_available: 12,
        team_size: 1,
        compute: 'laptop',
        goal: 'portfolio',
      });
    });
  });

  it('test_verdict_card_renders_all_6_dimensions', () => {
    render(<VerdictCard verdict={verdictFixture} />);
    expect(screen.getByText('Demand & Pain')).toBeInTheDocument();
    expect(screen.getByText('Competition')).toBeInTheDocument();
    expect(screen.getByText('Differentiation')).toBeInTheDocument();
    expect(screen.getByText('Feasibility')).toBeInTheDocument();
    expect(screen.getByText('Risk')).toBeInTheDocument();
    expect(screen.getByText('Learning')).toBeInTheDocument();
  });

  it('test_verdict_card_renders_all_4_gates', () => {
    render(<VerdictCard verdict={verdictFixture} />);
    expect(screen.getByText(/✓ evidence/i)).toBeInTheDocument();
    expect(screen.getByText(/✓ feasibility/i)).toBeInTheDocument();
    expect(screen.getByText(/✓ risk/i)).toBeInTheDocument();
    expect(screen.getByText(/✓ duplicate/i)).toBeInTheDocument();
  });

  it('test_verdict_card_go_uses_green_color', () => {
    render(<VerdictCard verdict={{ ...verdictFixture, verdict: 'GO' }} />);
    const pill = screen.getByText('GO');
    expect(pill).toHaveAttribute('data-verdict', 'GO');
    expect(pill).toHaveClass('pill-go');
  });

  it('test_verdict_card_pivot_uses_amber_color', () => {
    render(<VerdictCard verdict={{ ...verdictFixture, verdict: 'PIVOT' }} />);
    const pill = screen.getByText('PIVOT');
    expect(pill).toHaveAttribute('data-verdict', 'PIVOT');
    expect(pill).toHaveClass('pill-pivot');
  });

  it('test_verdict_card_nogo_uses_red_color', () => {
    render(<VerdictCard verdict={{ ...verdictFixture, verdict: 'NO-GO' }} />);
    const pill = screen.getByText('NO-GO');
    expect(pill).toHaveAttribute('data-verdict', 'NO-GO');
    expect(pill).toHaveClass('pill-nogo');
  });

  it('test_verdict_card_insufficient_uses_indigo_color', () => {
    render(<VerdictCard verdict={{ ...verdictFixture, verdict: 'INSUFFICIENT_EVIDENCE' }} />);
    const pill = screen.getByText('INSUFFICIENT EVIDENCE');
    expect(pill).toHaveAttribute('data-verdict', 'INSUFFICIENT_EVIDENCE');
    expect(pill).toHaveClass('pill-insufficient');
  });

  it('test_verdict_card_what_would_make_go_only_when_pivot_or_nogo', () => {
    const { rerender } = render(<VerdictCard verdict={{ ...verdictFixture, verdict: 'GO' }} />);
    expect(screen.queryByText(/what would make this go\?/i)).not.toBeInTheDocument();

    rerender(<VerdictCard verdict={{ ...verdictFixture, verdict: 'PIVOT' }} />);
    expect(screen.getByText(/what would make this go\?/i)).toBeInTheDocument();
  });

  it('test_verdict_card_numbers_use_tabular_nums_class', () => {
    render(<VerdictCard verdict={verdictFixture} />);
    const scoreEl = screen.getByText('70.5');
    expect(scoreEl).toHaveClass('tabular-nums');
  });

  it('test_challenge_button_opens_modal_and_calls_api', async () => {
    const user = userEvent.setup();
    mock.onPost('/ideas/idea_1/challenge').reply(200, {
      defended: true,
      reason: 'Two independent benchmarks confirm competition.',
    });

    render(
      <ToastProvider>
        <ChallengeModal ideaId="idea_1" isOpen onClose={() => undefined} />
      </ToastProvider>,
    );

    await user.type(
      screen.getByLabelText(/which claim do you want to challenge\?/i),
      'Competition score is too low',
    );
    await user.click(screen.getByRole('button', { name: /submit challenge/i }));

    expect(
      await screen.findByText(/critic defended the claim: two independent benchmarks/i),
    ).toBeInTheDocument();
  });

  it('test_approval_modal_renders_and_calls_approve', async () => {
    const user = userEvent.setup();
    mock.onPost('/runs/run_99/approve').reply(200, { status: 'ok' });

    render(
      <ToastProvider>
        <ApprovalModal
          runId="run_99"
          request={{ action: 'deep_search', cost: 0.15, reason: 'Need more evidence' }}
          onClose={() => undefined}
        />
      </ToastProvider>,
    );

    expect(screen.getByText('$0.15')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /approve/i }));

    await waitFor(() => {
      expect(mock.history.post.length).toBe(1);
      expect(mock.history.post[0].url).toBe('/runs/run_99/approve');
    });
  });

  it('test_protected_route_redirects_without_token', () => {
    renderApp(['/profile']);
    expect(screen.getByRole('heading', { name: /sign in/i })).toBeInTheDocument();
  });

  it('test_history_renders_ideas_list', async () => {
    localStorage.setItem('token', 'jwt-123');
    localStorage.setItem('user_id', 'u_1');
    localStorage.setItem('email', 'alice@nu.edu.pk');

    mock.onGet('/ideas').reply(200, [
      {
        id: 'idea_1',
        title: 'Offline Lab Rubric Grader',
        verdict: 'GO',
        score: 70.5,
        version: 1,
        created_at: '2026-11-30',
      },
    ]);

    renderApp(['/ideas']);
    expect(await screen.findByText('Offline Lab Rubric Grader')).toBeInTheDocument();
    expect(screen.getByText('70.5')).toHaveClass('tabular-nums');
  });
});
