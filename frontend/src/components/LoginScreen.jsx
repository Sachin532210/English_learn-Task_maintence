import { useRef, useState } from 'react';
import { api, setToken } from '../api';
import { BrandMark, Icon } from '../format';

/**
 * Full-screen sign-in gate shown whenever /api/state answers 401.
 * Uses the dashboard username + password when login is configured, and falls
 * back to the legacy DASHBOARD_TOKEN field when only a shared token is set.
 */
export default function LoginScreen({ info, notice, onAuthed }) {
  const loginEnabled = !!info?.login_enabled;

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [token, setTokenInput] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const passwordRef = useRef(null);

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    setError('');
    if (loginEnabled) {
      if (!username.trim()) { setError('Enter your username.'); return; }
      if (!password) { setError('Enter your password.'); return; }
    } else if (!token.trim()) {
      setError('Enter the dashboard token from your .env file.');
      return;
    }

    setBusy(true);
    try {
      if (loginEnabled) {
        await api('/api/auth/login', {
          method: 'POST',
          body: { username: username.trim(), password },
        });
      } else {
        setToken(token.trim());
      }
      const state = await api('/api/state');
      setPassword('');
      setTokenInput('');
      onAuthed(state);
    } catch (err) {
      if (!loginEnabled) {
        setToken('');
      } else if (err.status === 401) {
        setPassword('');
        passwordRef.current?.focus();
      }
      setError(
        err.status === 401 && !loginEnabled
          ? "That token didn't match. Check DASHBOARD_TOKEN in your .env file and try again."
          : err.message || 'Something went wrong. Please try again.',
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-screen">
      <section className="login-intro" aria-label="About SAISH">
        <div className="login-intro-inner">
          <div className="login-brand">
            <BrandMark className="login-mark" />
            <span className="login-wordmark">SAISH</span>
          </div>
          <p className="login-eyebrow">Your ruled page</p>
          <h1 className="login-headline">English lessons, <br />everyday life, <br /><em>one calm place.</em></h1>
          <ul className="login-points">
            <li><Icon name="book" /> Daily English practice with gentle corrections</li>
            <li><Icon name="wallet" /> Expenses in rupees, understood as you speak</li>
            <li><Icon name="clock" /> Reminders and summaries that reach you on WhatsApp</li>
          </ul>
        </div>
        <p className="login-intro-foot">SAISH — English tutor &amp; life assistant</p>
      </section>

      <section className="login-panel">
        <div className="login-card">
          <header className="login-card-head">
            <p className="login-kicker">Private dashboard</p>
            <h2>Welcome back</h2>
            <p className="login-sub">
              {loginEnabled
                ? 'Sign in to open your lessons, reminders and money notebook.'
                : 'This dashboard is protected. Enter the token from your .env file.'}
            </p>
          </header>

          {notice && <p className="login-notice" role="status">{notice}</p>}

          <form className="login-form" onSubmit={submit} noValidate>
            {loginEnabled ? (
              <>
                <label className="field">
                  <span>Username</span>
                  <input
                    className="input" type="text" name="username" value={username}
                    autoComplete="username" autoCapitalize="none" spellCheck={false}
                    placeholder="Your username" autoFocus
                    onChange={(e) => { setUsername(e.target.value); setError(''); }}
                    onKeyDown={(e) => {
                      // Enter in the username field moves to Password instead of
                      // submitting an incomplete form (and shifting the button).
                      if (e.key === 'Enter' && !password) {
                        e.preventDefault();
                        passwordRef.current?.focus();
                      }
                    }}
                  />
                </label>

                <label className="field">
                  <span>Password</span>
                  <span className="login-pw">
                    <input
                      ref={passwordRef}
                      className="input" type={showPassword ? 'text' : 'password'} name="password"
                      value={password} autoComplete="current-password" placeholder="Your password"
                      onChange={(e) => { setPassword(e.target.value); setError(''); }}
                    />
                    <button
                      type="button" className="login-pw-toggle"
                      aria-label={showPassword ? 'Hide password' : 'Show password'}
                      aria-pressed={showPassword}
                      onClick={() => setShowPassword((v) => !v)}
                    >
                      {showPassword ? 'Hide' : 'Show'}
                    </button>
                  </span>
                </label>
              </>
            ) : (
              <label className="field">
                <span>Dashboard token</span>
                <input
                  className="input" type="password" name="token" value={token}
                  autoComplete="off" placeholder="Paste DASHBOARD_TOKEN" autoFocus
                  onChange={(e) => { setTokenInput(e.target.value); setError(''); }}
                />
              </label>
            )}

            <p
              className={`form-error login-error${error ? '' : ' is-empty'}`.trim()}
              role={error ? 'alert' : undefined}
              aria-live="assertive"
            >
              {error || '\u00a0'}
            </p>

            <button type="submit" className="btn btn-leaf login-submit" disabled={busy}>
              {busy ? 'Signing in…' : 'Sign in'}
            </button>
          </form>

          {/* Accounts are created by the admin from inside the dashboard — no public sign-up here. */}
          <p className="login-foot">
            <Icon name="check" size={14} /> Your session stays on this device in a private cookie.
          </p>
        </div>
      </section>
    </div>
  );
}
