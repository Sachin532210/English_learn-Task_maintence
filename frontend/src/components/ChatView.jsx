import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { BrandMark, Icon, WaText, chatDayLabel, clockTime, plainText } from '../format';

const SUGGESTIONS = [
  "Start today's lesson",
  'Roleplay with me',
  'Show my speaking report',
  'I spent ₹200 on food today',
  'Remind me to call mom tomorrow at 7 pm',
  "What does 'commute' mean?",
  "Check my grammar: She don't like tea.",
];

const MIC_MIME_CANDIDATES = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4'];

function detectMicMode() {
  if (typeof window === 'undefined') return 'none';
  if (window.SpeechRecognition || window.webkitSpeechRecognition) return 'speech';
  if (navigator.mediaDevices?.getUserMedia && window.MediaRecorder) return 'recorder';
  return 'none';
}

export default function ChatView({ appState, profile, onProfile, seed, onSeedConsumed, toast }) {
  const tz = profile.timezone;
  const caps = appState.capabilities;

  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(true);
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [speak, setSpeak] = useState(!!profile.voice_replies);
  const [interim, setInterim] = useState('');
  const [recState, setRecState] = useState('idle'); // idle | listening | recording | transcribing
  const [callMode, setCallMode] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [micMode, setMicMode] = useState(detectMicMode);

  const logRef = useRef(null);
  const taRef = useRef(null);
  const audioRef = useRef(null);
  const recognitionRef = useRef(null);
  const recorderRef = useRef(null);
  const streamRef = useRef(null);
  const chunksRef = useRef([]);
  const resumeTimerRef = useRef(null);
  const emptyCountRef = useRef(0);
  const playTokenRef = useRef(0);
  const seedRef = useRef(null);
  const mountedRef = useRef(true);

  // "latest render" refs — async callbacks (speech, audio, timers) read these.
  const speakRef = useRef(speak);
  const callModeRef = useRef(callMode);
  const recStateRef = useRef('idle');
  const sendingRef = useRef(false);
  const micModeRef = useRef(micMode);
  const sendMessageRef = useRef(null);
  const startListeningRef = useRef(null);

  speakRef.current = speak;
  callModeRef.current = callMode;
  micModeRef.current = micMode;

  const updateRec = useCallback((next) => {
    recStateRef.current = next;
    setRecState(next);
  }, []);

  const setBusy = useCallback((next) => {
    sendingRef.current = next;
    setSending(next);
  }, []);

  // ── Playback ──────────────────────────────────────────────────────────

  const stopPlayback = useCallback(() => {
    playTokenRef.current += 1;
    setSpeaking(false);
    if (audioRef.current) {
      const a = audioRef.current;
      audioRef.current = null;
      try { a.onended = null; a.onerror = null; a.pause(); } catch { /* noop */ }
    }
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      try { window.speechSynthesis.cancel(); } catch { /* noop */ }
    }
  }, []);

  const maybeResume = useCallback(() => {
    if (!mountedRef.current) return;
    if (!callModeRef.current || sendingRef.current) return;
    clearTimeout(resumeTimerRef.current);
    resumeTimerRef.current = setTimeout(() => {
      if (mountedRef.current && callModeRef.current && !sendingRef.current && recStateRef.current === 'idle') {
        startListeningRef.current?.();
      }
    }, 400);
  }, []);

  const playReply = useCallback(async ({ audioUrl, replies }) => {
    if (!speakRef.current || !mountedRef.current) return;
    stopPlayback();
    const token = playTokenRef.current;
    setSpeaking(true);

    const finish = () => {
      if (playTokenRef.current !== token) return;
      setSpeaking(false);
      maybeResume();
    };

    if (audioUrl) {
      const a = new Audio(audioUrl);
      audioRef.current = a;
      let done = false;
      const end = () => {
        if (done) return;
        done = true;
        if (audioRef.current === a) audioRef.current = null;
        finish();
      };
      a.onended = end;
      a.onerror = end;
      try {
        await a.play();
      } catch {
        end();
      }
      return;
    }

    if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
      finish();
      return;
    }
    const utter = new window.SpeechSynthesisUtterance(plainText((replies || []).join('. ')));
    utter.lang = 'en-IN';
    utter.rate = 1;
    let done = false;
    const end = () => {
      if (done) return;
      done = true;
      finish();
    };
    utter.onend = end;
    utter.onerror = end;
    try {
      window.speechSynthesis.cancel();
      window.speechSynthesis.speak(utter);
    } catch {
      end();
    }
  }, [maybeResume, stopPlayback]);

  // ── Sending ───────────────────────────────────────────────────────────

  const sendMessage = useCallback(async (textArg, { voice = false } = {}) => {
    const raw = (textArg ?? '').toString().trim();
    if (!raw || sendingRef.current) return;
    setText('');
    setInterim('');
    const tmpId = `tmp-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    const optimistic = {
      id: tmpId, direction: 'in', kind: 'text', body: raw,
      created_at: new Date().toISOString(), pending: true,
    };
    setMessages((prev) => [...prev, optimistic]);
    setBusy(true);
    try {
      const res = await api('/api/chat/send', {
        method: 'POST',
        body: { text: raw, voice: voice || speakRef.current },
      });
      setMessages((prev) => {
        const without = prev.filter((m) => m.id !== tmpId);
        const ids = new Set(without.map((m) => m.id));
        return [...without, ...(res.messages || []).filter((m) => !ids.has(m.id))];
      });
      if (res.profile) onProfile(res.profile);
      setBusy(false);
      emptyCountRef.current = 0;
      playReply({ audioUrl: res.audio_url, replies: res.replies });
    } catch (e) {
      setBusy(false);
      setMessages((prev) => prev.map((m) => (m.id === tmpId ? { ...m, pending: false, failed: true } : m)));
      if (e.status !== 401) toast(e.message, 'pen');
      if (!callModeRef.current) setText(raw);
      else maybeResume();
    }
  }, [maybeResume, onProfile, playReply, setBusy, toast]);

  sendMessageRef.current = sendMessage;

  const retry = (msg) => {
    if (sendingRef.current) return;
    setMessages((prev) => prev.filter((m) => m.id !== msg.id));
    sendMessage(msg.body);
  };

  const sendVoice = useCallback(async (blob) => {
    if (sendingRef.current) return;
    const tmpId = `tmp-voice-${Date.now()}`;
    setMessages((prev) => [...prev, {
      id: tmpId, direction: 'in', kind: 'voice', body: '🎙️ Sending voice note…',
      created_at: new Date().toISOString(), pending: true,
    }]);
    setBusy(true);
    updateRec('transcribing');
    try {
      const form = new FormData();
      const mime = blob.type || 'audio/webm';
      const ext = mime.includes('ogg') ? 'ogg' : mime.includes('mp4') ? 'm4a' : 'webm';
      form.append('file', blob, `voice.${ext}`);
      const res = await api('/api/chat/voice', { method: 'POST', form });
      setMessages((prev) => {
        const without = prev.filter((m) => m.id !== tmpId);
        const ids = new Set(without.map((m) => m.id));
        return [...without, ...(res.messages || []).filter((m) => !ids.has(m.id))];
      });
      if (res.profile) onProfile(res.profile);
      setBusy(false);
      updateRec('idle');
      emptyCountRef.current = 0;
      playReply({ audioUrl: res.audio_url, replies: res.replies });
    } catch (e) {
      setMessages((prev) => prev.filter((m) => m.id !== tmpId));
      setBusy(false);
      updateRec('idle');
      if (e.status !== 401) toast(e.message, 'pen');
      if (callModeRef.current) maybeResume();
    }
  }, [maybeResume, onProfile, playReply, setBusy, toast, updateRec]);

  // ── Microphone ────────────────────────────────────────────────────────

  const stopListening = useCallback((userInitiated = false) => {
    clearTimeout(resumeTimerRef.current);
    if (recognitionRef.current) {
      const rec = recognitionRef.current;
      recognitionRef.current = null;
      try {
        rec.onend = null;
        rec.onerror = null;
        rec.onresult = null;
        rec.abort();
      } catch { /* noop */ }
      updateRec('idle');
      setInterim('');
      return;
    }
    if (recorderRef.current) {
      const rec = recorderRef.current;
      if (userInitiated) {
        // Keep onstop so the recording is still sent as a voice note.
        try { rec.stop(); } catch { recorderRef.current = null; }
      } else {
        rec.onstop = null;
        recorderRef.current = null;
        try { rec.stop(); } catch { /* noop */ }
        if (streamRef.current) {
          streamRef.current.getTracks().forEach((t) => t.stop());
          streamRef.current = null;
        }
        updateRec('idle');
      }
    }
  }, [updateRec]);

  const startRecording = useCallback(async () => {
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      setMicMode('none');
      micModeRef.current = 'none';
      toast('Voice input isn’t supported in this browser — type your message instead.', 'pen');
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mountedRef.current) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      streamRef.current = stream;
      const mime = MIC_MIME_CANDIDATES.find((t) => window.MediaRecorder.isTypeSupported?.(t)) || '';
      const rec = mime ? new window.MediaRecorder(stream, { mimeType: mime }) : new window.MediaRecorder(stream);
      chunksRef.current = [];
      rec.ondataavailable = (ev) => { if (ev.data && ev.data.size > 0) chunksRef.current.push(ev.data); };
      rec.onstop = () => {
        const type = rec.mimeType || mime || 'audio/webm';
        const blob = new Blob(chunksRef.current, { type });
        chunksRef.current = [];
        if (streamRef.current) {
          streamRef.current.getTracks().forEach((t) => t.stop());
          streamRef.current = null;
        }
        recorderRef.current = null;
        updateRec('idle');
        if (blob.size > 0) sendVoice(blob);
      };
      recorderRef.current = rec;
      rec.start();
      updateRec('recording');
    } catch {
      updateRec('idle');
      toast('Microphone access was blocked. Allow it in your browser settings, or type instead.', 'pen');
    }
  }, [sendVoice, toast, updateRec]);

  const startListening = useCallback(() => {
    if (recStateRef.current !== 'idle' || sendingRef.current) return;
    clearTimeout(resumeTimerRef.current);
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SR) {
      let rec;
      try {
        rec = new SR();
      } catch {
        rec = null;
      }
      if (rec) {
        let finalText = '';
        let failed = false;
        rec.lang = 'en-IN';
        rec.interimResults = true;
        rec.continuous = false;
        rec.maxAlternatives = 1;
        rec.onstart = () => updateRec('listening');
        rec.onresult = (ev) => {
          let interimText = '';
          for (let i = ev.resultIndex; i < ev.results.length; i += 1) {
            const result = ev.results[i];
            if (result.isFinal) finalText += result[0].transcript;
            else interimText += result[0].transcript;
          }
          setInterim(finalText + interimText);
          const finalPiece = finalText.trim();
          if (finalPiece) {
            // Some browsers deliver the final result before ending the session.
            updateRec('idle');
            setInterim('');
            recognitionRef.current = null;
            try { rec.onend = null; rec.stop(); } catch { /* noop */ }
            emptyCountRef.current = 0;
            sendMessageRef.current?.(finalPiece, { voice: true });
          }
        };
        rec.onerror = (ev) => {
          const code = ev?.error || '';
          if (code === 'not-allowed' || code === 'service-not-allowed') {
            failed = true;
            toast('Microphone access was blocked. Allow it in the browser settings, or type instead.', 'pen');
          } else if (code === 'audio-capture') {
            failed = true;
            toast('No microphone was found. Type your message instead.', 'pen');
          } else if (code === 'network') {
            failed = true;
            toast('Speech recognition needs an internet connection. Type instead, or use the voice-note mic.', 'pen');
          }
        };
        rec.onend = () => {
          if (recognitionRef.current === rec) recognitionRef.current = null;
          updateRec('idle');
          setInterim('');
          if (failed) return;
          // The final-result branch above already handled sending.
          if (sendingRef.current) return;
          emptyCountRef.current += 1;
          if (callModeRef.current && !finalText.trim()) {
            if (emptyCountRef.current > 3) {
              emptyCountRef.current = 0;
              callModeRef.current = false;
              setCallMode(false);
              toast('No speech heard — call mode ended.');
              return;
            }
            maybeResume();
          }
        };
        recognitionRef.current = rec;
        try {
          rec.start();
          return;
        } catch {
          recognitionRef.current = null;
          updateRec('idle');
        }
      }
    }
    startRecording();
  }, [maybeResume, startRecording, toast, updateRec]);

  startListeningRef.current = startListening;

  const toggleMic = () => {
    if (recStateRef.current !== 'idle') {
      stopListening(true);
      return;
    }
    if (sendingRef.current) return;
    emptyCountRef.current = 0;
    stopPlayback();
    startListening();
  };

  const endCall = useCallback(() => {
    callModeRef.current = false;
    setCallMode(false);
    clearTimeout(resumeTimerRef.current);
    stopListening(false);
    stopPlayback();
  }, [stopListening, stopPlayback]);

  const persistSpeak = useCallback(async (next) => {
    try {
      const res = await api('/api/profile', { method: 'PATCH', body: { voice_replies: next } });
      if (res.profile) onProfile(res.profile);
    } catch (e) {
      if (e.status !== 401) toast(e.message, 'pen');
    }
  }, [onProfile, toast]);

  const onToggleSpeak = (next) => {
    setSpeak(next);
    speakRef.current = next;
    if (!next) stopPlayback();
    persistSpeak(next);
  };

  const startCall = () => {
    if (micModeRef.current === 'none') {
      toast('This browser has no microphone support. Try Chrome or Edge, or keep typing.', 'pen');
      return;
    }
    emptyCountRef.current = 0;
    callModeRef.current = true;
    setCallMode(true);
    if (!speakRef.current) {
      setSpeak(true);
      speakRef.current = true;
      persistSpeak(true);
    }
    stopPlayback();
    clearTimeout(resumeTimerRef.current);
    resumeTimerRef.current = setTimeout(() => {
      if (mountedRef.current && callModeRef.current) startListeningRef.current?.();
    }, 350);
  };

  // ── Lifecycle ─────────────────────────────────────────────────────────

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const res = await api('/api/chat?limit=150');
        if (alive) setMessages(res.messages || []);
      } catch (e) {
        if (alive && e.status !== 401) toast(e.message, 'pen');
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => { alive = false; };
  }, [toast]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      clearTimeout(resumeTimerRef.current);
      playTokenRef.current += 1;
      const rec = recognitionRef.current;
      recognitionRef.current = null;
      if (rec) {
        try { rec.onend = null; rec.onerror = null; rec.onresult = null; rec.abort(); } catch { /* noop */ }
      }
      const recorder = recorderRef.current;
      recorderRef.current = null;
      if (recorder && recorder.state !== 'inactive') {
        recorder.onstop = null;
        try { recorder.stop(); } catch { /* noop */ }
      }
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((t) => t.stop());
        streamRef.current = null;
      }
      if (audioRef.current) {
        const a = audioRef.current;
        audioRef.current = null;
        try { a.onended = null; a.onerror = null; a.pause(); } catch { /* noop */ }
      }
      if ('speechSynthesis' in window) {
        try { window.speechSynthesis.cancel(); } catch { /* noop */ }
      }
    };
  }, []);

  useEffect(() => {
    if (loading || !seed || seedRef.current === seed.id) return;
    seedRef.current = seed.id;
    onSeedConsumed?.();
    sendMessageRef.current?.(seed.text);
  }, [loading, seed, onSeedConsumed]);

  useEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, sending, speaking]);

  useEffect(() => {
    const el = taRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight || 42, 132)}px`;
  }, [text, interim]);

  const clearChat = async () => {
    if (!window.confirm('Clear the whole chat history? Your lessons, tasks and expenses are not affected.')) return;
    try {
      await api('/api/chat', { method: 'DELETE' });
      setMessages([]);
      toast('Chat cleared');
    } catch (e) {
      if (e.status !== 401) toast(e.message, 'pen');
    }
  };

  // ── Derived display values ────────────────────────────────────────────

  const draft = interim || text;
  const busyRec = recState !== 'idle';
  const canSend = !!draft.trim() && !sending && recState !== 'transcribing';
  const callVisible = callMode || busyRec;
  let callText = 'Call mode on — tap the mic to talk';
  if (recState === 'listening') callText = 'Listening — speak now';
  else if (recState === 'recording') callText = 'Recording your voice note — tap the mic to send it';
  else if (recState === 'transcribing') callText = 'Transcribing your voice note…';
  else if (sending) callText = 'SAISH is thinking…';
  else if (speaking) callText = 'SAISH is speaking…';

  let micHint = 'Enter to send · Shift+Enter for a new line';
  if (micMode === 'speech') micHint = 'Enter to send · tap the mic to talk · Shift+Enter for a new line';
  else if (micMode === 'recorder') micHint = 'Enter to send · tap the mic to record a voice note';

  const statusLine = `${caps.llm ? 'Live AI tutor' : 'Demo tutor'} · ${
    speak ? (caps.tts ? 'spoken replies on' : 'browser voice on') : 'text replies'
  }`;

  // Group into day separators.
  const nodes = [];
  let lastDay = null;
  messages.forEach((m) => {
    const day = chatDayLabel(m.created_at, tz);
    if (day && day !== lastDay) {
      nodes.push(<div className="chat-day" key={`day-${m.id}`}>{day}</div>);
      lastDay = day;
    }
    const out = m.direction === 'out';
    const isVoice = m.kind === 'voice';
    const cls = `msg ${out ? 'out' : 'in'} ${m.failed ? 'is-failed' : ''}`.trim();
    nodes.push(
      <div key={m.id} className={cls} onClick={m.failed ? () => retry(m) : undefined}>
        {m.media_url ? (
          <div className="bubble voice">
            <audio controls preload="none" src={m.media_url} />
            <span className="voice-label">{isVoice ? 'Voice note' : 'Audio'}</span>
          </div>
        ) : null}
        {(m.body || !m.media_url) ? (
          <div className="bubble">
            {m.pending && !m.body ? <span className="muted">…</span> : <WaText text={m.body} />}
          </div>
        ) : null}
        <div className="msg-meta">
          {m.pending
            ? 'Sending…'
            : m.failed
              ? 'Not delivered — tap to retry'
              : clockTime(m.created_at, tz)}
          {isVoice && !m.pending && !m.failed ? <span className="via">· voice</span> : null}
        </div>
      </div>,
    );
  });

  return (
    <>
      <header className="view-head">
        <div>
          <h1 className="view-title">Chat with SAISH</h1>
          <p className="view-sub">
            The same conversation as WhatsApp — practise English, ask a grammar question, log an expense or set a reminder.
            Type it, or tap the mic and talk.
          </p>
        </div>
      </header>

      <div className="chat-shell">
        <div className="chat-head">
          <BrandMark className="chat-avatar" />
          <div className="chat-who">
            <strong>SAISH</strong>
            <span className={caps.llm ? 'is-live' : ''}>{statusLine}</span>
          </div>
          <div className="chat-head-tools">
            <label className="switch" title="Play SAISH's replies out loud">
              <input type="checkbox" checked={speak} onChange={(e) => onToggleSpeak(e.target.checked)} />
              <span className="track" aria-hidden="true" />
              <span className="sw-label">Speak replies</span>
            </label>
            <button type="button" className="icon-btn" title="Clear chat" aria-label="Clear chat history" onClick={clearChat}>
              <Icon name="trash" />
            </button>
          </div>
        </div>

        {callVisible && (
          <div className="call-bar" role="status">
            <span className="dot" aria-hidden="true" />
            <span className="call-state">{callText}</span>
            <button type="button" onClick={callMode ? endCall : () => stopListening(true)}>
              {callMode ? 'End call' : 'Cancel'}
            </button>
          </div>
        )}

        <div className="chat-log" ref={logRef} aria-live="polite" aria-label="Conversation">
          {loading ? (
            <div className="loading">Opening your conversation…</div>
          ) : messages.length === 0 && !sending ? (
            <div className="chat-empty">
              <BrandMark className="ce-mark" />
              <h3>Say hello to SAISH</h3>
              <p>Ask a grammar question, start today&rsquo;s lesson, log an expense or set a reminder — just like on WhatsApp.</p>
            </div>
          ) : (
            nodes
          )}
          {sending && (
            <div className="typing" aria-label="SAISH is typing">
              <i /><i /><i />
            </div>
          )}
        </div>
      </div>

      {messages.length === 0 && !loading && (
        <div className="chat-suggestions">
          {SUGGESTIONS.map((s) => (
            <button key={s} type="button" className="suggestion" onClick={() => sendMessage(s)}>
              {s}
            </button>
          ))}
        </div>
      )}

      <div className="chat-composer">
        <button
          type="button"
          className={`composer-btn mic ${recState === 'listening' || recState === 'recording' ? 'is-listening' : ''}`.trim()}
          aria-label={busyRec ? 'Stop listening' : 'Speak instead of typing'}
          title={busyRec ? 'Stop' : (micMode === 'speech' ? 'Speak (speech recognition)' : micMode === 'recorder' ? 'Record a voice note' : 'Voice input not supported')}
          onClick={toggleMic}
        >
          <Icon name="mic" />
        </button>
        <textarea
          ref={taRef}
          rows={1}
          value={draft}
          readOnly={recState === 'listening' || recState === 'recording'}
          placeholder={
            recState === 'listening' ? 'Listening…' : recState === 'recording' ? 'Recording…' : recState === 'transcribing' ? 'Transcribing…' : 'Message SAISH…'
          }
          aria-label="Message SAISH"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              if (recState === 'listening' || recState === 'recording') stopListening(true);
              if (canSend || (interim.trim() && !sending)) sendMessage(draft);
            }
          }}
        />
        <button
          type="button"
          className="composer-btn send"
          aria-label="Send message"
          title="Send"
          disabled={!canSend}
          onClick={() => {
            if (recState === 'listening' || recState === 'recording') stopListening(true);
            sendMessage(draft);
          }}
        >
          <Icon name="send" />
        </button>
      </div>
      <div className="composer-hint">
        <span>{micHint}</span>
        <span>
          {callMode ? (
            <button type="button" className="link-btn" onClick={endCall}>End the call</button>
          ) : (
            <button type="button" className="link-btn" onClick={startCall}>Start a voice call instead</button>
          )}
        </span>
      </div>
    </>
  );
}
