import { useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { Icon, formatPhone } from '../format';

const USERNAME_RE = /^[A-Za-z0-9][A-Za-z0-9_.-]{2,31}$/;
const DEFAULT_BOT = '918608853308';

/**
 * Admin-only "Add user" dialog, opened from inside the signed-in admin's
 * dashboard (username Sachin). Creates a new SAISH account for someone else —
 * username + password + their own WhatsApp number — without switching the
 * admin out of their session. There is no public sign-up screen.
 */
export default function SignupScreen({ appState, onClose, onCreated }) {
  const assistant = formatPhone(appState?.assistant_whatsapp_number || DEFAULT_BOT);

  const [name, setName] = useState('');
  const [username, setUsername] = useState('');
  const [whatsapp, setWhatsapp] = useState('+91 ');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [created, setCreated] = useState(null);
  const nameRef = useRef(null);
  const usernameRef = useRef(null);
  const whatsappRef = useRef(null);
  const passwordRef = useRef(null);
  const confirmRef = useRef(null);
  const dialogRef = useRef(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;

  useEffect(() => {
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const onKey = (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        closeRef.current?.();
      }
    };
    document.addEventListener('keydown', onKey);
    const t = setTimeout(() => nameRef.current?.focus(), 30);
    return () => {
      document.body.style.overflow = prevOverflow;
      document.removeEventListener('keydown', onKey);
      clearTimeout(t);
    };
  }, []);

  const validate = () => {
    if (!name.trim()) return 'Please enter a name for this account.';
    if (!USERNAME_RE.test(username.trim())) {
      return 'Username must be 3–32 characters: letters, numbers, dots, dashes or underscores.';
    }
    const digits = whatsapp.replace(/\D/g, '');
    if (digits.length < 10 || digits.length > 15) {
      return 'Enter the WhatsApp number with country code, e.g. +91 98765 43210.';
    }
    if (password.length < 8) return 'Password must be at least 8 characters.';
    if (password !== confirm) return 'Passwords do not match.';
    return '';
  };

  const resetForm = () => {
    setName('');
    setUsername('');
    setWhatsapp('+91 ');
    setPassword('');
    setConfirm('');
    setShowPassword(false);
    setError('');
  };

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    setError('');
    const problem = validate();
    if (problem) {
      setError(problem);
      return;
    }
    setBusy(true);
    try {
      const res = await api('/api/auth/register', {
        method: 'POST',
        body: {
          name: name.trim(),
          username: username.trim(),
          whatsapp_number: whatsapp.trim(),
          password,
        },
      });
      setCreated(res);
      resetForm();
      onCreated?.(res);
      setTimeout(() => nameRef.current?.focus(), 30);
    } catch (err) {
      setError(err.message || 'Could not create the account. Please try again.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="modal-backdrop" role="presentation"
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose?.(); }}
    >
      <div
        className="modal signup-modal" role="dialog" aria-modal="true"
        aria-labelledby="signup-title" ref={dialogRef}
      >
        <div className="modal-head">
          <div>
            <p className="login-kicker">Admin &middot; New account</p>
            <h2 className="modal-title" id="signup-title">Add a SAISH account</h2>
          </div>
          <button type="button" className="icon-btn" aria-label="Close create account" title="Close" onClick={onClose}>
            <Icon name="close" />
          </button>
        </div>
        <p className="muted small" style={{ marginBottom: 16 }}>
          Create a sign-in for someone else with their own username, password and WhatsApp number.
          They sign in from the normal sign-in screen — you stay signed in as admin.
        </p>

        {created && (
          <div className="signup-success" role="status">
            <span className="signup-success-icon" aria-hidden="true"><Icon name="check" size={16} /></span>
            <div>
              <strong>Account created for {created.name || created.username}</strong>
              <p>
                Username <code>{created.username}</code> &middot; WhatsApp <code>{formatPhone(created.wa_id)}</code>.
                Share the username and password with them so they can sign in.
              </p>
            </div>
          </div>
        )}

        <form className="login-form" onSubmit={submit} noValidate>
          <div className="signup-grid">
            <label className="field span-2">
              <span>Name</span>
              <input
                ref={nameRef} className="input" type="text" name="name" value={name}
                autoComplete="off" placeholder="e.g. Priya" maxLength={80} autoFocus
                onChange={(e) => { setName(e.target.value); setError(''); }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !username.trim()) {
                    e.preventDefault();
                    usernameRef.current?.focus();
                  }
                }}
              />
            </label>

            <label className="field span-2">
              <span>Username</span>
              <input
                ref={usernameRef} className="input" type="text" name="new-account-username" value={username}
                autoComplete="off" autoCapitalize="none" spellCheck={false}
                placeholder="e.g. priya.k" maxLength={32}
                onChange={(e) => { setUsername(e.target.value); setError(''); }}
              />
              <small className="form-hint">3–32 characters: letters, numbers, dots, dashes or underscores. They will sign in with this.</small>
            </label>

            <label className="field span-2">
              <span>WhatsApp number</span>
              <input
                ref={whatsappRef} className="input" type="tel" name="new-account-whatsapp" value={whatsapp}
                autoComplete="off" inputMode="tel" placeholder="+91 98765 43210" maxLength={24}
                onChange={(e) => { setWhatsapp(e.target.value); setError(''); }}
              />
              <small className="form-hint">
                Include the country code. SAISH&rsquo;s WhatsApp number is <strong>{assistant}</strong> — they
                message it from this number to get lessons and reminders.
              </small>
            </label>

            <label className="field">
              <span>Password</span>
              <span className="login-pw">
                <input
                  ref={passwordRef} className="input" type={showPassword ? 'text' : 'password'}
                  name="new-account-password" value={password} autoComplete="new-password"
                  placeholder="8+ characters"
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

            <label className="field">
              <span>Confirm password</span>
              <input
                ref={confirmRef} className="input" type={showPassword ? 'text' : 'password'}
                name="new-account-confirm" value={confirm} autoComplete="new-password"
                placeholder="Repeat password"
                onChange={(e) => { setConfirm(e.target.value); setError(''); }}
              />
            </label>
          </div>

          <p
            className={`form-error login-error${error ? '' : ' is-empty'}`.trim()}
            role={error ? 'alert' : undefined}
            aria-live="assertive"
          >
            {error || '\u00a0'}
          </p>

          <div className="modal-foot signup-foot">
            <button type="button" className="btn btn-ghost" onClick={onClose}>Done</button>
            <button type="submit" className="btn btn-leaf" disabled={busy}>
              {busy ? 'Creating account…' : created ? 'Create another account' : 'Create account'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
