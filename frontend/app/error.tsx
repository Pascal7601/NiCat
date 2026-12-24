'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';

export default function PageError({reset}: {reset: () => void}) {
  const staff = usePathname().startsWith('/staff');
  return <main className="auth-shell">
    <section className="auth-box card" role="alert">
      <h1>We couldn’t show this page</h1>
      <p>Try loading the page again. If you were saving a change, check its status before you repeat it.</p>
      <div className="row wrap">
        <button className="button" onClick={reset}>Try again</button>
        <Link className="button ghost" href={staff ? '/staff' : '/dashboard'}>Back to overview</Link>
      </div>
    </section>
  </main>;
}
