import { useCallback, useEffect, useState } from 'react';
import { api } from '../api';
import { Icon, WaText, categoryColor, keyToLabel, levelShort, money } from '../format';
import ReportCard from './ReportCard';

const NEGATIVE_RE = /not quite|incorrect|not right|not correct|❌|almost right|try again/i;

function stepStatusClass(status) {
  return status === 'done' ? 'is-done' : status === 'current' ? 'is-current' : '';
}

export default function TodayView({ appState, profile, onProfile, navigate, toast }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [sending, setSending] = useState(null);
  const [reply, setReply] = useState(null);
  const [busyTask, setBusyTask] = useState(null);

  const currency = appState.currency_symbol;

  const load = useCallback(async () => {
    try {
      const d = await api('/api/overview');
      setData(d);
      setError(null);
      if (d.profile) onProfile(d.profile);
    } catch (e) {
      if (e.status !== 401) setError(e.message);
    }
  }, [onProfile]);

  useEffect(() => {
    load();
  }, [load]);

  const sendChat = useCallback(async (text, key, kicker = 'SAISH replied') => {
    setSending(key);
    try {
      const res = await api('/api/chat/send', { method: 'POST', body: { text, voice: false } });
      if (res.profile) onProfile(res.profile);
      // Only the grading feedback / confirmation — the next question (and its
      // options) is rendered by the awaiting card right below.
      const out = (res.replies || [])[0] || '';
      if (out) setReply({ text: out, pen: NEGATIVE_RE.test(out), kicker });
      await load();
      return res;
    } catch (e) {
      if (e.status !== 401) toast(e.message, 'pen');
      return null;
    } finally {
      setSending(null);
    }
  }, [load, onProfile, toast]);

  const act = (text, key, kicker = 'SAISH replied') => {
    if (sending) return;
    setReply(null);
    sendChat(text, key, kicker);
  };

  const completeTask = async (task) => {
    setBusyTask(task.id);
    try {
      const res = await api(`/api/tasks/${task.id}/complete`, { method: 'POST' });
      toast(res.next ? `Done. Next one: ${res.next.due_label}` : 'Task done', 'leaf');
      await load();
    } catch (e) {
      if (e.status !== 401) toast(e.message, 'pen');
    } finally {
      setBusyTask(null);
    }
  };

  if (error && !data) {
    return (
      <div className="empty" role="alert">
        <h4>Couldn&rsquo;t open today&rsquo;s page</h4>
        <p>{error}</p>
        <button type="button" className="btn btn-ghost btn-sm" onClick={load}>
          <Icon name="refresh" size={15} /> Try again
        </button>
      </div>
    );
  }
  if (!data) {
    return <div className="loading" role="status">Opening today&rsquo;s page…</div>;
  }

  const { lesson, tasks, money: m, summary_text, long_date, roleplay } = data;
  const rp = roleplay || { active: false, completed: 0, scenarios: 10 };
  const aw = lesson.awaiting;
  const report = lesson.report || null;
  const completed = lesson.status === 'completed' && !aw && !lesson.active_kind;
  const topic = aw ? (lesson.active_topic || lesson.topic) : lesson.topic;
  const hasOptions = !!aw && Array.isArray(aw.options) && aw.options.length > 1;
  const preview = lesson.step_preview || [];
  const items = lesson.items || [];
  const activeStepKey = aw ? (aw.step || aw.kind) : null;
  const baseCount = preview.length || 7;
  const estMin = lesson.estimated_minutes || Math.max(3, Math.round(baseCount * 0.7));

  // SuperFluency step ladder for the hero side panel: real items once the
  // plan has been built, the preview ladder before it starts.
  let lessonSteps = [];
  if (aw && aw.plan_kind === 'review') {
    lessonSteps = [{ key: 'review', step: 'fix', label: 'Fix the mistakes', status: 'current' }];
  } else if (items.length > 0) {
    const grouped = new Map();
    items.forEach((it) => {
      const key = it.step || it.kind;
      if (!grouped.has(key)) grouped.set(key, { step: key, label: it.step_label || it.label, statuses: [] });
      grouped.get(key).statuses.push(it.status);
    });
    lessonSteps = Array.from(grouped.values()).map((g, idx) => {
      let status = 'todo';
      if (g.statuses.every((st) => st === 'done' || st === 'skipped')) status = 'done';
      else if (aw && g.step === activeStepKey) status = 'current';
      else if (g.statuses.some((st) => st === 'pending')) status = 'todo';
      return { key: `${g.step}-${idx}`, step: g.step, label: g.label, status };
    });
  } else {
    lessonSteps = preview.map((s) => ({
      key: s.step,
      step: s.step,
      label: s.label,
      status: aw && s.step === activeStepKey ? 'current' : 'todo',
    }));
  }

  const stepsTotal = aw ? aw.total : (items.length || baseCount);
  const streakLabel = `${lesson.streak} day${lesson.streak === 1 ? '' : 's'}`;

  const series = m.series || [];
  const maxSeries = Math.max(1, ...series.map((d) => d.total_paise));
  const pendingTasks = tasks.items || [];
  const recent = (m.recent || []).slice(0, 3);

  let desc;
  if (aw) {
    desc = aw.plan_kind === 'review'
      ? 'A quick review built from your mistake notebook. Answer here or carry on in the chat.'
      : `Step ${aw.position} of ${aw.total}: ${aw.step_label || aw.label}. Answer below, or pick it up again in the chat.`;
  } else if (completed) {
    desc = `You finished this lesson with ${Math.round(lesson.score ?? 0)}%. Your speaking report is below, and tomorrow\u2019s lesson is \u201c${lesson.next_topic}\u201d.`;
  } else {
    desc = `${baseCount} quick questions on \u201c${lesson.topic}\u201d \u2014 grammar, word order, translation, new words, a sentence and speaking. About ${estMin} minutes.`;
  }

  return (
    <>
      <header className="view-head">
        <div>
          <h1 className="view-title">
            {profile.name ? `${data.greeting}, ${profile.display_name}.` : `${data.greeting}.`}
          </h1>
          <p className="view-sub">
            {completed ? 'Today\u2019s lesson is in the bag. Here\u2019s the rest of your day on one page.' : 'Your lesson, tasks and money for today \u2014 all on one page.'}
          </p>
        </div>
        <div className="view-actions">
          <span className="chip chip-rule" title="Gems earned from lessons and roleplay">💎 {profile.gems ?? 0} gems</span>
          <span className="chip" title="Language used for quick explanations and translation practice">
            🌐 {profile.native_language_label || 'English'}
          </span>
        </div>
      </header>

      {/* ── Lesson hero ─────────────────────────────────────────── */}
      <section className={`hero ${completed ? 'is-complete' : ''}`} aria-label="Today's lesson">
        <div className="hero-top">
          <span className="hero-date">{long_date}</span>
          <div className="hero-chips">
            <span className="chip chip-rule">{levelShort(profile.level)}</span>
            {aw && <span className="chip chip-hi">{aw.plan_kind === 'review' ? 'Review in progress' : `Lesson in progress · Step ${aw.position}/${aw.total}`}</span>}
            {rp.active && <span className="chip chip-hi">🎭 Roleplay in progress</span>}
            {completed && <span className="chip chip-leaf">Lesson complete</span>}
          </div>
        </div>

        <div className="hero-body">
          <div>
            <div className={`hero-lesson-tag ${aw?.plan_kind === 'review' ? 'is-review' : ''}`}>
              <Icon name="book" />
              {aw ? (aw.plan_kind === 'review' ? 'Mistake review' : 'Lesson in progress') : completed ? 'Lesson complete' : 'Today\u2019s lesson'}
            </div>
            <h2 className="hero-topic">{topic}</h2>
            <p className="hero-desc">{desc}</p>
            <div className="hero-cta">
              {aw ? (
                <>
                  <button type="button" className="btn btn-leaf btn-lg" onClick={() => navigate('chat')}>
                    Open chat <Icon name="arrow" />
                  </button>
                  <button type="button" className="link-btn" onClick={() => navigate('progress')}>
                    Review my mistakes
                  </button>
                </>
              ) : completed ? (
                <>
                  <button type="button" className="btn btn-leaf btn-lg" disabled={!!sending} onClick={() => act('review', 'review')}>
                    <Icon name="book" /> {sending === 'review' ? 'Opening…' : 'Review mistakes'}
                  </button>
                  <button type="button" className="btn btn-ghost btn-lg" onClick={() => navigate('chat')}>
                    Free chat
                  </button>
                </>
              ) : (
                <>
                  <button type="button" className="btn btn-leaf btn-lg" disabled={!!sending} onClick={() => act('start lesson', 'start')}>
                    <Icon name="play" size={16} /> {sending === 'start' ? 'Starting…' : 'Start lesson'}
                  </button>
                  <button type="button" className="btn btn-ghost btn-lg" onClick={() => navigate('chat')}>
                    Open chat
                  </button>
                </>
              )}
            </div>
          </div>

          <aside className="hero-side">
            {aw ? (
              <>
                <div className="steps" aria-hidden="true">
                  {Array.from({ length: stepsTotal }, (_, i) => {
                    const n = i + 1;
                    const cls = n < aw.position ? 'is-done' : n === aw.position ? 'is-current' : '';
                    return <span key={n} className={`step ${cls}`.trim()} />;
                  })}
                </div>
                <div className="steps-caption">{aw.done} of {aw.total} answered · Question {aw.position} of {aw.total}</div>
                <ol className="step-list">
                  {lessonSteps.map((s) => (
                    <li key={s.key} className={stepStatusClass(s.status)}>
                      <span className="step-mark" aria-hidden="true">
                        {s.status === 'done' ? <Icon name="check" size={12} strokeWidth={3} /> : null}
                      </span>
                      <span>{s.label}</span>
                    </li>
                  ))}
                </ol>
                {lesson.streak > 0 ? (
                  <div className="streak-line"><Icon name="flame" className="flame" /> {streakLabel} in a row</div>
                ) : (
                  <div className="streak-line is-zero"><Icon name="flame" className="flame" /> Finish today to start your streak</div>
                )}
              </>
            ) : completed ? (
              <>
                <div className="hero-score">
                  <span className="big">{Math.round(lesson.score ?? 0)}</span>
                  <span className="of">% score</span>
                </div>
                <ul className="check-list">
                  <li><span className="ok"><Icon name="check" size={18} /></span> {lesson.items_done} of {lesson.items_total ?? lesson.items_done} questions done</li>
                  {report && (
                    <li>
                      <span className="ok"><Icon name="check" size={18} /></span>
                      Fluency {Math.round(report.fluency)}% · Grammar {Math.round(report.grammar)}% · Vocabulary {Math.round(report.vocabulary)}%
                    </li>
                  )}
                  <li><span className="ok"><Icon name="check" size={18} /></span> {streakLabel} streak</li>
                  <li><span className="ok"><Icon name="check" size={18} /></span> 💎 {profile.gems ?? 0} gems in your jar</li>
                  <li><span className="todo"><Icon name="cal" size={18} /></span> Tomorrow: {lesson.next_topic}</li>
                </ul>
              </>
            ) : (
              <>
                <div className="steps" aria-hidden="true">
                  {Array.from({ length: stepsTotal }, (_, i) => <span key={i} className="step" />)}
                </div>
                <div className="steps-caption">{stepsTotal} quick questions · about {estMin} minutes</div>
                <ol className="step-list">
                  {lessonSteps.map((s) => (
                    <li key={s.key}>
                      <span className="step-mark" aria-hidden="true" />
                      <span>{s.label}</span>
                    </li>
                  ))}
                </ol>
                {lesson.streak > 0 && (
                  <div className="streak-line"><Icon name="flame" className="flame" /> {streakLabel} in a row — keep it going</div>
                )}
              </>
            )}
          </aside>
        </div>

        {reply && (
          <div className={`awaiting-reply ${reply.pen ? 'is-pen' : ''}`} role="status">
            <span className="reply-kicker">{reply.kicker || 'SAISH replied'}</span>
            <WaText text={reply.text} />
            <div className="awaiting-reply-foot">
              <button type="button" className="link-btn" onClick={() => navigate('chat')}>Open chat</button>
            </div>
          </div>
        )}

        {aw && (
          <div className="awaiting">
            <div className="awaiting-meta">
              <span className="chip chip-hi">{aw.step_label || aw.label}</span>
              {aw.label && aw.step_label && aw.label !== aw.step_label && (
                <span className="chip chip-rule">{aw.label}</span>
              )}
              <span>Question {aw.position} of {aw.total}</span>
              <span className="chip chip-leaf">Awaiting your answer</span>
            </div>
            <div className="awaiting-q">{aw.prompt}</div>
            {hasOptions ? (
              <div className="options">
                {aw.options.map((opt, i) => {
                  const letter = String.fromCharCode(65 + i);
                  return (
                    <button
                      key={letter} type="button" className="option-btn" disabled={!!sending}
                      onClick={() => { setReply(null); sendChat(letter, `opt-${letter}`, 'Your last answer'); }}
                    >
                      <span className="option-letter">{letter}</span>
                      <span>{opt}</span>
                    </button>
                  );
                })}
              </div>
            ) : (
              <p className="awaiting-text">
                Write your answer in the chat — type it or tap the mic. SAISH will mark it and explain anything you missed.
              </p>
            )}
            <div className="awaiting-foot">
              <button type="button" className="link-btn" onClick={() => navigate('chat')}>Answer in chat</button>
              <button type="button" className="link-btn" disabled={!!sending} onClick={() => act('hint', 'hint', 'Your last answer')}>
                {sending === 'hint' ? 'Thinking…' : 'Hint'}
              </button>
              <button type="button" className="link-btn" disabled={!!sending} onClick={() => act('skip', 'skip', 'Your last answer')}>
                {sending === 'skip' ? 'Skipping…' : 'Skip'}
              </button>
              <button type="button" className="link-btn" disabled={!!sending} onClick={() => act('pause', 'pause', 'Your last answer')}>
                {sending === 'pause' ? 'Pausing…' : 'Pause'}
              </button>
            </div>
          </div>
        )}
      </section>

      {/* ── Today's speaking report ──────────────────────────────── */}
      {completed && report && (
        <section className="block report-block" aria-label="Speaking report">
          <div className="section-head">
            <h2 className="section-title">Your speaking report</h2>
            <span className="section-note">Saved with today&rsquo;s lesson — say &ldquo;report&rdquo; on WhatsApp anytime.</span>
          </div>
          <ReportCard report={report} showTopic={false} />
        </section>
      )}

      {/* ── Glance grid ─────────────────────────────────────────── */}
      <div className="glance">
        <section className="glance-card" aria-label="Tasks">
          <div className="section-head">
            <h2 className="section-title">Tasks</h2>
            <button type="button" className="link-btn" onClick={() => navigate('tasks')}>All tasks</button>
          </div>
          <p className="section-note">
            {tasks.pending === 0
              ? (tasks.completed_today ? `${tasks.completed_today} done today` : 'Nothing pending')
              : `${tasks.pending} open${tasks.overdue ? ` · ${tasks.overdue} overdue` : ''} · ${tasks.completed_today} done today`}
          </p>
          {pendingTasks.length === 0 ? (
            <div className="empty">
              <h4>Nothing on your list</h4>
              <p>Tell SAISH on WhatsApp: &ldquo;remind me to call mom tomorrow at 7 pm&rdquo; — or add one here.</p>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => navigate('tasks')}>
                <Icon name="plus" size={15} /> Add a task
              </button>
            </div>
          ) : (
            <>
              <ul className="ledger">
                {pendingTasks.slice(0, 5).map((t) => (
                  <li key={t.id}>
                    <button
                      type="button" className="tick" title="Mark as done" aria-label={`Mark "${t.title}" as done`}
                      disabled={busyTask === t.id} onClick={() => completeTask(t)}
                    >
                      <Icon name="check" size={12} strokeWidth={3} />
                    </button>
                    <div className="row-main">
                      <span className="row-title">{t.title}</span>
                      <span className={`row-meta ${t.overdue ? 'is-pen' : ''}`}>
                        <span className="due"><Icon name="cal" size={13} /> {t.overdue ? `Overdue · was ${t.due_label}` : t.due_label}</span>
                        {t.recurrence !== 'none' && <> · repeats {t.recurrence}</>}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
              {tasks.pending > 5 && (
                <button type="button" className="link-btn glance-more" onClick={() => navigate('tasks')}>
                  View all {tasks.pending} tasks
                </button>
              )}
            </>
          )}
        </section>

        <section className="glance-card" aria-label="Money">
          <div className="section-head">
            <h2 className="section-title">Money</h2>
            <button type="button" className="link-btn" onClick={() => navigate('money')}>Open money</button>
          </div>
          <p className="section-note">
            {m.yesterday > 0 ? `${money(m.yesterday, currency)} yesterday · ` : ''}{money(m.week, currency)} this week
          </p>
          <div className="mini-money">
            <div className="money-now">
              <div className="amount">{money(m.today, currency)}</div>
              <div className="caption">spent today</div>
            </div>
            <div className="mini-bars" aria-hidden="true">
              {series.map((d) => {
                const h = d.total_paise > 0 ? Math.max(10, Math.round((d.total_paise / maxSeries) * 100)) : 5;
                return (
                  <div key={d.date} className={`mb ${d.is_today ? 'is-today' : ''} ${d.total_paise > 0 ? 'has-value' : ''}`.trim()} title={`${d.label}: ${money(d.total_paise, currency)}`}>
                    <span className="mb-bar" style={{ height: `${h}%` }} />
                    <span className="mb-day">{(d.weekday || '').slice(0, 1)}</span>
                  </div>
                );
              })}
            </div>
          </div>
          {m.today_categories?.length > 0 ? (
            <div className="cat-dots">
              {m.today_categories.map((c) => (
                <span className="cat-item" key={c.category}>
                  <span className="cat-color" style={{ background: categoryColor(c.category) }} />
                  {c.category} {money(c.total_paise, currency)}
                </span>
              ))}
            </div>
          ) : (
            <p className="muted small">Nothing logged today yet. Just tell SAISH: &ldquo;I spent ₹200 on food today&rdquo;.</p>
          )}
          {recent.length > 0 ? (
            <ul className="ledger">
              {recent.map((e) => (
                <li key={e.id}>
                  <div className="row-main">
                    <span className="row-title">{e.note || e.category}</span>
                    <span className="row-meta">{e.category} · {keyToLabel(e.spent_on)}</span>
                  </div>
                  <span className="row-amount">{money(e.amount_paise, currency)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <div className="empty">
              <h4>A blank page</h4>
              <p>Your expenses will show up here the moment you tell SAISH about them.</p>
            </div>
          )}
        </section>
      </div>

      {/* ── Roleplay strip ──────────────────────────────────────── */}
      <section className={`roleplay-strip ${rp.active ? 'is-active' : ''}`.trim()} aria-label="Roleplay conversations">
        <div className="rp-icon" aria-hidden="true">{rp.active ? (rp.icon || '🎭') : '🎭'}</div>
        <div className="rp-main">
          <div className="rp-kicker">Real-life conversation practice</div>
          {rp.active ? (
            <h3 className="rp-title">
              {rp.title}
              <span className="rp-meta"> · Turn {rp.turn} of {rp.total_turns} with {rp.partner}</span>
            </h3>
          ) : (
            <h3 className="rp-title">Roleplay a real situation</h3>
          )}
          <p className="rp-desc">
            {rp.active
              ? `Continue in the chat — answer ${rp.partner} in English. Say "hint" if you get stuck, or "end roleplay" to stop.`
              : `${rp.completed || 0} of ${rp.scenarios || 10} scenarios completed · café, shopping, job interview, doctor, hotel, airport and more. +3 gems per on-topic reply.`}
          </p>
        </div>
        <div className="rp-actions">
          {rp.active ? (
            <button type="button" className="btn btn-leaf" onClick={() => navigate('chat')}>
              Continue in chat <Icon name="arrow" size={15} />
            </button>
          ) : (
            <>
              <button type="button" className="btn btn-leaf" disabled={!!sending} onClick={() => act('roleplay', 'roleplay')}>
                <Icon name="play" size={14} /> {sending === 'roleplay' ? 'Starting…' : 'Start roleplay'}
              </button>
              <button type="button" className="link-btn" onClick={() => navigate('chat')}>Open chat</button>
            </>
          )}
        </div>
      </section>

      {/* ── SAISH's note ─────────────────────────────────────────── */}
      <section className="note-wrap" aria-label="SAISH's summary of your day">
        <div className="note">
          <WaText text={summary_text} />
        </div>
        <div className="note-side">
          <h3>Your day, wrapped</h3>
          <p>
            This is the same round-up SAISH sends you on WhatsApp at <strong>{profile.summary_time_label || '9:00 pm'}</strong>.
            It keeps itself up to date as you finish your lesson, tick off tasks and log expenses.
          </p>
          <p>
            Want a different time, level, native language or name? Open <strong>Settings</strong> in the sidebar.
          </p>
          <button type="button" className="link-btn" onClick={() => navigate('chat')}>Talk to SAISH</button>
        </div>
      </section>
    </>
  );
}
