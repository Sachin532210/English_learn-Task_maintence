import { useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { Icon, formatPhone } from '../format';

const TIMEZONES = [
  'Asia/Kolkata', 'Asia/Dubai', 'Asia/Karachi', 'Asia/Dhaka', 'Asia/Kathmandu', 'Asia/Colombo',
  'Asia/Singapore', 'Asia/Tokyo', 'Europe/London', 'Europe/Berlin', 'Europe/Paris',
  'America/New_York', 'America/Chicago', 'America/Denver', 'America/Los_Angeles',
  'Australia/Sydney', 'UTC',
];

function CapabilityChip({ label, on, onText, offText }) {
  return (
    <span className={`chip ${on ? 'chip-leaf' : 'chip-hi'}`}>
      {label}: {on ? onText : offText}
    </span>
  );
}

export default function SettingsModal({ appState, profile, onClose, onSaved, toast }) {
  const [name, setName] = useState(profile.name || '');
  const [whatsapp, setWhatsapp] = useState(profile.wa_id || '');
  const [level, setLevel] = useState(profile.level);
  const [nativeLanguage, setNativeLanguage] = useState(profile.native_language || 'english');
  const [voiceReplies, setVoiceReplies] = useState(!!profile.voice_replies);
  const [quiet, setQuiet] = useState(!!profile.quiet);
  const [lessonTime, setLessonTime] = useState(profile.lesson_time || '07:30');
  const [summaryTime, setSummaryTime] = useState(profile.summary_time || '21:00');
  const [timezone, setTimezone] = useState(profile.timezone || 'Asia/Kolkata');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const nameRef = useRef(null);
  const dialogRef = useRef(null);

  const zones = TIMEZONES.includes(timezone) ? TIMEZONES : [timezone, ...TIMEZONES];

  useEffect(() => {
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const onKey = (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      }
    };
    document.addEventListener('keydown', onKey);
    const t = setTimeout(() => nameRef.current?.focus(), 30);
    return () => {
      document.body.style.overflow = prevOverflow;
      document.removeEventListener('keydown', onKey);
      clearTimeout(t);
    };
  }, [onClose]);

  const submit = async (e) => {
    e.preventDefault();
    setError('');
    setSaving(true);
    try {
      const res = await api('/api/profile', {
        method: 'PATCH',
        body: {
          name: name.trim(),
          whatsapp_number: whatsapp.trim(),
          level,
          native_language: nativeLanguage,
          voice_replies: voiceReplies,
          quiet,
          lesson_time: lessonTime,
          summary_time: summaryTime,
          timezone,
        },
      });
      if (res.profile) onSaved(res.profile);
      toast('Settings saved', 'leaf');
      onClose();
    } catch (err) {
      if (err.status !== 401) setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const caps = appState.capabilities || {};

  return (
    <div
      className="modal-backdrop" role="presentation"
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="settings-title" ref={dialogRef}>
        <div className="modal-head">
          <h2 className="modal-title" id="settings-title">Settings</h2>
          <button type="button" className="icon-btn" aria-label="Close settings" title="Close" onClick={onClose}>
            <Icon name="close" />
          </button>
        </div>
        <p className="muted small" style={{ marginBottom: 16 }}>
          These are saved to your profile and apply on WhatsApp too.
        </p>

        <form onSubmit={submit}>
          <div className="form-grid">
            <label className="field span-2">
              <span>What should SAISH call you?</span>
              <input
                ref={nameRef} className="input" type="text" value={name} maxLength={80}
                placeholder="Your name" autoComplete="given-name" onChange={(e) => setName(e.target.value)}
              />
            </label>

            <label className="field span-2">
              <span>Your WhatsApp number</span>
              <input
                className="input" type="tel" inputMode="tel" value={whatsapp} maxLength={24}
                placeholder="+91 98765 43210" autoComplete="tel"
                onChange={(e) => setWhatsapp(e.target.value)}
              />
              <small className="form-hint">
                Lessons, reminders and summaries are sent to this number on WhatsApp. Include the country code
                (e.g. 919876543210). Message SAISH from this number at{' '}
                <strong>{formatPhone(appState.assistant_whatsapp_number || '918608853308')}</strong>.
              </small>
            </label>

            <label className="field">
              <span>Your level</span>
              <select className="select" value={level} onChange={(e) => setLevel(e.target.value)}>
                {(appState.levels || []).map((l) => <option key={l.key} value={l.key}>{l.label}</option>)}
              </select>
            </label>

            <label className="field">
              <span>Explain in your language</span>
              <select className="select" value={nativeLanguage} onChange={(e) => setNativeLanguage(e.target.value)}>
                {(appState.native_languages || [{ key: 'english', label: 'English', native: '' }]).map((l) => (
                  <option key={l.key} value={l.key}>
                    {l.label}{l.native && l.key !== 'english' ? ` — ${l.native}` : ''}
                  </option>
                ))}
              </select>
              <span className="form-hint">
                Used for quick explanations and the daily translation step. English stays the main focus.
              </span>
            </label>

            <label className="field">
              <span>Time zone</span>
              <select className="select" value={timezone} onChange={(e) => setTimezone(e.target.value)}>
                {zones.map((z) => <option key={z} value={z}>{z.replace(/_/g, ' ')}</option>)}
              </select>
            </label>

            <label className="field">
              <span>Lesson drop time</span>
              <input
                className="input" type="time" value={lessonTime} required
                onChange={(e) => setLessonTime(e.target.value)}
              />
            </label>

            <label className="field">
              <span>Evening summary time</span>
              <input
                className="input" type="time" value={summaryTime} required
                onChange={(e) => setSummaryTime(e.target.value)}
              />
            </label>

            <div className="field span-2">
              <span>Daily messages</span>
              <label className="switch">
                <input type="checkbox" checked={quiet} onChange={(e) => setQuiet(e.target.checked)} />
                <span className="track" aria-hidden="true" />
                <span className="sw-label">Pause scheduled lesson drops and evening summaries</span>
              </label>
              <span className="form-hint">
                You can still message SAISH anytime (say <em>start lesson</em>). On WhatsApp, send <em>mute</em> or
                <em> unmute</em> to switch this.
              </span>
            </div>

            <div className="field span-2">
              <span>Voice</span>
              <label className="switch">
                <input type="checkbox" checked={voiceReplies} onChange={(e) => setVoiceReplies(e.target.checked)} />
                <span className="track" aria-hidden="true" />
                <span className="sw-label">Speak replies on WhatsApp and in chat</span>
              </label>
              <span className="form-hint">
                Uses a natural voice when TTS is switched on; otherwise your browser reads replies aloud in chat.
              </span>
            </div>
          </div>

          {error && <p className="form-error" role="alert">{error}</p>}

          <div className="modal-foot">
            <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-leaf" disabled={saving}>
              {saving ? 'Saving…' : 'Save changes'}
            </button>
          </div>
        </form>

        <div className="settings-note">
          <h4>Connections</h4>
          <div className="cap-row">
            <CapabilityChip label="WhatsApp" on={!!caps.whatsapp} onText="live" offText="demo mode" />
            <CapabilityChip label="AI tutor" on={!!caps.llm} onText="live" offText="built-in demo" />
            <CapabilityChip label="Spoken replies (TTS)" on={!!caps.tts} onText="on" offText="browser voice" />
            <CapabilityChip label="Speech-to-text" on={!!caps.stt} onText="on" offText="browser mic" />
          </div>
          <p>
            Your account{profile.username ? <> (<code>{profile.username}</code>)</> : null} is linked to WhatsApp number{' '}
            <code>{formatPhone(profile.wa_id)}</code>. To chat with SAISH on WhatsApp, message{' '}
            <code>{formatPhone(appState.assistant_whatsapp_number || '918608853308')}</code> from that number.
            The webhook endpoint is <code>/webhook</code>
            {appState.auth_required ? ', and the dashboard requires sign-in.' : '.'}
          </p>
          <p>
            With no keys everything still works in demo mode: the built-in tutor, rule-based parsing and your
            browser&rsquo;s microphone. Add <code>WHATSAPP_TOKEN</code>, <code>WHATSAPP_PHONE_NUMBER_ID</code>,{' '}
            <code>WHATSAPP_APP_SECRET</code> and <code>LLM_API_KEY</code> to <code>.env</code> to go live.
          </p>
        </div>
      </div>
    </div>
  );
}
