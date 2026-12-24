import { useCallback, useEffect, useRef, useState } from 'react';
import { api, getToken, setToken } from './api';
import { BrandMark, Icon } from './format';
import ChatView from './components/ChatView';
import LoginScreen from './components/LoginScreen';
import MoneyView from './components/MoneyView';
import ProgressView from './components/ProgressView';
import SettingsModal from './components/SettingsModal';
import SignupScreen from './components/SignupScreen';
import TasksView from './components/TasksView';
import TodayView from './components/TodayView';

const VIEWS = ['today', 'chat', 'progress', 'tasks', 'money'];
const LABELS = { today: 'Today', chat: 'Chat', progress: 'Progress', tasks: 'Tasks', money: 'Money' };

// `/?token=…` links (used in shareable/bookmarked dashboard URLs) are traded
// for localStorage once, then stripped from the address bar.
(function pickTokenFromUrl() {
  try {
    const params = new URLSearchParams(window.location.search);
    const t = params.get('token');
    if (!t) return;
    setToken(t);
    params.delete('token');
    const qs = params.toString();
    window.history.replaceState(null, '', window.location.pathname + (qs ? `?${qs}` : '') + window.location.hash);
  } catch {
    /* noop */
  }
})();

function viewFromHash() {
  const raw = window.location.hash.replace(/^#\/?/, '').split('?')[0];
  return VIEWS.includes(raw) ? raw : 'today';
}

/** Which sign-in methods are configured (never throws; falls back to token mode). */
async function fetchAuthInfo() {
  try {
    const res = await fetch('/api/auth/me', { headers: { Accept: 'application/json' } });
    if (res.ok) return await res.json();
  } catch {
    /* fall through */
  }
  return { authenticated: false, login_enabled: false, token_enabled: true, auth_required: true };
}

export default function App() {
  const [appState, setAppState] = useState(null);
  const [profile, setProfile] = useState(null);
  const [bootLoading, setBootLoading] = useState(true);
  const [bootError, setBootError] = useState(null);
  const [bootAttempt, setBootAttempt] = useState(0);
  const [authInfo, setAuthInfo] = useState(null);
  const [authNotice, setAuthNotice] = useState('');

  const [view, setView] = useState(viewFromHash);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [addUserOpen, setAddUserOpen] = useState(false);
  const [chatSeed, setChatSeed] = useState(null);
  const [toastMsg, setToastMsg] = useState(null);
  const toastTimer = useRef(null);
  const authedRef = useRef(false);

  const toast = useCallback((text, kind = '') => {
    setToastMsg({ text, kind, id: Date.now() });
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToastMsg(null), 3400);
  }, []);

  useEffect(() => () => clearTimeout(toastTimer.current), []);

  const handleAuthed = useCallback((state) => {
    authedRef.current = true;
    setAppState(state);
    setProfile(state.profile);
    setAuthInfo(null);
    setAuthNotice('');
    setBootError(null);
    setBootLoading(false);
  }, []);

  const signOut = useCallback(async () => {
    try {
      await api('/api/auth/logout', { method: 'POST' });
    } catch {
      /* even if the request fails, clear the client state */
    }
    setToken('');
    authedRef.current = false;
    setSettingsOpen(false);
    setAddUserOpen(false);
    setAppState(null);
    setProfile(null);
    setBootError(null);
    setAuthNotice('You have been signed out.');
    setAuthInfo(await fetchAuthInfo());
    setBootLoading(false);
  }, []);

  // Boot: fetch /api/state. A 401 means we show the sign-in screen instead.
  useEffect(() => {
    let alive = true;
    setBootLoading(true);
    setBootError(null);
    setAuthInfo(null);
    setAuthNotice('');
    (async () => {
      try {
        // When locked, ask /api/auth/me first so first-time visitors see the
        // sign-in screen without a guaranteed 401 console entry.
        if (!getToken()) {
          const info = await fetchAuthInfo();
          if (!alive) return;
          if (info.login_enabled && !info.authenticated) {
            setAuthInfo(info);
            return;
          }
        }
        const s = await api('/api/state');
        if (!alive) return;
        authedRef.current = true;
        setAppState(s);
        setProfile(s.profile);
      } catch (e) {
        if (!alive) return;
        if (e.status === 401) {
          const info = await fetchAuthInfo();
          if (!alive) return;
          authedRef.current = false;
          setAuthInfo(info);
        } else {
          setBootError(e.message);
        }
      } finally {
        if (alive) setBootLoading(false);
      }
    })();
    return () => { alive = false; };
  }, [bootAttempt]);

  // Hash routing + session-expired events.
  useEffect(() => {
    const onHash = () => { setView(viewFromHash()); window.scrollTo({ top: 0 }); };
    const onUnauthorized = async () => {
      if (authedRef.current) {
        authedRef.current = false;
        setAuthNotice('Your session has ended. Please sign in again.');
      }
      setAppState(null);
      setProfile(null);
      setAuthInfo(await fetchAuthInfo());
      setBootLoading(false);
    };
    window.addEventListener('hashchange', onHash);
    window.addEventListener('saish:unauthorized', onUnauthorized);
    return () => {
      window.removeEventListener('hashchange', onHash);
      window.removeEventListener('saish:unauthorized', onUnauthorized);
    };
  }, []);

  const go = useCallback((next) => {
    setView(next);
    if (window.location.hash !== `#${next}`) window.location.hash = `#${next}`;
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }, []);

  const sendToChat = useCallback((text) => {
    setChatSeed({ text, id: Date.now() });
    go('chat');
  }, [go]);

  const clearSeed = useCallback(() => setChatSeed(null), []);
  const closeSettings = useCallback(() => setSettingsOpen(false), []);
  const closeAddUser = useCallback(() => setAddUserOpen(false), []);

  const toastEl = (
    <div
      className={`toast ${toastMsg ? 'is-on' : ''} ${toastMsg?.kind ? `is-${toastMsg.kind}` : ''}`.trim()}
      role="status" aria-live="polite"
    >
      {toastMsg?.text || ''}
    </div>
  );

  // ── Signed out: sign-in screen only (accounts are created by the admin
  //    from inside the dashboard) or a boot card. ───────────────────────
  if (!appState || !profile) {
    if (authInfo) {
      return (
        <LoginScreen
          info={authInfo}
          notice={authNotice}
          onAuthed={handleAuthed}
        />
      );
    }
    const line = bootLoading
      ? 'Opening your notebook…'
      : (bootError || 'Checking your session…');
    return (
      <div className="boot-screen">
        <div className="boot-card">
          <BrandMark />
          <h1>SAISH</h1>
          <p role={bootError ? 'alert' : undefined}>{line}</p>
          {bootError && !bootLoading && (
            <button type="button" className="btn btn-leaf" onClick={() => setBootAttempt((n) => n + 1)}>
              <Icon name="refresh" size={16} /> Try again
            </button>
          )}
        </div>
      </div>
    );
  }

  const streak = profile.streak || 0;
  const caps = appState.capabilities || {};
  const whatsappLive = !!caps.whatsapp;
  // Account creation lives inside the admin's own session only (username Sachin).
  const canCreateUsers = !!(profile.is_admin && appState.signup_enabled);

  const viewProps = { appState, profile, onProfile: setProfile, navigate: go, toast };

  return (
    <div className="app">
      <a className="skip-link" href="#view">Skip to content</a>

      <aside className="spine" aria-label="SAISH">
        <a className="brand" href="#today" aria-label="SAISH — go to Today">
          <BrandMark />
          <span className="brand-text">
            <span className="brand-word">SAISH</span>
            <span className="brand-tag">English tutor &amp; life assistant</span>
          </span>
        </a>

        <nav className="tabs" aria-label="Sections">
          {VIEWS.map((v) => (
            <a
              key={v} href={`#${v}`} aria-current={view === v ? 'page' : undefined}
              onClick={() => { if (view === v) window.scrollTo({ top: 0, behavior: 'smooth' }); }}
            >
              <span className="tab-dot" aria-hidden="true" />
              {LABELS[v]}
            </a>
          ))}
        </nav>

        <div className="spine-foot">
          <button
            type="button" className={`stamp ${streak === 0 ? 'is-zero' : ''}`.trim()}
            onClick={() => go('progress')} title="Your current lesson streak — open Progress"
          >
            <span className="stamp-num">{streak}</span>
            <span className="stamp-label">day{streak === 1 ? '' : 's'} streak</span>
          </button>

          <div
            className={`bridge ${whatsappLive ? 'is-live' : 'is-demo'}`}
            title={whatsappLive
              ? 'WhatsApp Cloud API is connected — SAISH replies on WhatsApp.'
              : 'Demo mode — chat lives in this dashboard. Add WhatsApp keys in .env to go live.'}
          >
            <span className="bridge-dot" aria-hidden="true" />
            <span>{whatsappLive ? 'WhatsApp: live' : 'Demo mode'}</span>
          </div>

          {canCreateUsers && (
            <button
              type="button" className="spine-btn spine-btn-admin" onClick={() => setAddUserOpen(true)}
              title="Admin: create an account for someone else"
            >
              <Icon name="plus" />
              <span>Add user</span>
            </button>
          )}

          <button type="button" className="spine-btn" onClick={() => setSettingsOpen(true)} title="Settings">
            <Icon name="settings" />
            <span>Settings</span>
          </button>

          {appState.auth_required && (
            <button type="button" className="spine-btn" onClick={signOut} title="Sign out">
              <Icon name="logout" />
              <span>Sign out</span>
            </button>
          )}
        </div>
      </aside>

      <main className="desk">
        <div className="sheet" id="view" tabIndex={-1}>
          <div key={view} className="view-enter">
            {view === 'today' && <TodayView {...viewProps} sendToChat={sendToChat} />}
            {view === 'chat' && (
              <ChatView {...viewProps} seed={chatSeed} onSeedConsumed={clearSeed} />
            )}
            {view === 'progress' && <ProgressView {...viewProps} />}
            {view === 'tasks' && <TasksView {...viewProps} />}
            {view === 'money' && <MoneyView {...viewProps} />}
          </div>
        </div>
      </main>

      {canCreateUsers && addUserOpen && (
        <SignupScreen
          appState={appState}
          onClose={closeAddUser}
          onCreated={(acc) => toast(`Account created for ${acc.username}`, 'leaf')}
        />
      )}
      {settingsOpen && (
        <SettingsModal
          appState={appState}
          profile={profile}
          onClose={closeSettings}
          onSaved={(p) => {
            setProfile(p);
            setAppState((s) => (s ? { ...s, profile: p, dashboard_wa_id: p.wa_id } : s));
          }}
          toast={toast}
        />
      )}
      {toastEl}
    </div>
  );
}
