'use client';

import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { ClientError } from '@/lib/client';
import { staffGet } from '@/lib/staff-workspace';

type GateStatus = 'checking' | 'allowed' | 'forbidden' | 'disabled' | 'error';

export type StaffPermissions = Record<
  | 'sources'
  | 'exams'
  | 'questions'
  | 'review_questions'
  | 'tutor'
  | 'contributions'
  | 'followups'
  | 'marking'
  | 'documents'
  | 'generate'
  | 'past_papers'
  | 'external_authorization',
  boolean
>;
type Overview = {
  current_user_id: string;
  permissions: StaffPermissions;
  counts: Record<string, number>;
  tools: Record<string, boolean>;
  archive: Record<string, boolean>;
};

const destinations: Record<string, keyof StaffPermissions> = {
  '/review': 'marking',
  '/staff/sources': 'sources',
  '/staff/exams': 'exams',
  '/staff/questions': 'questions',
  '/staff/review-questions': 'review_questions',
  '/staff/tutor': 'tutor',
  '/staff/followups': 'followups',
  '/staff/contributions': 'contributions',
  '/staff/documents': 'documents',
  '/staff/generate': 'generate',
  '/staff/past-papers': 'past_papers',
  '/staff/external-authorizations': 'external_authorization',
};
const StaffContext = createContext<Overview | null>(null);
export function useOverview() {
  const overview = useContext(StaffContext);
  if (!overview) throw new Error('Staff page outside workspace');
  return overview;
}

/**
 * Login/navigation guard only. Every staff API must still enforce IsAuthenticated,
 * is_staff, and object/action permissions in Django. The HttpOnly auth cookies are
 * scoped to /api, so /staff cannot read them server-side.
 */
export default function StaffAccessGate({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [status, setStatus] = useState<GateStatus>('checking');
  const [verifiedPath, setVerifiedPath] = useState<string | null>(null);
  const [overview, setOverview] = useState<Overview | null>(null);

  useEffect(() => {
    let mounted = true;
    setStatus('checking');

    staffGet<Overview>('/overview/')
      .then((result) => {
        if (mounted) {
          setOverview(result);
          setVerifiedPath(pathname);
          setStatus('allowed');
        }
      })
      .catch((error: unknown) => {
        if (!mounted) return;
        if (error instanceof ClientError && error.status === 401) {
          // Only a known, local staff path is sent as the post-login destination.
          const safePath = destinations[pathname] ? pathname : '/staff';
          router.replace(`/login?next=${encodeURIComponent(safePath)}`);
          return;
        }
        if (error instanceof ClientError && error.status === 403) {
          setStatus('forbidden');
        } else if (error instanceof ClientError && error.status === 404) {
          setStatus('disabled');
        } else {
          setStatus('error');
        }
      });

    return () => {
      mounted = false;
    };
  }, [pathname, router]);

  if (status === 'allowed' && verifiedPath === pathname && overview) {
    const key = destinations[pathname];
    const { permissions, tools } = overview;
    const inactive =
      (key === 'past_papers' && !tools.past_papers_enabled) ||
      (key === 'tutor' && !tools.tutor_enabled) ||
      (key === 'followups' && !tools.followups_enabled);
    if (key && (!permissions[key] || inactive)) {
      return (
        <main className="auth-shell">
          <section className="auth-box card">
            <h1>{inactive ? 'This tool is turned off' : 'This page is unavailable for your role'}</h1>
            <p>Your available tools are listed on the staff overview.</p>
            <div className="row wrap">
              {permissions.review_questions && (
                <Link className="button" href="/staff/review-questions">
                  Review questions
                </Link>
              )}
              <Link href="/staff" className="button ghost">
                Staff overview
              </Link>
            </div>
          </section>
        </main>
      );
    }
    return <StaffContext.Provider value={overview}>{children}</StaffContext.Provider>;
  }

  if (status === 'checking' || (status === 'allowed' && verifiedPath !== pathname)) {
    return (
      <main className="auth-shell" role="status" aria-live="polite">
        <div className="auth-box card">
          <p className="eyebrow">NiCat · Academic workspace</p>
          <h1>Checking staff access…</h1>
          <p className="subhead">Verifying your NiCat session and staff permissions.</p>
        </div>
      </main>
    );
  }

  const heading =
    status === 'forbidden'
      ? 'Staff access required'
      : status === 'disabled'
        ? 'Staff workspace unavailable'
        : 'Unable to verify access';
  const message =
    status === 'forbidden'
      ? 'You are signed in, but your account does not have staff workspace permissions.'
      : status === 'disabled'
        ? 'The staff workspace is disabled or unavailable on this server.'
        : 'We could not check your access. Check that the Django API is running, then try again.';

  return (
    <main className="auth-shell">
      <section className="auth-box card" role="alert">
        <p className="eyebrow">NiCat · Academic workspace</p>
        <h1>{heading}</h1>
        <p className="subhead">{message}</p>
        {status === 'error' && (
          <button className="button" onClick={() => location.reload()}>
            Retry
          </button>
        )}
        <Link href="/dashboard" className="button ghost">
          Return to student dashboard
        </Link>
      </section>
    </main>
  );
}
