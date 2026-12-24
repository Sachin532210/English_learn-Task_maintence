import { useCallback, useEffect, useState } from 'react';
import { WaText, keyToLabel } from '../format';

function Metric({ label, value }) {
  const pct = Math.max(0, Math.min(100, Math.round(Number(value) || 0)));
  return (
    <div className="rep-metric">
      <div className="rep-metric-top">
        <span>{label}</span>
        <strong>{pct}%</strong>
      </div>
      <div className="rep-track" aria-hidden="true">
        <div className="rep-fill" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

/**
 * Speaking report saved with a completed lesson (Plan.report).
 * Shared by the Today view (today's lesson) and Progress (latest report).
 */
export default function ReportCard({ report, showTopic = true }) {
  if (!report) return null;
  const score = Math.round(Number(report.score) || 0);
  const corrections = report.corrections || [];
  const strengths = report.strengths || [];
  const focus = report.focus || [];
  const nextSteps = report.next_steps || [];
  const when = report.date ? keyToLabel(report.date) : '';

  return (
    <article className="report-card" aria-label={`Speaking report${report.topic ? ` — ${report.topic}` : ''}`}>
      <header className="rep-head">
        <div className="rep-head-main">
          <div className="rep-kicker">🗣️ Speaking report{when ? ` · ${when}` : ''}</div>
          {showTopic && report.topic && <h3 className="rep-topic">{report.topic}</h3>}
          <p className="rep-meta">
            {report.items_done ?? 0} of {report.items_total ?? 0} questions answered · {report.words_spoken ?? 0} words used
          </p>
        </div>
        <div className="rep-score" title="Overall lesson score">
          <span className="rep-score-num">{score}</span>
          <span className="rep-score-of">% score</span>
        </div>
      </header>

      <div className="rep-metrics">
        <Metric label="Fluency" value={report.fluency} />
        <Metric label="Grammar" value={report.grammar} />
        <Metric label="Vocabulary" value={report.vocabulary} />
      </div>

      {(strengths.length > 0 || focus.length > 0) && (
        <div className="rep-grid">
          {strengths.length > 0 && (
            <div className="rep-block">
              <h4>✅ What went well</h4>
              <ul>
                {strengths.map((s, i) => <li key={i}>{s}</li>)}
              </ul>
            </div>
          )}
          {focus.length > 0 && (
            <div className="rep-block">
              <h4>🎯 Focus next</h4>
              <ul>
                {focus.map((s, i) => <li key={i}>{s}</li>)}
              </ul>
            </div>
          )}
        </div>
      )}

      {corrections.length > 0 && (
        <div className="rep-block rep-corrections">
          <h4>✏️ Corrections</h4>
          <ul>
            {corrections.map((c, i) => (
              <li key={i}>
                <span className="rep-orig">{c.original}</span>
                <span className="rep-arrow" aria-hidden="true"> → </span>
                <span className="rep-corr">{c.corrected}</span>
                {c.explanation && <span className="rep-exp">{c.explanation}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}

      {nextSteps.length > 0 && (
        <div className="rep-block rep-next">
          <h4>👉 Next steps</h4>
          <ul>
            {nextSteps.map((s, i) => (
              <li key={i}><WaText text={s} /></li>
            ))}
          </ul>
        </div>
      )}
    </article>
  );
}
