import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { RotateCcw } from "lucide-react";
import StudentTutorExplanation from "@/components/StudentTutorExplanation";
import { ClientError, clientRequest, route } from "@/lib/client";
import type { Attempt, GradeResult, PracticeSummary } from "@/lib/types";
import styles from "./summary.module.css";

const labels = { correct: "Correct", incorrect: "Incorrect", unanswered: "Unanswered" };

export default function PracticeResult({ result, summary, tutor }: {
    result: GradeResult;
    summary: PracticeSummary;
    tutor: boolean;
}) {
    const router = useRouter();
    const [pending, setPending] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const missed = summary.incorrect + summary.unanswered;

    async function retry() {
        if (pending || error) return;
        setPending(true);
        try {
            const session = await clientRequest<Attempt>(route.retryPractice(result.attempt_id), {
                method: "POST",
            });
            router.push("/attempts/" + session.id);
        } catch (cause) {
            setError(cause instanceof ClientError && cause.status === 409
                ? "The available questions changed. Refresh these results to check again."
                : "We couldn't confirm the retry. Check your history for a new session before trying again.");
            setPending(false);
        }
    }

    return <div className={styles.page}>
        <Link href="/results" className="text-link">← All results</Link>
        <p className="eyebrow">Practice complete</p>
        <h1>{summary.title.replace(/^Practice · /, "")}</h1>
        <section className={"card " + styles.summary} aria-label="Practice summary">
            <div className={styles.metrics}>
                <div><strong>{Number(result.final_percentage)}%</strong>
                    {Number(result.scored_marks)} / {Number(result.scored_possible_marks)} {Number(result.scored_possible_marks) === 1 ? "mark" : "marks"}</div>
                {(["correct", "incorrect", "unanswered"] as const).map(key =>
                    <div key={key}><strong className={styles[key]}>{summary[key]}</strong>{labels[key]}</div>
                )}
            </div>
            <div className={styles.actions}>
                {missed === 0 ? <p><strong>Perfect score!</strong> You answered every question correctly.</p>
                    : summary.retry_count ? <>
                        <p>Practise incorrect and unanswered questions in a new session. This score stays in your history.
                            {summary.retry_count < missed && <> Only {summary.retry_count} of {missed} missed questions are still available.</>}
                        </p>
                        {!error && <button className="button" disabled={pending} onClick={retry}>
                            <RotateCcw size={17} aria-hidden/>{pending ? "Starting…" : `Retry missed questions (${summary.retry_count})`}
                        </button>}
                    </> : <p>None of the missed questions are currently available for retry.</p>}
                {error && <div role="alert">{error} <Link className="text-link" href="/results">View history</Link>{" "}
                    <button className="button secondary" onClick={() => window.location.reload()}>Refresh results</button>
                </div>}
                <Link className="text-link" href="/practice">New practice</Link>
                <Link className="text-link" href="/revision">Plan your revision</Link>
            </div>
        </section>
        <h2>Question review</h2>
        {result.items.map((item, index) => (
            <article key={item.question_id} className={"card " + styles.review}>
                <div className={styles.meta}>
                    <strong>Question {index + 1}</strong>
                    {item.outcome && <strong className={styles[item.outcome]}>{labels[item.outcome]}</strong>}
                    <span>{Number(item.awarded)} / {Number(item.possible)} {Number(item.possible) === 1 ? "mark" : "marks"}</span>
                </div>
                <h3>{item.prompt}</h3>
                <dl>
                    <dt>Your answer</dt><dd>{item.selected_answer ?? "No answer"}</dd>
                    {item.outcome !== "correct" && <><dt>Correct answer</dt><dd>{item.correct_answer}</dd></>}
                    <dt>Explanation</dt><dd>{item.explanation?.trim() || "No reviewed explanation is available."}</dd>
                </dl>
                {tutor && <StudentTutorExplanation attemptId={result.attempt_id} questionId={item.question_id} released />}
            </article>
        ))}
    </div>;
}
