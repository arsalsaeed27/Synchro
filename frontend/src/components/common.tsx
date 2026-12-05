import type { ReactNode } from 'react';

import type { Run } from '@/api/types';
import { displayStatus, type Tone } from '@/lib/runStatus';

const TONES: Readonly<Record<Tone, string>> = {
  good: 'border-good text-good-light',
  bad: 'border-bad text-bad-light',
  info: 'border-info text-info',
  neutral: 'border-muted text-muted',
};

export function StatusPill({ run }: { run: Pick<Run, 'status' | 'paused' | 'error_message'> }) {
  const { label, tone } = displayStatus(run);
  return (
    <span className={`inline-block rounded-full border px-2 py-0.5 text-xs ${TONES[tone]}`}>
      {label}
    </span>
  );
}

export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="mb-4 flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-2xl font-bold">{title}</h1>
      <div className="flex flex-wrap gap-2">{children}</div>
    </header>
  );
}

export function Panel({
  title,
  children,
  className = '',
}: {
  title?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`panel ${className}`}>
      {title && <h2 className="mb-3 text-base font-semibold">{title}</h2>}
      {children}
    </section>
  );
}

export function Stat({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="rounded-lg border border-border bg-raised p-3">
      <p className="text-xs text-muted">{label}</p>
      <p className="font-heading text-2xl font-bold">{value}</p>
    </div>
  );
}

export function Pager({
  offset,
  limit,
  total,
  onChange,
}: {
  offset: number;
  limit: number;
  total: number;
  onChange: (offset: number) => void;
}) {
  return (
    <nav className="mt-3 flex items-center justify-between gap-3 text-sm" aria-label="Pages">
      <button
        type="button"
        className="btn-secondary"
        disabled={offset === 0}
        onClick={() => {
          onChange(Math.max(0, offset - limit));
        }}
      >
        Previous
      </button>
      <span className="text-muted">
        {total === 0 ? 0 : offset + 1}–{Math.min(total, offset + limit)} of {total}
      </span>
      <button
        type="button"
        className="btn-secondary"
        disabled={offset + limit >= total}
        onClick={() => {
          onChange(offset + limit);
        }}
      >
        Next
      </button>
    </nav>
  );
}
