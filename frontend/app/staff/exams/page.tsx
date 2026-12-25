'use client';

import Link from 'next/link';
import { useState } from 'react';
import { ArrowDown, ArrowUp, Plus, Trash2 } from 'lucide-react';
import StaffFrame from '@/components/staff/StaffFrame';
import { RequestError, useRequest } from '@/components/RequestState';
import { ClientError } from '@/lib/client';
import { staffPost, staffUrl } from '@/lib/staff-workspace';
import styles from './builder.module.css';

type Unit = { id: string; title: string };
type Item = { id: string; prompt: string; kind: string; marks: string; topic: string; options: string[] };

export default function ExamBuilder() {
  const units = useRequest<Unit[]>(staffUrl + '/exams/units/');
  const [unit, setUnit] = useState('');
  const [title, setTitle] = useState('');
  const [minutes, setMinutes] = useState('45');
  const [instructions, setInstructions] = useState('');
  const [release, setRelease] = useState(false);
  const [search, setSearch] = useState('');
  const [items, setItems] = useState<Item[]>([]);
  const [preview, setPreview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [uncertain, setUncertain] = useState(false);
  const [published, setPublished] = useState<Unit | null>(null);
  const bank = useRequest<Item[]>(unit ? staffUrl + '/exams/units/' + unit + '/' : null);
  const available = (bank.data ?? []).filter(q =>
    !items.some(item => item.id === q.id) &&
    (q.prompt + ' ' + q.topic).toLowerCase().includes(search.toLowerCase().trim())
  );
  const total = items.reduce((sum, q) => sum + Math.round(Number(q.marks) * 100), 0) / 100;
  const unitName = units.data?.find(row => row.id === unit)?.title;

  function move(index: number, step: number) {
    const order = [...items];
    const [question] = order.splice(index, 1);
    order.splice(index + step, 0, question);
    setItems(order);
  }

  function changeUnit(next: string) {
    if (items.length && !window.confirm('Changing units removes your selected questions. Continue?')) return;
    setUnit(next);
    setItems([]);
    setSearch('');
  }

  async function publish() {
    if (busy || uncertain || !preview) return;
    setBusy(true);
    setError('');
    try {
      setPublished(await staffPost<Unit>('/exams/publish/', {
        title: title.trim(), unit_id: unit, duration_minutes: Number(minutes),
        instructions: instructions.trim(), show_explanations_after_submit: release,
        revision_ids: items.map(item => item.id),
      }));
    } catch (cause) {
      if (cause instanceof ClientError && cause.status < 500) {
        setError(cause.message);
      } else {
        setUncertain(true);
        setError('Publication could not be confirmed. Check the exam catalogue before creating another exam.');
      }
    } finally {
      setBusy(false);
    }
  }

  return <StaffFrame title={published ? 'Exam published' : preview ? 'Review exam' : 'Create exam'}
    description={published ? 'Students can now start this timed exam.' : preview
      ? 'Check the order and settings. Publishing makes this version permanent.'
      : 'Build a timed exam from reviewed questions. Your draft stays on this page until you publish.'}>
    {published ? <section className="card">
      <h2>{published.title}</h2>
      <p>{unitName} · {minutes} minutes · {total} marks</p>
      <Link className="button" href={'/exams/' + published.id}>View published exam</Link>
    </section> : <div className={styles.builder}>
      {preview ? <section className="card">
        <h2>{title}</h2>
        <p>{unitName} · {minutes} minutes · {release ? 'Release explanations after final grading' : 'Keep answers and explanations hidden'}</p>
        {instructions && <p className={styles.prompt}>{instructions}</p>}
        <p>Students will see this exam in the catalogue immediately. Selected questions will be excluded from new practice sessions.</p>
      </section> : <form id="settings" className={'card ' + styles.settings} onSubmit={event => {
        event.preventDefault();
        if (items.length && title.trim()) { setPreview(true); setError(''); window.scrollTo(0, 0); }
      }}>
        <label>Exam title<input required maxLength={255} value={title} placeholder="e.g. Data Structures CAT 1"
          onChange={e => setTitle(e.target.value)} /></label>
        <label>Unit<select required value={unit} onChange={e => changeUnit(e.target.value)}>
          <option value="">Choose a unit</option>
          {units.data?.map(u => <option key={u.id} value={u.id}>{u.title}</option>)}
        </select></label>
        <label>Duration (minutes)<input type="number" required min={1} max={1440} value={minutes}
          onChange={e => setMinutes(e.target.value)} /></label>
        <label className={styles.full}>Instructions (optional)<textarea rows={2} value={instructions}
          onChange={e => setInstructions(e.target.value)} /></label>
        <label className={styles.full}><input type="checkbox" checked={release} onChange={e => setRelease(e.target.checked)} />
          {' '}Show correct answers and explanations after final grading</label>
        <RequestError message={units.error} retry={units.retry} />
        {units.data?.length === 0 && <p className={styles.full}>No units have published questions yet.</p>}
      </form>}
      <div className={preview ? '' : styles.columns}>
        {!preview && <section className="card">
          <h2>Question bank</h2>
          {!unit ? <p className="muted">Choose a unit to see its questions.</p> : <>
            <label>Search questions or topics<input type="search" value={search} onChange={e => setSearch(e.target.value)} /></label>
            <RequestError message={bank.error} retry={bank.retry} />
            {bank.loading ? <p role="status">Loading questions…</p> : !bank.error && <div className={styles.pool}>
              {!available.length && <p>{search ? 'No more matching questions.' : items.length ? 'All available questions have been added.' : 'No eligible questions in this unit.'}</p>}
              {available.map(q => <article key={q.id} className={styles.item}>
                <Question item={q} />
                <button className="button secondary" aria-label={'Add ' + q.prompt} onClick={() => setItems([...items, q])}>
                  <Plus size={16} aria-hidden /> Add
                </button>
              </article>)}
            </div>}
          </>}
        </section>}
        <section className="card">
          <h2>Exam order</h2>
          <p role="status">{items.length} {items.length === 1 ? 'question' : 'questions'} · {total} {total === 1 ? 'mark' : 'marks'}</p>
          {!items.length && <p className="muted">Add questions from the bank, then arrange them here.</p>}
          {items.map((q, i) => <article key={q.id} className={styles.item}>
            <strong>Question {i + 1}</strong>
            <Question item={q} />
            {!preview && <div className={styles.tools}>
              <button disabled={!i} aria-label={`Move question ${i + 1} up`} onClick={() => move(i, -1)}><ArrowUp size={18}/></button>
              <button disabled={i === items.length - 1} aria-label={`Move question ${i + 1} down`} onClick={() => move(i, 1)}><ArrowDown size={18}/></button>
              <button aria-label={`Remove question ${i + 1}`} onClick={() => setItems(items.filter(row => row.id !== q.id))}><Trash2 size={18}/></button>
            </div>}
          </article>)}
          <RequestError message={error || null} />
          {uncertain ? <Link className="text-link" href="/exams">Check catalogue</Link> : preview ?
            <div className={styles.tools}>
              <button className="button secondary" disabled={busy} onClick={() => { setPreview(false); setError(''); bank.retry(); }}>Edit draft</button>
              <button className="button" disabled={busy} onClick={publish}>{busy ? 'Publishing…' : 'Publish exam'}</button>
            </div> : <button form="settings" className="button" disabled={!items.length || !title.trim()}>Review exam</button>}
        </section>
      </div>
    </div>}
  </StaffFrame>;
}

function Question({ item }: { item: Item }) {
  return <>
    <p className="muted tiny">{item.topic} · {item.kind === 'single_choice' ? 'Multiple choice' : 'Written'} · {Number(item.marks)} {Number(item.marks) === 1 ? 'mark' : 'marks'}</p>
    <p className={styles.prompt}>{item.prompt}</p>
    {!!item.options.length && <ol type="A">{item.options.map((text, i) => <li key={i}>{text}</li>)}</ol>}
  </>;
}
