import { useEffect, useMemo, useRef, useState } from "react";

import { Button } from "../../components";
import type { NoteSummary } from "../../lib/api/client";
import { exactTime, shortDateTime } from "../../lib/format";
import { useLocale, useMessages } from "../../lib/i18n";
import { ChevronDownIcon, ChevronUpIcon } from "../../shell/icons";
import { notesMessages } from "./notes.messages";

/** Rows drawn at once: a page stays quick with thousands of notes. */
const STEP = 100;

type SortKey = "title" | "modified";

/**
 * The notes of a folder or a search as a table to work with: sort, narrow by
 * type and tag, choose some or all, then move or delete them.
 *
 * Mount it with a `key` for what it lists: a choice never outlives the list
 * it was made in.
 */
export function NoteList({
  notes,
  folder,
  title,
  ranked = false,
  writable,
  revision,
  onOpen,
  onMove,
  onDelete,
}: {
  notes: NoteSummary[];
  /** The folder listed, left out of the folder shown under a title. */
  folder: string;
  title: string;
  /** The order given is the best one (a search), until a column is chosen. */
  ranked?: boolean;
  writable: boolean;
  /** Counts the changes made to the notes: a choice ends with each. */
  revision: number;
  onOpen: (permalink: string) => void;
  onMove: (notes: NoteSummary[]) => void;
  onDelete: (notes: NoteSummary[]) => void;
}) {
  const t = useMessages(notesMessages);
  const locale = useLocale();
  const [sort, setSort] = useState<{ by: SortKey; up: boolean } | null>(
    ranked ? null : { by: "modified", up: false },
  );
  const [type, setType] = useState("");
  const [tag, setTag] = useState("");
  const [chosen, setChosen] = useState<ReadonlySet<string>>(new Set());
  const [seen, setSeen] = useState(revision);
  if (revision !== seen) {
    setSeen(revision);
    setChosen(new Set());
  }
  const [limit, setLimit] = useState(STEP);
  const lastChosen = useRef<string | null>(null);

  const types = useMemo(() => distinct(notes.map((note) => note.type)), [notes]);
  const tags = useMemo(() => distinct(notes.flatMap((note) => note.tags)), [notes]);

  const listed = useMemo(() => {
    const kept = notes.filter(
      (note) => (!type || note.type === type) && (!tag || note.tags.includes(tag)),
    );
    if (!sort) return kept;
    const names = new Intl.Collator(locale, { numeric: true, sensitivity: "base" });
    const order = (a: NoteSummary, b: NoteSummary) =>
      sort.by === "title"
        ? names.compare(a.title, b.title)
        : a.modified.localeCompare(b.modified) || names.compare(b.title, a.title);
    return kept.sort((a, b) => (sort.up ? order(a, b) : order(b, a)));
  }, [notes, type, tag, sort, locale]);

  // What the filter hides, or is gone, is not acted on.
  const selected = listed.filter((note) => chosen.has(note.permalink));
  const all = selected.length > 0 && selected.length === listed.length;
  const allBox = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (allBox.current) allBox.current.indeterminate = selected.length > 0 && !all;
  });

  function choose(permalink: string, range: boolean) {
    const from = listed.findIndex((note) => note.permalink === lastChosen.current);
    const to = listed.findIndex((note) => note.permalink === permalink);
    const next = new Set(chosen);
    const on = !next.has(permalink);
    const rows =
      range && from >= 0 ? listed.slice(Math.min(from, to), Math.max(from, to) + 1) : [listed[to]];
    for (const note of rows) {
      if (on) next.add(note.permalink);
      else next.delete(note.permalink);
    }
    lastChosen.current = permalink;
    setChosen(next);
  }

  function header(by: SortKey, label: string, firstUp: boolean) {
    const active = sort?.by === by;
    const Arrow = sort?.up ? ChevronUpIcon : ChevronDownIcon;
    return (
      <th
        scope="col"
        className={`notelist__${by}`}
        aria-sort={active ? (sort.up ? "ascending" : "descending") : undefined}
      >
        <button
          type="button"
          className="notelist__sort"
          onClick={() => setSort({ by, up: active ? !sort.up : firstUp })}
        >
          {label}
          {active ? <Arrow className="icon icon--sm" /> : null}
        </button>
      </th>
    );
  }

  function filter(label: string, every: string, value: string, set: (v: string) => void, all: string[]) {
    if (all.length < 2) return null;
    return (
      <select
        className="vaultpick notelist__filter"
        aria-label={label}
        value={value}
        onChange={(event) => set(event.target.value)}
      >
        <option value="">{every}</option>
        {all.map((item) => (
          <option key={item} value={item}>
            {item}
          </option>
        ))}
      </select>
    );
  }

  return (
    <>
      <div className="pane__head notelist__head">
        {selected.length > 0 ? (
          <>
            <span aria-live="polite">{t.chosen(selected.length, locale)}</span>
            <span className="notelist__actions">
              <Button size="sm" onClick={() => onMove(selected)}>
                {t.move}
              </Button>
              <Button size="sm" onClick={() => onDelete(selected)}>
                {t.delete}
              </Button>
              <Button size="sm" variant="plain" onClick={() => setChosen(new Set())}>
                {t.unchoose}
              </Button>
            </span>
          </>
        ) : (
          <>
            <span className="notelist__title" title={folder || undefined}>
              {title}
            </span>
            <span className="notelist__actions">
              {filter(t.type, t.everyType, type, setType, types)}
              {filter(t.tag, t.everyTag, tag, setTag, tags)}
            </span>
          </>
        )}
      </div>
      <div className="notelist scrollpane">
        {listed.length === 0 ? (
          <p className="notelist__none t-sm t-muted">{t.nothingHere}</p>
        ) : (
          <table className="table table--flush notelist__table">
            <caption className="sr-only">{title}</caption>
            <thead>
              <tr>
                {writable ? (
                  <th scope="col" className="notelist__box">
                    <input
                      ref={allBox}
                      type="checkbox"
                      aria-label={t.chooseAll}
                      checked={all}
                      onChange={() =>
                        setChosen(all ? new Set() : new Set(listed.map((note) => note.permalink)))
                      }
                    />
                  </th>
                ) : null}
                {header("title", t.titleColumn, true)}
                {header("modified", t.changedColumn, false)}
              </tr>
            </thead>
            <tbody>
              {listed.slice(0, limit).map((note) => {
                const where =
                  folder && note.folder.startsWith(`${folder}/`)
                    ? note.folder.slice(folder.length + 1)
                    : note.folder === folder
                      ? ""
                      : note.folder;
                return (
                  <tr
                    key={note.permalink}
                    className={chosen.has(note.permalink) ? "table__row--selected" : undefined}
                  >
                    {writable ? (
                      <td className="notelist__box">
                        <input
                          type="checkbox"
                          aria-label={t.choose(note.title)}
                          checked={chosen.has(note.permalink)}
                          onChange={(event) =>
                            choose(note.permalink, (event.nativeEvent as MouseEvent).shiftKey)
                          }
                        />
                      </td>
                    ) : null}
                    <td className="notelist__title">
                      <button
                        type="button"
                        className="notelist__open"
                        title={note.title}
                        onClick={() => onOpen(note.permalink)}
                      >
                        {note.title}
                      </button>
                      {where ? <span className="notelist__where">{where}</span> : null}
                    </td>
                    <td
                      className="notelist__modified"
                      title={note.modified ? exactTime(note.modified, locale) : undefined}
                    >
                      {note.modified ? shortDateTime(note.modified, undefined, locale) : ""}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
        {listed.length > limit ? (
          <div className="notelist__more">
            <Button size="sm" onClick={() => setLimit(limit + STEP)}>
              {t.showMore}
            </Button>
            <span className="t-meta">{t.shownOf(limit, listed.length, locale)}</span>
          </div>
        ) : null}
      </div>
    </>
  );
}

function distinct(values: string[]): string[] {
  return [...new Set(values.filter(Boolean))].sort((a, b) => a.localeCompare(b));
}
