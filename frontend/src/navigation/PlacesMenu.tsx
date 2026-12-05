/** A menu button listing the places of the network: arrows move, Enter chooses, Escape closes. */
import { useEffect, useRef, useState, type KeyboardEvent } from 'react';

import type { Place } from './places';

interface Props {
  /** Undefined while the geometry is still loading. */
  readonly places: readonly Place[] | undefined;
  readonly onSelect: (place: Place) => void;
}

export function PlacesMenu({ places, onSelect }: Props) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const button = useRef<HTMLButtonElement>(null);
  const items = useRef<(HTMLButtonElement | null)[]>([]);
  const count = places?.length ?? 0;

  useEffect(() => {
    if (open) items.current[active]?.focus();
  }, [open, active]);
  // another network: start again from the top
  useEffect(() => {
    setOpen(false);
    setActive(0);
  }, [places]);

  const close = () => {
    setOpen(false);
    button.current?.focus();
  };

  const openAt = (index: number) => {
    setActive(index);
    setOpen(true);
  };

  const onKeyDown = (event: KeyboardEvent) => {
    if (!open) {
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault();
        openAt(event.key === 'ArrowDown' ? 0 : count - 1);
      }
      return;
    }
    const moves: Readonly<Record<string, number>> = {
      ArrowDown: (active + 1) % count,
      ArrowUp: (active - 1 + count) % count,
      Home: 0,
      End: count - 1,
    };
    const next = moves[event.key];
    if (next !== undefined) {
      event.preventDefault();
      setActive(next);
    } else if (event.key === 'Escape') {
      event.preventDefault();
      close();
    } else if (event.key === 'Tab') {
      setOpen(false);
    }
  };

  return (
    <div
      className="relative"
      onKeyDown={onKeyDown}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
    >
      <button
        ref={button}
        type="button"
        className="btn-secondary"
        aria-haspopup="menu"
        aria-expanded={open}
        disabled={count === 0}
        onClick={() => {
          if (open) setOpen(false);
          else openAt(0);
        }}
      >
        Places ▾
      </button>
      {open && places && (
        <ul
          role="menu"
          aria-label="Places"
          className="absolute left-0 top-full z-30 mt-1 max-h-96 w-64 overflow-y-auto rounded-lg border border-border bg-raised p-1"
        >
          {places.map((place, index) => (
            <li key={place.id} role="none">
              <button
                ref={(element) => {
                  items.current[index] = element;
                }}
                type="button"
                role="menuitem"
                tabIndex={index === active ? 0 : -1}
                className="min-h-touch w-full rounded px-3 text-left hover:bg-panel focus:bg-panel focus:outline focus:outline-2 focus:outline-accent"
                onClick={() => {
                  onSelect(place);
                  close();
                }}
              >
                {place.label}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
