'use client';
import { useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { isDemo } from '@/lib/preview';
import { Notice } from '@/components/Shell';
export default function Register() {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const router = useRouter();
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (password !== confirm) {
      setError('Passwords do not match');
      return;
    }
    if (isDemo) {
      router.push('/dashboard');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const r = await fetch('/api/auth/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      });
      if (!r.ok) {
        const body = await r.json().catch(() => ({}));
        const first = Object.values(body)
          .flat()
          .find((value) => typeof value === 'string');
        throw new Error(
          typeof first === 'string' ? first : 'Could not create the account. Please try again.',
        );
      }
      router.replace('/login');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Registration failed');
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
        <h1>Create your account</h1>
        <p className="subhead">Start preparing with structured university-style practice.</p>
        {isDemo && <Notice>Preview mode — no user accounts will be created.</Notice>}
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
                minLength={8}
                autoComplete="new-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>
            <label>
              <span className="form-label">Confirm password</span>
              <input
                className="field"
                type="password"
                autoComplete="new-password"
                required
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
              />
            </label>
            {error && (
              <div role="alert" className="error">
                {error}
              </div>
            )}
            <button disabled={busy} className="button full">
              {busy ? 'Creating account…' : 'Create account'}
            </button>
          </form>
        </div>
        <div className="footer-note">
          Already registered? <Link href="/login">Sign in</Link>
        </div>
      </div>
    </main>
  );
}
