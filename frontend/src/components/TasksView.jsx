import { useCallback, useEffect, useState } from 'react';
import { api } from '../api';
import { Icon, clockTime, keyToLabel, localInputToIso, nowLocalInput, tzDateKey } from '../format';

const RECURRENCE_LABELS = {
  none: "Doesn't repeat",
  daily: 'Every day',
  weekly: 'Every week',
  monthly: 'Every month',
};

export default function TasksView({ profile, toast }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [title, setTitle] = useState('');
  const [when, setWhen] = useState('');
  const [recurrence, setRecurrence] = useState('none');
  const [formError, setFormError] = useState('');
  const [saving, setSaving] = useState(false);
  const [busy, setBusy] = useState(null);
  const [minWhen] = useState(() => nowLocalInput(0));
  const tz = profile.timezone;

  const load = useCallback(async () => {
    try {
      const res = await api('/api/tasks');
      setData(res);
      setError(null);
    } catch (e) {
      if (e.status !== 401) setError(e.message);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const addTask = async (e) => {
    e.preventDefault();
    const clean = title.trim();
    if (!clean) {
      setFormError('Give the task a title first.');
      return;
    }
    setFormError('');
    setSaving(true);
    try {
      const iso = localInputToIso(when);
      const body = { title: clean, recurrence };
      if (iso) {
        body.remind_at = iso;
        body.due_at = iso;
      }
      await api('/api/tasks', { method: 'POST', body });
      setTitle('');
      setWhen('');
      setRecurrence('none');
      toast(iso ? 'Task added — SAISH will remind you' : 'Task added', 'leaf');
      await load();
    } catch (err) {
      if (err.status !== 401) setFormError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const completeTask = async (task) => {
    setBusy(task.id);
    try {
      const res = await api(`/api/tasks/${task.id}/complete`, { method: 'POST' });
      toast(res.next ? `Done. Next one: ${res.next.due_label}` : 'Task done', 'leaf');
      await load();
    } catch (e) {
      if (e.status !== 401) toast(e.message, 'pen');
    } finally {
      setBusy(null);
    }
  };

  const restoreTask = async (task) => {
    setBusy(task.id);
    try {
      await api(`/api/tasks/${task.id}`, { method: 'PATCH', body: { done: false } });
      toast('Moved back to your to-do list');
      await load();
    } catch (e) {
      if (e.status !== 401) toast(e.message, 'pen');
    } finally {
      setBusy(null);
    }
  };

  const deleteTask = async (task) => {
    if (!window.confirm(`Delete "${task.title}"?`)) return;
    setBusy(task.id);
    try {
      await api(`/api/tasks/${task.id}`, { method: 'DELETE' });
      toast('Task deleted');
      await load();
    } catch (e) {
      if (e.status !== 401) toast(e.message, 'pen');
    } finally {
      setBusy(null);
    }
  };

  if (error && !data) {
    return (
      <div className="empty" role="alert">
        <h4>Couldn&rsquo;t load your tasks</h4>
        <p>{error}</p>
        <button type="button" className="btn btn-ghost btn-sm" onClick={load}>
          <Icon name="refresh" size={15} /> Try again
        </button>
      </div>
    );
  }
  if (!data) {
    return <div className="loading" role="status">Opening your to-do list…</div>;
  }

  const pending = data.pending || [];
  const completed = data.completed || [];
  const counts = data.counts || { pending: 0, overdue: 0, completed: 0, completed_today: 0 };

  return (
    <>
      <header className="view-head">
        <div>
          <h1 className="view-title">Tasks &amp; reminders</h1>
          <p className="view-sub">
            Everything you&rsquo;ve asked SAISH to remember, in one list. Add one here, or just message:
            &ldquo;remind me to call mom tomorrow at 7 pm&rdquo;.
          </p>
        </div>
        <div className="view-actions">
          <span className="chip chip-rule">{counts.pending} open</span>
          {counts.overdue > 0 && <span className="chip chip-pen">{counts.overdue} overdue</span>}
          <span className="chip chip-leaf">{counts.completed_today} done today</span>
        </div>
      </header>

      <form className="add-panel" onSubmit={addTask} aria-label="Add a task">
        <div className="add-row">
          <label className="field">
            <span>Task</span>
            <input
              className="input" type="text" placeholder="e.g. Pay electricity bill"
              value={title} maxLength={240} onChange={(e) => setTitle(e.target.value)}
            />
          </label>
          <label className="field">
            <span>Remind me at</span>
            <input
              className="input" type="datetime-local" value={when} min={minWhen}
              onChange={(e) => setWhen(e.target.value)}
            />
          </label>
          <label className="field">
            <span>Repeat</span>
            <select className="select" value={recurrence} onChange={(e) => setRecurrence(e.target.value)}>
              {Object.entries(RECURRENCE_LABELS).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
          </label>
          <button type="submit" className="btn btn-leaf" disabled={saving}>
            <Icon name="plus" size={17} /> {saving ? 'Adding…' : 'Add task'}
          </button>
        </div>
        {formError && <p className="form-error task-add-error" role="alert">{formError}</p>}
      </form>

      <section aria-label="Pending tasks">
        <div className="section-head">
          <h2 className="section-title">To do</h2>
          <span className="section-note">{pending.length} pending · reminders arrive on WhatsApp</span>
        </div>
        {pending.length === 0 ? (
          <div className="empty">
            <h4>All clear</h4>
            <p>Nothing pending right now. Add a task above, or tell SAISH on WhatsApp and it will show up here too.</p>
          </div>
        ) : (
          <ul className="task-list">
            {pending.map((t) => (
              <li key={t.id} className="task-row">
                <button
                  type="button" className="tick" title="Mark as done" aria-label={`Mark "${t.title}" as done`}
                  disabled={busy === t.id} onClick={() => completeTask(t)}
                >
                  <Icon name="check" size={12} strokeWidth={3} />
                </button>
                <div className="task-main">
                  <span className="task-title">{t.title}</span>
                  <div className="task-meta">
                    <span className={`due ${t.overdue ? 'is-pen' : ''}`.trim()}>
                      <Icon name="cal" size={14} /> {t.overdue ? `Overdue — was ${t.due_label}` : t.due_label}
                    </span>
                    {t.recurrence !== 'none' && (
                      <span className="chip chip-rule">Repeats {t.recurrence}</span>
                    )}
                    {t.overdue && <span className="chip chip-pen">Overdue</span>}
                  </div>
                </div>
                <div className="task-actions">
                  <button
                    type="button" className="icon-btn" title="Delete task" aria-label={`Delete "${t.title}"`}
                    disabled={busy === t.id} onClick={() => deleteTask(t)}
                  >
                    <Icon name="trash" />
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <details className="done-details">
        <summary>Completed ({completed.length})</summary>
        {completed.length === 0 ? (
          <p className="muted small">Nothing completed yet — tick a task above and it will be filed here.</p>
        ) : (
          <ul className="task-list">
            {completed.map((t) => (
              <li key={t.id} className="task-row is-done">
                <button
                  type="button" className="tick" title="Move back to to-do" aria-label={`Restore "${t.title}"`}
                  disabled={busy === t.id} onClick={() => restoreTask(t)}
                >
                  <Icon name="check" size={12} strokeWidth={3} />
                </button>
                <div className="task-main">
                  <span className="task-title">{t.title}</span>
                  <div className="task-meta">
                    {t.completed_at && (
                      <span className="due">
                        <Icon name="check" size={14} /> Done {keyToLabel(tzDateKey(t.completed_at, tz), { weekday: 'short' })} · {clockTime(t.completed_at, tz)}
                      </span>
                    )}
                    {t.recurrence !== 'none' && <span className="chip chip-rule">Repeats {t.recurrence}</span>}
                  </div>
                </div>
                <div className="task-actions">
                  <button
                    type="button" className="icon-btn" title="Delete task" aria-label={`Delete "${t.title}"`}
                    disabled={busy === t.id} onClick={() => deleteTask(t)}
                  >
                    <Icon name="trash" />
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </details>
    </>
  );
}
