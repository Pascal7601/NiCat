export const historyPath = '/api/nicat/document-intake/';

export type DocumentItem = {
  id: string;
  title: string;
  programme_title: string;
  unit_title: string;
  suggested_unit_title: string;
  state: string;
  question_status: string | null;
  scan_state: string;
  extraction_state: string;
  question_counts?: { total: number; pending: number; approved: number; published: number; declined: number } | null;
  possible_duplicate: boolean;
  created_at: string;
  rejection_reason?: string | null;
};

const labels: Record<string, string> = {
  pending_scan: 'Waiting for file scan',
  queued: 'Waiting for AI',
  running: 'Preparing questions',
  review: 'Questions awaiting review',
  ready_to_import: 'Questions approved; waiting for staff publication',
  published: 'Approved questions added to the bank',
  declined: 'No questions approved',
  failed: 'Could not prepare questions. Ask staff to retry using your upload reference.',
  blocked: 'Processing stopped. Ask staff to check your upload reference.',
  needs_mapping: 'Unit / course awaiting academic verification',
  pending_review: 'Awaiting rights and academic review',
  rights_hold: 'Rights clarification required',
  approved_for_questions: 'Approved for question drafting',
  rejected: 'Rejected',
  withdrawn: 'Withdrawn',
  processing_error: 'Processing needs staff attention',
};

export function statusLabel(item: DocumentItem) {
  if (item.state === 'processing_error' && item.extraction_state === 'error') {
    return 'Could not read the text. Upload a clearer copy or paste at least 100 characters of text.';
  }
  if (item.state === 'processing_error' && item.scan_state === 'error')
    return 'The scanner will retry automatically. No need to upload again.';
  if (item.state === 'rejected' && item.scan_state === 'blocked') return 'File blocked during scanning';
  if (item.state === 'pending_scan' && item.scan_state === 'processing') return 'Scanning file';
  if (item.question_status)
    return labels[item.question_status] ?? 'Processing questions';
  return labels[item.state] ?? 'Checking submission';
}

export function progress(item: DocumentItem) {
  const counts = item.question_counts;
  if (!counts) return '';
  return [
    counts.published + ' published',
    counts.pending ? counts.pending + ' awaiting review' : '',
    counts.approved ? counts.approved + ' approved · awaiting import' : '',
    counts.declined ? counts.declined + ' declined' : '',
  ]
    .filter(Boolean)
    .join(' · ');
}
