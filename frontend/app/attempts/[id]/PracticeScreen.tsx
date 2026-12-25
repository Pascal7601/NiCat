import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Check, ChevronLeft, ChevronRight, LayoutGrid } from "lucide-react";
import type { Attempt, Question } from "@/lib/types";
import { isDemo } from "@/lib/preview";
import styles from "./practice.module.css";

interface Props {
    attempt: Attempt;
    busy: boolean;
    savingChoice: string | null;
    error: string | null;
    save: (question: Question, choice: string) => Promise<boolean>;
    submit: () => Promise<void>;
}

export default function PracticeScreen({ attempt, busy, savingChoice, error, save, submit }: Props) {
    const { questions } = attempt;
    const [index, setIndex] = useState(() => {
        if (typeof window === "undefined") return 0;
        const position = Number(window.location.hash.match(/^#question-(\d+)$/)?.[1]);
        return position > 0 && position <= questions.length ? position - 1 : 0;
    });
    const [open, setOpen] = useState(false);
    const [failed, setFailed] = useState<string | null>(null);
    const prompt = useRef<HTMLHeadingElement>(null);
    const question = questions[index];
    const saved = question.response?.selected_option_id;
    const count = questions.filter(q => q.response?.selected_option_id).length;
    const last = index === questions.length - 1;
    const blocked = busy || !!failed;

    useEffect(() => {
        prompt.current?.focus({ preventScroll: true });
        window.scrollTo(0, 0);
    }, [index]);

    function go(next: number) {
        if (blocked) return;
        window.history.replaceState(window.history.state, "", "#question-" + (next + 1));
        setOpen(false);
        setIndex(next);
        if (next === index) prompt.current?.focus();
    }

    async function choose(choice: string) {
        if (busy || question.feedback) return;
        setFailed(null);
        if (!(await save(question, choice))) setFailed(choice);
    }

    return (
        <main className={styles.screen}>
            <header className={styles.top}>
                <span className="brand"><span className="brand-mark">N</span>NiCat</span>
                <Link href="/practice" onClick={e => { if (busy) e.preventDefault(); }}>
                    Exit practice
                </Link>
            </header>
            <div className={styles.content}>
                <p className={styles.kicker}>Untimed practice</p>
                <h1>{attempt.exam_title?.replace(/^Practice · /, "") || "Practice session"}</h1>
                {isDemo && <p>Preview only. Answers will disappear on reload.</p>}
                <section className={styles.panel}>
                    <div className={styles.row}>
                        <strong>Question {index + 1} of {questions.length}</strong>
                        <span role="status">{savingChoice ? "Saving…" : count + " of " + questions.length + " saved"}</span>
                    </div>
                    <progress aria-label="Question position" value={index + 1} max={questions.length} />
                    <h2 tabIndex={-1} ref={prompt} id="prompt">{question.prompt}</h2>
                    <fieldset key={question.id} aria-labelledby="prompt" disabled={!!question.feedback}>
                        {question.options.map(option => (
                            <label key={option.id}>
                                <input type="radio" name="choice" value={option.id}
                                    checked={(savingChoice ?? saved) === option.id}
                                    aria-disabled={busy}
                                    onClick={e => { if (busy) e.preventDefault(); }}
                                    onChange={() => void choose(option.id)} />
                                {option.text}
                            </label>
                        ))}
                    </fieldset>
                    {question.feedback && <p>Answer checked and locked.</p>}
                    {error && <div className={styles.error} role="alert">
                        {failed && <p>Could not confirm “{question.options.find(option => option.id === failed)?.text}”. {saved ? "Your previous answer is still selected." : "No answer is confirmed yet."}</p>}
                        {error}
                        <div className={styles.links}>
                            {failed && <button onClick={() => void choose(failed)}>Retry save</button>}
                            <button disabled={busy} onClick={() => window.location.reload()}>Reload session</button>
                        </div>
                    </div>}
                    <div className={styles.actions}>
                        <button disabled={blocked || !index} onClick={() => go(index - 1)}>
                            <ChevronLeft aria-hidden size={18}/>Previous
                        </button>
                        {!saved && !last && <button disabled={blocked} onClick={() => go(index + 1)}>Skip</button>}
                        {last ? <button className={styles.primary} disabled={blocked} onClick={submit}>
                            Submit practice
                        </button> : <button className={styles.primary} disabled={blocked} onClick={() => go(index + 1)}>
                            Next <ChevronRight aria-hidden size={18}/>
                        </button>}
                    </div>
                </section>
                <div className={styles.row}>
                    <button aria-expanded={open} aria-controls="navigator" onClick={() => setOpen(!open)}>
                        <LayoutGrid aria-hidden size={18}/>{open ? "Hide questions" : "All questions"}
                    </button>
                    {!last && <button disabled={blocked} onClick={submit}>Submit practice</button>}
                </div>
                <nav id="navigator" hidden={!open} aria-label="Question navigator">
                    {questions.map((q, i) => (
                        <button key={q.id} disabled={blocked} aria-current={i === index ? "step" : undefined}
                            aria-label={`Question ${i + 1}, ${q.response?.selected_option_id ? "saved" : "unanswered"}`}
                            onClick={() => go(i)}>
                            {i + 1}{q.response?.selected_option_id && <Check size={14} aria-hidden/>}
                        </button>
                    ))}
                </nav>
            </div>
        </main>
    );
}
