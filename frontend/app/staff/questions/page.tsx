'use client';

import Link from 'next/link';
import StaffFrame from '@/components/staff/StaffFrame';
import { useOverview } from '@/components/staff/StaffAccessGate';
import QuestionBrowser from '@/components/staff/QuestionBrowser';

export default function StaffQuestionBank() {
  const { permissions, tools } = useOverview();
  return (
    <StaffFrame
      title="Published question bank"
      description="Approved questions appear here immediately. Eligible questions can enter practice or be selected for a timed exam."
    >
      <div className="row wrap page-actions">
        {permissions.review_questions && (
          <Link className="button" href="/staff/review-questions">
            Review new questions
          </Link>
        )}
        {permissions.tutor && tools.tutor_enabled && (
          <Link className="button ghost" href="/staff/tutor">
            Tutor explanations
          </Link>
        )}
      </div>
      <QuestionBrowser />
    </StaffFrame>
  );
}
