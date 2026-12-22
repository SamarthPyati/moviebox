'use client';
import { useEffect } from 'react';
import { api } from '@/lib/api';

/** Tells the server that a page is still open, since it quits when unused (see movietime). */
export default function CheckIn() {
  useEffect(() => {
    const timer = setInterval(api.checkIn, 60_000);
    return () => clearInterval(timer);
  }, []);
  return null;
}
