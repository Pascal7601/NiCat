"use client";

import { useState } from "react";
import { Menu, X } from "lucide-react";
import Link from "next/link";
import { Sparkles } from "lucide-react";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import {
    BookOpenCheck,
    BookMarked,
    FileUp,
    ClipboardCheck,
    ListChecks,
    GraduationCap,
    LayoutDashboard,
    LibraryBig,
    MessageSquareText,
    ShieldCheck,
} from "lucide-react";
import LogoutButton from "@/components/LogoutButton";
import { useOverview } from "@/components/staff/StaffAccessGate";

const staffLinks = [
    {
        href: "/staff",
        label: "Overview",
        icon: LayoutDashboard,
        permission: null,
    },
    {
        href: "/staff/review-questions",
        label: "Review questions",
        icon: Sparkles,
        permission: "review_questions",
    },
    {
        href: "/staff/questions",
        label: "Question bank",
        icon: ListChecks,
        permission: "questions",
    },
    {
        href: "/staff/documents",
        label: "Document intake",
        icon: FileUp,
        permission: "documents",
    },
    {
        href: "/staff/external-authorizations",
        label: "External AI rights",
        icon: ShieldCheck,
        permission: "external_authorization",
    },
    {
        href: "/staff/sources",
        label: "Source library",
        icon: LibraryBig,
        permission: "sources",
    },
    {
        href: "/staff/exams",
        label: "Create exam",
        icon: ClipboardCheck,
        permission: "exams",
    },
    {
        href: "/staff/tutor",
        label: "AI Tutor review",
        icon: BookOpenCheck,
        permission: "tutor",
    },
    {
        href: "/staff/followups",
        label: "Follow-up reviews",
        icon: MessageSquareText,
        permission: "followups",
    },
] as const;

export default function StaffFrame({
    title,
    description,
    children,
}: {
    title: string;
    description: string;
    children: ReactNode;
}) {
    const pathname = usePathname();
    const [expanded, setExpanded] = useState(false);
    const { permissions, tools } = useOverview();
    const archived = ["/staff/past-papers", "/staff/contributions", "/staff/generate"].includes(pathname);

    return (
        <div className="app-frame staff-workspace">
            <aside
                className="sidebar staff-sidebar" data-expanded={expanded}
                aria-label="Academic staff sidebar"
            >
                <Link href="/staff" className="brand">
                    <span className="brand-mark">N</span>
                    NiCat
                </Link>
                <button className="mobile-nav-toggle" type="button" aria-expanded={expanded}
                    aria-controls="staff-menu marking-menu" onClick={() => setExpanded(!expanded)}>
                    {expanded ? <X size={16}/> : <Menu size={16}/>} {expanded ? "Close" : "Menu"}
                </button>
                <p className="tagline">Study smarter. Score higher.</p>

                <div className="nav-label">ACADEMIC WORKSPACE</div>
                <nav id="staff-menu" aria-label="Staff navigation" className="staff-nav">
                    {staffLinks
                        .filter(
                            (link) =>
                                !link.permission ||
                                (permissions[link.permission] &&
                                  (link.permission !== "tutor" || tools.tutor_enabled) &&
                                  (link.permission !== "followups" || tools.followups_enabled)),
                        )
                        .map(({ href, label, icon: Icon }) => {
                            const selected =
                                pathname === href ||
                                (href !== "/staff" &&
                                    pathname.startsWith(`${href}/`));
                            return (
                                <Link
                                    key={href}
                                    href={href}
                                    className={`nav-link ${selected ? "selected" : ""}`}
                                    aria-current={selected ? "page" : undefined}
                                >
                                    <Icon size={18} aria-hidden="true" />
                                    <span>{label}</span>
                                </Link>
                            );
                        })}
                </nav>

                <div className="nav-label">{permissions.marking ? "EXAM OPERATIONS" : "SWITCH WORKSPACE"}</div>
                <nav id="marking-menu" aria-label="Marking" className="staff-nav">
                    {permissions.marking && <Link className={pathname === "/review" ? "nav-link selected" : "nav-link"}
                        aria-current={pathname === "/review" ? "page" : undefined} href="/review">
                        <ClipboardCheck size={18} aria-hidden="true" />
                        <span>Written-answer marking</span>
                    </Link>}
                    <Link className="nav-link" href="/dashboard">
                        <BookMarked size={18} aria-hidden="true" />
                        <span>Student dashboard</span>
                    </Link>
                </nav>

                <div className="sidebar-foot">
                    <div className="staff-foot-label">
                        <GraduationCap size={18} aria-hidden="true" />
                        <span>NiCat staff</span>
                    </div>
                    <span className="tiny">Authorized academic workspace</span>
                    <LogoutButton />
                </div>
            </aside>

            <main className="main staff-main" id="main-content">
                <header className="topline staff-topline">
                    <div>
                        <div className="eyebrow">NICAT · STAFF WORKSPACE</div>
                        <h1>{title}</h1>
                        <p className="subhead">{description}</p>
                    </div>
                    <span className="profile-icon" aria-hidden="true">
                        ST
                    </span>
                </header>
                {archived && <p className="banner-warning">
                    Earlier submissions keep their original permissions.
                    {permissions.review_questions && <> For new submissions, <Link className="text-link" href="/staff/review-questions">review questions here</Link>.</>}
                </p>}
                <div className="staff-content">{children}</div>
            </main>
        </div>
    );
}
