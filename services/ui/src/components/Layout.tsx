import { useState } from 'react';
import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';

const NAV_LINKS = [
  { to: '/validate', label: 'Validate' },
  { to: '/discover', label: 'Discover' },
  { to: '/ideas', label: 'History' },
  { to: '/compare', label: 'Compare' },
  { to: '/profile', label: 'Profile' },
];

export function Layout() {
  const { email, logout } = useAuth();
  const navigate = useNavigate();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  return (
    <div className="min-h-screen flex flex-col bg-bg-base text-text-primary">
      {/* Top Nav */}
      <header className="h-14 sticky top-0 z-30 bg-bg-base border-b border-border-subtle px-4 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <button
            type="button"
            aria-label="Toggle navigation"
            onClick={() => setMobileMenuOpen((prev) => !prev)}
            className="btn md:hidden py-1 px-2 text-xs"
          >
            Menu
          </button>
          <span className="text-lg font-semibold flex items-center gap-2">
            <span className="inline-block w-2 h-2 rounded-full bg-accent" />
            Idea Generator
          </span>
        </div>

        <div className="flex items-center gap-3">
          {email && <span className="text-sm text-text-secondary">{email}</span>}
          <button type="button" onClick={handleLogout} className="btn text-sm">
            Logout
          </button>
        </div>
      </header>

      <div className="flex flex-1">
        {/* Desktop Sidebar */}
        <aside className="hidden md:flex w-56 flex-col bg-bg-surface border-r border-border-subtle py-4">
          <nav className="flex flex-col gap-1">
            {NAV_LINKS.map((link) => (
              <NavLink
                key={link.to}
                to={link.to}
                className={({ isActive }) =>
                  `px-4 py-2 text-sm font-medium transition-colors ${
                    isActive
                      ? 'bg-bg-hover border-l-2 border-accent text-text-primary'
                      : 'text-text-secondary hover:bg-bg-hover hover:text-text-primary'
                  }`
                }
              >
                {link.label}
              </NavLink>
            ))}
          </nav>
        </aside>

        {/* Mobile Sheet Sidebar */}
        {mobileMenuOpen && (
          <div className="fixed inset-0 z-40 md:hidden flex">
            <div className="w-56 bg-bg-surface border-r border-border-subtle py-4 flex flex-col gap-1">
              {NAV_LINKS.map((link) => (
                <NavLink
                  key={link.to}
                  to={link.to}
                  onClick={() => setMobileMenuOpen(false)}
                  className={({ isActive }) =>
                    `px-4 py-2 text-sm font-medium ${
                      isActive
                        ? 'bg-bg-hover border-l-2 border-accent text-text-primary'
                        : 'text-text-secondary hover:bg-bg-hover'
                    }`
                  }
                >
                  {link.label}
                </NavLink>
              ))}
            </div>
            <button
              type="button"
              aria-label="Close navigation"
              onClick={() => setMobileMenuOpen(false)}
              className="flex-1 bg-bg-base/70"
            />
          </div>
        )}

        {/* Main Content */}
        <main className="flex-1">
          <div className="max-w-6xl mx-auto px-6 py-8">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
