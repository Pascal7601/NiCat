'use client';

import Link from 'next/link';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  ClipboardCheck,
  CloudUpload,
  FileCheck2,
  FileText,
  FolderOpen,
  Info,
  LockKeyhole,
  ShieldCheck,
  Trash2,
} from 'lucide-react';
import { Shell, Heading } from '@/components/Shell';
import { clientRequest } from '@/lib/client';
import styles from './documents.module.css';
import { useStudent } from '@/components/StudentSession';
import { useRequest } from '@/components/RequestState';
import { historyPath, progress, statusLabel, type DocumentItem } from '@/lib/uploads';

type Programme = { id: string; name: string; university: string };
type Unit = { id: string; title: string };
type OldNote = { id: string; title: string; unit_title: string; state: string };
const MAX_BYTES = 8 * 1024 * 1024;
const UNLISTED_UNIT = '__unlisted__';

function statusClass(state: string): string {
  if (state === 'published' || state === 'approved_for_questions') return styles.stateApproved;
  if (['rejected', 'processing_error', 'failed', 'blocked', 'declined'].includes(state)) return styles.stateError;
  if (state === 'rights_hold' || state === 'needs_mapping') return styles.stateWarning;
  if (state === 'withdrawn') return styles.stateNeutral;
  return styles.statePending;
}

function readableSize(bytes: number): string {
  return bytes >= 1024 * 1024
    ? `${(bytes / (1024 * 1024)).toFixed(1)} MB`
    : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

export default function DocumentContributePage() {
  const features = useStudent()?.features;
  const old = useRequest<{ items: OldNote[] }>(
    features?.old_notes ? '/api/nicat/contributions/' : null,
  );
  const [mode, setMode] = useState<'file' | 'paste'>('file');
  const [notes, setNotes] = useState('');
  const [historyError, setHistoryError] = useState('');
  const [unitLoading, setUnitLoading] = useState(false);
  const [reload, setReload] = useState(0);
  const canUpload = !!features?.uploads;
  const paste = mode === 'paste';
  const [programmes, setProgrammes] = useState<Programme[]>([]);
  const [units, setUnits] = useState<Unit[]>([]);
  const [programme, setProgramme] = useState('');
  const [unit, setUnit] = useState('');
  const [suggestedUnitTitle, setSuggestedUnitTitle] = useState('');
  const [suggestedUnitCode, setSuggestedUnitCode] = useState('');
  const [yearNumber, setYearNumber] = useState('');
  const [semesterNumber, setSemesterNumber] = useState('');
  const [provider, setProvider] = useState('');
  const [title, setTitle] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [rightsBasis, setRightsBasis] = useState('permission');
  const [rightsEvidence, setRightsEvidence] = useState('');
  const [owner, setOwner] = useState('');
  const [kind, setKind] = useState('original_notes');
  const own = kind === 'original_notes';
  const providerName =
    provider === 'gemini' ? 'Google Gemini' : provider === 'openai' ? 'OpenAI' : 'local preview';
  const needsUnitMapping = unit === UNLISTED_UNIT;
  const sendsToProvider = Boolean(provider && !needsUnitMapping);
  const [generate, setGenerate] = useState(false);
  const [items, setItems] = useState<DocumentItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const fileInputRef = useRef<HTMLInputElement>(null);

  async function loadHistory() {
    try {
      const data = await clientRequest<{ items: DocumentItem[] }>(historyPath);
      setItems(data.items);
      setHistoryError('');
    } catch {
      setHistoryError(
        'Could not refresh submissions. Your most recent changes may take a moment to appear.',
      );
    }
  }

  useEffect(() => {
    if (new URLSearchParams(window.location.search).get('mode') === 'paste') setMode('paste');
    if (window.location.hash === '#submissions')
      document.getElementById('submissions')?.scrollIntoView();
    if (!canUpload) {
      setLoading(false);
      return;
    }
    let active = true;
    setLoading(true);
    setError('');
    void loadHistory();
    clientRequest<{ items: Programme[]; ai_provider: string }>(historyPath + 'programmes/')
      .then((data) => {
        if (!active) return;
        setProgrammes(data.items);
        setProvider(data.ai_provider);
        if (!data.items.length)
          setError('No programmes have been added yet. Ask staff to set up your programme.');
      })
      .catch(() => {
        if (active) setError('Could not load programmes. Please try again.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [canUpload, reload]);

  useEffect(() => {
    setUnits([]);
    setUnit('');
    setSuggestedUnitTitle('');
    setSuggestedUnitCode('');
    setYearNumber('');
    setSemesterNumber('');
    if (!programme) {
      setUnitLoading(false);
      return;
    }
    let active = true;
    setUnitLoading(true);
    setError('');
    clientRequest<{ items: Unit[] }>(
      historyPath + 'programmes/' + encodeURIComponent(programme) + '/units/',
    )
      .then((data) => {
        if (active) setUnits(data.items);
      })
      .catch(() => {
        if (active) setError('Could not load units. Please try again.');
      })
      .finally(() => {
        if (active) setUnitLoading(false);
      });
    return () => {
      active = false;
    };
  }, [programme, reload]);

  useEffect(() => {
    if (
      !items.some(
        (item) =>
          item.state === 'pending_scan' ||
          (item.state === 'processing_error' && item.scan_state === 'error') ||
          ['queued', 'running', 'review', 'ready_to_import'].includes(item.question_status ?? ''),
      )
    )
      return;
    const timer = window.setInterval(() => {
      if (!document.hidden && !busy) void loadHistory();
    }, 12000);
    return () => window.clearInterval(timer);
  }, [items, busy]);

  function chooseFile(next: File | null) {
    setError('');
    setGenerate(false);
    if (next && next.size > MAX_BYTES) {
      setFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      setError('The file is larger than 8 MB. Please select a smaller PDF or TXT document.');
      return;
    }
    if (next && !/\.(pdf|txt)$/i.test(next.name)) {
      setFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      setError('Only PDF and TXT files are accepted.');
      return;
    }
    setFile(next);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const upload = paste
        ? new File([notes.trim()], 'Revision notes.txt', { type: 'text/plain' })
        : file;
      const validUnitSelection = needsUnitMapping
        ? suggestedUnitTitle.trim().length >= 4
        : Boolean(unit);
      if (
        !upload ||
        !programme ||
        !validUnitSelection ||
        !generate ||
        (paste && notes.trim().length < 100)
      ) {
        throw new Error(
          needsUnitMapping
            ? 'Enter the missing unit name and authorize question drafting.'
            : 'Select a programme and unit, then authorize question drafting.',
        );
      }
      const body = new FormData();
      const fields: Record<string, string> = {
        programme_id: programme,
        ...(needsUnitMapping
          ? {
              suggested_unit_title: suggestedUnitTitle.trim(),
              ...(suggestedUnitCode.trim()
                ? { suggested_unit_code: suggestedUnitCode.trim() }
                : {}),
              ...(yearNumber ? { year_number: yearNumber } : {}),
              ...(semesterNumber ? { semester_number: semesterNumber } : {}),
            }
          : { unit_id: unit }),
        title: title.trim() || (upload.name.length >= 5 ? upload.name.slice(0, 180) : 'Study material'),
        document_type: kind,
        rights_basis: own ? 'own_work' : rightsBasis,
        rights_evidence: own ? '' : rightsEvidence,
        author_or_owner: own ? 'Uploader' : owner,
        permit_question_generation: String(generate),
        ...(sendsToProvider ? { ai_consent_provider: provider } : {}),
      };
      for (const [key, value] of Object.entries(fields)) {
        if (value) body.append(key, value);
      }
      body.append('file', upload, upload.name);
      const response = await fetch('/api/nicat/document-upload', {
        method: 'POST',
        body,
        credentials: 'same-origin',
        cache: 'no-store',
      });
      const payload: unknown = await response.json().catch(() => ({}));
      if (!response.ok) {
        const obj = payload && typeof payload === 'object' ? (payload as Record<string, unknown>) : {};
        throw new Error(
          typeof obj.message === 'string'
            ? obj.message
            : typeof obj.detail === 'string'
              ? obj.detail
              : String(Object.values(obj).flat()[0] ?? 'Upload failed'),
        );
      }
      setNotice(
        needsUnitMapping
          ? `Material received. We will scan it and ask academic staff to verify ${suggestedUnitTitle.trim()} before rights and academic review. It will not be sent to an AI provider automatically.`
          : sendsToProvider
            ? 'Material received. We will scan it and prepare questions for review.'
            : 'Material received. It will be scanned and sent for staff rights and academic review before an authorized staff member can request question drafting. It will not be sent to an AI provider automatically.',
      );
      setNotes('');
      setFile(null);
      setTitle('');
      setUnit('');
      setSuggestedUnitTitle('');
      setSuggestedUnitCode('');
      setYearNumber('');
      setSemesterNumber('');
      setGenerate(false);
      setOwner('');
      setRightsEvidence('');
      if (fileInputRef.current) fileInputRef.current.value = '';
      await loadHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed');
    } finally {
      setBusy(false);
    }
  }

  async function withdraw(id: string, earlier = false) {
    if (
      busy ||
      !window.confirm(
        'Withdraw this submission? Any questions already published will stay in the bank.',
      )
    )
      return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await clientRequest(
        `/api/nicat/${earlier ? 'contributions' : 'document-intake'}/${encodeURIComponent(id)}/withdraw/`,
        {
          method: 'POST',
        },
      );
      if (earlier) old.retry();
      else await loadHistory();
      setNotice('Submission withdrawn.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not withdraw document.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Shell section="documents">
      <div className={styles.page}>
        <Heading
          eyebrow="NICAT · ACADEMIC CONTRIBUTIONS"
          title="Share study material"
          subtitle="Upload a file or paste text. Choose a listed unit or suggest a missing one; material stays private and is reviewed before questions are published."
        />

        {!canUpload && (
          <p className="empty">
            New submissions are currently unavailable.{' '}
            <Link className="text-link" href="/exams">
              Browse exams
            </Link>
          </p>
        )}
        {error && (
          <div className={styles.errorMessage} role="alert">
            <AlertCircle size={19} />
            <span>{error}</span>
            <button type="button" className="button ghost" onClick={() => setReload((n) => n + 1)}>
              Retry
            </button>
          </div>
        )}
        {notice && (
          <div className={styles.successMessage} role="status">
            <CheckCircle2 size={19} />
            <span>{notice}</span>
          </div>
        )}

        {canUpload && loading && (
          <p className="skeleton" role="status">
            Loading programmes…
          </p>
        )}
        {canUpload && !loading && programmes.length > 0 && (
          <div className={styles.workspace}>
            <form className={styles.formColumn} onSubmit={(event) => void submit(event)}>
              <section className={styles.sectionCard}>
                <header className={styles.sectionHeader}>
                  <div className={styles.sectionNumber}>01</div>
                  <div>
                    <h2>Academic details</h2>
                    <p>Help us match your document to the right programme and unit.</p>
                  </div>
                </header>
                <div className={styles.fields}>
                  <div className={styles.field}>
                    <label htmlFor="nicat-programme">
                      Programme <span className={styles.required}>*</span>
                    </label>
                    <select
                      id="nicat-programme"
                      required
                      value={programme}
                      onChange={(e) => setProgramme(e.target.value)}
                      disabled={loading}
                    >
                      <option value="">{loading ? 'Loading programmes…' : 'Choose a programme'}</option>
                      {programmes.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name} · {p.university}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className={styles.field}>
                    <label htmlFor="nicat-unit">
                      Unit / course <span className={styles.required}>*</span>
                    </label>
                    <select
                      id="nicat-unit"
                      required
                      value={unit}
                      onChange={(e) => setUnit(e.target.value)}
                      disabled={!programme || unitLoading}
                    >
                      <option value="">
                        {!programme
                          ? 'Select a programme first'
                          : unitLoading
                            ? 'Loading units…'
                            : !units.length
                              ? 'No units mapped yet — request one below'
                              : 'Choose a unit'}
                      </option>
                      {units.map((u) => (
                        <option key={u.id} value={u.id}>
                          {u.title}
                        </option>
                      ))}
                      <option value={UNLISTED_UNIT}>My unit / course is not listed</option>
                    </select>
                  </div>
                </div>
                {needsUnitMapping && (
                  <div className={styles.fields}>
                    <div className={styles.field}>
                      <label htmlFor="nicat-suggested-unit">
                        Unit / course name <span className={styles.required}>*</span>
                      </label>
                      <input
                        id="nicat-suggested-unit"
                        required
                        minLength={4}
                        maxLength={200}
                        value={suggestedUnitTitle}
                        onChange={(e) => setSuggestedUnitTitle(e.target.value)}
                        placeholder="e.g. Object-Oriented Programming"
                      />
                    </div>
                    <div className={styles.field}>
                      <label htmlFor="nicat-suggested-code">Unit code <span className={styles.optional}>Optional</span></label>
                      <input
                        id="nicat-suggested-code"
                        maxLength={50}
                        value={suggestedUnitCode}
                        onChange={(e) => setSuggestedUnitCode(e.target.value)}
                        placeholder="e.g. BBIT 2104"
                      />
                    </div>
                    <div className={styles.field}>
                      <label htmlFor="nicat-year">Year of study <span className={styles.optional}>Optional</span></label>
                      <input
                        id="nicat-year"
                        type="number"
                        min={1}
                        max={8}
                        step={1}
                        value={yearNumber}
                        onChange={(e) => setYearNumber(e.target.value)}
                      />
                    </div>
                    <div className={styles.field}>
                      <label htmlFor="nicat-semester">Semester <span className={styles.optional}>Optional</span></label>
                      <input
                        id="nicat-semester"
                        type="number"
                        min={1}
                        max={4}
                        step={1}
                        value={semesterNumber}
                        onChange={(e) => setSemesterNumber(e.target.value)}
                      />
                    </div>
                    <p className={styles.fieldHint}>
                      This is a suggestion, not an official catalogue entry. Academic staff must verify the unit and its curriculum placement before the document can proceed to review.
                    </p>
                  </div>
                )}
              </section>

              <section className={styles.sectionCard}>
                <header className={styles.sectionHeader}>
                  <div className={styles.sectionNumber}>02</div>
                  <div>
                    <h2>About your document</h2>
                    <p>Choose a file or paste text from your material.</p>
                  </div>
                </header>
                <div className={styles.fields}>
                  <div className={styles.field}>
                    <label htmlFor="nicat-document-title">
                      Document title <span className={styles.optional}>Optional</span>
                    </label>
                    <input
                      id="nicat-document-title"
                      minLength={5}
                      maxLength={180}
                      value={title}
                      onChange={(e) => setTitle(e.target.value)}
                      placeholder={paste ? 'Revision notes' : 'Defaults to the filename'}
                    />
                  </div>
                  <div className={styles.field}>
                    <label htmlFor="nicat-kind">
                      Document type <span className={styles.required}>*</span>
                    </label>
                    <select
                      id="nicat-kind"
                      value={kind}
                      onChange={(e) => {
                        setKind(e.target.value);
                        setGenerate(false);
                      }}
                    >
                      <option value="original_notes">My own revision notes</option>
                      <option value="licensed_notes">Licensed / authorized notes</option>
                      <option value="licensed_paper">Past paper with republication permission</option>
                      <option value="other_licensed">Other licensed material</option>
                    </select>
                  </div>
                  <div className={styles.field}>
                    <div
                      className="row wrap"
                      style={{ marginBottom: 16 }}
                      role="group"
                      aria-label="Submission method"
                    >
                      {(['file', 'paste'] as const).map((value) => (
                        <button
                          type="button"
                          key={value}
                          aria-pressed={mode === value}
                          className={mode === value ? 'button' : 'button ghost'}
                          onClick={() => {
                            if (mode !== value) {
                              setMode(value);
                              setGenerate(false);
                              setError('');
                              setFile(null);
                            }
                          }}
                        >
                          {value === 'file' ? 'Upload file' : 'Paste text'}
                        </button>
                      ))}
                    </div>
                    {paste ? (
                      <>
                        <label htmlFor="nicat-notes">Study material</label>
                        <textarea
                          id="nicat-notes"
                          className="field"
                          rows={8}
                          minLength={100}
                          maxLength={100000}
                          required
                          value={notes}
                          onChange={(e) => {
                            setNotes(e.target.value);
                            setGenerate(false);
                          }}
                        />
                        <p className={styles.fieldHint}>
                          {notes.trim().length.toLocaleString()} characters · Minimum 100. We process
                          pasted text as a private TXT file.
                        </p>
                      </>
                    ) : (
                      <>
                        <label htmlFor="nicat-document-file">
                          Upload your file <span className={styles.required}>*</span>
                        </label>
                        <div className={styles.uploadZone}>
                          <div className={styles.uploadIcon}>
                            <CloudUpload size={25} />
                          </div>
                          <div className={styles.uploadDetails}>
                            <strong>{file ? file.name : 'Choose a PDF or TXT document'}</strong>
                            <p>
                              {file
                                ? `${readableSize(file.size)} selected`
                                : 'Maximum file size 8 MB · Original is stored privately'}
                            </p>
                          </div>
                          <input
                            id="nicat-document-file"
                            ref={fileInputRef}
                            type="file"
                            accept=".pdf,.txt,application/pdf,text/plain"
                            required
                            onChange={(e) => chooseFile(e.target.files?.[0] ?? null)}
                          />
                        </div>
                      </>
                    )}
                    <p className={styles.fieldHint}>
                      Files are checked before processing. Do not upload documents containing student
                      IDs, private grades, or unnecessary personal data.
                    </p>
                  </div>
                </div>
              </section>

              <section className={styles.sectionCard}>
                <header className={styles.sectionHeader}>
                  <div className={styles.sectionNumber}>03</div>
                  <div>
                    <h2>Permission to use this material</h2>
                  </div>
                </header>
                {!own && (
                  <div className={styles.fields}>
                    <div className={styles.field}>
                      <label htmlFor="nicat-owner">Author or rights holder</label>
                      <input
                        id="nicat-owner"
                        value={owner}
                        onChange={(e) => setOwner(e.target.value)}
                        minLength={2}
                        maxLength={180}
                        required
                      />
                    </div>
                    <div className={styles.field}>
                      <label htmlFor="nicat-rights">Permission</label>
                      <select
                        id="nicat-rights"
                        value={rightsBasis}
                        onChange={(e) => setRightsBasis(e.target.value)}
                      >
                        <option value="permission">Permission from the owner</option>
                        <option value="open_license">Open licence</option>
                      </select>
                    </div>
                    <div className={styles.field}>
                      <label htmlFor="nicat-evidence">Permission or licence reference</label>
                      <input
                        id="nicat-evidence"
                        maxLength={1000}
                        required
                        value={rightsEvidence}
                        onChange={(e) => setRightsEvidence(e.target.value)}
                      />
                    </div>
                  </div>
                )}
                <div className={styles.permissionList}>
                  <label
                    className={`${styles.permissionItem} ${styles.permissionRequired}`}
                    htmlFor="nicat-permit-questions"
                  >
                    <input
                      id="nicat-permit-questions"
                      type="checkbox"
                      checked={generate}
                      onChange={(e) => setGenerate(e.target.checked)}
                      required
                    />
                    <span>
                      <strong>
                        {!sendsToProvider
                          ? own
                            ? 'I wrote these notes and authorize NiCat to use them for question drafting after review.'
                            : 'I have permission to share and reuse this material for question drafting.'
                          : own
                            ? 'I wrote these notes.'
                            : 'I have permission to share and reuse this material.'}
                      </strong>
                      <small>
                        {!sendsToProvider
                          ? 'This submission stays private and will not be sent to an AI provider automatically. Staff must verify the unit (if missing), review rights and academic suitability, and separately authorize any later AI processing.'
                          : provider === 'mock'
                            ? 'This is a local test. Questions cannot be published.'
                            : `I authorise NiCat to send extracted text to ${providerName} to prepare questions and to publish reviewed questions from this material.`}
                      </small>
                    </span>
                  </label>
                </div>
                <div className={styles.submitArea}>
                  <div className={styles.submitReassurance}>
                    <LockKeyhole size={17} /> The file stays private
                  </div>
                  <button
                    type="submit"
                    className={`button ${styles.submitButton}`}
                    disabled={
                      busy ||
                      (paste ? notes.trim().length < 100 : !file) ||
                      !programme ||
                      (needsUnitMapping ? suggestedUnitTitle.trim().length < 4 : !unit) ||
                      !generate
                    }
                  >
                    {busy ? 'Submitting…' : paste ? 'Submit text' : 'Upload document'}
                    {!busy && <ArrowRight size={17} />}
                  </button>
                </div>
              </section>
            </form>

            <aside className={styles.helpColumn} aria-label="How uploads work">
              <div className={styles.helpCard}>
                <div className={styles.helpTitle}>
                  <ClipboardCheck size={19} />
                  <h2>What happens next?</h2>
                </div>
                <ol className={styles.timeline}>
                  <li>
                    <span>1</span>
                    <div>
                      <strong>Private upload</strong>
                      <p>We receive your original file and keep it out of the public library.</p>
                    </div>
                  </li>
                  <li>
                    <span>2</span>
                    <div>
                      <strong>{sendsToProvider ? 'Question preparation' : 'Staff review and preparation'}</strong>
                      <p>
                        {sendsToProvider
                          ? `After a file scan, ${providerName} prepares question drafts from the material.`
                          : 'After scanning, staff verify the unit, rights and academic suitability. An authorized staff member can request source-grounded question drafts after approval.'}
                      </p>
                    </div>
                  </li>
                  <li>
                    <span>3</span>
                    <div>
                      <strong>{sendsToProvider ? 'Question review' : 'Independent review'}</strong>
                      <p>
                        {sendsToProvider
                          ? 'A reviewer checks each question and its answer before it can enter the question bank.'
                          : 'Rights and academic reviews happen before question drafting. Generated questions are then checked separately before publication.'}
                      </p>
                    </div>
                  </li>
                </ol>
              </div>
              <div className={styles.privacyCard}>
                <div className={styles.helpTitle}>
                  <ShieldCheck size={19} />
                  <h2>Your document stays protected</h2>
                </div>
                <p>
                  Your file stays out of the public library and AI Tutor. Withdrawing stops further
                  processing. It does not undo completed AI requests or remove questions already
                  published.
                </p>
                <div className={styles.privacyRule}>
                  <Info size={17} />
                  <span>Being the uploader does not automatically establish copyright ownership.</span>
                </div>
              </div>
            </aside>
          </div>
        )}

        {canUpload && (
          <section
            id="submissions"
            className={styles.historySection}
            aria-labelledby="nicat-history-heading"
          >
            <header className={styles.historyHeader}>
              <div className={styles.historyTitle}>
                <div className={styles.historyIcon}>
                  <FolderOpen size={22} />
                </div>
                <div>
                  <h2 id="nicat-history-heading">My submissions</h2>
                  <p>Track the review status of your uploaded materials.</p>
                </div>
              </div>
              <div className="row wrap">
                <span className={styles.historyCount}>
                  {items.length} {items.length === 1 ? 'submission' : 'submissions'}
                </span>
                <button
                  className="button ghost"
                  type="button"
                  disabled={busy || loading}
                  onClick={() => void loadHistory()}
                >
                  Refresh status
                </button>
              </div>
            </header>
            {historyError && (
              <p className="error" role="alert">
                {historyError}
              </p>
            )}
            {loading ? (
              <p role="status">Loading submissions…</p>
            ) : items.length === 0 ? (
              <div className={styles.emptyState}>
                <FileCheck2 size={30} />
                <h3>No submissions yet</h3>
                <p>Once you submit a document, its progress will appear here.</p>
              </div>
            ) : (
              <ul className={styles.historyList}>
                {items.map((d) => (
                  <li key={d.id} className={styles.historyItem}>
                    <div className={styles.fileBadge}>
                      <FileText size={20} />
                    </div>
                    <div className={styles.fileContent}>
                      <strong>{d.title}</strong>
                      <p>
                        {d.programme_title} <span aria-hidden="true">·</span>{' '}
                        {d.unit_title || d.suggested_unit_title || 'Unit pending mapping'}
                      </p>
                      <div className={styles.statusRow}>
                        <span
                          className={`${styles.statusBadge} ${statusClass(d.question_status ?? d.state)}`}
                        >
                          {statusLabel(d)}
                        </span>
                        {(['failed', 'blocked'].includes(d.question_status ?? '') ||
                          d.state === 'processing_error') && (
                          <small style={{ overflowWrap: 'anywhere' }}>Upload reference {d.id}</small>
                        )}
                        {d.question_counts && <span className={styles.scanText}>{progress(d)}</span>}
                        {d.state === 'rejected' && d.rejection_reason && (
                          <p className="muted tiny" style={{ marginTop: 8 }}>
                            Staff feedback: {d.rejection_reason}
                          </p>
                        )}
                        {d.possible_duplicate && (
                          <span className={styles.duplicateText}>
                            <AlertCircle size={13} /> Possible duplicate
                          </span>
                        )}
                      </div>
                    </div>
                    {d.state !== 'withdrawn' && (
                      <button
                        className={styles.withdrawButton}
                        type="button"
                        disabled={busy}
                        onClick={() => void withdraw(d.id)}
                        aria-label={`Withdraw ${d.title}`}
                      >
                        <Trash2 size={15} /> Withdraw
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {items.some((item) => item.question_counts?.published) && (
              <p className="muted" style={{ padding: '0 24px 16px' }}>
                Approved questions are in the question bank. They appear in practice exams when included
                in a published exam.
              </p>
            )}
          </section>
        )}
        {old.error && (
          <p role="alert" className="error">
            Earlier notes could not be loaded.{' '}
            <button className="button ghost" onClick={old.retry}>
              Retry
            </button>
          </p>
        )}
        {!!old.data?.items.length && (
          <details className="card">
            <summary>Earlier pasted notes ({old.data.items.length})</summary>
            <p>
              These notes retain their original permissions. They will not be sent to AI automatically.
            </p>
            {old.data.items.map((item) => (
              <div className="topic-row" key={item.id}>
                <div>
                  {item.title} · {item.unit_title} · {item.state.replaceAll('_', ' ')}
                </div>
                {item.state !== 'withdrawn' && (
                  <button
                    className="button ghost"
                    disabled={busy}
                    onClick={() => void withdraw(item.id, true)}
                  >
                    Withdraw
                  </button>
                )}
              </div>
            ))}
          </details>
        )}
        <div className={styles.footerLinks}>
          <Link href="/dashboard">
            Back to dashboard <ArrowRight size={15} />
          </Link>
        </div>
      </div>
    </Shell>
  );
}
