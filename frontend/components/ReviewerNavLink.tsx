'use client';

import Link from 'next/link';
import { ClipboardCheck, PanelsTopLeft } from 'lucide-react';
import { useStudent } from './StudentSession';

export default function ReviewerNavLink({ selected }: { selected: boolean }) {
  const user = useStudent();
  return (
    <>
      {user?.features.workspace && (
        <Link className="nav-link" href="/staff">
          <PanelsTopLeft size={18} aria-hidden="true" /> Staff workspace
        </Link>
      )}
      {user?.can_review_written && (
        <Link
          href="/review"
          className={selected ? 'nav-link selected' : 'nav-link'}
          aria-current={selected ? 'page' : undefined}
        >
          <ClipboardCheck size={18} aria-hidden="true" /> Mark answers
        </Link>
      )}
    </>
  );
}
