import type { NextConfig } from "next";

if (
    process.env.NODE_ENV === "production" &&
    process.env.NEXT_PUBLIC_NICAT_DEMO_MODE === "true"
) {
    throw new Error("NiCat production builds must disable demo mode.");
}

const config: NextConfig = {
    reactStrictMode: true,
    poweredByHeader: false,
    output: "standalone",
    async redirects() {
        // Old bookmarks open the active queue. Archive links retain prior records.
        return ["documents", "generate", "past-papers", "contributions"].map(page => ({
            source: "/staff/" + page,
            missing: [{ type: "query" as const, key: "archive", value: "1" }],
            destination: "/staff/review-questions",
            permanent: false,
        }));
    },
};

export default config;
