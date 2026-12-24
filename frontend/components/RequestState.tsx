'use client';
import { useEffect, useState } from 'react';
import { clientRequest } from '@/lib/client';

export function useRequest<T>(path: string | null, preview?: T) {
  const [data, setData] = useState<T | null>(preview ?? null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(!!path && preview === undefined);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (!path || preview !== undefined) {
      setData(preview ?? null);
      setLoading(false);
      setError(null);
      return;
    }
    let active = true;
    setData(null);
    setError(null);
    setLoading(true);
    clientRequest<T>(path)
      .then((value) => {
        if (active) setData(value);
      })
      .catch((error) => {
        if (active) setError(error instanceof Error ? error.message : 'Request failed');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [path, preview !== undefined, revision]);
  return { data, error, loading, setData, retry: () => setRevision((v) => v + 1) };
}

export function RequestError({ message, retry }: { message: string | null; retry?: () => void }) {
  if (!message) return null;
  return (
    <div role="alert" className="error">
      {message}{' '}
      {retry && (
        <button type="button" className="button ghost" onClick={retry}>
          Try again
        </button>
      )}
    </div>
  );
}
