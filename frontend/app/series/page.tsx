import type { Metadata } from 'next';
import Discover from '@/components/Discover';

export const metadata: Metadata = { title: 'Series on MovieBox' };

export default function Series() {
  return <Discover kind="series" />;
}
