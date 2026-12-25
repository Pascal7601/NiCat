'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { Shell, Heading, Notice } from '@/components/Shell';
import { clientRequest } from '@/lib/client';
import { isDemo } from '@/lib/preview';
import { useStudent } from '@/components/StudentSession';
import { useRequest } from '@/components/RequestState';
import { route } from '@/lib/client';
import type { AttemptHistory } from '@/lib/types';

type Recommendation = {
  mode: 'exam' | 'practice';
  topic_id: string;
  topic: string;
  percentage: number;
  questions: number;
  awarded_marks: string;
  possible_marks: string;
  priority: 'revise' | 'maintain';
  approved_sources_available: boolean;
  guidance: string;
};

type ResponseData = {
  attempts_considered: number;
  recommendations: Recommendation[];
};

export default function RevisionPage() {
  const features = useStudent()?.features;
  const enabled = features?.revision ?? false;
  const history = useRequest<AttemptHistory[]>(!enabled && !isDemo ? route.history : null);
  const finalized = history.data?.filter((item) => item.status === 'graded_final') ?? [];
  const [data, setData] = useState<ResponseData | null>(null);
  const [loading, setLoading] = useState(enabled);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!enabled) return;
    let active = true;
    clientRequest<ResponseData>('/api/nicat/study-coach/recommendations/')
      .then((result) => {
        if (active) setData(result);
      })
      .catch(() => {
        if (active) setError('Could not load personalized revision topics.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [enabled]);

  return (
    <Shell section="revision">
      <Heading
        eyebrow="PERSONALIZED REVISION"
        title="Your revision priorities"
        subtitle={
          enabled
            ? 'Practice and timed exam scores are ranked separately by topic.'
            : 'Revisit feedback from completed practice sessions and timed exams.'
        }
      />
      <Link href="/results" className="muted tiny">
        ← Back to Performance
      </Link>
      {isDemo && (
        <Notice>Revision recommendations require your final results.</Notice>
      )}
      {history.error && (
        <p role="alert" className="error">
          {history.error}{' '}
          <button className="button ghost" onClick={history.retry}>
            Retry
          </button>
        </p>
      )}
      {history.data &&
        finalized.map((item) => (
          <Link key={item.id} href={'/results/' + item.id} className="card activity-row">
            <div>
              <strong>{item.exam_title || 'Practice exam'}</strong>
              <p className="muted tiny">{new Date(item.started_at).toLocaleDateString('en-KE')}</p>
            </div>
            <span className="text-link">Review feedback →</span>
          </Link>
        ))}
      {((history.data && !finalized.length) || data?.recommendations.length === 0) && (
        <section className="empty">
          <h2>Your revision list starts with a final result</h2>
          <p>Finish a practice session or exam, or wait for any written answers to be marked.</p>
          <Link className="button" href="/exams">
            Browse exams
          </Link>
        </section>
      )}
      {(loading || history.loading) && (
        <div className="skeleton" aria-label="Loading recommendations" />
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {data && data.recommendations.length > 0 && (
        <>
          <p className="muted tiny">
            Based on up to {data.attempts_considered} of your most recent finalized attempts.
          </p>
          {data.recommendations.map((rec) => (
            <section key={rec.mode + rec.topic_id} className="card" style={{ marginTop: 16 }}>
              <div className="row between wrap">
                <h2>{rec.topic}</h2>
                <span className="badge">
                  {rec.priority === 'revise' ? 'Revision priority' : 'Keep practicing'}
                </span>
              </div>
              <p>
                <strong>{rec.percentage}%</strong> ({rec.awarded_marks} / {rec.possible_marks} marks)
              </p>
              <p className="muted tiny">{rec.mode === 'practice' ? 'Untimed practice' : 'Timed exams'} · {rec.questions} scored {rec.questions === 1 ? 'question' : 'questions'}</p>
              <p>{rec.guidance}</p>
              {features?.tutor && (
                <p className="muted tiny">
                  {rec.approved_sources_available
                    ? 'Approved study excerpts are available for this topic.'
                    : 'No approved Tutor excerpts are currently available for this topic.'}
                </p>
              )}
            </section>
          ))}
          <p className="muted tiny" style={{ marginTop: 20 }}>
            These study suggestions leave your exam marks unchanged.
          </p>
        </>
      )}
    </Shell>
  );
}
