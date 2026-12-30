/**
 * Memories › Browse: the memory picker and search, the folders of the memory,
 * and beside them either the notes of the chosen folder (`notes/NoteList`) or
 * the open note with what is known about it (fields, links, history).
 *
 * Memory, folder and note are in the address, so the browser's back button
 * leads from a note to its list and from a folder to the one before.
 *
 * States, each with its own words — an error is never shown as "empty"
 * (report §5.7): loading (skeleton), couldn't load (ErrorState with Try
 * again), no memories yet (EmptyState with Create memory), and the browser.
 *
 * Honest simplifications: a note's text renders as plain text; the local graph is one hop.
 *
 * `VaultView` is keyed by `vaultKey` and `NotePane` by `permalink`: React
 * remounts each with fresh state on a switch, rather than an effect
 * resetting the previous one's state by hand.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useSearchParams } from "react-router-dom";

import {
  Button,
  Dialog,
  Disclosure,
  EmptyState,
  ErrorState,
  Field,
  LabeledInput,
  LinkButton,
  LoadingState,
  NameInput,
  useToast,
} from "../components";
import { Skeleton } from "../components/Skeleton";
import type {
  CommitSummary,
  GatewayVaultIdentity,
  LocalGraph,
  ListedNote,
  NoteRecord,
  SearchHit,
  VaultSummary,
} from "../lib/api/client";
import { api } from "../lib/api/client";
import { describeApiError } from "../lib/errors";
import { parseCapture } from "../lib/capture";
import { splitNoteLinks } from "../lib/noteLinks";
import { isGeneratedDescription } from "../lib/description";
import { exactTime, shortDateTime } from "../lib/format";
import { type Locale, useLocale, useMessages } from "../lib/i18n";
import { SEARCH_DEBOUNCE_MS, useDebouncedValue } from "../lib/useDebouncedValue";
import { ChevronLeftIcon, SearchIcon, VaultsIcon } from "../shell/icons";
import "./memories.css";
import { type HistoryKind, explorerMessages } from "./Explorer.messages";
import { FolderTree } from "./notes/FolderTree";
import {
  DeleteNotesDialog,
  MoveNotesDialog,
  ResetMemoryDialog,
  type ChosenNote,
} from "./notes/NoteDialogs";
import { NoteList } from "./notes/NoteList";
import { folderTree, INBOX, isIn } from "./notes/folders";
import { notesMessages } from "./notes/notes.messages";
import { NewTemporaryMemory, TemporaryMemoryBanner } from "./TemporaryMemory";


/** The memory tools an AI app sees, each renameable (report §3.7). */
const RENAMEABLE_TOOLS = [
  "search",
  "read",
  "write",
  "edit",
  "move",
  "delete",
  "list",
  "recent_activity",
] as const;

/** Mirrors `palaia_hub.gateway.naming.sanitize_tool_name` for the inline
 * preview only; the hub's own answer (`sanitized`) is the truth. */
function previewToolName(raw: string): string {
  let value = raw.replace(/[^a-zA-Z0-9_]+/g, "_").replace(/^_+|_+$/g, "");
  if (/^[0-9]/.test(value)) value = `t_${value}`;
  return value || "tool";
}

type ExplorerText = (typeof explorerMessages.byLocale)["en"];

const HISTORY_KIND: Record<string, HistoryKind> = {
  write: "created",
  edit: "edited",
  move: "moved",
  rename: "renamed",
  delete: "deleted",
};

/**
 * "Created by Claude Code CLI · 23 Oct, 15:35" from one commit: the author
 * is the AI app that made the change (`Attribution.git_author`), "human"
 * is the person in the dashboard, "palaia" is palaia itself. The raw
 * subject and commit id stay in the tooltip.
 */
function describeCommit(
  commit: CommitSummary,
  t: ExplorerText,
  locale: Locale,
): { text: string; title: string } {
  const subject = commit.subject.split("\n")[0] ?? "";
  const summary = subject.includes(": ") ? subject.slice(subject.lastIndexOf(": ") + 2) : subject;
  const kind = HISTORY_KIND[summary.split(" ")[0]?.toLowerCase() ?? ""] ?? "saved";
  const author = commit.author_name?.trim() ?? "";
  const who = author === "human" ? null : author === "palaia" || author === "" ? "palaia" : author;
  const when = commit.committed_at ? shortDateTime(commit.committed_at, undefined, locale) : "";
  return {
    text: t.history(kind, who, when),
    title: [subject, commit.sha.slice(0, 7), commit.committed_at ? exactTime(commit.committed_at, locale) : ""]
      .filter(Boolean)
      .join(" · "),
  };
}

export function Explorer() {
  const t = useMessages(explorerMessages);
  const [vaults, setVaults] = useState<VaultSummary[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [vaultKey, setVaultKey] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  // A link to one note (`?memory=…&note=…`, the command palette's): each
  // arrival switches to that memory once, also when this page is already open.
  const location = useLocation();
  const [params] = useSearchParams();
  const linkedMemory = params.get("memory");
  const [followedLink, setFollowedLink] = useState<string | null>(null);
  if (vaults && linkedMemory && followedLink !== location.key) {
    setFollowedLink(location.key);
    if (vaults.some((v) => v.key === linkedMemory)) setVaultKey(linkedMemory);
  }

  // `select`: switch to this memory once the list is back (one just
  // created); `null` drops the current one (a temporary memory just closed)
  // and falls back to the first one left.
  const loadVaults = useCallback((select?: string | null) => {
    api
      .listVaults()
      .then((list) => {
        setVaults(list);
        setLoadError(null);
        setVaultKey((current) => {
          const wanted = select === undefined ? current : select;
          return wanted && list.some((v) => v.key === wanted) ? wanted : (list[0]?.key ?? null);
        });
      })
      .catch((err: unknown) => {
        // Report §5.7: a failed listing is not "no memories yet".
        setLoadError(describeApiError(err));
      });
  }, []);

  useEffect(() => {
    loadVaults();
  }, [loadVaults]);

  const createDialog = (
    <CreateMemoryDialog
      open={creating}
      onClose={() => setCreating(false)}
      onCreated={(key) => {
        setCreating(false);
        loadVaults(key);
      }}
    />
  );

  if (vaults === null) {
    if (loadError) {
      return (
        <ErrorState
          title={t.loadErrorTitle}
          details={loadError}
          onRetry={() => {
            setLoadError(null);
            loadVaults();
          }}
        >
          {t.loadErrorText}
        </ErrorState>
      );
    }
    return <LoadingState label={t.loading} />;
  }

  if (vaults.length === 0 || !vaultKey) {
    return (
      <>
        <EmptyState
          mark={<VaultsIcon className="icon icon--xl" />}
          title={t.noMemoriesTitle}
          actions={
            <Button variant="primary" onClick={() => setCreating(true)}>
              {t.createMemory}
            </Button>
          }
        >
          {t.noMemoriesText}
        </EmptyState>
        {createDialog}
      </>
    );
  }

  return (
    <>
      <VaultView
        key={vaultKey}
        vaultKey={vaultKey}
        vaults={vaults}
        onSwitchVault={setVaultKey}
        onVaultsChanged={loadVaults}
        onCreateMemory={() => setCreating(true)}
      />
      {createDialog}
    </>
  );
}

/** "New memory": a name, what it's for, and — under Advanced — where its
 * folder lives. The same request the setup wizard's memory step sends. */
function CreateMemoryDialog({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (key: string) => void;
}) {
  const t = useMessages(explorerMessages);
  const toast = useToast();
  const [name, setName] = useState("");
  const [purpose, setPurpose] = useState("");
  const [folder, setFolder] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function create() {
    setSaving(true);
    setError(null);
    try {
      const created = await api.createVault({
        key: name,
        purpose: purpose.trim() || undefined,
        path: folder.trim() || undefined,
      });
      toast.show(t.createdToast(created.key));
      setName("");
      setPurpose("");
      setFolder("");
      onCreated(created.key);
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="form"
      title={t.newMemoryTitle}
      description={t.newMemoryDescription}
      footer={
        <>
          <Button onClick={onClose} disabled={saving}>
            {t.cancel}
          </Button>
          <Button
            variant="primary"
            onClick={() => void create()}
            loading={saving}
            disabled={!name}
          >
            {saving ? t.creating : t.createMemory}
          </Button>
        </>
      }
    >
      <NameInput
        max={32}
        label={t.nameLabel}
        placeholder={t.namePlaceholder}
        hint={t.nameHint}
        value={name}
        onValue={setName}
      />
      <LabeledInput
        label={t.purposeLabel}
        optional
        placeholder={t.purposePlaceholder}
        hint={t.purposeHint}
        value={purpose}
        onChange={(event) => setPurpose(event.target.value)}
      />
      <Disclosure summary={t.advanced}>
        <Field label={t.folderLabel} optional hint={t.folderHint}>
          <input
            className="input input--mono"
            placeholder="/data/memories/work"
            value={folder}
            onChange={(event) => setFolder(event.target.value)}
          />
        </Field>
      </Disclosure>
      {error ? (
        <p className="field__error" role="alert">
          {error}
        </p>
      ) : null}
    </Dialog>
  );
}

/**
 * Advanced › Tool names for one memory: what AI apps see this memory's
 * tools as. Renaming is live everywhere the memory is used; an app that
 * already approved a tool may ask again. Hidden on a palaia without tool
 * sets (404).
 */
function MemoryToolNames({ vaultKey }: { vaultKey: string }) {
  const t = useMessages(explorerMessages);
  const toast = useToast();
  const [identity, setIdentity] = useState<GatewayVaultIdentity | null | undefined>(undefined);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .listGatewayVaults()
      .then((list) => {
        if (cancelled) return;
        const found = list.find((v) => v.key === vaultKey) ?? null;
        setIdentity(found);
        setDraft(found?.tool_renames ?? {});
      })
      .catch(() => {
        if (!cancelled) setIdentity(null);
      });
    return () => {
      cancelled = true;
    };
  }, [vaultKey]);

  if (!identity) return null;

  function setValue(tool: string, value: string) {
    setDraft((prev) => {
      const next = { ...prev };
      if (value.trim()) next[tool] = value.trim();
      else delete next[tool];
      return next;
    });
  }

  async function save() {
    if (!identity) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const result = await api.updateGatewayVault(identity.key, { tool_renames: draft });
      setIdentity(result);
      setDraft(result.tool_renames);
      if (result.sanitized.length > 0) {
        setNotice(
          result.sanitized
            .map((s) => t.sanitizedNote(s.requested, s.applied))
            .join(" "),
        );
      }
      toast.show(t.toolNamesSaved(identity.key));
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Disclosure summary={t.toolNamesSummary(identity.key)} section>
      <div className="stack stack--3 memories-tools">
        <p>{t.toolNamesText}</p>
        <div className="memories-tools__grid">
          {RENAMEABLE_TOOLS.map((tool) => {
            const value = draft[tool] ?? "";
            return (
              <label key={tool} className="memories-tools__row">
                <span className="t-mono">{`${identity.namespace}_${value ? previewToolName(value) : tool}`}</span>
                <input
                  className="input input--mono"
                  aria-label={t.newNameFor(tool)}
                  placeholder={tool}
                  value={value}
                  onChange={(event) => setValue(tool, event.target.value)}
                />
              </label>
            );
          })}
        </div>
        {notice ? <p className="t-sm">{notice}</p> : null}
        {error ? (
          <p className="field__error" role="alert">
            {error}
          </p>
        ) : null}
        <div>
          <Button size="sm" onClick={() => void save()} loading={saving}>
            {saving ? t.saving : t.saveToolNames}
          </Button>
        </div>
      </div>
    </Disclosure>
  );
}

function VaultView({
  vaultKey,
  vaults,
  onSwitchVault,
  onVaultsChanged,
  onCreateMemory,
}: {
  vaultKey: string;
  vaults: VaultSummary[];
  onSwitchVault: (key: string) => void;
  onVaultsChanged: (select?: string | null) => void;
  onCreateMemory: () => void;
}) {
  const t = useMessages(explorerMessages);
  const n = useMessages(notesMessages);
  const [creatingTemporary, setCreatingTemporary] = useState(false);
  const [notes, setNotes] = useState<ListedNote[] | null>(null);
  const [notesError, setNotesError] = useState<string | null>(null);
  const [notesAttempt, setNotesAttempt] = useState(0);
  const [action, setAction] = useState<
    { kind: "move" | "delete"; notes: ChosenNote[] } | { kind: "reset" } | null
  >(null);
  const [query, setQuery] = useState("");
  const [searchResults, setSearchResults] = useState<SearchHit[] | null>(null);
  const [searchError, setSearchError] = useState<string | null>(null);
  // `null` until known: whether any AI app has an access key at all, so the
  // empty note pane only suggests connecting one when none is.
  const [hasApps, setHasApps] = useState<boolean | null>(null);
  // An older link (`?focus=search`) still lands in the search box.
  const [params, setParams] = useSearchParams();
  // Until the page has moved to the memory in the address, or when that one
  // is gone, its folder and note are not this memory's.
  const here = (params.get("memory") ?? vaultKey) === vaultKey;
  const selected = here ? params.get("note") : null;
  const wantedFolder = here ? (params.get("folder") ?? "") : "";
  const focusSearch = params.get("focus") === "search";
  const searchInput = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (focusSearch) searchInput.current?.focus();
  }, [focusSearch]);

  useEffect(() => {
    let cancelled = false;
    // `VaultView` is keyed by memory, so a switch remounts it clean.
    api
      .listNotes(vaultKey)
      .then((list) => {
        if (cancelled) return;
        setNotes(list);
        setNotesError(null);
      })
      .catch((err: unknown) => {
        // Issue 378: a listing that failed is not an empty memory.
        if (!cancelled) setNotesError(describeApiError(err));
      });
    return () => {
      cancelled = true;
    };
  }, [vaultKey, notesAttempt]);

  useEffect(() => {
    let cancelled = false;
    api
      .listTokens()
      .then((tokens) => {
        if (!cancelled) setHasApps(tokens.some((token) => !token.revoked_at));
      })
      .catch(() => {
        if (!cancelled) setHasApps(null);
      });
    return () => {
      cancelled = true;
    };
  }, [vaultKey]);

  // Issue 384: search once typing pauses, and cancel the request a newer
  // keystroke made stale, so results never arrive out of order.
  const debouncedQuery = useDebouncedValue(query, SEARCH_DEBOUNCE_MS);
  useEffect(() => {
    const text = debouncedQuery.trim();
    if (!text) return;
    const controller = new AbortController();
    api
      .search(vaultKey, text, controller.signal)
      .then((hits) => {
        if (controller.signal.aborted) return;
        setSearchResults(hits);
        setSearchError(null);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setSearchResults([]);
        setSearchError(describeApiError(err));
      });
    return () => controller.abort();
  }, [debouncedQuery, vaultKey]);

  function go(to: { folder?: string; note?: string }, replace = false) {
    const next = new URLSearchParams({ memory: vaultKey });
    if (to.folder) next.set("folder", to.folder);
    if (to.note) next.set("note", to.note);
    setParams(next, { replace });
  }

  function onQueryChange(text: string) {
    setQuery(text);
    // Results are a list, so an open note makes way for it.
    if (text.trim() && selected) go({ folder });
    // Clearing the box clears the results at once — nothing to wait for.
    if (!text.trim()) {
      setSearchResults(null);
      setSearchError(null);
    }
  }

  const tree = useMemo(() => folderTree(notes ?? []), [notes]);
  // A folder that is gone (its last note moved away) gives way to all notes.
  const folder = notes?.some((item) => isIn(item.folder, wantedFolder)) ? wantedFolder : "";
  const listed = useMemo(() => {
    if (!searchResults) return (notes ?? []).filter((item) => isIn(item.folder, folder));
    const known = new Map((notes ?? []).map((item) => [item.path, item]));
    return searchResults.map((hit) => known.get(hit.path) ?? summaryOf(hit));
  }, [notes, searchResults, folder]);
  const byMeaning = useMemo(
    () =>
      new Set(
        (searchResults ?? [])
          .filter((hit) => hit.matched.length > 0 && !hit.matched.includes("text"))
          .map((hit) => hit.path),
      ),
    [searchResults],
  );

  /** A note's address: its permalink, or its path when another file carries
   * the same permalink. */
  function addressOf(note: ListedNote): string {
    const same = (notes ?? []).filter((item) => item.permalink === note.permalink);
    return same.length > 1 ? note.path : note.permalink;
  }

  /** After notes were moved or deleted, or the memory was emptied. */
  function changed() {
    setNotesAttempt((attempt) => attempt + 1);
    onVaultsChanged();
    setAction(null);
  }

  // Loaded, and nothing in it: the middle pane explains instead of asking
  // to pick a note.
  const isEmpty = notes !== null && notes.length === 0 && !notesError;
  const vault = vaults.find((v) => v.key === vaultKey) ?? null;
  const description =
    vault && !isGeneratedDescription(vault.purpose, vault.key) ? vault.purpose : null;

  const writable = vault?.writable !== false;
  const listTitle = searchResults
    ? n.results
    : folder === ""
      ? n.allNotes
      : folder === INBOX || folder.startsWith(`${INBOX}/`)
        ? n.toFile + folder.slice(INBOX.length).replaceAll("/", " / ")
        : folder.replaceAll("/", " / ");

  return (
    <div className="stack">
      <section className="searchrow memories-toolbar" aria-label={t.findNotes}>
        {vaults.length > 1 ? (
          <select
            className="vaultpick"
            value={vaultKey}
            onChange={(event) => {
              onSwitchVault(event.target.value);
              setParams({ memory: event.target.value });
            }}
            aria-label={t.memoryLabel}
          >
            {vaults.map((v) => (
              <option key={v.key} value={v.key}>
                {v.key}
                {v.ephemeral ? t.temporarySuffix : ""}
              </option>
            ))}
          </select>
        ) : (
          <span className="memories-toolbar__name" title={t.lookingAt}>
            <VaultsIcon className="icon" />
            {vaultKey}
          </span>
        )}
        <label className="searchbox">
          <SearchIcon className="icon icon--sm" />
          <input
            ref={searchInput}
            value={query}
            onChange={(event) => onQueryChange(event.target.value)}
            placeholder={t.searchPlaceholder(vault?.note_count ?? 0, vaultKey)}
            aria-label={t.searchLabel}
          />
          {searchResults ? (
            <span className="t-meta">{t.resultsCount(searchResults.length)}</span>
          ) : null}
        </label>
        <div className="memories-toolbar__actions">
          <Button size="sm" onClick={onCreateMemory}>
            {t.newMemory}
          </Button>
          <Button
            size="sm"
            variant="plain"
            onClick={() => setCreatingTemporary(true)}
          >
            {t.newTemporaryMemory}
          </Button>
        </div>
      </section>

      <NewTemporaryMemory
        open={creatingTemporary}
        onCreated={(key) => {
          setCreatingTemporary(false);
          onVaultsChanged(key);
        }}
        onCancel={() => setCreatingTemporary(false)}
      />

      {vault?.ephemeral ? (
        <TemporaryMemoryBanner
          vault={vault}
          vaults={vaults}
          notes={notes ?? []}
          onClosed={() => onVaultsChanged(null)}
          onPromoted={() => onVaultsChanged()}
        />
      ) : null}

      <section className={`explorer${selected ? " explorer--note" : ""}`}>
        <div className="pane pane--tree">
          <div className="pane__head">
            <span>{n.folders}</span>
          </div>
          <div className="pane__body scrollpane">
            {notes === null && !notesError ? (
              <div className="stack stack--2">
                <Skeleton height={16} />
                <Skeleton height={16} width="70%" />
                <Skeleton height={16} width="85%" />
              </div>
            ) : (
              <FolderTree
                key={notes === null ? "none" : "loaded"}
                tree={tree}
                total={notes?.length ?? 0}
                current={searchResults ? null : folder}
                onChoose={(path) => {
                  onQueryChange("");
                  go({ folder: path });
                }}
              />
            )}
          </div>
          <div className="memories-about">
            <p className="t-sm">
              {description ?? <span className="t-muted">{t.noDescription}</span>}
              {writable ? null : <span className="t-muted">{t.readOnly}</span>}
            </p>
            {hasApps === false && !isEmpty ? (
              <LinkButton size="sm" variant="primary" to="/apps">
                {t.connectApp}
              </LinkButton>
            ) : null}
            {writable && !vault?.ephemeral && notes !== null && !isEmpty ? (
              <Button size="sm" onClick={() => setAction({ kind: "reset" })}>
                {n.reset}
              </Button>
            ) : null}
          </div>
        </div>

        {/* Kept while a note is open: going back finds the same order,
            filter and place in the list. */}
        <div className="pane pane--wide" hidden={selected !== null}>
          {searchResults && searchError ? (
            <p className="pane__body t-sm t-muted" role="alert">
              {t.searchFailed(searchError)}
            </p>
          ) : searchResults && searchResults.length === 0 ? (
            <p className="pane__body t-sm t-muted">{t.noMatch(query)}</p>
          ) : notesError && !searchResults ? (
            <div className="pane__body stack stack--2" role="alert">
              <p className="t-sm">{t.notesLoadFailed}</p>
              <p className="t-sm t-muted">{notesError}</p>
              <div>
                <Button size="sm" onClick={() => setNotesAttempt((attempt) => attempt + 1)}>
                  {t.tryAgain}
                </Button>
              </div>
            </div>
          ) : notes === null && !searchResults ? (
            <div className="pane__body stack stack--2">
              <Skeleton height={28} />
              <Skeleton height={28} />
              <Skeleton height={28} />
            </div>
          ) : isEmpty ? (
            // An empty memory says how it fills, and holds the one step
            // that starts it when no AI app is connected yet.
            <EmptyState
              mark={<VaultsIcon className="icon icon--xl" />}
              title={t.emptyTitle(vaultKey)}
              actions={
                <>
                  {hasApps === false ? (
                    <LinkButton variant="primary" to="/apps">
                      {t.connectApp}
                    </LinkButton>
                  ) : null}
                  <LinkButton to="/memories/import">{t.importNotes}</LinkButton>
                </>
              }
            >
              {hasApps === false ? t.emptyTextApps : t.emptyText}
            </EmptyState>
          ) : (
            <NoteList
              key={searchResults ? `search ${debouncedQuery}` : `folder ${folder}`}
              notes={listed}
              folder={searchResults ? "" : folder}
              title={listTitle}
              ranked={searchResults !== null}
              byMeaning={byMeaning}
              writable={writable}
              revision={notesAttempt}
              onOpen={(note) => go({ folder, note: addressOf(note) })}
              onMove={(chosen) => setAction({ kind: "move", notes: chosen.map(asChosen) })}
              onDelete={(chosen) => setAction({ kind: "delete", notes: chosen.map(asChosen) })}
            />
          )}
        </div>

        {selected ? (
          <NotePane
            key={`${selected} ${notesAttempt}`}
            vaultKey={vaultKey}
            permalink={selected}
            writable={writable}
            onSelect={(permalink) => go({ folder, note: permalink })}
            onBack={() => go({ folder })}
            onMove={({ title }) => setAction({ kind: "move", notes: [{ ref: selected, title }] })}
            onDelete={({ title }) => setAction({ kind: "delete", notes: [{ ref: selected, title }] })}
          />
        ) : null}
      </section>

      {action?.kind === "delete" ? (
        <DeleteNotesDialog
          vaultKey={vaultKey}
          notes={action.notes}
          onClose={() => setAction(null)}
          onDone={(gone) => {
            setSearchResults(
              (hits) =>
                hits?.filter((hit) => !gone.has(hit.path) && !gone.has(hit.permalink)) ?? null,
            );
            // The address of a deleted note leads nowhere: leave it out of
            // the way back.
            if (selected && gone.has(selected)) go({ folder }, true);
            changed();
          }}
        />
      ) : null}
      {action?.kind === "move" ? (
        <MoveNotesDialog
          vaultKey={vaultKey}
          notes={action.notes}
          folders={[...new Set((notes ?? []).map((item) => item.folder).filter(Boolean))].sort()}
          onClose={() => setAction(null)}
          onDone={() => {
            // An address that is a path does not follow the note.
            if (notes?.some((item) => item.path === selected)) go({ folder }, true);
            changed();
          }}
        />
      ) : null}
      {action?.kind === "reset" && vault ? (
        <ResetMemoryDialog
          vault={vault}
          onClose={() => setAction(null)}
          onDone={() => {
            onQueryChange("");
            go({}, true);
            changed();
          }}
        />
      ) : null}

      <MemoryToolNames vaultKey={vaultKey} />
    </div>
  );
}

/** A row to act on. The path means this file alone. */
function asChosen(note: ListedNote): ChosenNote {
  return { ref: note.path, title: note.title };
}

/** A search hit the list of notes does not hold yet (saved a moment ago). */
function summaryOf(hit: SearchHit): ListedNote {
  return {
    path: hit.path,
    permalink: hit.permalink,
    title: hit.title,
    type: "",
    tags: [],
    folder: "",
    modified: "",
    status: "",
    capture_id: "",
  };
}

function NotePane({
  vaultKey,
  permalink,
  writable,
  onSelect,
  onBack,
  onMove,
  onDelete,
}: {
  vaultKey: string;
  permalink: string;
  writable: boolean;
  onSelect: (permalink: string) => void;
  onBack: () => void;
  onMove: (note: NoteRecord) => void;
  onDelete: (note: NoteRecord) => void;
}) {
  const t = useMessages(explorerMessages);
  const n = useMessages(notesMessages);
  const locale = useLocale();
  const [note, setNote] = useState<NoteRecord | null>(null);
  const [noteError, setNoteError] = useState<string | null>(null);
  const [graph, setGraph] = useState<LocalGraph | null>(null);
  const [graphError, setGraphError] = useState<string | null>(null);
  const [commits, setCommits] = useState<CommitSummary[] | null>(null);
  const [historyError, setHistoryError] = useState<string | null>(null);

  useEffect(() => {
    // Issue 378: a failed read used to leave the skeleton up for good.
    // (`NotePane` is keyed by permalink, so a new note starts clean.)
    let cancelled = false;
    api
      .readNote(vaultKey, permalink)
      .then((record) => {
        if (!cancelled) setNote(record);
      })
      .catch((err: unknown) => {
        if (!cancelled) setNoteError(describeApiError(err));
      });
    api
      .noteGraph(vaultKey, permalink)
      .then((value) => {
        if (!cancelled) setGraph(value);
      })
      .catch((err: unknown) => {
        if (!cancelled) setGraphError(describeApiError(err));
      });
    api
      .noteHistory(vaultKey, permalink)
      .then((value) => {
        if (!cancelled) setCommits(value);
      })
      .catch((err: unknown) => {
        if (!cancelled) setHistoryError(describeApiError(err));
      });
    return () => {
      cancelled = true;
    };
  }, [vaultKey, permalink]);

  function linkList(label: string, items: { permalink: string; title: string }[]) {
    if (items.length === 0) return null;
    return (
      <div className="stack stack--1">
        <span className="t-sm t-muted">{label}</span>
        <ul className="memories-links">
          {items.map((n) => (
            <li key={n.permalink}>
              <button type="button" className="wlink linklike" onClick={() => onSelect(n.permalink)}>
                {n.title}
              </button>
            </li>
          ))}
        </ul>
      </div>
    );
  }

  const capture = note ? parseCapture(note.body) : null;

  // Issue 683: `[[Target]]` in the text reads as the name. It is a link once
  // the hub says the target leads to a note, and plain text when it does not.
  function bodyText(body: string) {
    return splitNoteLinks(body).map((part, index) => {
      if (part.kind === "text") return part.text;
      const found = graph?.resolved.find((entry) => entry.target === part.target);
      return found ? (
        <button
          key={index}
          type="button"
          className="wlink linklike"
          title={found.title === part.label ? undefined : found.title}
          onClick={() => onSelect(found.permalink)}
        >
          {part.label}
        </button>
      ) : (
        part.label
      );
    });
  }

  return (
    <>
      <div className="pane">
        <div className="pane__head notelist__head">
          <Button size="sm" variant="plain" onClick={onBack}>
            <ChevronLeftIcon className="icon icon--sm" />
            {n.backToList}
          </Button>
          {note && writable ? (
            <span className="notelist__actions">
              <Button size="sm" onClick={() => onMove(note)}>
                {n.move}
              </Button>
              <Button size="sm" onClick={() => onDelete(note)}>
                {n.delete}
              </Button>
            </span>
          ) : null}
        </div>
        {note === null ? (
          <div className="pane__body">
            {noteError ? (
              <div className="stack stack--2" role="alert">
                <p className="t-sm">{t.noteLoadFailed}</p>
                <p className="t-sm t-muted">{noteError}</p>
              </div>
            ) : (
              <div className="stack stack--2">
                <Skeleton height={28} width="60%" />
                <Skeleton height={16} />
                <Skeleton height={16} width="90%" />
              </div>
            )}
          </div>
        ) : (
          <article className="note scrollpane">
            <h2 className="note__title">{note.title}</h2>
            <div className="note__meta">
              {note.type && note.type !== "note" ? <span className="chip">{note.type}</span> : null}
              {note.tags.map((tag) => (
                <span className="chip" key={tag}>
                  {tag}
                </span>
              ))}
              {note.modified ? (
                <span className="t-meta" title={exactTime(note.modified, locale)}>
                  {t.updated(shortDateTime(note.modified, undefined, locale))}
                </span>
              ) : null}
            </div>
            {capture ? (
              // A capture's storage form has tags and a hash; a person reads
              // the text and three plain facts about it.
              <>
                <p className="note__body">{bodyText(capture.text)}</p>
                <dl className="fm note__facts">
                  <dt>{t.about}</dt>
                  <dd>{capture.about}</dd>
                  <dt>{t.whyKept}</dt>
                  <dd>{capture.why}</dd>
                  <dt>{t.from}</dt>
                  <dd>{capture.source}</dd>
                </dl>
              </>
            ) : (
              <p className="note__body">{bodyText(note.body)}</p>
            )}
          </article>
        )}
      </div>

      <div className="pane pane--ctx">
        <div className="pane__head">
          <span>{t.details}</span>
        </div>
        <div className="ctx scrollpane">
          <div className="ctx__block">
            <span className="t-over">{t.fields}</span>
            {note ? (
              <dl className="fm">
                <dt>{t.fieldType}</dt>
                <dd>{note.type || "—"}</dd>
                <dt>{t.fieldTags}</dt>
                <dd>{note.tags.join(", ") || "—"}</dd>
                <dt>{t.fieldCreated}</dt>
                <dd title={note.created ? exactTime(note.created, locale) : undefined}>
                  {note.created ? shortDateTime(note.created, undefined, locale) || note.created : "—"}
                </dd>
                <dt>{t.fieldPath}</dt>
                <dd className="t-mono">{note.permalink}</dd>
              </dl>
            ) : noteError ? (
              <p className="t-sm t-muted">{t.notAvailable}</p>
            ) : (
              <Skeleton height={60} />
            )}
          </div>
          <div className="ctx__block">
            <span className="t-over">{t.links}</span>
            {graph === null ? (
              graphError ? (
                <p className="t-sm t-muted">{t.linksLoadFailed(graphError)}</p>
              ) : (
                <Skeleton height={40} />
              )
            ) : graph.outbound.length === 0 && graph.inbound.length === 0 ? (
              <p className="t-sm t-muted">{t.noLinks}</p>
            ) : (
              <>
                {linkList(t.linksTo, graph.outbound)}
                {linkList(t.linkedFrom, graph.inbound)}
              </>
            )}
          </div>
          <div className="ctx__block">
            <span className="t-over">{t.historyHead}</span>
            {commits === null ? (
              historyError ? (
                <p className="t-sm t-muted">{t.historyLoadFailed(historyError)}</p>
              ) : (
                <Skeleton height={40} />
              )
            ) : commits.length === 0 ? (
              <p className="t-sm t-muted">{t.noHistory}</p>
            ) : (
              <ul className="memories-history">
                {commits.slice(0, 5).map((commit) => {
                  const line = describeCommit(commit, t, locale);
                  return (
                    <li key={commit.sha} title={line.title}>
                      {line.text}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </div>
      </div>
    </>
  );
}

