'use client';

import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import Link from 'next/link';
import { clientRequest, ClientError, route } from '@/lib/client';
import { isDemo } from '@/lib/preview';
import type { User } from '@/lib/types';

const Profile = createContext<User | null>(null);
export const useStudent = () => useContext(Profile);

export default function StudentSession({ children }: { children: ReactNode }) {
  const path = usePathname();
  const protectedPage = /^\/(dashboard|practice|exams|attempts|results|contribute|revision|review)(\/|$)/.test(
    path,
  );
  if (isDemo || !protectedPage) return children;
  return (
    <CheckSession key={path} path={path}>
      {children}
    </CheckSession>
  );
}

function CheckSession({ path, children }: { path: string; children: ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<User>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    clientRequest<User>(route.me)
      .then((profile) => {
        if (active) setUser(profile);
      })
      .catch((error) => {
        if (!active) return;
        if (error instanceof ClientError && error.status === 401) {
          router.replace('/login?next=' + encodeURIComponent(path));
        } else setFailed(true);
      });
    return () => {
      active = false;
    };
  }, [path, router]);

  if (failed)
    return (
      <main className="auth-shell">
        <section className="auth-box card" role="alert">
          <h1>Unable to load your account</h1>
          <p>Check your connection and try again.</p>
          <button className="button" onClick={() => location.reload()}>
            Try again
          </button>
        </section>
      </main>
    );
  if (!user)
    return (
      <main className="auth-shell" role="status">
        Loading your workspace…
      </main>
    );
  if (path === '/review' && !user.can_review_written)
    return (
      <main className="auth-shell">
        <section className="auth-box card">
          <h1>Written-answer marking</h1>
          <p>This account cannot mark exam answers.</p>
          <Link className="button" href={user.features.workspace ? '/staff' : '/dashboard'}>
            Return to your workspace
          </Link>
        </section>
      </main>
    );
  return <Profile.Provider value={user}>{children}</Profile.Provider>;
}
