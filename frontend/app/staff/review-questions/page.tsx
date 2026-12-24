'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useOverview } from '@/components/staff/StaffAccessGate';
import StaffFrame from '@/components/staff/StaffFrame';
import { clientRequest } from '@/lib/client';
import styles from '../generate/question-generation.module.css';

type Draft = {
  id: string;
  document: string;
  unit: string;
  provider: string;
  material: string;
  owner: string;
  permission: string;
  rights_basis: string;
  review_version: string;
  topics: { id: string; title: string }[];
  kind: 'mcq' | 'short' | 'essay';
  prompt: string;
  explanation: string;
  evidence_quote: string;
  options: string[];
  correct_index: number | null;
  paper?: { context: string; excerpt: string } | null;
  rubric: { criterion: string; marks: number }[];
  validation_errors: string[];
};
type Inbox = {
  items: Draft[];
  total: number;
  page: number;
  pages: number;
  scanning: number;
  preparing: number;
  recent: { id: string; prompt: string; state: string; job__document__title: string }[];
  failed_uploads: { id: string; title: string; scan_state: string; extraction_state: string }[];
  issues: { id: string; document__title: string; failure_code: string }[];
};
const root = '/api/nicat/question-generation/';

function PaperText({ text, onUse }: { text: string; onUse: (question: string) => void }) {
  const field = useRef<HTMLTextAreaElement>(null);
  const [error, setError] = useState('');
  function copySelection() {
    const area = field.current;
    if (!area) return;
    const selected = area.value.slice(area.selectionStart, area.selectionEnd).trim();
    if (selected.length < 15 || selected.length > 1600) {
      setError('Select the question first, using 15 to 1,600 characters.');
      return;
    }
    setError('');
    onUse(selected);
  }
  return (
    <div>
      <label>
        Select the question in the extracted text
        <textarea readOnly rows={4} value={text} ref={field} />
      </label>
      <button type="button" className="button ghost" onClick={copySelection}>
        Use selected text
      </button>
      {error && (
        <p role="alert" className={styles.error}>
          {error}
        </p>
      )}
    </div>
  );
}

function PublicationCheck({ question, disabled, publish }: {
  question: Draft;
  disabled: boolean;
  publish: (topic: string) => void;
}) {
  const [topic, setTopic] = useState(question.topics.length === 1 ? question.topics[0].id : '');
  const [confirmed, setConfirmed] = useState(false);
  return (
    <div className={styles.form}>
      <label>
        Question topic
        <select
          className="field"
          style={{ minWidth: 0, width: '100%' }}
          value={topic}
          disabled={disabled}
          onChange={(event) => {
            setTopic(event.target.value);
            setConfirmed(false);
          }}
        >
          <option value="" disabled>Choose a topic in {question.unit}</option>
          {question.topics.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
        </select>
      </label>
      <label style={{ display: 'flex', alignItems: 'flex-start', gap: 10 }}>
        <input
          type="checkbox"
          disabled={disabled || !topic}
          checked={confirmed}
          onChange={(event) => setConfirmed(event.target.checked)}
        />
        {question.kind === 'mcq'
          ? 'I checked the options, correct answer, explanation and permission to publish.'
          : 'I checked the marking rubric, explanation and permission to publish.'}
      </label>
      <div>
        <button
          className="button"
          disabled={disabled || !topic || !confirmed}
          onClick={() => publish(topic)}
        >
          {question.paper?.excerpt ? 'Confirm match & publish' : 'Approve & publish'}
        </button>
      </div>
    </div>
  );
}

export default function ReviewQuestions() {
  const { permissions } = useOverview();
  const [queue, setQueue] = useState<Inbox>();
  const [editing, setEditing] = useState<Draft>();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  async function refresh(page = 1) {
    setBusy(true);
    setError('');
    try {
      setQueue(await clientRequest<Inbox>(root + (page === 1 ? 'inbox/' : `inbox/page/${page}/`)));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load the review queue.');
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    void refresh();
  }, []);
  useEffect(() => {
    if (!queue || queue.total || busy || editing || error) return;
    const timer = window.setInterval(() => {
      if (!document.hidden) void refresh();
    }, 20000);
    return () => window.clearInterval(timer);
  }, [queue, busy, editing, error]);

  async function decide(q: Draft, action: 'approve' | 'reject' | 'edit', topic?: string) {
    setBusy(true);
    setError('');
    setMessage('');
    const { prompt, kind, options, correct_index, explanation, rubric, evidence_quote } = q;
    const body =
      action === 'edit'
        ? { prompt, kind, options, correct_index, explanation, rubric, evidence_quote }
        : action === 'approve'
          ? {
              action,
              confirmed_excerpt: q.paper?.excerpt || undefined,
              topic_id: topic,
              review_confirmed: true,
              review_version: q.review_version,
            }
          : { action };
    try {
      await clientRequest(root + 'candidates/' + q.id + (action === 'edit' ? '/edit/' : '/action/'), {
        method: 'POST',
        body: JSON.stringify(body),
      });
      setEditing(undefined);
      setMessage(
        action === 'approve'
          ? 'Published to the question bank.'
          : action === 'reject'
            ? 'Question rejected.'
            : 'Changes saved. Check the updated question before approval.',
      );
      await refresh(queue?.page);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save your decision.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <StaffFrame
      title="Review questions"
      description="Check the question, suggested answer and permission to reuse the material. Approval publishes this question to the bank."
    >
      <div className={styles.stack} style={{ maxWidth: 860 }}>
        <div className={styles.heading}>
          <strong>
            {queue
              ? queue.total + ' awaiting review'
              : error
                ? 'Review queue unavailable'
                : 'Loading questions…'}
          </strong>
          <button className="button ghost" disabled={busy || !!editing} onClick={() => void refresh(queue?.page)}>
            Refresh
          </button>
        </div>
        {error && (
          <p className={styles.error} role="alert">
            {error}
          </p>
        )}
        {message && (
          <p className={styles.success} role="status">
            {message}
          </p>
        )}
        {queue && !!(queue.issues.length || queue.failed_uploads.length) && (
          <details className="card">
            <summary>
              Uploads needing attention ({queue.issues.length + queue.failed_uploads.length})
            </summary>
            {queue.failed_uploads.map((item) => (
              <p key={item.id}>
                <strong>{item.title}</strong> ·{' '}
                {item.extraction_state === 'error'
                  ? 'Could not read the document. Check extraction or OCR before retrying.'
                  : 'Scanner unavailable. The upload worker will retry.'}{' '}
                <span className="tiny">Upload {item.id}</span>
              </p>
            ))}
            {queue.issues.map((issue) => (
              <p key={issue.id}>
                <strong>{issue.document__title}</strong> · {issue.failure_code.replaceAll('_', ' ')} ·{' '}
                <span className="tiny">Job {issue.id}</span>
              </p>
            ))}
          </details>
        )}
        {queue && (queue.scanning > 0 || queue.preparing > 0) && (
          <p className="banner-warning" role="status">
            {queue.scanning} {queue.scanning === 1 ? 'upload' : 'uploads'} being scanned ·{' '}
            {queue.preparing} in AI preparation. Drafts will appear here when ready.
          </p>
        )}
        {queue && queue.pages > 1 && (
          <nav className={styles.heading} aria-label="Review queue">
            <button
              className="button ghost"
              disabled={busy || !!editing || queue.page === 1}
              onClick={() => void refresh(queue.page - 1)}
            >
              Previous
            </button>
            <span aria-live="polite">Page {queue.page} of {queue.pages}</span>
            <button
              className="button ghost"
              disabled={busy || !!editing || queue.page === queue.pages}
              onClick={() => void refresh(queue.page + 1)}
            >
              Next
            </button>
          </nav>
        )}
        {queue?.total === 0 && !queue.scanning && !queue.preparing && (
          <section className="card">
            <h2>No questions waiting for review</h2>
            <p className="muted">
              New drafts from other students appear here after scanning and AI preparation. You cannot
              approve your own uploads.
            </p>
            {permissions.questions && (
              <Link className="text-link" href="/staff/questions">
                Browse the question bank →
              </Link>
            )}
          </section>
        )}
        {queue?.items.map((q) => {
          const draft = editing?.id === q.id ? editing : undefined;
          const mcq = q.kind === 'mcq';
          const excerpt = q.paper?.excerpt;
          const position = excerpt && q.paper ? q.paper.context.indexOf(excerpt) : -1;
          const errors = q.validation_errors.filter(
            (code) =>
              !q.paper || (code !== 'question_not_in_paper' && code !== 'source_quote_not_found'),
          );
          const blocked = errors.length > 0 || (!!q.paper && !excerpt);
          return (
            <article key={q.id} className={'card ' + styles.candidate}>
              <div className={styles.heading}>
                <strong>
                  {q.document} · {q.unit}
                </strong>
                <span className={styles.pill}>{mcq ? 'Multiple choice' : 'Written answer'}</span>
              </div>
              <p className="muted tiny">
                {q.material} · {q.owner} · {q.rights_basis} {q.permission && ' · ' + q.permission}
              </p>
              {errors.length > 0 && (
                <p className={styles.error}>{errors.join(', ').replaceAll('_', ' ')}</p>
              )}
              {q.paper && !q.paper.context && (
                <p className={styles.error}>
                  No matching passage found. Edit the wording using the original paper or reject the
                  draft.
                </p>
              )}
              {q.paper?.context && !draft && (
                <div>
                  <strong>{excerpt ? 'Compare with the paper' : 'Check the extracted text'}</strong>
                  <blockquote style={{ overflowWrap: 'anywhere' }}>
                    {excerpt && position >= 0 ? (
                      <>
                        {q.paper.context.slice(0, position)}
                        <mark>{excerpt}</mark>
                        {q.paper.context.slice(position + excerpt.length)}
                      </>
                    ) : (
                      q.paper.context
                    )}
                  </blockquote>
                  <p className="muted">
                    {excerpt
                      ? 'Confirm only if the highlighted text and the question below mean the same thing.'
                      : 'Choose Edit to use the wording from the paper. Reject the draft if the question is missing.'}
                  </p>
                </div>
              )}
              {draft ? (
                <form
                  className={styles.form}
                  onSubmit={(e) => {
                    e.preventDefault();
                    void decide(draft, 'edit');
                  }}
                >
                  {q.paper?.context && (
                    <PaperText
                      text={q.paper.context}
                      onUse={(question) =>
                        setEditing({
                          ...draft,
                          prompt: question,
                          evidence_quote: question.slice(0, 650),
                        })
                      }
                    />
                  )}
                  <label>
                    Question
                    <textarea
                      required
                      minLength={15}
                      maxLength={1600}
                      value={draft.prompt}
                      onChange={(e) => setEditing({ ...draft, prompt: e.target.value })}
                    />
                  </label>
                  {mcq ? (
                    <>
                      {Array.from({ length: 4 }, (_, i) => (
                        <label key={i}>
                          Option {i + 1}
                          <input
                            required
                            maxLength={350}
                            value={draft.options[i] ?? ''}
                            onChange={(e) => {
                              const options = draft.options.slice(0, 4);
                              options[i] = e.target.value;
                              setEditing({ ...draft, options });
                            }}
                          />
                        </label>
                      ))}
                      <label>
                        Correct option
                        <select
                          required
                          value={draft.correct_index ?? ''}
                          onChange={(e) =>
                            setEditing({ ...draft, correct_index: Number(e.target.value) })
                          }
                        >
                          <option value="" disabled>
                            Select the answer
                          </option>
                          {[0, 1, 2, 3].map((i) => (
                            <option key={i} value={i}>
                              {i + 1}. {draft.options[i]}
                            </option>
                          ))}
                        </select>
                      </label>
                    </>
                  ) : (
                    <>
                      {draft.rubric.map((r, i) => (
                        <div key={i}>
                          <label>
                            Marking point {i + 1}
                            <input
                              required
                              minLength={5}
                              maxLength={300}
                              value={String(r.criterion ?? '')}
                              onChange={(e) =>
                                setEditing({
                                  ...draft,
                                  rubric: draft.rubric.map((x, j) =>
                                    j === i ? { ...x, criterion: e.target.value } : x,
                                  ),
                                })
                              }
                            />
                          </label>
                          <label>
                            Marks
                            <input
                              required
                              type="number"
                              step="0.01"
                              min="0.01"
                              max="20"
                              value={r.marks ?? ''}
                              onChange={(e) =>
                                setEditing({
                                  ...draft,
                                  rubric: draft.rubric.map((x, j) =>
                                    j === i ? { ...x, marks: Number(e.target.value) } : x,
                                  ),
                                })
                              }
                            />
                          </label>
                          <button
                            type="button"
                            className="button ghost"
                            onClick={() =>
                              setEditing({ ...draft, rubric: draft.rubric.filter((_, j) => j !== i) })
                            }
                          >
                            Remove point
                          </button>
                        </div>
                      ))}
                      {draft.rubric.length < 8 && (
                        <button
                          type="button"
                          className="button ghost"
                          onClick={() =>
                            setEditing({
                              ...draft,
                              rubric: [...draft.rubric, { criterion: '', marks: 1 }],
                            })
                          }
                        >
                          Add marking point
                        </button>
                      )}
                    </>
                  )}
                  <label>
                    Suggested solution
                    <textarea
                      required
                      minLength={20}
                      maxLength={4000}
                      value={draft.explanation}
                      onChange={(e) => setEditing({ ...draft, explanation: e.target.value })}
                    />
                  </label>
                  <label>
                    Exact source excerpt
                    <textarea
                      required
                      minLength={15}
                      maxLength={650}
                      value={draft.evidence_quote}
                      onChange={(e) => setEditing({ ...draft, evidence_quote: e.target.value })}
                    />
                  </label>
                  <div className={styles.actions}>
                    <button className="button" disabled={busy}>
                      Save changes
                    </button>
                    <button
                      className="button ghost"
                      type="button"
                      disabled={busy}
                      onClick={() => setEditing(undefined)}
                    >
                      Cancel
                    </button>
                  </div>
                </form>
              ) : (
                <>
                  <h2 style={{ whiteSpace: 'pre-wrap' }}>{q.prompt}</h2>
                  {mcq && (
                    <ol>
                      {q.options.map((option, i) => (
                        <li key={i}>
                          {q.correct_index === i ? (
                            <strong>{option} (suggested answer)</strong>
                          ) : (
                            option
                          )}
                        </li>
                      ))}
                    </ol>
                  )}
                  <p>
                    <strong>AI solution</strong> · {q.explanation}
                  </p>
                  {!mcq && (
                    <ul>
                      {q.rubric.map((r, i) => (
                        <li key={i}>
                          {String(r.criterion)} ({String(r.marks)} marks)
                        </li>
                      ))}
                    </ul>
                  )}
                  {!q.paper && <blockquote>{q.evidence_quote}</blockquote>}
                  {q.provider === 'mock' ? (
                    <p className="muted">Test draft. Only rejection is available.</p>
                  ) : (
                    <PublicationCheck
                      key={q.review_version}
                      question={q}
                      disabled={busy || !!editing || blocked}
                      publish={(topic) => void decide(q, 'approve', topic)}
                    />
                  )}
                  <div className={styles.actions}>
                    <button
                      className="button ghost"
                      disabled={busy || !!editing || q.provider === 'mock'}
                      onClick={() =>
                        setEditing(
                          mcq ? { ...q, rubric: [] } : { ...q, options: [], correct_index: null },
                        )
                      }
                    >
                      Edit
                    </button>
                    <button
                      className="button ghost"
                      disabled={busy || !!editing}
                      onClick={() => void decide(q, 'reject')}
                    >
                      Reject
                    </button>
                  </div>
                </>
              )}
            </article>
          );
        })}
        {!!queue?.recent.length && (
          <section className="card">
            <h2>Your recent decisions</h2>
            {queue.recent.map((item) => (
              <div className="topic-row" key={item.id}>
                <div>
                  <strong>{item.prompt}</strong>
                  <p className="muted tiny">{item.job__document__title}</p>
                </div>
                <span className="badge">{item.state === 'imported' ? 'Published' : 'Rejected'}</span>
              </div>
            ))}
          </section>
        )}
      </div>
    </StaffFrame>
  );
}
