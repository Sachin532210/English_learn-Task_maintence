import { useCallback, useEffect, useState } from 'react';
import { api } from '../api';
import { Icon, keyToLabel, tzDateKey } from '../format';
import ReportCard from './ReportCard';

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const VOCAB_PREVIEW = 12;

function TrendChart({ trend }) {
  const W = 720;
  const H = 250;
  const padL = 42;
  const padR = 20;
  const padT = 24;
  const padB = 40;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const n = trend.length;
  const clamp = (v) => Math.max(0, Math.min(100, Number(v) || 0));
  const x = (i) => (n === 1 ? padL + plotW / 2 : padL + (i / (n - 1)) * plotW);
  const y = (v) => padT + (1 - clamp(v) / 100) * plotH;
  const baseY = y(0);

  const line = trend.map((p, i) => `${i === 0 ? 'M' : 'L'} ${x(i).toFixed(1)} ${y(p.score).toFixed(1)}`).join(' ');
  const area = `${line} L ${x(n - 1).toFixed(1)} ${baseY} L ${x(0).toFixed(1)} ${baseY} Z`;
  const labelEvery = n <= 7 ? 1 : Math.ceil(n / 7);

  return (
    <div className="chart-wrap">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Lesson score trend">
        {[0, 25, 50, 75, 100].map((v) => (
          <g key={v}>
            <line x1={padL} x2={W - padR} y1={y(v)} y2={y(v)} stroke={v === 0 ? '#D9E3F2' : '#E9EEF7'} strokeWidth="1.5" />
            {(v === 0 || v === 50 || v === 100) && (
              <text x={padL - 9} y={y(v) + 4} textAnchor="end" fontSize="11" fontWeight="600" fill="#8B96AB">{v}</text>
            )}
          </g>
        ))}
        <path d={area} fill="#E3F3E9" />
        <path d={line} fill="none" stroke="#159A55" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
        {trend.map((p, i) => {
          const showLabel = i % labelEvery === 0 || i === n - 1;
          return (
            <g key={`${p.date}-${i}`}>
              <circle cx={x(i)} cy={y(p.score)} r="5.5" fill="#fff" stroke="#0E6B3C" strokeWidth="3">
                <title>{`${p.topic || 'Lesson'} — ${Math.round(p.score)}%`}</title>
              </circle>
              <text x={x(i)} y={y(p.score) - 13} textAnchor="middle" fontSize="12" fontWeight="800" fill="#16233F">
                {Math.round(p.score)}%
              </text>
              {showLabel && (
                <text x={x(i)} y={baseY + 21} textAnchor="middle" fontSize="11.5" fontWeight="600" fill="#5F6D87">
                  {p.label}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export default function ProgressView({ profile, toast }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [tab, setTab] = useState('open');
  const [showAllVocab, setShowAllVocab] = useState(false);
  const [busyMistake, setBusyMistake] = useState(null);
  const tz = profile.timezone;

  const load = useCallback(async () => {
    try {
      const res = await api('/api/progress');
      setData(res);
      setError(null);
    } catch (e) {
      if (e.status !== 401) setError(e.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const toggleMistake = async (m) => {
    const action = m.status === 'open' ? 'resolve' : 'reopen';
    setBusyMistake(m.id);
    try {
      await api(`/api/mistakes/${m.id}/${action}`, { method: 'POST' });
      toast(action === 'resolve' ? 'Moved to your resolved list' : 'Mistake reopened', action === 'resolve' ? 'leaf' : '');
      await load();
    } catch (e) {
      if (e.status !== 401) toast(e.message, 'pen');
    } finally {
      setBusyMistake(null);
    }
  };

  if (error && !data) {
    return (
      <div className="empty" role="alert">
        <h4>Couldn&rsquo;t load your progress</h4>
        <p>{error}</p>
        <button type="button" className="btn btn-ghost btn-sm" onClick={load}>
          <Icon name="refresh" size={15} /> Try again
        </button>
      </div>
    );
  }
  if (!data) {
    return <div className="loading" role="status">Turning back to your progress pages…</div>;
  }

  const summary = data.summary || { total: 0, correct: 0, accuracy: 0, skills: [] };
  const skills = summary.skills || [];
  const calendar = data.calendar || [];
  const lead = calendar.length ? calendar[0].weekday : 0;
  const trend = data.trend || [];
  const mistakes = data.mistakes || { open: 0, resolved: 0, items: [] };
  const shownMistakes = (mistakes.items || []).filter((m) => m.status === tab);
  const vocab = data.vocab || { total: 0, due: 0, items: [] };
  const vocabItems = vocab.items || [];
  const visibleVocab = showAllVocab ? vocabItems : vocabItems.slice(0, VOCAB_PREVIEW);
  const accuracy = summary.total ? Math.round(summary.accuracy) : null;
  const today = data.today;
  const badges = data.badges || [];
  const ownedBadges = badges.filter((b) => b.earned);
  const report = data.latest_report || (data.reports && data.reports[0]) || null;

  const statusWord = (c) => {
    if (c.date === today) return c.status === 'completed' ? 'today · completed' : 'today · not done yet';
    if (c.status === 'completed') return `completed${c.score != null ? ` · ${Math.round(c.score)}%` : ''}`;
    if (c.status === 'missed') return 'no lesson';
    return 'upcoming';
  };

  return (
    <>
      <header className="view-head">
        <div>
          <h1 className="view-title">Progress</h1>
          <p className="view-sub">
            Four weeks of practice at a glance, gems and badges you&rsquo;ve collected, your latest speaking report, and the red-pen corrections still waiting for you.
          </p>
        </div>
        <div className="view-actions">
          <span className="chip chip-rule">{data.level_label}</span>
          <span className="chip" title="Language for quick explanations and translation practice">🌐 {data.native_language_label || 'English'}</span>
          <span className="chip chip-hi" title="Gems earned from lessons and roleplay">💎 {data.gems ?? 0} gems</span>
          {data.next_topic && data.today_status !== 'completed' && (
            <span className="chip">Up next: {data.next_topic}</span>
          )}
        </div>
      </header>

      <div className="stat-row">
        <div className="stat is-hi">
          <span className="stat-num">{data.streak || 0}</span>
          <span className="stat-label">day streak</span>
        </div>
        <div className="stat">
          <span className="stat-num">{data.longest_streak || 0}</span>
          <span className="stat-label">best streak</span>
        </div>
        <div className="stat is-leaf">
          <span className="stat-num">{data.lessons_completed || 0}</span>
          <span className="stat-label">of {data.total_lessons_in_bank} lessons in your bank</span>
        </div>
        <div className="stat">
          <span className="stat-num">{accuracy === null ? '—' : `${accuracy}%`}</span>
          <span className="stat-label">{summary.total ? `accuracy · ${summary.total} answers` : 'accuracy · no answers yet'}</span>
        </div>
      </div>

      <div className="progress-grid">
        <section className="panel" aria-label="Last four weeks">
          <div className="section-head">
            <h2 className="section-title">Last four weeks</h2>
            <span className="section-note">A green day means you finished the lesson.</span>
          </div>
          <div className="cal-head" aria-hidden="true">
            {WEEKDAYS.map((d) => <span key={d}>{d}</span>)}
          </div>
          <div className="cal">
            {Array.from({ length: lead }, (_, i) => <span key={`lead-${i}`} aria-hidden="true" />)}
            {calendar.map((c) => {
              const cls = `cal-cell is-${c.status} ${c.date === today ? 'is-today' : ''}`.trim();
              return (
                <div key={c.date} className={cls} title={`${keyToLabel(c.date, { weekday: 'short' })} — ${statusWord(c)}`}>
                  {Number(c.date.slice(8, 10))}
                </div>
              );
            })}
          </div>
          <div className="cal-legend">
            <span><i className="cal-dot done" aria-hidden="true" /> Lesson done</span>
            <span><i className="cal-dot missed" aria-hidden="true" /> Missed</span>
            <span><i className="cal-dot today" aria-hidden="true" /> Today</span>
          </div>
        </section>

        <section className="panel" aria-label="Skill mix">
          <div className="section-head">
            <h2 className="section-title">Skill mix</h2>
            <span className="section-note">Accuracy by question type.</span>
          </div>
          {summary.total === 0 ? (
            <div className="empty">
              <h4>Nothing to measure yet</h4>
              <p>Finish today&rsquo;s lesson or ask SAISH a grammar question in the chat, then come back.</p>
            </div>
          ) : (
            <div className="skills">
              {skills.map((s) => {
                const has = s.total > 0;
                const pct = has ? Math.round(s.accuracy) : 0;
                const cls = `skill ${!has || pct === 0 ? 'is-zero' : pct < 50 ? 'is-low' : ''}`.trim();
                return (
                  <div key={s.kind} className={cls}>
                    <div className="skill-top">
                      <span>{s.label}</span>
                      <span className="pct">
                        {has ? `${pct}%` : '—'}
                        <small>{has ? `${s.correct}/${s.total}` : 'no answers yet'}</small>
                      </span>
                    </div>
                    <div className="skill-track" aria-hidden="true">
                      <div className="skill-fill" style={{ width: has ? `${Math.max(pct, pct > 0 ? 4 : 0)}%` : '0%' }} />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      </div>

      <section className="block" aria-label="Gems and badges">
        <div className="section-head">
          <h2 className="section-title">Gems &amp; badges</h2>
          <span className="section-note">
            {ownedBadges.length} of {badges.length} badges earned · {data.gems ?? 0} gems
          </span>
        </div>
        <div className="gem-banner">
          <div className="gem-total">
            <span className="gem-icon" aria-hidden="true">💎</span>
            <div>
              <div className="gem-num">{data.gems ?? 0}</div>
              <div className="gem-cap">gems collected</div>
            </div>
          </div>
          <p className="gem-how">
            Earn <strong>+2 gems</strong> for every correct answer, <strong>+5</strong> for finishing a daily lesson
            (<strong>+3</strong> more for a perfect round), <strong>+3</strong> for a mistake review, and{' '}
            <strong>+3</strong> per on-topic roleplay reply (<strong>+5</strong> for finishing a conversation).
          </p>
        </div>
        <div className="badge-grid">
          {badges.map((b) => (
            <article key={b.id} className={`badge-card ${b.earned ? 'is-earned' : 'is-locked'}`.trim()}>
              <span className="badge-icon" aria-hidden="true">{b.icon}</span>
              <div className="badge-main">
                <div className="badge-label">{b.label}</div>
                <div className="badge-desc">{b.description}</div>
              </div>
              <span className={`badge-state ${b.earned ? 'is-on' : ''}`.trim()}>
                {b.earned ? 'Earned' : 'Locked'}
              </span>
            </article>
          ))}
        </div>
      </section>

      <section className="block" aria-label="Latest speaking report">
        <div className="section-head">
          <h2 className="section-title">Latest speaking report</h2>
          <span className="section-note">
            {report
              ? `${report.date ? keyToLabel(report.date) : ''}${report.topic ? ` · ${report.topic}` : ''}`
              : 'Finish a lesson to unlock it'}
          </span>
        </div>
        {report ? (
          <ReportCard report={report} />
        ) : (
          <div className="empty">
            <h4>No speaking report yet</h4>
            <p>
              Finish a lesson and SAISH scores your fluency, grammar and vocabulary here — and on WhatsApp
              whenever you say &ldquo;report&rdquo;.
            </p>
          </div>
        )}
      </section>

      <section className="block" aria-label="Score trend">
        <div className="section-head">
          <h2 className="section-title">Score trend</h2>
          <span className="section-note">Your last {trend.length || 0} completed lesson{trend.length === 1 ? '' : 's'}, out of 100.</span>
        </div>
        {trend.length === 0 ? (
          <div className="chart-empty">Finish a lesson and your scores will be drawn here, one point at a time.</div>
        ) : (
          <TrendChart trend={trend} />
        )}
      </section>

      <section className="block" aria-label="Mistake notebook">
        <div className="section-head">
          <h2 className="section-title">Mistake notebook</h2>
          <span className="section-note">{mistakes.open} open · {mistakes.resolved} resolved</span>
        </div>
        <div className="mistake-tabs" role="group" aria-label="Filter mistakes">
          <button type="button" aria-pressed={tab === 'open'} onClick={() => setTab('open')}>Open ({mistakes.open})</button>
          <button type="button" aria-pressed={tab === 'resolved'} onClick={() => setTab('resolved')}>Resolved ({mistakes.resolved})</button>
        </div>
        {shownMistakes.length === 0 ? (
          <div className="empty">
            {tab === 'open' ? (
              <>
                <h4>A clean page</h4>
                <p>No open mistakes right now. Every correction SAISH makes in the chat or a lesson is saved here until you mark it fixed.</p>
              </>
            ) : (
              <>
                <h4>Nothing resolved yet</h4>
                <p>Once you&rsquo;ve got a correction right, mark it fixed and it moves here.</p>
              </>
            )}
          </div>
        ) : (
          <div className="mistakes">
            {shownMistakes.map((m) => (
              <article key={m.id} className={`mistake ${m.status === 'resolved' ? 'resolved' : ''}`.trim()}>
                <div className="mistake-main">
                  <div className="mistake-pair">
                    <span className="mistake-original">{m.original}</span>
                    <span className="mistake-arrow" aria-hidden="true">→</span>
                    <span className="mistake-corrected">{m.corrected}</span>
                  </div>
                  <div className="mistake-body">
                    {m.explanation && <p className="mistake-exp">{m.explanation}</p>}
                    <div className="mistake-meta">
                      <span className="chip chip-rule">{m.category}</span>
                      <span className="chip">from {m.source}</span>
                      {m.times_seen > 1 && <span className="small muted">seen {m.times_seen}×</span>}
                    </div>
                  </div>
                </div>
                <div className="mistake-actions">
                  <button
                    type="button" className="btn btn-ghost btn-sm" disabled={busyMistake === m.id}
                    onClick={() => toggleMistake(m)}
                  >
                    {m.status === 'open' ? 'Mark fixed' : 'Reopen'}
                  </button>
                  {m.last_seen_at && <span className="mistake-date">{keyToLabel(tzDateKey(m.last_seen_at, tz))}</span>}
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="block" aria-label="Word bank">
        <div className="section-head">
          <h2 className="section-title">Word bank</h2>
          <span className="section-note">
            {vocab.total} word{vocab.total === 1 ? '' : 's'} · {vocab.due} due for review
          </span>
        </div>
        {vocabItems.length === 0 ? (
          <div className="empty">
            <h4>No words saved yet</h4>
            <p>Ask SAISH &ldquo;meaning of commute&rdquo; in the chat, or finish a lesson — every new word lands here with a review schedule.</p>
          </div>
        ) : (
          <>
            <div className="vocab-grid">
              {visibleVocab.map((v) => (
                <article key={v.id} className="vocab-card">
                  <div className="word">{v.word}</div>
                  <div className="meaning">{v.meaning}</div>
                  {v.example && <div className="example">&ldquo;{v.example}&rdquo;</div>}
                  <div className="vc-foot">
                    {v.due ? (
                      <span className="chip chip-hi">Due now</span>
                    ) : (
                      <span className="chip chip-rule">Next: {keyToLabel(v.due_on)}</span>
                    )}
                    <span className="small muted">{v.reps} review{v.reps === 1 ? '' : 's'}</span>
                  </div>
                </article>
              ))}
            </div>
            {vocabItems.length > VOCAB_PREVIEW && (
              <button type="button" className="link-btn vocab-toggle" onClick={() => setShowAllVocab((v) => !v)}>
                {showAllVocab ? 'Show fewer words' : `Show all ${vocabItems.length} words`}
              </button>
            )}
          </>
        )}
      </section>
    </>
  );
}
