"use client";

import Link from "next/link";
import {
    ArrowRight,
    BookOpen,
    Clock3,
    CheckCircle2,
    ClipboardList,
} from "lucide-react";

import { Shell, Heading, Notice } from "@/components/Shell";
import { RequestError, useRequest } from "@/components/RequestState";

import { route } from "@/lib/client";
import { isDemo } from "@/lib/preview";
import { demoExam, demoHistory } from "@/lib/demo";

import type { Paged, Exam, AttemptHistory } from "@/lib/types";
import { useStudent } from "@/components/StudentSession";
import { historyPath, progress, statusLabel, type DocumentItem } from "@/lib/uploads";

const previewExams: Paged<Exam> = {
    count: 1,
    next: null,
    previous: null,
    results: [demoExam],
};

export default function Dashboard() {
    const exams = useRequest<Paged<Exam>>(
        route.exams,
        isDemo ? previewExams : undefined,
    );

    const history = useRequest<AttemptHistory[]>(
        route.history,
        isDemo ? demoHistory : undefined,
    );

    const features = useStudent()?.features;
    const uploads = useRequest<{ items: DocumentItem[] }>(features?.uploads ? historyPath : null);
    const available = exams.data?.results ?? [];
    const attempts = history.data ?? [];

    const currentAttempt = attempts.find(
        (item) => item.status === "in_progress",
    );

    const resumingPractice = currentAttempt?.mode === "practice";
    const pendingCount = attempts.filter(
        (item) => item.status === "grading_pending",
    ).length;

    const finalizedCount = attempts.filter(
        (item) => item.status === "graded_final",
    ).length;

    const stats = [
        {
            label: "Published exams",
            value:
                exams.loading || exams.error
                    ? "—"
                    : String(exams.data?.count ?? 0),
        },
        {
            label: "Recent attempts",
            value:
                history.loading || history.error
                    ? "—"
                    : String(attempts.length),
        },
        {
            label: "Final results",
            value:
                history.loading || history.error ? "—" : String(finalizedCount),
        },
        {
            label: "Awaiting marking",
            value:
                history.loading || history.error ? "—" : String(pendingCount),
        },
    ];

    return (
        <Shell section="dashboard">
            <Heading
                eyebrow="WELCOME TO NICAT"
                title="Your learning dashboard"
                subtitle="Continue a practice session, explore an exam, or review your progress."
            />

            {isDemo && (
                <Notice>
                    Preview mode — figures are illustrative and do not represent
                    saved results.
                </Notice>
            )}

            <RequestError message={exams.error ?? history.error} retry={() => { exams.retry(); history.retry(); }}/>

            <section className="hero">
                <div>
                    <h2>
                        {currentAttempt
                            ? resumingPractice ? "Continue your practice session." : "You have an unfinished examination."
                            : "Choose how to study"}
                    </h2>

                    <p>
                        {currentAttempt
                            ? "Return to your saved attempt before starting another session."
                            : "Practice at your own pace with feedback, or take a timed exam and review your results in Performance."}
                    </p>

                    <Link
                        className="button white"
                        href={
                            currentAttempt
                                ? `/attempts/${currentAttempt.id}`
                                : isDemo ? "/exams" : "/practice"
                        }
                    >
                        {currentAttempt
                            ? resumingPractice ? "Resume practice" : "Resume examination"
                            : isDemo ? "Browse exams" : "Start practice"}

                        <ArrowRight size={17} aria-hidden="true" />
                    </Link>
                    {!isDemo && !currentAttempt && (
                        <Link className="button white" style={{ margin: "8px 0 0 8px" }} href="/exams">
                            Browse timed exams
                        </Link>
                    )}
                </div>

                <BookOpen size={76} strokeWidth={1.2} aria-hidden="true" />
            </section>

            {features?.uploads && <section className="card dashboard-uploads">
                <div className="row between wrap">
                    <h2>Contribute study material</h2>
                    <Link className="button" href="/contribute/documents">Upload or paste text <ArrowRight size={16}/></Link>
                </div>
                <RequestError message={uploads.error} retry={uploads.retry}/>
                {uploads.loading && <p role="status">Loading submissions…</p>}
                {uploads.data && !uploads.data.items.length && <p className="muted">
                    Choose your programme and unit, then share notes or a past paper with permission. AI prepares the questions and one reviewer checks them.
                </p>}
                {uploads.data?.items.slice(0,3).map(item =>
                    <div key={item.id} className="topic-row">
                        <div><strong>{item.title}</strong><p className="muted tiny">{item.unit_title} · {statusLabel(item)}</p></div>
                        {item.question_counts && <span className="tiny">{progress(item)}</span>}
                    </div>)}
                {!!uploads.data?.items.length && <Link className="text-link" href="/contribute/documents#submissions">
                    Track all submissions →
                </Link>}
            </section>}

            <section className="stat-grid" aria-label="Study summary">
                {stats.map((item) => (
                    <article className="card stat" key={item.label}>
                        <div className="label">{item.label}</div>

                        <div
                            className="value"
                            aria-label={`${item.label}: ${item.value}`}
                        >
                            {item.value}
                        </div>

                        <div className="stat-accent" />
                    </article>
                ))}
            </section>

            <p className="muted tiny">
                Attempt totals cover your latest 50 sessions.
            </p>

            <div className="section-heading">
                <h2>Available examinations</h2>

                <Link href="/exams" className="text-link">
                    Browse all exams →
                </Link>
            </div>

            {exams.error ? null : exams.loading ? (
                <div
                    className="skeleton"
                    aria-label="Loading published exams"
                />
            ) : available.length === 0 ? (
                <div className="empty">
                    No timed exams are published yet. <Link href="/practice" className="text-link">Check the practice bank</Link> for untimed questions.
                </div>
            ) : (
                <div className="unit-grid">
                    {available.slice(0, 3).map((exam) => (
                        <article className="card unit-card" key={exam.id}>
                            <span className="unit-icon">
                                <ClipboardList size={22} aria-hidden="true" />
                            </span>

                            <h3>{exam.title}</h3>

                            <p>
                                <Clock3 size={14} aria-hidden="true" />{" "}
                                {Math.round(exam.duration_seconds / 60)} minutes
                            </p>

                            <p className="unit-instructions">
                                {exam.instructions}
                            </p>

                            <footer>
                                <Link
                                    href={`/exams/${exam.id}`}
                                    className="text-link"
                                >
                                    View exam
                                    <ArrowRight size={15} aria-hidden="true" />
                                </Link>
                            </footer>
                        </article>
                    ))}
                </div>
            )}

            <div className="section-heading">
                <h2>Your recent activity</h2>

                <Link href="/results" className="text-link">
                    Attempt history →
                </Link>
            </div>

            {history.error ? null : history.loading ? (
                <div
                    className="skeleton"
                    aria-label="Loading recent attempts"
                />
            ) : attempts.length === 0 ? (
                <div className="empty">
                    Your history will appear here after you start practice or a timed exam.
                </div>
            ) : (
                <div className="card">
                    {attempts.slice(0, 3).map((attempt) => (
                        <div className="topic-row" key={attempt.id}>
                            <div>
                                <strong>
                                    {attempt.exam_title ??
                                        "Practice examination"}
                                </strong>

                                <p className="muted tiny">
                                    {new Date(
                                        attempt.started_at,
                                    ).toLocaleString("en-KE", {
                                        timeZone: "Africa/Nairobi",
                                    })}
                                </p>
                            </div>

                            <Link
                                className="text-link"
                                href={
                                    attempt.status === "in_progress" ||
                                    attempt.status === "expired"
                                        ? `/attempts/${attempt.id}`
                                        : `/results/${attempt.id}`
                                }
                            >
                                {attempt.status === "in_progress"
                                    ? "Resume"
                                    : attempt.status === "expired"
                                      ? "View status"
                                      : attempt.status === "grading_pending"
                                        ? "Awaiting marking"
                                        : "View result"}

                                {attempt.status === "graded_final" && (
                                    <CheckCircle2
                                        size={16}
                                        aria-hidden="true"
                                    />
                                )}
                            </Link>
                        </div>
                    ))}
                </div>
            )}

            <p className="muted tiny">NiCat results are for independent practice. <Link className="text-link" href="/revision">Plan your revision →</Link></p>
        </Shell>
    );
}
