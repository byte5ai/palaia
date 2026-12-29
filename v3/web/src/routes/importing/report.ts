/** What an import report says, in the shape the page shows it. */
import type { ImportReasonKind, ImportReport } from "../../lib/api/client";

/** Folders named in the preview; the rest is one line. */
const FOLDERS_SHOWN = 5;

export interface FolderCount {
  /** `null`: notes outside every folder. */
  name: string | null;
  count: number;
}

/** The new notes by their folder in the other tool, largest first; empty when
 * there is nothing to tell apart. `more` counts the notes of the folders left
 * out. */
export function folders(report: ImportReport): { shown: FolderCount[]; more: number } {
  let paths = report.items
    .filter((item) => item.outcome === "created")
    .map((item) => item.source_path.split("/").slice(0, -1));
  // An export that sits in one folder says nothing by naming it.
  while (paths.length > 0 && paths[0]!.length > 0 && paths.every((p) => p[0] === paths[0]![0])) {
    paths = paths.map((path) => path.slice(1));
  }
  const counts = new Map<string | null, number>();
  for (const path of paths) counts.set(path[0] ?? null, (counts.get(path[0] ?? null) ?? 0) + 1);
  if (counts.size < 2) return { shown: [], more: 0 };
  const sorted = [...counts].map(([name, count]) => ({ name, count })).sort((a, b) => b.count - a.count);
  const shown = sorted.length > FOLDERS_SHOWN + 1 ? sorted.slice(0, FOLDERS_SHOWN) : sorted;
  const more = sorted.slice(shown.length).reduce((sum, folder) => sum + folder.count, 0);
  return { shown, more };
}

/** Kinds nobody misses: files that never were a note. */
const NOT_NOTES: ImportReasonKind[] = ["empty", "not_a_note", "not_memory"];
/** The order the kinds are told in: what the person may want to act on first. */
const ORDER: ImportReasonKind[] = [
  "missing",
  "failed",
  "changed",
  "locked",
  "unreadable",
  "other",
  "duplicate",
  "outdated",
  "empty",
  "not_a_note",
  "not_memory",
];

export interface LeftOutKind {
  kind: ImportReasonKind;
  names: string[];
  /** The hub's own words, where the kind says too little. */
  reasons: string[];
}

export interface LeftOut {
  kinds: LeftOutKind[];
  /** Notes that did not come along. */
  notes: number;
  /** Files that never were a note. */
  files: number;
}

export function leftOut(report: ImportReport): LeftOut {
  const lines = [
    ...report.skipped.map((skip) => ({ path: skip.source_path, reason: skip.reason })),
    ...report.items
      .filter((item) => item.outcome === "skipped")
      .map((item) => ({ path: item.source_path, reason: item.detail })),
  ];
  const found = new Map<ImportReasonKind, LeftOutKind>();
  for (const { path, reason } of lines) {
    const kind = report.reason_kinds?.[reason] ?? "other";
    const entry = found.get(kind) ?? { kind, names: [], reasons: [] };
    entry.names.push(path.replace(/\.md$/, ""));
    if (kind === "other" && !entry.reasons.includes(reason)) entry.reasons.push(reason);
    found.set(kind, entry);
  }
  const kinds = ORDER.flatMap((kind) => found.get(kind) ?? []);
  const count = (which: LeftOutKind[]) => which.reduce((sum, entry) => sum + entry.names.length, 0);
  return {
    kinds,
    notes: count(kinds.filter((entry) => !NOT_NOTES.includes(entry.kind))),
    files: count(kinds.filter((entry) => NOT_NOTES.includes(entry.kind))),
  };
}
