import { useEffect, useMemo, useRef, useState } from "react";

import { Button } from "../../components";
import type { ListedNote } from "../../lib/api/client";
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
  byMeaning,
  writable,
  revision,
  onOpen,
  onMove,
  onDelete,
}: {
  notes: ListedNote[];
  /** The folder listed, left out of the folder shown under a title. */
  folder: string;
  title: string;
  /** The order given is the best one (a search), until a column is chosen. */
  ranked?: boolean;
  /** The paths of the notes a search found only by their meaning: their row
   * says so, as the words looked for are not in them. */
  byMeaning?: ReadonlySet<string>;
  writable: boolean;
  /** Counts the changes made to the notes: a choice ends with each. */
  revision: number;
  onOpen: (note: ListedNote) => void;
  onMove: (notes: ListedNote[]) => void;
  onDelete: (notes: ListedNote[]) => void;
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
    const order = (a: ListedNote, b: ListedNote) =>
      sort.by === "title"
        ? names.compare(a.title, b.title)
        : a.modified.localeCompare(b.modified) || names.compare(b.title, a.title);
    return kept.sort((a, b) => (sort.up ? order(a, b) : order(b, a)));
  }, [notes, type, tag, sort, locale]);

  // What the filter hides, or is gone, is not acted on.
  const selected = listed.filter((note) => chosen.has(note.path));
  const all = selected.length > 0 && selected.length === listed.length;
  const allBox = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (allBox.current) allBox.current.indeterminate = selected.length > 0 && !all;
  });

  function choose(path: string, range: boolean) {
    const from = listed.findIndex((note) => note.path === lastChosen.current);
    const to = listed.findIndex((note) => note.path === path);
    const next = new Set(chosen);
    const on = !next.has(path);
    const rows =
      range && from >= 0 ? listed.slice(Math.min(from, to), Math.max(from, to) + 1) : [listed[to]];
    for (const note of rows) {
      if (on) next.add(note.path);
      else next.delete(note.path);
    }
    lastChosen.current = path;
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
                        setChosen(all ? new Set() : new Set(listed.map((note) => note.path)))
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
                const place =
                  folder && note.folder.startsWith(`${folder}/`)
                    ? note.folder.slice(folder.length + 1)
                    : note.folder === folder
                      ? ""
                      : note.folder;
                const where = [byMeaning?.has(note.path) ? t.byMeaning : "", place]
                  .filter(Boolean)
                  .join(" · ");
                return (
                  <tr
                    key={note.path}
                    className={chosen.has(note.path) ? "table__row--selected" : undefined}
                  >
                    {writable ? (
                      <td className="notelist__box">
                        <input
                          type="checkbox"
                          aria-label={t.choose(note.title)}
                          checked={chosen.has(note.path)}
                          onChange={(event) =>
                            choose(note.path, (event.nativeEvent as MouseEvent).shiftKey)
                          }
                        />
                      </td>
                    ) : null}
                    <td className="notelist__title">
                      <button
                        type="button"
                        className="notelist__open"
                        title={note.title}
                        onClick={() => onOpen(note)}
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
