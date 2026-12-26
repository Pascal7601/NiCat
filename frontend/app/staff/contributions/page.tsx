'use client';

import { useCallback, useEffect, useState } from 'react';
import StaffFrame from '@/components/staff/StaffFrame';
import { useOverview } from '@/components/staff/StaffAccessGate';
import { useStudent } from '@/components/StudentSession';
import {
  errorText,
  idPath,
  staffGet,
  staffPost,
  type ContributionDetail,
  type ContributionItem,
} from '@/lib/staff-workspace';

export default function StaffContributions() {
  const { tools } = useOverview();
  const staff = useStudent();
  const [items, setItems] = useState<ContributionItem[]>([]);
  const [selected, setSelected] = useState<ContributionDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const refresh = useCallback(async () => {
    const result = await staffGet<{ items: ContributionItem[] }>('/contributions/');
    setItems(result.items);
  }, []);

  useEffect(() => {
    void refresh()
      .catch((cause) => setError(errorText(cause)))
      .finally(() => setLoading(false));
  }, [refresh]);

  async function open(id: string) {
    setError('');
    setNotice('');
    try {
      setSelected(await staffGet<ContributionDetail>(`/contributions/${idPath(id)}/`));
    } catch (cause) {
      setError(errorText(cause));
    }
  }

  async function run(
    action: () => Promise<unknown>,
    success: string,
  ) {
    if (busy) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await action();
      await refresh();
      if (selected) await open(selected.id);
      setNotice(success);
    } catch (cause) {
      setError(errorText(cause));
    } finally {
      setBusy(false);
    }
  }

  function update(
    key: 'rights_review_note' | 'academic_review_note',
    value: string,
  ) {
    setSelected((current) => current ? { ...current, [key]: value } : null);
  }

  const canEditRights = tools.contribution_rights_edit;
  const canReviewRights = tools.contribution_rights_review;
  const canEditAcademic = tools.contribution_content_edit;
  const canReviewAcademic = tools.contribution_content_review;
  const rightsPending = selected?.state === 'pending_review' && !selected.rights_reviewed_by;
  const academicCanReject = selected && ['pending_review', 'rights_hold'].includes(selected.state);
  const academicCanApprove = selected?.state === 'pending_review'
    && !!selected.rights_reviewed_by
    && selected.rights_reviewed_by !== staff?.id;

  return (
    <StaffFrame
      title="Earlier pasted notes"
      description="Review author-written notes submitted under the previous contribution workflow."
    >
      {error && <p role="alert" className="error">{error}</p>}
      {notice && <p role="status">{notice}</p>}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(310px,1fr))', gap: 18 }}>
        <section className="card" style={{ padding: 20 }}>
          <h2>Review queue</h2>
          {loading ? (
            <p role="status">Loading contributions…</p>
          ) : !items.length ? (
            <p className="muted">No earlier pasted-note submissions.</p>
          ) : (
            <div style={{ display: 'grid', gap: 9 }}>
              {items.map((item) => (
                <button
                  type="button"
                  key={item.id}
                  onClick={() => void open(item.id)}
                  className="button ghost"
                  style={{ textAlign: 'left', whiteSpace: 'normal' }}
                >
                  <strong>{item.title}</strong> · {item.unit}
                  <p className="muted tiny">
                    {item.state} · rights {item.rights_cleared ? 'cleared' : 'pending'}
                    {item.possible_duplicate ? ' · duplicate flag' : ''}
                  </p>
                </button>
              ))}
            </div>
          )}
          <button
            type="button"
            className="button ghost"
            disabled={busy || loading}
            onClick={() => void run(refresh, 'Contribution queue refreshed.')}
          >
            Refresh queue
          </button>
        </section>

        <section className="card" style={{ padding: 20 }}>
          <h2>Review details</h2>
          {!selected ? (
            <p className="muted">Select a submission to see its content and decision history.</p>
          ) : (
            <>
              <h3>{selected.title}</h3>
              <p className="muted tiny">
                {selected.unit} · {selected.state} · possible duplicate: {selected.possible_duplicate ? 'yes' : 'no'}
              </p>
              <p className="muted tiny">
                Student declared original authorship: {selected.author_declaration ? 'yes' : 'no'};
                public display permission: {selected.allow_display ? 'yes' : 'no'};
                future Tutor use permission: {selected.allow_ai_use ? 'yes' : 'no'}.
              </p>
              <div style={{
                whiteSpace: 'pre-wrap',
                background: 'var(--surface-secondary,#f4f4f4)',
                padding: 14,
                borderRadius: 10,
                marginBottom: 14,
                maxHeight: 280,
                overflow: 'auto',
              }}>
                {selected.body}
              </div>

              <h3>Rights review</h3>
              <p className="muted tiny">
                {selected.rights_reviewed_by
                  ? 'Rights clearance has been recorded.'
                  : selected.state === 'rights_hold'
                    ? 'This submission is on rights hold. The legacy workflow has no release-hold action.'
                    : 'Rights clearance must be completed before academic approval.'}
              </p>
              <label style={{ display: 'grid', gap: 6 }}>
                Rights review rationale
                <textarea
                  value={selected.rights_review_note}
                  onChange={(event) => update('rights_review_note', event.target.value)}
                  rows={3}
                  readOnly={!canEditRights || !rightsPending}
                />
              </label>
              {(canEditRights || canReviewRights) && rightsPending && (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, margin: '9px 0 18px' }}>
                  {canEditRights && <button
                    className="button ghost"
                    disabled={busy || selected.rights_review_note.trim().length < 15}
                    onClick={() => void run(
                      () => staffPost(`/contributions/${idPath(selected.id)}/`, {
                        field: 'rights_review_note',
                        note: selected.rights_review_note,
                      }),
                      'Rights rationale saved.',
                    )}
                  >
                    Save rights rationale
                  </button>}
                  {canReviewRights && <button
                    className="button"
                    disabled={busy || selected.rights_review_note.trim().length < 15}
                    onClick={() => void run(
                      () => staffPost(`/contributions/${idPath(selected.id)}/action/`, { action: 'clear_rights' }),
                      'Rights cleared. A different academic reviewer must complete the next step.',
                    )}
                  >
                    Clear rights
                  </button>}
                  {canReviewRights && <button
                    className="button ghost"
                    disabled={busy || selected.rights_review_note.trim().length < 15}
                    onClick={() => void run(
                      () => staffPost(`/contributions/${idPath(selected.id)}/action/`, { action: 'hold_rights' }),
                      'Rights hold recorded.',
                    )}
                  >
                    Place on rights hold
                  </button>}
                </div>
              )}
              {!canEditRights && !selected.rights_reviewed_by && (
                <p className="muted tiny">Your role has read-only access to rights review.</p>
              )}

              <h3>Academic review</h3>
              <label style={{ display: 'grid', gap: 6 }}>
                Academic review rationale
                <textarea
                  value={selected.academic_review_note}
                  onChange={(event) => update('academic_review_note', event.target.value)}
                  rows={3}
                  readOnly={!canEditAcademic || !academicCanReject}
                />
              </label>
              {(canEditAcademic || canReviewAcademic) && academicCanReject && (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, margin: '9px 0 18px' }}>
                  {canEditAcademic && <button
                    className="button ghost"
                    disabled={busy || selected.academic_review_note.trim().length < 15}
                    onClick={() => void run(
                      () => staffPost(`/contributions/${idPath(selected.id)}/`, {
                        field: 'academic_review_note',
                        note: selected.academic_review_note,
                      }),
                      'Academic rationale saved.',
                    )}
                  >
                    Save academic rationale
                  </button>}
                  {academicCanApprove && (
                    <button
                      className="button"
                      disabled={busy || selected.academic_review_note.trim().length < 15}
                      onClick={() => void run(
                        () => staffPost(`/contributions/${idPath(selected.id)}/action/`, { action: 'approve' }),
                        'Academically approved. The contribution remains private; no question or source is published.',
                      )}
                    >
                      Academic approval
                    </button>
                  )}
                  {canReviewAcademic && selected.academic_review_note.trim().length >= 15 && <button
                    className="button ghost"
                    disabled={busy}
                    onClick={() => void run(
                      () => staffPost(`/contributions/${idPath(selected.id)}/action/`, { action: 'reject' }),
                      'Submission rejected.',
                    )}
                  >
                    Reject
                  </button>}
                </div>
              )}
              {selected.state === 'rights_hold' && (
                <p className="muted tiny">
                  Academic approval is unavailable while the rights hold remains active. An authorized content reviewer may reject the submission.
                </p>
              )}
              {!canEditAcademic && selected.state !== 'approved' && (
                <p className="muted tiny">Your role has read-only access to academic review.</p>
              )}

              {canReviewAcademic && selected.state !== 'withdrawn' && selected.state !== 'rejected' && (
                <button
                  className="button ghost"
                  disabled={busy}
                  onClick={() => void run(
                    () => staffPost(`/contributions/${idPath(selected.id)}/action/`, { action: 'withdraw' }),
                    'Contribution withdrawn.',
                  )}
                >
                  Withdraw contribution
                </button>
              )}

              <h3 style={{ marginTop: 18 }}>Decision history</h3>
              {selected.decisions.length === 0 ? (
                <p className="muted tiny">No recorded decisions yet.</p>
              ) : (
                <ol>
                  {selected.decisions.map((decision, index) => (
                    <li key={`${decision.created_at}-${index}`}>
                      {decision.action}: {decision.rationale}
                    </li>
                  ))}
                </ol>
              )}
            </>
          )}
        </section>
      </div>
    </StaffFrame>
  );
}
