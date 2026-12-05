import { useToasts } from './toasts';

export function Toaster() {
  const { toasts, dismiss } = useToasts();
  return (
    <div
      className="fixed bottom-4 right-4 z-50 flex w-80 max-w-[calc(100vw-2rem)] flex-col gap-2"
      aria-live="polite"
    >
      {toasts.map((t) => (
        <div
          key={t.id}
          role={t.kind === 'error' ? 'alert' : 'status'}
          className={`flex items-start gap-2 rounded-lg border bg-raised p-3 text-sm ${
            t.kind === 'error' ? 'border-bad' : 'border-good'
          }`}
        >
          <span className="flex-1">{t.text}</span>
          <button
            type="button"
            className="text-muted hover:text-text"
            aria-label="Dismiss message"
            onClick={() => {
              dismiss(t.id);
            }}
          >
            ×
          </button>
        </div>
      ))}
    </div>
  );
}
