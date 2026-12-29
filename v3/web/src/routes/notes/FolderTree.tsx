import { useState } from "react";

import { useLocale, useMessages } from "../../lib/i18n";
import { ChevronDownIcon, ChevronRightIcon } from "../../shell/icons";
import { ancestors, type FolderNode, INBOX, openTo } from "./folders";
import { notesMessages } from "./notes.messages";

/** The folders of a memory with how many notes each holds. Choosing one shows
 * its notes, the arrow beside it shows its folders. */
export function FolderTree({
  tree,
  total,
  current,
  onChoose,
}: {
  tree: FolderNode[];
  total: number;
  current: string | null;
  onChoose: (folder: string) => void;
}) {
  const t = useMessages(notesMessages);
  const locale = useLocale();
  const [open, setOpen] = useState(() => new Set(openTo(tree, current ?? "")));
  // A folder reached another way (a link, the list) is never hidden.
  const [shown, setShown] = useState(current);
  if (current !== shown) {
    setShown(current);
    if (current) setOpen((was) => new Set([...was, ...ancestors(current)]));
  }

  function toggle(path: string) {
    setOpen((was) => {
      const next = new Set(was);
      if (!next.delete(path)) next.add(path);
      return next;
    });
  }

  function row(label: string, path: string, count: number) {
    return (
      <button
        type="button"
        className={`folders__name${path === current ? " folders__name--on" : ""}`}
        aria-current={path === current ? "true" : undefined}
        title={path || undefined}
        onClick={() => {
          setOpen((was) => new Set([...was, ...openTo(tree, path)]));
          onChoose(path);
        }}
      >
        <span className="folders__label">{label}</span>
        <span className="folders__count">{count.toLocaleString(locale)}</span>
      </button>
    );
  }

  function branch(nodes: FolderNode[]) {
    return (
      <ul className="folders">
        {nodes.map((node) => {
          const isOpen = open.has(node.path);
          const label = node.path === INBOX ? t.toFile : node.name;
          return (
            <li key={node.path}>
              <div className="folders__row">
                {node.children.length > 0 ? (
                  <button
                    type="button"
                    className="folders__toggle"
                    aria-expanded={isOpen}
                    aria-label={t.subfolders(label)}
                    onClick={() => toggle(node.path)}
                  >
                    {isOpen ? (
                      <ChevronDownIcon className="icon icon--sm" />
                    ) : (
                      <ChevronRightIcon className="icon icon--sm" />
                    )}
                  </button>
                ) : (
                  <span className="folders__toggle" />
                )}
                {row(label, node.path, node.count)}
              </div>
              {isOpen && node.children.length > 0 ? branch(node.children) : null}
            </li>
          );
        })}
      </ul>
    );
  }

  return (
    <nav aria-label={t.folders}>
      <div className="folders__row">{row(t.allNotes, "", total)}</div>
      {branch(tree)}
    </nav>
  );
}
