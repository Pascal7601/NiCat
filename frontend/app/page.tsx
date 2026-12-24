'use client';

import { useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { clientRequest, route } from '@/lib/client';
import { isDemo } from '@/lib/preview';
import { homeFor, type User } from '@/lib/types';

export default function Home() {
  const router = useRouter();
  useEffect(() => {
    let current = true;
    if (isDemo) {
      router.replace('/login');
      return;
    }
    clientRequest<User>(route.me)
      .then((user) => {
        if (current) router.replace(homeFor(user));
      })
      .catch(() => {
        if (current) router.replace('/login');
      });
    return () => {
      current = false;
    };
  }, [router]);
  return (
    <main className="auth-shell" role="status">
      Opening NiCat…
    </main>
  );
}
