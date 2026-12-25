import Link from 'next/link';
import { RequestError, useRequest } from '@/components/RequestState';
import { route } from '@/lib/client';
import type { StudentPerformance } from '@/lib/nicat-api-contract';
import type { PracticeCatalogue } from '@/lib/types';
import styles from './performance.module.css';

const modes = ['practice', 'exam'] as const;
const labels = { practice: 'Untimed practice', exam: 'Timed exams' };

export default function Performance() {
  const scores = useRequest<StudentPerformance>(route.performance);
  const data = scores.data;
  // Match the study coach's revision threshold. Keep samples separate by mode.
  const topics = data ? modes.flatMap(mode => data[mode].topics.map(row => ({ ...row, mode })))
    .filter(row => Number(row.percentage) < 75 && row.questions > 0)
    .sort((a, b) => Number(a.percentage) - Number(b.percentage) || b.questions - a.questions) : [];
  const catalogue = useRequest<PracticeCatalogue>(topics.length ? route.practiceCatalogue : null);
  if (scores.loading) return <div className="skeleton" role="status" aria-label="Loading performance" />;
  if (!data) return <RequestError message={scores.error} retry={scores.retry} />;

  const suggestions = topics.map(row => {
    const unit = catalogue.data?.units.find(item => item.id === row.unit_id);
    const pool = unit?.topics.find(item => item.id === row.topic_id);
    return { ...row, available: pool?.count ?? 0, unit: unit?.title };
  }).sort((a, b) => Number(b.available > 0) - Number(a.available > 0)).slice(0, 3);

  return (
    <section aria-label="Performance">
      <div className="section-heading">
        <h2>Performance</h2>
        <Link className="text-link" href="/results">All results →</Link>
      </div>
      {!data.practice.attempts && !data.exam.attempts ? (
        <div className="card">Your first final result will appear here. Pending work won’t affect your scores.</div>
      ) : (
        <>
          <div className={styles.scores}>
            {modes.map(mode => {
              const score = data[mode];
              return (
                <article key={mode} className="card">
                  <div className="row between wrap">
                    <strong>{labels[mode]}</strong>
                    <span className={styles.value}>{score.percentage === null ? '—' : Number(score.percentage) + '%'}</span>
                  </div>
                  <div className={styles.track} aria-hidden="true">
                    <div style={{ width: Number(score.percentage) + '%' }} />
                  </div>
                  <span className="muted tiny">{score.attempts
                    ? `${score.attempts} final ${score.attempts === 1 ? 'result' : 'results'} · ${Number(score.awarded_marks)} of ${Number(score.possible_marks)} marks`
                    : 'No final results yet'}</span>
                </article>
              );
            })}
          </div>
          <div className={styles.review}>
            <h3>Topics to revisit</h3>
            {!topics.length ? <p className="muted">No scored topics below 75% yet.</p> : (
              <>
                <p className="muted tiny">Up to three topics below 75%, with available practice first. Scores include all final results.</p>
                <RequestError message={catalogue.error && 'Could not check practice availability.'} retry={catalogue.retry} />
                {suggestions.map(row => (
                  <div className="topic-row" key={row.mode + row.topic_id}>
                    <div>
                      <strong>{row.topic} · {Number(row.percentage)}%</strong>
                      <div className="muted tiny">
                        {row.unit && row.unit + ' · '}{labels[row.mode]} · {row.questions} scored {row.questions === 1 ? 'question' : 'questions'}
                        {row.questions < 3 && ' · Small sample'}
                      </div>
                    </div>
                    {catalogue.data && (row.available > 0 ? (
                      <Link className="text-link" href={{ pathname: '/practice', query: { unit: row.unit_id, topic: row.topic_id } }}>
                        Practice {row.topic} →
                      </Link>
                    ) : <span className="muted tiny">No practice questions available</span>)}
                  </div>
                ))}
              </>
            )}
          </div>
        </>
      )}
    </section>
  );
}
