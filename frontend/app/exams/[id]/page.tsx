'use client';
import { useParams, useRouter } from 'next/navigation';
import { useState } from 'react';
import Link from 'next/link';
import { Clock3, ShieldCheck } from 'lucide-react';
import { Shell, Heading, Notice } from '@/components/Shell';
import { RequestError, useRequest } from '@/components/RequestState';
import { clientRequest, route } from '@/lib/client';
import { isDemo } from '@/lib/preview';
import { demoExam } from '@/lib/demo';
import type { Exam, Attempt } from '@/lib/types';
export default function ExamDetail() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { data, error, loading, retry } = useRequest<Exam>(
    route.exam(id),
    isDemo ? demoExam : undefined,
  );
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  async function begin() {
    if (isDemo) {
      router.push('/attempts/demo-attempt');
      return;
    }
    setBusy(true);
    try {
      const a = await clientRequest<Attempt>(route.begin(id), { method: 'POST' });
      router.push(`/attempts/${a.id}`);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : 'Could not start exam');
      setBusy(false);
    }
  }
  return (
    <Shell section="exams">
      <Heading
        eyebrow="BEFORE YOU START"
        title={data?.title ?? 'Exam details'}
        subtitle="Check the examination instructions before you begin."
      />
      <Link href="/exams" className="muted tiny">
        ← Back to exams
      </Link>
      {loading ? (
        <div role="status" className="skeleton">
          Loading exam…
        </div>
      ) : !data ? (
        <RequestError message={error ?? 'This exam is unavailable.'} retry={retry} />
      ) : (
        <section className="card" style={{ maxWidth: 820, marginTop: 24 }}>
          <span className="badge">Independent practice exam</span>
          <h2>{data?.title}</h2>
          <p className="muted">{data?.instructions}</p>
          <div className="row wrap" style={{ margin: '26px 0' }}>
            <span className="badge">
              <Clock3 size={14} /> {Math.round((data?.duration_seconds ?? 0) / 60)} minutes
            </span>
            <span className="badge">
              <ShieldCheck size={14} /> Autosave on each answer
            </span>
          </div>
          <Notice>
            The timer starts when you begin. A marker checks written answers before you receive your
            final percentage.
          </Notice>
          {isDemo && (
            <Notice>
              Preview mode — interactions are local only and do not submit or save to a backend.
            </Notice>
          )}
          <RequestError message={error ?? actionError} />
          <button disabled={busy || !data} onClick={begin} className="button">
            {busy ? 'Starting…' : 'Start examination'}
          </button>
        </section>
      )}
    </Shell>
  );
}
