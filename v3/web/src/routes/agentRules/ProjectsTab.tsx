/**
 * Agent rules › Projects (SPEC-710 "Dashboard"): each project with its git
 * addresses and folders, and its agent text; add, change, delete (refused
 * with the hub's sentence while rules point at it).
 */
import { useId, useState } from "react";

import {
  Button,
  Card,
  CardHeader,
  ConfirmDialog,
  Dialog,
  EmptyState,
  Field,
  IconButton,
  LabeledInput,
  NameInput,
  useToast,
} from "../../components";
import type { AgentProject } from "../../lib/api/client";
import { api } from "../../lib/api/client";
import { useMessages } from "../../lib/i18n";
import { EditIcon, TrashIcon, VaultsIcon } from "../../shell/icons";
import { agentRulesMessages } from "./AgentRules.messages";
import { type Failure, useAgentRules, useFailure } from "./context";
import { projectsTabMessages } from "./ProjectsTab.messages";
import { AgentTextEditor, FailureNote } from "./shared";


function lines(text: string): string[] {
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

function ProjectCard({ project, onDelete }: { project: AgentProject; onDelete: () => void }) {
  const t = useMessages(projectsTabMessages);
  const shared = useMessages(agentRulesMessages);
  const { doc, openProject } = useAgentRules();
  const rules = doc.rules.filter((rule) => rule.project === project.id && !rule.removed).length;
  const facts = [
    project.remotes.length > 0 ? t.remotesLine(project.remotes.join(", ")) : null,
    project.paths.length > 0 ? t.pathsLine(project.paths.join(", ")) : null,
  ].filter(Boolean);
  return (
    <Card data-testid={`project-${project.id}`}>
      <CardHeader
        title={project.name}
        description={`${project.id} · ${t.rulesCount(rules)}`}
        actions={
          <div className="row row--tight">
            <IconButton title={shared.edit} onClick={() => openProject(project)}>
              <EditIcon className="icon" />
            </IconButton>
            <IconButton title={t.delete} className="iconbtn--danger" onClick={onDelete}>
              <TrashIcon className="icon" />
            </IconButton>
          </div>
        }
      />
      <div className="card__body stack stack--3">
        {facts.map((fact) => (
          <p key={fact} className="t-sm t-mono agentrules-text">
            {fact}
          </p>
        ))}
        <div className="stack stack--1">
          <h3 className="t-strong">{t.textTitle}</h3>
          <p className="t-sm t-muted">{t.textDescription}</p>
        </div>
        <AgentTextEditor
          key={`${project.id}-${project.text.version}`}
          text={project.text}
          historyKey={`project:${project.id}`}
          label={shared.agentTextLabel}
          save={(body) => api.setProjectAgentText(project.id, body)}
        />
      </div>
    </Card>
  );
}

export function ProjectsTab() {
  const t = useMessages(projectsTabMessages);
  const toast = useToast();
  const toFailure = useFailure();
  const { doc, refresh, openProject } = useAgentRules();
  const [deleting, setDeleting] = useState<AgentProject | null>(null);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);

  async function remove(project: AgentProject) {
    setBusy(true);
    setFailure(null);
    try {
      await api.deleteAgentProject(project.id);
      toast.show(t.deleted);
      setDeleting(null);
      await refresh();
    } catch (err) {
      // Rules still point at it (409): the hub names them.
      setFailure(toFailure(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack stack--4">
      <p className="t-muted">{t.intro}</p>
      {doc.projects.length === 0 ? (
        <EmptyState
          mark={<VaultsIcon className="icon icon--xl" />}
          title={t.emptyTitle}
          actions={<Button onClick={() => openProject(null)}>{t.addProject}</Button>}
        >
          {t.emptyBody}
        </EmptyState>
      ) : (
        doc.projects.map((project) => (
          <ProjectCard
            key={project.id}
            project={project}
            onDelete={() => {
              setFailure(null);
              setDeleting(project);
            }}
          />
        ))
      )}
      <ConfirmDialog
        open={deleting !== null}
        onCancel={() => setDeleting(null)}
        onConfirm={() => deleting && void remove(deleting)}
        title={t.deleteTitle(deleting?.name ?? "")}
        confirmLabel={t.deleteConfirm}
        destructive
        busy={busy}
      >
        <p>{t.deleteBody}</p>
        <FailureNote failure={failure} />
      </ConfirmDialog>
    </div>
  );
}

/** Add or change a project (its short name only when adding). */
export function ProjectDialog({
  project,
  onClose,
}: {
  project: AgentProject | null;
  onClose: () => void;
}) {
  const t = useMessages(projectsTabMessages);
  const shared = useMessages(agentRulesMessages);
  const toast = useToast();
  const toFailure = useFailure();
  const { refresh } = useAgentRules();
  const remotesId = useId();
  const pathsId = useId();
  const [id, setId] = useState(project?.id ?? "");
  const [name, setName] = useState(project?.name ?? "");
  const [remotes, setRemotes] = useState((project?.remotes ?? []).join("\n"));
  const [paths, setPaths] = useState((project?.paths ?? []).join("\n"));
  const [errors, setErrors] = useState<{ id?: string; name?: string; match?: string }>({});
  const [failure, setFailure] = useState<Failure | null>(null);
  const [saving, setSaving] = useState(false);

  async function save() {
    const body = { name: name.trim(), remotes: lines(remotes), paths: lines(paths) };
    const found: typeof errors = {};
    if (!project && !id) found.id = t.idInvalid;
    if (!body.name) found.name = t.nameRequired;
    if (body.remotes.length === 0 && body.paths.length === 0) found.match = t.needMatch;
    setErrors(found);
    setFailure(null);
    if (found.id || found.name || found.match) return;
    setSaving(true);
    try {
      if (project) await api.updateAgentProject(project.id, body);
      else await api.createAgentProject({ id, ...body });
      toast.show(shared.saved);
      await refresh();
      onClose();
    } catch (err) {
      setFailure(toFailure(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      size="form"
      title={project ? t.dialogEdit(project.name) : t.dialogNew}
      description={t.dialogDescription}
      footer={
        <>
          <Button onClick={onClose} disabled={saving}>
            {shared.cancel}
          </Button>
          <Button variant="primary" onClick={() => void save()} loading={saving}>
            {saving ? shared.saving : project ? t.saveEdit : t.saveNew}
          </Button>
        </>
      }
    >
      {project ? null : (
        <NameInput
          max={48}
          label={t.id}
          hint={t.idHint}
          error={errors.id}
          className="input--mono"
          value={id}
          onValue={(next) => {
            setId(next);
            setErrors((prev) => ({ ...prev, id: undefined }));
          }}
        />
      )}
      <LabeledInput
        label={t.name}
        error={errors.name}
        invalid={Boolean(errors.name)}
        value={name}
        onChange={(event) => {
          setName(event.target.value);
          setErrors((prev) => ({ ...prev, name: undefined }));
        }}
      />
      <Field label={t.remotes} hint={t.remotesHint} error={errors.match} controlId={remotesId}>
        <textarea
          id={remotesId}
          className="input input--mono"
          rows={3}
          spellCheck={false}
          value={remotes}
          onChange={(event) => setRemotes(event.target.value)}
        />
      </Field>
      <Field label={t.paths} hint={t.pathsHint} optional controlId={pathsId}>
        <textarea
          id={pathsId}
          className="input input--mono"
          rows={3}
          spellCheck={false}
          value={paths}
          onChange={(event) => setPaths(event.target.value)}
        />
      </Field>
      <FailureNote failure={failure} />
    </Dialog>
  );
}
