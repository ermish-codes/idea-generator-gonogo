import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider } from './contexts/AuthContext';
import { ToastProvider } from './contexts/ToastContext';
import { ProtectedRoute } from './components/ProtectedRoute';
import { Layout } from './components/Layout';
import { LoginPage } from './pages/LoginPage';
import { RegisterPage } from './pages/RegisterPage';
import { ProfilePage } from './pages/ProfilePage';
import { ValidatePage } from './pages/ValidatePage';
import { RunPage } from './pages/RunPage';
import { VerdictPage } from './pages/VerdictPage';
import { HistoryPage } from './pages/HistoryPage';
import { DiscoverPage } from './pages/DiscoverPage';
import { ComparePage } from './pages/ComparePage';

const queryClient = new QueryClient();

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />

      <Route element={<ProtectedRoute />}>
        <Route element={<Layout />}>
          <Route path="/profile" element={<ProfilePage />} />
          <Route path="/validate" element={<ValidatePage />} />
          <Route path="/runs/:id" element={<RunPage />} />
          <Route path="/ideas/:id/verdict/:version" element={<VerdictPage />} />
          <Route path="/ideas" element={<HistoryPage />} />
          <Route path="/discover" element={<DiscoverPage />} />
          <Route path="/compare" element={<ComparePage />} />
        </Route>
      </Route>

      <Route path="*" element={<Navigate to="/validate" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <ToastProvider>
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </ToastProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}
