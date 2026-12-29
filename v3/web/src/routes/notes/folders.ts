/** The folders of a memory as a tree, and which notes a folder holds. */
import type { NoteSummary } from "../../lib/api/client";

export interface FolderNode {
  /** The last part of the path, as the tree shows it. */
  name: string;
  path: string;
  /** Notes in this folder and every one below it. */
  count: number;
  children: FolderNode[];
}

/** Notes an AI app captured wait here to be sorted, so it comes first. */
export const INBOX = "inbox";

export function isIn(folder: string, parent: string): boolean {
  return parent === "" || folder === parent || folder.startsWith(`${parent}/`);
}

export function folderTree(notes: Pick<NoteSummary, "folder">[]): FolderNode[] {
  const root: FolderNode = { name: "", path: "", count: 0, children: [] };
  const byPath = new Map<string, FolderNode>([["", root]]);
  const nodeAt = (path: string): FolderNode => {
    const known = byPath.get(path);
    if (known) return known;
    const cut = path.lastIndexOf("/");
    const node: FolderNode = { name: path.slice(cut + 1), path, count: 0, children: [] };
    byPath.set(path, node);
    nodeAt(cut < 0 ? "" : path.slice(0, cut)).children.push(node);
    return node;
  };
  for (const { folder } of notes) {
    if (!folder) continue;
    const parts = folder.split("/");
    parts.forEach((_, index) => (nodeAt(parts.slice(0, index + 1).join("/")).count += 1));
  }
  const byName = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
  for (const node of byPath.values()) {
    node.children.sort(
      (a, b) =>
        Number(b.path === INBOX) - Number(a.path === INBOX) || byName.compare(a.name, b.name),
    );
  }
  return root.children;
}

/** The folders to open so that `path` shows what is in it: the way there, the
 * folder itself, and on through every folder that is the only one where it
 * is, so an import does not hide behind one click after the other. */
export function openTo(tree: FolderNode[], path: string): string[] {
  const open = [...ancestors(path), path];
  let level = tree;
  for (const step of open) level = level.find((node) => node.path === step)?.children ?? level;
  while (level.length === 1 && level[0].children.length > 0) {
    open.push(level[0].path);
    level = level[0].children;
  }
  return open;
}

export function ancestors(path: string): string[] {
  const parts = path.split("/");
  return parts.slice(0, -1).map((_, index) => parts.slice(0, index + 1).join("/"));
}
