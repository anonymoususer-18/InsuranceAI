import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom';

import { useAuth } from '../auth/AuthContext.jsx';
import ChatWidget from './ChatWidget.jsx';

export default function Layout() {
  const { user, isAuthenticated, isAdmin, logout } = useAuth();
  const navigate = useNavigate();

  return (
    <div className="app">
      <header className="topbar">
        <div className="container topbar-inner">
          <Link to="/" className="brand" aria-label="InsureHub home">
            <svg viewBox="0 0 32 32" width="28" height="28" aria-hidden="true">
              <path d="M16 2 4 7v8c0 7.5 5.1 13.4 12 15 6.9-1.6 12-7.5 12-15V7z" fill="currentColor" />
              <path d="m11 16 3.5 3.5L21 13" stroke="#fff" strokeWidth="2.6" fill="none" strokeLinecap="round" />
            </svg>
            <span>InsureHub</span>
          </Link>
          <nav className="nav">
            <NavLink to="/quote/health">Health</NavLink>
            <NavLink to="/quote/life">Term Life</NavLink>
            <NavLink to="/quote/motor">Car</NavLink>
            <NavLink to="/quote/travel">Travel</NavLink>
            <NavLink to="/help">Help</NavLink>
          </nav>
          <div className="nav-actions">
            {isAuthenticated ? (
              <>
                {isAdmin && <NavLink to="/admin/claims">Claims desk</NavLink>}
                <NavLink to="/dashboard">My account</NavLink>
                <span className="muted hide-sm">Hi, {user?.full_name?.split(' ')[0]}</span>
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => {
                    logout();
                    void navigate('/');
                  }}
                >
                  Log out
                </button>
              </>
            ) : (
              <>
                <NavLink to="/login">Log in</NavLink>
                <Link to="/register" className="btn btn-primary btn-sm">
                  Sign up
                </Link>
              </>
            )}
          </div>
        </div>
      </header>
      <main className="container main">
        <Outlet />
      </main>
      <ChatWidget />
      <footer className="footer">
        <div className="container">
          <p>
            InsureHub is a demo marketplace. Insurers and plans shown are fictional; no real policies
            are issued and no real payments are taken.
          </p>
        </div>
      </footer>
    </div>
  );
}
