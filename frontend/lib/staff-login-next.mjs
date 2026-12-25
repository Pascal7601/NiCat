// Accept only application paths. Never send a post-login redirect to another origin.
const destinations = new Set([
  '/dashboard', '/practice', '/exams', '/results', '/review', '/revision', '/contribute', '/contribute/documents',
  '/staff', '/staff/exams', '/staff/sources', '/staff/questions', '/staff/review-questions', '/staff/documents',
  '/staff/tutor', '/staff/contributions', '/staff/followups', '/staff/generate', '/staff/past-papers',
]);
const detail = /^\/(?:attempts|exams|results)\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

export function staffReturnPath(search, fallback = '/dashboard') {
  const next = new URLSearchParams(search).get('next');
  if (!next) return fallback === '/staff' || fallback === '/review' ? fallback : '/dashboard';
  return destinations.has(next) || detail.test(next) ? next : '/dashboard';
}

// Public registration creates students. Carry only an approved student destination.
export function studentReturnQuery(search) {
  const path = staffReturnPath(search);
  if (path === '/dashboard' || path.startsWith('/staff') || path === '/review') return '';
  return '?next=' + encodeURIComponent(path);
}
