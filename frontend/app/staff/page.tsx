'use client';

import Link from 'next/link';
import {
  ArrowRight,
  BookOpen,
  ClipboardCheck,
  FileUp,
  LibraryBig,
  MessagesSquare,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import StaffFrame from '@/components/staff/StaffFrame';
import { useOverview } from '@/components/staff/StaffAccessGate';

const queues = [
  {
    key: 'documents',
    count: 'documents_pending',
    label: 'Awaiting staff action',
    title: 'Document intake',
    path: '/staff/documents',
    icon: FileUp,
    text: 'Verify missing unit mappings and review private student submissions.',
  },
  {
    key: 'external_authorization',
    count: 'external_authorization_pending',
    label: 'Documents awaiting vendor rights review',
    title: 'External AI rights',
    path: '/staff/external-authorizations',
    icon: ShieldCheck,
    text: 'Authorize or revoke external processing for approved documents without opening generation jobs.',
  },
  {
    key: 'questions',
    count: 'published',
    label: 'Published',
    title: 'Question bank',
    path: '/staff/questions',
    icon: BookOpen,
    text: 'Browse approved questions by unit, programme or topic.',
  },
  {
    key: 'exams',
    count: 'published_exams',
    label: 'Published exams',
    title: 'Create exam',
    path: '/staff/exams',
    icon: ClipboardCheck,
    text: 'Choose questions, set the timer and publish a timed exam.',
  },
  {
    key: 'marking',
    count: 'marking_pending',
    label: 'Answers pending',
    title: 'Written answers',
    path: '/review',
    icon: ClipboardCheck,
    text: 'Mark submitted exam answers and send feedback.',
  },
  {
    key: 'sources',
    count: 'sources_pending',
    label: 'Excerpts pending',
    title: 'Source library',
    path: '/staff/sources',
    icon: LibraryBig,
    text: 'Manage reference material for tutor explanations.',
  },
  {
    key: 'tutor',
    count: 'tutor_drafts',
    label: 'Drafts',
    title: 'Tutor explanations',
    path: '/staff/tutor',
    icon: Sparkles,
    text: 'Review explanations students can see after marking.',
  },
  {
    key: 'followups',
    count: 'followups_pending',
    label: 'Replies pending',
    title: 'Student follow-ups',
    path: '/staff/followups',
    icon: MessagesSquare,
    text: 'Review replies to questions about marked answers.',
  },
] as const;

const earlier = [
  ['past_papers', 'Past papers', 'past-papers'],
  ['generate', 'Generation history', 'generate'],
  ['contributions', 'Pasted notes', 'contributions'],
];

export default function StaffHome() {
  const { permissions, counts, tools, archive } = useOverview();
  const active = queues.filter(
    (q) =>
      permissions[q.key] &&
      (q.key !== 'tutor' || tools.tutor_enabled) &&
      (q.key !== 'followups' || tools.followups_enabled),
  );
  const history = earlier.filter(([key]) => archive[key]);
  const pending = counts.questions_pending ?? 0;
  return (
    <StaffFrame title="Staff overview" description="Review submissions and manage practice material.">
      {permissions.review_questions && (
        <section className="hero">
          <div>
            <h2>
              {pending
                ? pending + (pending === 1 ? ' question awaits action' : ' questions await action')
                : 'Review queue is clear'}
            </h2>
            <p>
              Review candidates from approved uploads. Some require a separate publisher to import
              them into the question bank.
            </p>
            <Link href="/staff/review-questions" className="button white">
              Review & publish questions <ArrowRight size={16} />
            </Link>
          </div>
          <ClipboardCheck size={72} strokeWidth={1.4} aria-hidden="true" />
        </section>
      )}
      {!permissions.review_questions && !active.length && (
        <div className="empty">
          No active queues are assigned to this account. Upload reviews require the question reviewer
          permission.
          <p>
            <Link href="/dashboard" className="text-link">
              Student dashboard
            </Link>
          </p>
        </div>
      )}
      {!!active.length && (
        <div className="workspace-grid">
          {active.map(({ key, title, path, text, count, label, icon: Icon }) => (
            <Link key={key} className="card workspace-tile" href={path}>
              <div className="row between">
                <Icon size={21} color="var(--primary)" />
                {counts[count] !== undefined && (
                  <span className="badge">
                    {counts[count]} · {label}
                  </span>
                )}
              </div>
              <h2>{title}</h2>
              <p className="muted">{text}</p>
              <span className="text-link">
                Open <ArrowRight size={15} />
              </span>
            </Link>
          ))}
        </div>
      )}
      {!!history.length && (
        <details className="card archive">
          <summary>Archived workflows</summary>
          <p>Earlier past-paper, generation and pasted-note workflows remain available for reference.</p>
          <div className="row wrap">
            {history.map(([key, title, path]) => (
              <Link className="button ghost" key={key} href={'/staff/' + path + '?archive=1'}>
                {title}
              </Link>
            ))}
          </div>
        </details>
      )}
    </StaffFrame>
  );
}
