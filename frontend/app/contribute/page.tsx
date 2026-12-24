import { redirect } from 'next/navigation';

export default function ContributePage() {
  redirect('/contribute/documents?mode=paste');
}
