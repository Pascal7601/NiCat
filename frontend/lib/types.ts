export type UUID = string;
export interface Paged<T> {
    count: number;
    next: string | null;
    previous: string | null;
    results: T[];
}
export interface User {
    id: UUID;
    email: string;
    date_joined: string;
    can_review_written: boolean;
    features: {
        workspace: boolean;
        uploads: boolean;
        old_notes: boolean;
        revision: boolean;
        tutor: boolean;
        followups: boolean;
        ai_marking: boolean;
    };
}
export function homeFor(user: User) {
    if (user.features.workspace) return "/staff";
    return user.can_review_written ? "/review" : "/dashboard";
}

export interface Programme {
    id: UUID;
    name: string;
    code: string;
    university_name: string;
}
export interface Exam {
    id: UUID;
    title: string;
    unit_id: UUID;
    duration_seconds: number;
    instructions: string;
}
export type AttemptStatus =
    | "in_progress"
    | "grading_pending"
    | "graded_final"
    | "expired";
export type QuestionKind =
    | "single_choice"
    | "written"
    | "numeric"
    | "code_text"
    | "case_study";
export interface QuestionOption {
    id: UUID;
    text: string;
}
export interface SavedResponse {
    selected_option_id: UUID | null;
    text_answer: string;
}
export interface PracticeFeedback {
    checked_at: string;
    selected_option_id: UUID;
    is_correct: boolean;
    correct_option_id: UUID;
    correct_answer: string;
    explanation: string | null;
}
export interface Question {
    feedback?: PracticeFeedback;
    id: UUID;
    position: number;
    kind: QuestionKind;
    prompt: string;
    marks: string;
    topic: string;
    provenance: string;
    options: QuestionOption[];
    response: SavedResponse | null;
}
export interface Attempt {
    mode: "exam" | "practice";
    id: UUID;
    exam_title?: string;
    status: AttemptStatus;
    started_at: string;
    deadline_at: string | null;
    submitted_at: string | null;
    questions: Question[];
}
export interface Submission {
    id: UUID;
    status: AttemptStatus;
    result_url: string;
}
export interface GradeItem {
    prompt?: string;
    selected_answer?: string | null;
    outcome?: "correct" | "incorrect" | "unanswered";
    question_id: UUID;
    status: "pending_review" | "final";
    awarded: string | null;
    possible: string;
    explanation: string | null;
    correct_answer: string | null;
    student_feedback?: string | null;
}
export interface PracticeSummary {
    title: string;
    correct: number;
    incorrect: number;
    unanswered: number;
    retry_count: number;
}
export interface GradeResult {
    exam_title?: string;
    practice_summary?: PracticeSummary;
    attempt_id: UUID;
    status: AttemptStatus;
    scored_marks: string;
    scored_possible_marks: string;
    ungraded_possible_marks: string;
    final_percentage: string | null;
    items: GradeItem[];
}

export interface AttemptHistory {
    final_percentage?: string | null;
    mode: "exam" | "practice";
    id: UUID;
    exam_title?: string;
    status: AttemptStatus;
    started_at: string;
    deadline_at?: string | null;
    submitted_at?: string | null;
}

export interface PendingWrittenItem {
    grade_item_id: UUID;
    attempt_id: UUID;
    question_id: UUID;
    prompt: string;
    kind: QuestionKind;
    possible_marks: string;
    response: string;
    reviewer_rubric: {
        criterion: string;
        max_marks: string;
    }[];
}

export interface PendingWrittenQueue {
    count: number;
    items: PendingWrittenItem[];
}

export interface MarkWrittenResponse {
    grade_item_id: UUID;
    item_status: "final";
    awarded: string;
    attempt_status: AttemptStatus;
    scored_marks: string;
    scored_possible_marks: string;
    ungraded_possible_marks: string;
    final_percentage: string | null;
}

type PracticeChoice = { id: string; title: string; count: number };
export type PracticeCatalogue = { max_count: number; units: (PracticeChoice & { topics: PracticeChoice[] })[] };
