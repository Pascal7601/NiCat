'use client';
import { Suspense, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { Notice } from '@/components/Shell';
import { isDemo } from '@/lib/preview';
import { staffReturnPath, studentReturnQuery } from '@/lib/staff-login-next.mjs';
import { clientRequest, route } from '@/lib/client';
import { homeFor, type User } from '@/lib/types';
export default function Login() {
  return <Suspense fallback={<p role="status">Loading…</p>}><AuthForm /></Suspense>;
}

function AuthForm() {
  const params = useSearchParams();
  const destination = studentReturnQuery(params.toString());
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const router = useRouter();
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (isDemo) {
      router.push('/dashboard');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const r = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      });
      if (!r.ok) {
        const body = await r.json().catch(() => ({}));
        throw new Error(body?.detail ?? body?.message ?? 'Unable to sign in');
      }
      const profile = await clientRequest<User>(route.me);
      const home = homeFor(profile);
      router.replace(staffReturnPath(window.location.search, home));
      router.refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Login failed');
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="auth-shell">
      <div className="auth-box">
        <Link href="/" className="brand">
          <span className="brand-mark">N</span> NiCat
        </Link>
        <h1>Welcome back</h1>
        <p className="subhead">Sign in to your student or staff workspace.</p>
        {isDemo && (
          <Notice>
            Preview mode — use any credentials to explore local UI. No Django account is created.
          </Notice>
        )}
        {params.get('created') === '1' && <p role="status">Account created. Sign in to continue.</p>}
        <div className="card">
          <form onSubmit={submit}>
            <label>
              <span className="form-label">Email address</span>
              <input
                className="field"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </label>
            <label>
              <span className="form-label">Password</span>
              <input
                className="field"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>
            {error && (
              <div role="alert" className="error">
                {error}
              </div>
            )}
            <button className="button full" disabled={busy}>
              {busy ? 'Signing in…' : 'Sign in'}
            </button>
          </form>
        </div>
        <div className="footer-note">
          New to NiCat? <Link href={'/register' + destination}>Create an account</Link>
        </div>
      </div>
    </main>
  );
}
