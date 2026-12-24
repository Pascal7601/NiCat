"use client";
import { useState } from "react";
import { Menu, X } from "lucide-react";
import Link from "next/link";
import { useStudent } from "./StudentSession";
import ReviewerNavLink from "./ReviewerNavLink";
import {
    BookOpen,
    ChartNoAxesColumnIncreasing,
    LayoutDashboard,
    NotebookPen,
    Target,
    FileUp,
    GraduationCap,
} from "lucide-react";
import LogoutButton from "./LogoutButton";
export function Shell({
    section,
    children,
}: {
    section: "dashboard" | "practice" | "exams" | "results" | "review" | "documents" | "revision";
    children: React.ReactNode;
}) {
    const user = useStudent();
    const [expanded, setExpanded] = useState(false);
    const links = [
        {
            id: "dashboard",
            href: "/dashboard",
            label: "Dashboard",
            icon: LayoutDashboard,
        },
        { id: "practice", href: "/practice", label: "Practice", icon: Target },
        { id: "exams", href: "/exams", label: "Browse exams", icon: BookOpen },
        {
            id: "results",
            href: "/results",
            label: "My results",
            icon: ChartNoAxesColumnIncreasing,
        },
        { id: "revision", href: "/revision", label: "Revision", icon: NotebookPen },
        {
            id: "documents",
            href: "/contribute/documents",
            label: "Share study material",
            icon: FileUp,
        },
    ] as const;
    return (
        <div className="app-frame">
            <aside className="sidebar student-sidebar" data-expanded={expanded}>
                <Link href="/dashboard" className="brand">
                    <span className="brand-mark">N</span> NiCat
                </Link>
                <button className="mobile-nav-toggle" type="button" aria-expanded={expanded}
                    aria-controls="student-menu" onClick={() => setExpanded(!expanded)}>
                    {expanded ? <X size={16}/> : <Menu size={16}/>} {expanded ? "Close" : "Menu"}
                </button>
                <p className="tagline">Study smarter. Score higher.</p>
                <div className="nav-label">WORKSPACE</div>
                <nav id="student-menu" aria-label="Main navigation">
                    {links.filter(link => link.id !== "documents" || user?.features.uploads || user?.features.old_notes).map(({ id, href, label, icon: Icon }) => (
                        <Link
                            key={id}
                            className={`nav-link ${section === id ? "selected" : ""}`}
                            aria-current={section === id ? "page" : undefined}
                            href={href}
                        >
                            <Icon size={18} />
                            {label}
                        </Link>
                    ))}
                    <ReviewerNavLink selected={section === "review"} />
                </nav>
                <div className="sidebar-foot">
                    <GraduationCap size={18} /> Student workspace
                    <br />
                    <span className="tiny">Independent practice platform</span>
                    <LogoutButton />
                </div>
            </aside>
            <main className="main" id="main-content">{children}</main>
        </div>
    );
}
export function Heading({
    eyebrow,
    title,
    subtitle,
}: {
    eyebrow: string;
    title: string;
    subtitle: string;
}) {
    return (
        <>
            <div className="topline">
                <div>
                    <div className="eyebrow">{eyebrow}</div>
                    <h1>{title}</h1>
                    <p className="subhead">{subtitle}</p>
                </div>
                <span className="profile-icon" aria-hidden>
                    NC
                </span>
            </div>
        </>
    );
}
export function Notice({ children }: { children: React.ReactNode }) {
    return (
        <div className="banner-warning" role="note">
            {children}
        </div>
    );
}
