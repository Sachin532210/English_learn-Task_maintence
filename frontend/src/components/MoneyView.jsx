import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { Icon, categoryColor, compactMoney, keyToLabel, ledgerDayLabel, money } from '../format';

const PERIODS = [
  { key: 'today', label: 'Today' },
  { key: 'week', label: 'This week' },
  { key: 'month', label: 'This month' },
  { key: 'last_week', label: 'Last week' },
  { key: 'last_month', label: 'Last month' },
  { key: 'all', label: 'All time' },
];

function SpendBars({ series, symbol }) {
  const W = 720;
  const H = 230;
  const padL = 50;
  const padR = 14;
  const padT = 26;
  const padB = 38;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const baseY = padT + plotH;
  const n = series.length;
  const max = Math.max(1, ...series.map((d) => d.total_paise));
  const peakIndex = series.reduce((best, d, i) => (d.total_paise > series[best].total_paise ? i : best), 0);
  const slot = plotW / Math.max(n, 1);
  const barW = Math.max(5, Math.min(40, slot * 0.56));
  const labelEvery = n <= 10 ? 1 : Math.ceil(n / 8);
  const showValues = n <= 10;

  return (
    <div className="chart-wrap">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Daily spending bar chart">
        {[0, 0.5, 1].map((f) => {
          const gy = baseY - f * plotH;
          return (
            <g key={f}>
              <line x1={padL} x2={W - padR} y1={gy} y2={gy} stroke={f === 0 ? '#D9E3F2' : '#E9EEF7'} strokeWidth="1.5" />
              <text x={padL - 9} y={gy + 4} textAnchor="end" fontSize="11" fontWeight="600" fill="#8B96AB">
                {compactMoney(Math.round(max * f), symbol)}
              </text>
            </g>
          );
        })}
        {series.map((d, i) => {
          const cx = padL + slot * i + slot / 2;
          const h = d.total_paise > 0 ? Math.max(4, (d.total_paise / max) * plotH) : 3;
          const isPeak = i === peakIndex && d.total_paise > 0;
          const showLabel = i % labelEvery === 0 || i === n - 1;
          return (
            <g key={d.date}>
              <rect
                x={cx - barW / 2} y={baseY - h} width={barW} height={h} rx={Math.min(6, barW / 2)}
                fill={d.total_paise > 0 ? (isPeak ? '#159A55' : '#8FA3C4') : '#E3E8F1'}
              >
                <title>{`${keyToLabel(d.date, { weekday: 'short' })}: ${money(d.total_paise, symbol)}`}</title>
              </rect>
              {showValues && d.total_paise > 0 && (
                <text x={cx} y={baseY - h - 7} textAnchor="middle" fontSize="11" fontWeight="700" fill="#33425F">
                  {compactMoney(d.total_paise, symbol)}
                </text>
              )}
              {showLabel && (
                <text x={cx} y={baseY + 20} textAnchor="middle" fontSize="11.5" fontWeight="600" fill="#5F6D87">
                  {n <= 7 ? (d.weekday || d.label) : d.label}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export default function MoneyView({ appState, profile, toast }) {
  const currency = appState.currency_symbol;
  const tz = profile.timezone;
  const today = appState.today;

  const [period, setPeriod] = useState('month');
  const [category, setCategory] = useState('');
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busyId, setBusyId] = useState(null);

  const [amount, setAmount] = useState('');
  const [cat, setCat] = useState('Food');
  const [note, setNote] = useState('');
  const [date, setDate] = useState(today);
  const [formError, setFormError] = useState('');
  const [saving, setSaving] = useState(false);

  const reqRef = useRef(0);

  const load = useCallback(async () => {
    const reqId = ++reqRef.current;
    const params = new URLSearchParams({ period });
    if (category) params.set('category', category);
    try {
      const res = await api(`/api/expenses?${params.toString()}`);
      if (reqRef.current !== reqId) return;
      setData(res);
      setError(null);
    } catch (e) {
      if (reqRef.current !== reqId) return;
      if (e.status !== 401) setError(e.message);
    }
  }, [period, category]);

  useEffect(() => {
    load();
  }, [load]);

  const addExpense = async (e) => {
    e.preventDefault();
    const value = Number(amount);
    if (!amount.trim() || !Number.isFinite(value) || value <= 0) {
      setFormError('Enter an amount greater than zero.');
      return;
    }
    setFormError('');
    setSaving(true);
    try {
      const res = await api('/api/expenses', {
        method: 'POST',
        body: {
          amount: Math.round(value * 100) / 100,
          category: cat,
          note: note.trim(),
          spent_on: date || today,
        },
      });
      toast(`Added ${money(res.expense.amount_paise, currency)} to ${res.expense.category}`, 'leaf');
      setAmount('');
      setNote('');
      await load();
    } catch (err) {
      if (err.status !== 401) setFormError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const deleteExpense = async (exp) => {
    if (!window.confirm(`Delete ${money(exp.amount_paise, currency)} — ${exp.note || exp.category}?`)) return;
    setBusyId(exp.id);
    try {
      await api(`/api/expenses/${exp.id}`, { method: 'DELETE' });
      toast('Expense deleted');
      await load();
    } catch (e) {
      if (e.status !== 401) toast(e.message, 'pen');
    } finally {
      setBusyId(null);
    }
  };

  if (error && !data) {
    return (
      <div className="empty" role="alert">
        <h4>Couldn&rsquo;t load your money page</h4>
        <p>{error}</p>
        <button type="button" className="btn btn-ghost btn-sm" onClick={load}>
          <Icon name="refresh" size={15} /> Try again
        </button>
      </div>
    );
  }
  if (!data) {
    return <div className="loading" role="status">Counting your rupees…</div>;
  }

  const overview = data.overview || {};
  const categories = data.categories || [];
  const series = data.series || [];
  const items = data.items || [];
  const allCategories = data.all_categories || appState.expense_categories || [];

  const groups = [];
  const byDate = new Map();
  items.forEach((e) => {
    if (!byDate.has(e.spent_on)) {
      const g = { date: e.spent_on, items: [], total: 0 };
      byDate.set(e.spent_on, g);
      groups.push(g);
    }
    const g = byDate.get(e.spent_on);
    g.items.push(e);
    g.total += e.amount_paise;
  });

  const rangeText = data.start === data.end
    ? keyToLabel(data.start, { weekday: 'short' })
    : `${keyToLabel(data.start)} – ${keyToLabel(data.end, { year: data.start.slice(0, 4) !== data.end.slice(0, 4) })}`;

  const seriesHasSpend = series.some((d) => d.total_paise > 0);

  return (
    <>
      <header className="view-head">
        <div>
          <h1 className="view-title">Money</h1>
          <p className="view-sub">
            Every rupee you tell SAISH about — &ldquo;I spent ₹200 on food today&rdquo; — lands here, sorted,
            totalled and easy to scan.
          </p>
        </div>
      </header>

      <div className="money-top">
        <div className="money-total">
          <div className="amount">{money(data.total_paise, currency)}</div>
          <div className="caption">
            {data.title}
            {data.category_filter ? ` · ${data.category_filter}` : ''} · {rangeText} · {data.count} {data.count === 1 ? 'expense' : 'expenses'}
          </div>
        </div>
        <div className="money-mini">
          <div><span className="mm-label">Today</span><span className="mm-val">{money(overview.today || 0, currency)}</span></div>
          <div><span className="mm-label">This week</span><span className="mm-val">{money(overview.week || 0, currency)}</span></div>
          <div><span className="mm-label">This month</span><span className="mm-val">{money(overview.month || 0, currency)}</span></div>
          <div><span className="mm-label">All time</span><span className="mm-val">{money(overview.all_time || 0, currency)}</span></div>
        </div>
      </div>

      <div className="money-controls">
        <div className="period-tabs" role="group" aria-label="Period">
          {PERIODS.map((p) => (
            <button key={p.key} type="button" aria-pressed={period === p.key} onClick={() => setPeriod(p.key)}>
              {p.label}
            </button>
          ))}
        </div>
        <div className="toolbar">
          <label className="sr-only" htmlFor="money-cat-filter">Filter by category</label>
          <select
            id="money-cat-filter" className="select select-sm" value={category}
            onChange={(e) => setCategory(e.target.value)}
          >
            <option value="">All categories</option>
            {allCategories.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
          {category && (
            <button type="button" className="link-btn" onClick={() => setCategory('')}>Clear filter</button>
          )}
        </div>
      </div>

      <div className="money-grid">
        <section className="panel" aria-label="Daily spending">
          <div className="section-head">
            <h2 className="section-title">Day by day</h2>
            <span className="section-note">Last {series.length} day{series.length === 1 ? '' : 's'} up to {keyToLabel(data.end)}</span>
          </div>
          {seriesHasSpend ? (
            <SpendBars series={series} symbol={currency} />
          ) : (
            <div className="chart-empty">No spending recorded in this period yet. Log one above or tell SAISH on WhatsApp.</div>
          )}
        </section>

        <section className="panel" aria-label="Spending by category">
          <div className="section-head">
            <h2 className="section-title">Where it went</h2>
            <span className="section-note">Share of {data.title.toLowerCase()}</span>
          </div>
          {categories.length === 0 ? (
            <div className="empty">
              <h4>No categories yet</h4>
              <p>Once you log an expense for this period, the split shows up here.</p>
            </div>
          ) : (
            <div className="cat-bars">
              {categories.map((c) => {
                const color = categoryColor(c.category);
                return (
                  <div className="cat-row" key={c.category}>
                    <span className="cat-dot-lg" style={{ background: color }} aria-hidden="true" />
                    <span className="cat-name">{c.category}</span>
                    <span className="cat-amt">
                      {money(c.total_paise, currency)}
                      <span className="cat-share">{c.share}%</span>
                    </span>
                    <div className="cat-bar-track" aria-hidden="true">
                      <div className="cat-bar-fill" style={{ width: `${Math.max(c.share, 2)}%`, background: color }} />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      </div>

      <section aria-label="Expense ledger">
        <div className="section-head">
          <h2 className="section-title">Expenses</h2>
          <span className="section-note">
            {items.length} shown{items.length >= 300 ? ' (latest 300)' : ''}
            {data.category_filter ? ` · filtered by ${data.category_filter}` : ''}
          </span>
        </div>

        <details className="add-expense">
          <summary>Add an expense</summary>
          <form className="expense-form" onSubmit={addExpense}>
            <label className="field">
              <span>Amount ({currency})</span>
              <input
                className="input" type="number" inputMode="decimal" step="0.01" min="0.01" placeholder="0"
                value={amount} onChange={(e) => setAmount(e.target.value)}
              />
            </label>
            <label className="field">
              <span>Category</span>
              <select className="select" value={cat} onChange={(e) => setCat(e.target.value)}>
                {allCategories.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </label>
            <label className="field">
              <span>Note</span>
              <input
                className="input" type="text" placeholder="e.g. Lunch with the team" maxLength={200}
                value={note} onChange={(e) => setNote(e.target.value)}
              />
            </label>
            <label className="field">
              <span>Date</span>
              <input
                className="input" type="date" value={date} max={today}
                onChange={(e) => setDate(e.target.value)}
              />
            </label>
            <button type="submit" className="btn btn-leaf" disabled={saving}>
              <Icon name="plus" size={17} /> {saving ? 'Saving…' : 'Save'}
            </button>
            {formError && <p className="form-error" role="alert" style={{ gridColumn: '1 / -1', marginTop: 0 }}>{formError}</p>}
          </form>
        </details>

        {groups.length === 0 ? (
          <div className="empty" style={{ marginTop: 14 }}>
            <h4>No expenses here</h4>
            <p>
              {category || period !== 'all'
                ? 'Try another period or category, or add one above.'
                : 'Add one above, or just tell SAISH on WhatsApp: “I spent ₹200 on food today”.'}
            </p>
          </div>
        ) : (
          <div style={{ marginTop: 10 }}>
            {groups.map((g) => (
              <div className="ledger-group" key={g.date}>
                <div className="ledger-date">
                  <span className="ld-day">{ledgerDayLabel(g.date, tz)}</span>
                  <span className="ld-total">{g.items.length} {g.items.length === 1 ? 'expense' : 'expenses'} · {money(g.total, currency)}</span>
                </div>
                {g.items.map((e) => (
                  <div className="expense-row" key={e.id}>
                    <span className="cat-color" style={{ background: categoryColor(e.category), width: 11, height: 11 }} aria-hidden="true" />
                    <div className="ex-main">
                      <span className="ex-note">{e.note || e.category}</span>
                      <span className="ex-cat">
                        <span className="cat-color" style={{ background: categoryColor(e.category), width: 8, height: 8 }} aria-hidden="true" />
                        {e.category}
                        {e.note ? '' : ' · no note'}
                      </span>
                    </div>
                    <span className="ex-amt">{money(e.amount_paise, currency)}</span>
                    <button
                      type="button" className="icon-btn" title="Delete expense" aria-label={`Delete ${money(e.amount_paise, currency)} expense`}
                      disabled={busyId === e.id} onClick={() => deleteExpense(e)}
                    >
                      <Icon name="trash" />
                    </button>
                  </div>
                ))}
              </div>
            ))}
          </div>
        )}
      </section>
    </>
  );
}
