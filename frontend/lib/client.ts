/** Browser talks only to same-origin BFF; JWTs never reach client JavaScript. */
export class ClientError extends Error {
    constructor(
        public status: number,
        message: string,
    ) {
        super(message);
        this.name = "ClientError";
    }
}
export async function clientRequest<T>(
    path: string,
    options: RequestInit = {},
): Promise<T> {
    // Next serves these routes without a final slash. Its proxy restores the Django slash.
    const url = path.startsWith("/api/") ? path : `/api/nicat/${path.replace(/^\//, "")}`;
    const res = await fetch(
        url.replace(/\/(?=\?|$)/, ""),
        {
            ...options,
            credentials: "same-origin",
            cache: "no-store",
            headers: {
                Accept: "application/json",
                ...(options.body !== undefined
                    ? { "Content-Type": "application/json" }
                    : {}),
                ...options.headers,
            },
        },
    );
    if (!res.ok) {
        const body: unknown = await res.json().catch(() => null);
        const error =
            body && typeof body === "object"
                ? (body as Record<string, unknown>)
                : {};
        const validation = Object.values(error).flat().find(value => typeof value === "string");
        const detail =
            typeof error.message === "string"
                ? error.message
                : typeof error.detail === "string"
                  ? error.detail
                  : res.status === 404
                    ? "This item or feature is unavailable."
                    : typeof validation === "string" ? validation :
                      "The request failed. Please try again.";
        throw new ClientError(res.status, detail);
    }
    if (res.status === 204) return undefined as T;
    return res.json() as Promise<T>;
}
export const isDemo = process.env.NEXT_PUBLIC_NICAT_DEMO_MODE === "true";
export const route = {
    practiceCatalogue: "/api/nicat/practice/catalogue/",
    practiceStart: "/api/nicat/practice/sessions/",
    exams: "/api/nicat/exams/",
    history: "/api/nicat/me/attempts/",
    performance: "/api/nicat/me/performance/",
    me: "/api/nicat/me/",
    exam: (id: string) => `/api/nicat/exams/${encodeURIComponent(id)}/`,
    begin: (id: string) =>
        `/api/nicat/exams/${encodeURIComponent(id)}/attempts/`,
    attempt: (id: string) => `/api/nicat/attempts/${encodeURIComponent(id)}/`,
    save: (a: string, q: string) =>
        `/api/nicat/attempts/${encodeURIComponent(a)}/responses/${encodeURIComponent(q)}/`,
    checkPracticeAnswer: (a: string, q: string) =>
        `/api/nicat/attempts/${encodeURIComponent(a)}/responses/${encodeURIComponent(q)}/check/`,
    submit: (a: string) =>
        `/api/nicat/attempts/${encodeURIComponent(a)}/submit/`,
    retryPractice: (a: string) =>
        `/api/nicat/attempts/${encodeURIComponent(a)}/retry/`,
    result: (a: string) =>
        `/api/nicat/attempts/${encodeURIComponent(a)}/result/`,
    reviewQueue: "/api/nicat/review/pending/",

    markWritten: (id: string) =>
        `/api/nicat/review/grade-items/${encodeURIComponent(id)}/mark/`,
};
