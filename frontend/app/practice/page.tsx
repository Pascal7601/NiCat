'use client';

import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense, useRef, useState, type FormEvent } from 'react';
import { ArrowRight, BookOpen, History, Infinity as Untimed, ListChecks, Minus, Plus, Target } from 'lucide-react';
import { Heading, Shell } from '@/components/Shell';
import { RequestError, useRequest } from '@/components/RequestState';
import { ClientError, clientRequest, route } from '@/lib/client';
import { isDemo } from '@/lib/preview';
import type { AttemptHistory, PracticeCatalogue } from '@/lib/types';
import styles from './practice.module.css';

function questions(n: number) {
  return n === 1 ? '1 question' : `${n} questions`;
}

export default function PracticePage() {
  return <Suspense fallback={<p role="status">Loading practice…</p>}><PracticeSelection /></Suspense>;
}

function PracticeSelection() {
  const params = useSearchParams();
  return <Launcher key={params.toString()} initialUnit={params.get('unit') ?? ''} initialTopic={params.get('topic') ?? ''} />;
}

function Launcher({ initialUnit, initialTopic }: { initialUnit: string; initialTopic: string }) {
  const router = useRouter();
  const catalogue = useRequest<PracticeCatalogue>(isDemo ? null : route.practiceCatalogue);
  const history = useRequest<AttemptHistory[]>(isDemo ? null : route.history);
  const sessions = history.data?.filter((item) => item.mode === 'practice' && item.status === 'in_progress') ?? [];
  const [unitId, setUnitId] = useState(initialUnit);
  const [topicId, setTopicId] = useState(initialTopic);
  const [size, setSize] = useState('10');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const starting = useRef(false);
  const units = catalogue.data?.units ?? [];
  const unit = units.find((item) => item.id === unitId) ?? units[0];
  const topic = unit?.topics.find((item) => item.id === topicId);
  const stale = !!catalogue.data && ((!!unitId && unit?.id !== unitId) || (!!topicId && !topic?.count));
  const available = topic?.count ?? unit?.count ?? 0;
  const limit = Math.min(available, catalogue.data?.max_count ?? 0);
  const count = size === '' ? 0 : Math.min(Number(size), limit);
  const valid = !stale && Number.isInteger(count) && count > 0;

  async function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!unit || !valid || starting.current) return;
    starting.current = true;
    setBusy(true);
    setError('');
    try {
      const result = await clientRequest<{ id: string }>(route.practiceStart, {
        method: 'POST',
        body: JSON.stringify({ unit_id: unit.id, topic_id: topic?.id, count }),
      });
      router.push('/attempts/' + encodeURIComponent(result.id));
    } catch (err) {
      starting.current = false;
      setBusy(false);
      if (err instanceof ClientError && err.status === 409) {
        setError('Availability changed. Check the updated topics and question count before starting again.');
        catalogue.retry();
      } else if (err instanceof ClientError && err.status === 401) {
        router.replace('/login?next=/practice');
      } else {
        setError('Could not confirm the start. Check your saved sessions before trying again.');
        history.retry();
      }
    }
  }

  return (
    <Shell section="practice">
      <Heading eyebrow="QUESTION BANK" title="Practice" subtitle="Choose what to work on and answer at your own pace." />
      <div className={styles.stack}>
        {error && <div className="error" role="alert">{error}</div>}
        <RequestError message={history.error && 'Could not load saved sessions.'} retry={history.retry} />
        {sessions.length > 0 && (
          <section className={styles.resume} aria-label="Saved practice">
            <History aria-hidden="true" size={22} />
            <div>
              <strong>{sessions[0].exam_title ?? 'Unfinished practice'}</strong>
              <p>Started {new Date(sessions[0].started_at).toLocaleDateString('en-GB', { dateStyle: 'medium' })}
                {sessions.length > 1 && <> · <Link className="text-link" href="/results">All attempts</Link></>}
              </p>
            </div>
            <Link className="button secondary" href={`/attempts/${sessions[0].id}`}>Resume practice <ArrowRight size={16} /></Link>
          </section>
        )}
        <RequestError message={catalogue.error} retry={catalogue.retry} />
        {catalogue.loading && <p role="status">Loading available questions…</p>}
        {!catalogue.loading && !catalogue.error && !unit && (
          <section className="card">
            <BookOpen aria-hidden="true" />
            <h2>{isDemo ? 'Practice requires a live account' : 'No practice questions available yet'}</h2>
            <p className="muted">Units appear here when reviewed questions are available for independent practice.</p>
            <Link className="button secondary" href="/exams">Browse exams</Link>
            {!isDemo && <button className="button ghost" onClick={catalogue.retry}>Refresh</button>}
          </section>
        )}
        {stale && unit && (
          <div className="error" role="alert">
            This selection is no longer available. Choose another topic or{' '}
            <button type="button" className="button ghost" onClick={() => {
              setUnitId(''); setTopicId(''); setError('');
            }}>Reset selection</button>
          </div>
        )}
        {unit && (
          <form className={styles.grid} onSubmit={start}>
            <fieldset className={styles.settings} disabled={busy}>
              <legend>New session</legend>
              <label htmlFor="unit">Unit</label>
              <select id="unit" className="field" value={unit.id}
                onChange={(e) => { setUnitId(e.target.value); setTopicId(''); setError(''); }}>
                {units.map((u) => <option key={u.id} value={u.id}>{u.title} ({u.count})</option>)}
              </select>
              <label htmlFor="topic">Topic</label>
              <select id="topic" className="field" value={topic?.id ?? ''}
                onChange={(e) => { setTopicId(e.target.value); setError(''); }}>
                <option value="">All topics ({unit.count})</option>
                {unit.topics.map((t) => <option key={t.id} value={t.id}>{t.title} ({t.count})</option>)}
              </select>
              <label htmlFor="size">Number of questions</label>
              <div className={styles.stepper}>
                <button type="button" aria-label="One fewer question" disabled={count <= 1}
                  onClick={() => setSize(String(count - 1))}><Minus size={18} /></button>
                <input id="size" type="number" inputMode="numeric" min={1} max={limit} required
                  aria-describedby="available" value={size === '' ? '' : count}
                  onChange={(e) => setSize(e.target.value === '' ? '' : String(Math.min(limit, Number(e.target.value))))} />
                <button type="button" aria-label="One more question" disabled={count >= limit}
                  onClick={() => setSize(String(count + 1))}><Plus size={18} /></button>
              </div>
              <p className="muted" id="available" aria-live="polite">
                {questions(available)} available{available > limit && ` · Up to ${limit} per session`}
              </p>
            </fieldset>
            <section className={styles.summary} aria-label="Session summary">
              <div className={styles.kicker}><Target size={19} /> Your session</div>
              <h2>{unit.title}</h2>
              <p>{topic?.title ?? 'All topics'}</p>
              <div className={styles.details}>
                <span><ListChecks size={20} /> {valid ? questions(count) : 'Choose a count'} · Multiple choice</span>
                <span><Untimed size={20} /> Untimed · Save and resume</span>
              </div>
              <button className="button white full" type="submit" disabled={!valid || busy}>
                {busy ? 'Starting…' : 'Start practice'} <ArrowRight size={18} />
              </button>
            </section>
          </form>
        )}
      </div>
    </Shell>
  );
}
