'use client';

import { useCallback, useEffect, useState } from 'react';
import StaffFrame from '@/components/staff/StaffFrame';
import { clientRequest } from '@/lib/client';

type ExternalSource = {
  id: string;
  title: string;
  programme: string;
  unit: string;
  external_authorized: boolean;
  can_authorize: boolean;
  can_revoke: boolean;
};

type SourceList = {
  provider: string;
  items: ExternalSource[];
};

const API = '/api/nicat/question-generation/external-authorizations/';

function errorText(error: unknown) {
  return error instanceof Error ? error.message : 'The request could not be completed.';
}

export default function ExternalAIAuthorsPage() {
  const [provider, setProvider] = useState('mock');
  const [items, setItems] = useState<ExternalSource[]>([]);
  const [rationales, setRationales] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const refresh = useCallback(async () => {
    const result = await clientRequest<SourceList>(API);
    setProvider(result.provider);
    setItems(result.items);
  }, []);

  useEffect(() => {
    void refresh()
      .catch((cause) => setError(errorText(cause)))
      .finally(() => setLoading(false));
  }, [refresh]);

  async function decide(item: ExternalSource, revoke: boolean) {
    const rationale = (rationales[item.id] || '').trim();
    if (busyId || rationale.length < 40) return;

    setBusyId(item.id);
    setError('');
    setNotice('');
    try {
      await clientRequest(API, {
        method: 'POST',
        body: JSON.stringify({
          document_id: item.id,
          rationale,
          revoke,
        }),
      });
      await refresh();
      setRationales((current) => ({ ...current, [item.id]: '' }));
      setNotice(
        revoke
          ? 'External-processing authorization revoked for "' + item.title + '".'
          : 'External-processing authorization recorded for "' + item.title + '".',
      );
    } catch (cause) {
      setError(errorText(cause));
    } finally {
      setBusyId(null);
    }
  }

  const providerLabel = provider === 'openai'
    ? 'OpenAI'
    : provider === 'mock'
      ? 'Local/mock provider'
      : provider;

  return (
    <StaffFrame
      title="External AI rights review"
      description="Review document-specific permission before an approved source can be processed by an external AI provider."
    >
      <div style={{ display: 'grid', gap: 16 }}>
        {error && <p role="alert" className="error">{error}</p>}
        {notice && <p role="status">{notice}</p>}

        <section className="card" style={{ padding: 20 }}>
          <h2>Processing provider</h2>
          <p className="muted">
            Current provider: <strong>{providerLabel}</strong>. This page only records vendor/data-rights decisions.
            It does not queue generation jobs, reveal source text, or approve generated questions.
          </p>
          {provider !== 'openai' && (
            <p className="muted tiny">
              New authorizations are currently supported only when OpenAI is the configured provider.
              Existing active authorizations can still be revoked.
            </p>
          )}
        </section>

        <section className="card" style={{ padding: 20 }}>
          <div className="row between">
            <h2>Eligible documents</h2>
            <button
              type="button"
              className="button ghost"
              disabled={loading || !!busyId}
              onClick={() => {
                setError('');
                void refresh().catch((cause) => setError(errorText(cause)));
              }}
            >
              Refresh
            </button>
          </div>

          {loading ? (
            <p role="status" className="muted">Loading eligible documents…</p>
          ) : items.length === 0 ? (
            <p className="muted">
              No eligible documents or active authorizations are available to this reviewer.
              Documents appear here only after scanning, unit mapping, rights clearance and independent academic approval.
            </p>
          ) : (
            <div style={{ display: 'grid', gap: 14 }}>
              {items.map((item) => {
                const rationale = rationales[item.id] || '';
                const busy = busyId === item.id;
                return (
                  <article
                    key={item.id}
                    style={{
                      border: '1px solid var(--border, #ddd)',
                      borderRadius: 12,
                      padding: 16,
                      display: 'grid',
                      gap: 10,
                    }}
                  >
                    <div>
                      <h3>{item.title}</h3>
                      <p className="muted tiny">{item.programme} · {item.unit}</p>
                      <p className="muted tiny">
                        {item.external_authorized
                          ? 'Authorized for the current provider and source revision.'
                          : item.can_revoke
                            ? 'An authorization record is active. Revalidate its scope before relying on it; revoke it if the scope has changed.'
                            : 'No current vendor authorization.'}
                      </p>
                    </div>

                    {(item.can_authorize || item.can_revoke) && (
                      <>
                        <label style={{ display: 'grid', gap: 6 }}>
                          Rights assessment rationale (minimum 40 characters)
                          <textarea
                            className="field"
                            rows={3}
                            minLength={40}
                            value={rationale}
                            onChange={(event) =>
                              setRationales((current) => ({
                                ...current,
                                [item.id]: event.target.value,
                              }))
                            }
                            placeholder="Record ownership/licence evidence, provider terms, purpose limitation and data-minimization review."
                            disabled={busy}
                          />
                        </label>
                        <div className="row wrap">
                          {item.can_authorize && (
                            <button
                              type="button"
                              className="button"
                              disabled={busyId !== null || rationale.trim().length < 40}
                              onClick={() => void decide(item, false)}
                            >
                              Authorize {providerLabel}
                            </button>
                          )}
                          {item.can_revoke && (
                            <button
                              type="button"
                              className="button ghost"
                              disabled={busyId !== null || rationale.trim().length < 40}
                              onClick={() => void decide(item, true)}
                            >
                              Revoke authorization
                            </button>
                          )}
                        </div>
                      </>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </section>
      </div>
    </StaffFrame>
  );
}
