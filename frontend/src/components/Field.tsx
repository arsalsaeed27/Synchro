import { useId, type ReactNode } from 'react';

export interface ControlProps {
  readonly id: string;
  readonly 'aria-invalid': boolean;
  readonly 'aria-describedby': string | undefined;
}

interface Props {
  readonly label: string;
  readonly error?: string | undefined;
  readonly hint?: string;
  /** Receives the attributes that tie the control to its label and messages. */
  readonly children: (control: ControlProps) => ReactNode;
}

export function Field({ label, error, hint, children }: Props) {
  const id = useId();
  const noteId = error || hint ? `${id}-note` : undefined;
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      {children({ id, 'aria-invalid': Boolean(error), 'aria-describedby': noteId })}
      {noteId && (
        <p id={noteId} className={`text-xs ${error ? 'text-bad-light' : 'text-muted'}`}>
          {error ?? hint}
        </p>
      )}
    </div>
  );
}
