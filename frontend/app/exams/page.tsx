'use client';

import Link from 'next/link';
import { useState } from 'react';
import { ArrowRight, Clock3 } from 'lucide-react';
import { Shell, Heading, Notice } from '@/components/Shell';
import { RequestError, useRequest } from '@/components/RequestState';
import { useStudent } from '@/components/StudentSession';
import { route } from '@/lib/client';
import { isDemo } from '@/lib/preview';
import { demoExam } from '@/lib/demo';
import type { Exam, Paged } from '@/lib/types';

export default function Exams() {
  const [search, setSearch] = useState('');
  const user = useStudent();
  const [page, setPage] = useState(1);
  const { data, error, loading, retry } = useRequest<Paged<Exam>>(
    page === 1 ? route.exams : route.exams + "?page=" + page,
    isDemo ? { count: 1, next: null, previous: null, results: [demoExam] } : undefined,
  );
  const list =
    data?.results.filter((exam) => exam.title.toLowerCase().includes(search.trim().toLowerCase())) ??
    [];
  return (
    <Shell section="exams">
      <Heading
        eyebrow="PRACTICE LIBRARY"
        title="Browse exams"
        subtitle="Choose a published practice exam and review the instructions before starting."
      />
      {isDemo && <Notice>Preview exams are illustrative and cannot be submitted.</Notice>}
      <RequestError message={error} retry={retry} />
      {loading && (
        <div className="skeleton" role="status">
          Loading exams…
        </div>
      )}
      {data && !data.results.length && (
        <section className="empty">
          <h2>No practice exams published yet</h2>
          <p>
            Questions approved from uploads go into the question bank. A practice exam appears here once
            it has been assembled and published.
          </p>
          {user?.features.uploads && (
            <Link href="/contribute/documents" className="button">
              Share study material
            </Link>
          )}
        </section>
      )}
      {!!data?.results.length && (
        <>
          <input
            type="search"
            className="searchbox"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={data.next || data.previous ? "Search titles on this page" : "Search exam titles"}
            aria-label="Search exams"
          />
          <div className="section-heading">
            <h2>Available practice exams</h2>
            <span className="muted tiny">
              {list.length} of {data.count}
            </span>
          </div>
          {!list.length && (
            <div className="empty">
              No matching exams.{' '}
              <button className="button ghost" onClick={() => setSearch('')}>
                Clear search
              </button>
            </div>
          )}
          {(data.previous || data.next) && (
            <nav className="row wrap" aria-label="Exam pages">
              <button className="button secondary" disabled={!data.previous}
                onClick={() => { setSearch(''); setPage(page - 1); }}>Previous page</button>
              <span>Page {page}</span>
              <button className="button secondary" disabled={!data.next}
                onClick={() => { setSearch(''); setPage(page + 1); }}>Next page</button>
            </nav>
          )}
          {list.map((exam) => (
            <article className="card exam-card" key={exam.id}>
              <div>
                <span className="badge">Practice CAT</span>
                <h3>{exam.title}</h3>
                <p>
                  <Clock3 size={15} /> {Math.ceil(exam.duration_seconds / 60)} minutes
                </p>
                <p className="tiny">{exam.instructions}</p>
              </div>
              <Link href={'/exams/' + exam.id} className="button">
                View exam <ArrowRight size={16} />
              </Link>
            </article>
          ))}
        </>
      )}
    </Shell>
  );
}
