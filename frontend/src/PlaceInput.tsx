import { type KeyboardEvent, useEffect, useId, useState } from "react";
import { findPlaces, type Place } from "./api";

type Props = { label: string; text: string; onType: (text: string) => void; onPick: (place: Place) => void };

/** A text box with place suggestions: arrow keys to move, Enter to choose, Escape to close. */
export function PlaceInput({ label, text, onType, onPick }: Props) {
  const id = useId();
  const [places, setPlaces] = useState<Place[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);

  useEffect(() => {
    if (!open || text.trim().length < 3) return setPlaces([]);
    const stop = new AbortController();
    const wait = setTimeout(() => {
      findPlaces(text, stop.signal)
        .then((found) => {
          setPlaces(found);
          setActive(-1);
        })
        .catch(() => {}); // suggestions are a help; submitting reports real problems
    }, 250);
    return () => {
      clearTimeout(wait);
      stop.abort();
    };
  }, [text, open]);

  function pick(place: Place) {
    onPick(place);
    setOpen(false);
  }

  function onKeyDown(e: KeyboardEvent) {
    if (!open || !places.length) return;
    if (e.key === "ArrowDown") setActive((active + 1) % places.length);
    else if (e.key === "ArrowUp") setActive((active <= 0 ? places.length : active) - 1);
    else if (e.key === "Enter" && active >= 0) pick(places[active]);
    else if (e.key === "Escape") setOpen(false);
    else return;
    e.preventDefault();
  }

  const showing = open && places.length > 0;
  return (
    <div className="place">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        role="combobox"
        aria-expanded={showing}
        aria-controls={`${id}-list`}
        aria-autocomplete="list"
        aria-activedescendant={active >= 0 ? `${id}-${active}` : undefined}
        autoComplete="off"
        value={text}
        placeholder="City or address"
        onChange={(e) => {
          onType(e.target.value);
          setOpen(true);
        }}
        onFocus={(e) => e.target.select()}
        onBlur={() => setOpen(false)}
        onKeyDown={onKeyDown}
      />
      {showing && (
        <ul id={`${id}-list`} role="listbox" aria-label={`${label} suggestions`}>
          {places.map((p, i) => (
            <li key={p.label} id={`${id}-${i}`} role="option" aria-selected={i === active} onMouseDown={(e) => { e.preventDefault(); pick(p); }}>
              {p.label}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
