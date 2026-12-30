/**
 * Typed API client (SPEC-109), generated against the hub's own OpenAPI
 * schema — see `schema.gen.ts` (produced by `npm run gen:api`, which runs
 * `scripts/generate-openapi-schema.py` against `palaia_hub.app.create_app`
 * and then `openapi-typescript`; both files are committed so a plain
 * `npm ci && npm run build` never needs Python or a running hub).
 *
 * Every REST call in the dashboard goes through this module rather than a
 * bare `fetch`, so a change to the hub's schema becomes a TypeScript error
 * here instead of a runtime surprise in a component.
 */

import { browserLocale } from "../i18n";
import { reportUnknownAddress } from "../unknownAddress";
import type { components, paths } from "./schema.gen";

export type HealthResponse =
  paths["/api/health"]["get"]["responses"][200]["content"]["application/json"];
export type InfoResponse =
  paths["/api/info"]["get"]["responses"][200]["content"]["application/json"];

/** SPEC-205's exposure-wizard surface — generated (unlike the wizard/
 * explorer types below), since `/api/mode` and `/api/exposure` are mounted
 * unconditionally, same as `/api/health`/`/api/info`. */
export type ModeStatus =
  paths["/api/mode"]["get"]["responses"][200]["content"]["application/json"];
export type ModeChangeRequest =
  paths["/api/mode"]["post"]["requestBody"]["content"]["application/json"];
export type ExposureStatus =
  paths["/api/exposure"]["get"]["responses"][200]["content"]["application/json"];
export type ChecklistItem = components["schemas"]["ChecklistItemOut"];
export type TunnelGuidance =
  paths["/api/exposure/tunnel"]["post"]["responses"][200]["content"]["application/json"];
export type SelfTestResult =
  paths["/api/exposure/selftest"]["post"]["responses"][200]["content"]["application/json"];

/** issues 559/561: where first-run setup stands, read from the hub. */
export type SetupStatus = Omit<
  paths["/api/setup"]["get"]["responses"][200]["content"]["application/json"],
  "consolidation_unanswered" | "cloud_port_commands" | "cloud_port"
> & {
  /** Where a tunnel points at on the server. Absent on an older hub. */
  cloud_port?: number;
  /** Docker Desktop, started without the port a tunnel needs: what starts
   * palaia again with it (issue 1395), as steps, each only once the one before
   * worked. Absent on an older hub. */
  cloud_port_commands?: string[] | null;
  /** SPEC-702: the memories whose consolidation nobody answered yet (mode
   * "unset"). Setup cannot finish while this is not empty. Absent on a hub
   * that does not know consolidation: that setup has no such step. */
  consolidation_unanswered?: string[];
};
export type SetupUpdate =
  paths["/api/setup"]["put"]["requestBody"]["content"]["application/json"];

/**
 * `/api/info`'s `sign_in` field (SPEC-204 deliverable #4). Hand-written for
 * the same reason as the block below: `create_app(HubConfig())` — what the
 * generator runs — never has an OAuth server attached, so the committed
 * schema types this field as `unknown` rather than this shape.
 */
export interface SignInInfo {
  method: "password" | "idp" | "none";
  provider_name: string | null;
  /** SPEC-401: whether this hub's admin surface requires a session at all
   * (mandatory when the dashboard is public, off on a private network). */
  required?: boolean;
  /** Where the one sign-in door is — the password form, or the configured
   * provider's start. `null` when this hub has no sign-in server. */
  sign_in_url?: string | null;
}

/** `GET`/`POST /api/auth/owner` (issue 342): whether the one owner account
 * exists. Hand-written like `SignInInfo` — the generator's hub has no
 * sign-in server, so the route is not in the committed schema. */
export interface OwnerAccountState {
  configured: boolean;
}

/** SPEC-501 and its amendment of 2026-12-09: the update check, the update
 * channel and the update button — generated, since the routes are mounted
 * unconditionally like `/api/info`. */
export type UpdateGuidance = components["schemas"]["UpdateGuidanceOut"];
export type UpdateCheckResponse = components["schemas"]["UpdateCheckOut"];
export type UpdateStatus = components["schemas"]["UpdateStatusOut"];
export type UpdateRun = components["schemas"]["UpdateRunOut"];
export type UpdateChannel = components["schemas"]["UpdateChannelIn"]["update_channel"];
export type UpdateInstallResult = components["schemas"]["UpdateInstallOut"];
/** The `detail` of a refused `POST /api/update/install` (409). */
export interface UpdateRefusal {
  code: "no_updater" | "version_not_available" | "already_running" | string;
  message: string;
}

/** `GET /api/session` (SPEC-401 deliverable #6) — mirrors the route in
 * `palaia_hub.app`. */
export interface SessionState {
  signed_in: boolean;
  username: string | null;
  required: boolean;
  sign_in_url: string;
  session_ttl_seconds: number;
}

/**
 * SPEC-110's dashboard endpoints (wizard vault creation, memory explorer,
 * token last-seen) are opt-in on the hub (see `palaia_hub.dashboard_api` /
 * `palaia_hub.auth.routes`) and so are absent from the committed
 * `schema.gen.ts` snapshot — the same reason `/api/auth/tokens` was never
 * added there either (see this file's header comment: the generator runs
 * `create_app(HubConfig())` with none of the opt-in stores attached). These
 * types are hand-written against the response models in
 * `dashboard_api.py`/`auth/models.py` instead of generated; keep them in
 * sync by hand if those models change.
 */
/** `GET /api/vaults/recent-activity` — `palaia_hub.dashboard_api.
 * RecentChangeOut`: the most recently changed notes across every vault,
 * newest first. Seeds Home's activity feed on load. */
export interface RecentChange {
  vault: string;
  permalink: string;
  title: string;
  /** ISO 8601, or empty when the note carries no `modified`. */
  modified: string;
  /** Who made the last change: an AI app's name, "human" for an edit
   * outside palaia, or empty for palaia itself. Absent on older hubs. */
  actor?: string;
}

export interface VaultSummary {
  key: string;
  purpose: string | null;
  path: string;
  writable: boolean;
  note_count: number;
  /** A temporary, task-bound memory (issue 168): keep what matters, then
   * close it. */
  ephemeral?: boolean;
  /** When a temporary memory is due to be closed (ISO 8601 UTC), if set. */
  expires?: string | null;
  /** Whether a backup holds this memory: false for one kept in a folder
   * outside palaia's data folder. Absent on older hubs. */
  in_backup?: boolean;
}

/** `POST /api/vaults/{key}/promote` — `palaia_hub.dashboard_api.PromoteOut`. */
export interface PromoteResult {
  source: string;
  target: string;
  promoted: { source: string; permalink: string; path: string }[];
}

/** `POST /api/vaults/{key}/close` — `palaia_hub.dashboard_api.CloseVaultOut`. */
export interface CloseVaultResult {
  key: string;
  archived_to: string;
}

/** `GET /api/vaults/import-sources` — `palaia_hub.import_api.ImportSourcesOut`
 * (issue 739, 782): the tools an import can read, the largest import in
 * bytes (the hub checks its free disk space on top) and the upload's chunk size. */
export interface ImportSources {
  sources: {
    name: string;
    label: string;
    /** Issue 1301: palaia can read it directly from a running service. */
    live?: boolean;
    /** For those: what an address looks like. */
    example_url?: string | null;
    /** `server`: an MCP server palaia connects to. `api`: the service's own
     * API, with an access key. */
    live_kind?: "server" | "api" | null;
    /** For `api`: where the hosted service answers, "" when there is none. */
    address?: string;
    key_required?: boolean;
  }[];
  max_upload_bytes: number;
  chunk_bytes: number;
}

/** What a live import reads: a connected server, or a service's API at an
 * address (its key is kept only until everything is read). */
export type LiveFrom = { server: string } | { address: string; access_key: string };

/** `palaia_hub.import_api.LiveServerOut` (issue 1301): a connected outside
 * server a live import could read. */
export interface LiveServer {
  key: string;
  name: string;
  sign_in_needed: boolean;
}

/** Counts of an import job's preview or apply. */
export interface ImportCounts {
  created: number;
  already_imported: number;
  not_written: number;
  unmappable: number;
  total: number;
}

/** `palaia_hub.import_api.ImportJobOut` (issue 782): one import, run by the
 * hub independent of the browser — the upload, the preview, the apply. */
export interface ImportJob {
  id: string;
  vault: string;
  source: string;
  /** `live`: read directly from the outside server `server` (issue 1301). */
  transport: "upload" | "session" | "live";
  server?: string;
  origin: string;
  state: "open" | "previewing" | "queued" | "running" | "done" | "failed" | "cancelled";
  upload_name: string;
  upload_size: number;
  upload_received: number;
  /** The file's `File.lastModified` the job was created with (issue 957). */
  upload_last_modified: number | null;
  staged: boolean;
  /** A service is read with an access key (which never comes back). */
  keyed?: boolean;
  /** Every file of the upload is staged, so its source may still change. */
  staged_all: boolean;
  staged_files: number;
  done: number;
  total: number;
  /** The note a direct import read last, while it reads. */
  reading?: string;
  detected_source: string | null;
  preview_counts: ImportCounts | null;
  counts: ImportCounts | null;
  error: string | null;
  candidates: { name: string; label: string }[] | null;
  resumed: number;
  created_at: string;
  updated_at: string;
  finished_at: string | null;
  /** SPEC-702: what the person answered for "after this import" (`null`:
   * not answered, e.g. a job older than the question). */
  consolidation?: ConsolidationAnswer | null;
}

/** `palaia_hub.import_api.UploadOut`: what the hub holds of an upload. */
export interface ImportUpload {
  received: number;
  chunks: { offset: number; length: number; crc32: number }[];
}

/** One source file's outcome — `palaia_hub.gateway.vault_protocol.
 * ImportReportEntry`. */
export interface ImportReportItem {
  source_path: string;
  permalink: string;
  destination: "note" | "capture";
  outcome: "created" | "already-imported" | "skipped";
  detail: string;
  commit: string | null;
}

/** `POST /api/vaults/{key}/import` — `palaia_hub.gateway.vault_protocol.
 * ImportReportResult`, the import core's report (the same JSON the CLI and
 * the MCP tools give). */
export interface ImportReport {
  source: string;
  source_path: string;
  vault: string | null;
  detected: boolean;
  dry_run: boolean;
  created: number;
  already_imported: number;
  unmappable: number;
  total: number;
  items: ImportReportItem[];
  skipped: { source_path: string; reason: string }[];
  /** The kind of every reason above, to say it in the person's words. */
  reason_kinds?: Record<string, ImportReasonKind>;
}

/** `palaia_hub.importers.reasons.ReasonKind`. */
export type ImportReasonKind =
  | "changed"
  | "duplicate"
  | "missing"
  | "failed"
  | "outdated"
  | "locked"
  | "empty"
  | "not_a_note"
  | "unreadable"
  | "not_memory"
  | "other";

export interface NoteSummary {
  permalink: string;
  title: string;
  type: string;
  tags: string[];
  folder: string;
  modified: string;
  status: string;
  capture_id: string;
}

/** A note of a list. Two files can carry the same permalink (a copy made in
 * an editor), so the path is what tells them apart. */
export interface ListedNote extends NoteSummary {
  path: string;
}

export interface NoteRecord extends NoteSummary {
  body: string;
  created: string;
}

export interface SearchHit {
  permalink: string;
  title: string;
  snippet: string;
  score: number;
  path: string;
  /** How it was found: by its words, by its meaning, or by both. */
  matched: ("text" | "meaning")[];
}

export interface CommitSummary {
  sha: string;
  subject: string;
  author_name: string;
  committed_at: string;
}

export interface GraphNode {
  permalink: string;
  title: string;
}

export interface LocalGraph {
  outbound: GraphNode[];
  inbound: GraphNode[];
  /** Each link target as written in the note's text that leads to a note. */
  resolved: { target: string; permalink: string; title: string }[];
}

/** One curator maintenance proposal waiting for the owner's decision —
 * mirrors `palaia_hub.gateway.vault_protocol.ProposalSummary`. */
export interface ProposalSummary {
  permalink: string;
  title: string;
  status: string;
  created: string;
  /** The proposal's full markdown: the explanation, the plan, pre-images. */
  body: string;
}

export interface ReviewQueueResult {
  proposals: ProposalSummary[];
  decide_tool: string;
}

export interface ReviewDecideResult {
  permalink: string;
  status: string;
}

export interface InboxStatus {
  count: number;
  oldest_capture_id: string | null;
  oldest_age_seconds: number | null;
  last_capture_id: string | null;
  last_captured_at: string | null;
}

/** SPEC-504 deliverable #3: the local-only first-run funnel's read side.
 * Every `*_at` field is a Unix timestamp (seconds) or `null` until that
 * step happens on this hub — see `palaia_hub.funnel`'s module docstring
 * for why this is never transmitted anywhere beyond this one hub. */
export interface FunnelStatus {
  hub_started_at: number | null;
  vault_created_at: number | null;
  client_connected_at: number | null;
  first_memory_at: number | null;
  time_to_first_memory_seconds: number | null;
  time_to_first_memory_display: string | null;
}

/** Issue #1201: the Overview's one-time notices, dismissed on the hub so a
 * dismissal holds in every browser. */
export type NoticeKey = "first-memory" | "ai-tools-moved" | "addon-updates";

export interface Notices {
  /** Each dismissed notice and what was dismissed (for the moved notice,
   * which move); an absent notice still shows. */
  dismissed: Partial<Record<NoticeKey, string>>;
}

/** SPEC-210 deliverable #3: one vault's index status, as
 * `palaia_hub.dashboard_api.IndexStatusOut` returns it. */
export interface EmbedStatus {
  enabled: boolean;
  available: boolean;
  model: string;
  dim: number;
  total: number;
  ready: number;
  pending: number;
  failed: number;
  reason: string;
}

export interface IndexStatus {
  vault: string;
  schema_version: number;
  notes: number;
  observations: number;
  relations: number;
  unresolved_relations: number;
  embeds: EmbedStatus;
  embed_progress_percent: number;
  embed_summary: string;
}

/** `GET /api/auth/tokens/usage` — `palaia_hub.auth.routes.ClientUsageOut`
 * (issue 524): how much one client looked up and saved in its memory. */
export interface ClientUsage {
  client_id: string;
  /** The token's name, or `null` for a connection signed in another way. */
  name: string | null;
  profile: string | null;
  revoked: boolean;
  lookups: number;
  saves: number;
  sessions: number;
  /** Sessions whose first memory call was a save, not a lookup. */
  sessions_saved_first: number;
  days: { day: string; lookups: number; saves: number }[];
}

export interface TokenInfo {
  id: string;
  name: string;
  profile: string;
  scopes: string[];
  created_at: string;
  revoked_at: string | null;
  last_used_at: string | null;
}

/**
 * `GET /api/auth/sign-ins` (issue #703): an app signed in to this hub
 * through the browser, with the owner's account instead of an access key.
 * Hand-written like `SignInInfo` — the generator's hub has no sign-in
 * server, so the route is not in the committed schema. Mirrors
 * `palaia_hub.oauth.models.SignedInApp`.
 */
export interface SignedInApp {
  /** The app's public sign-in id, e.g. Claude Code's
   * `https://claude.ai/oauth/claude-code-client-metadata`. */
  client_id: string;
  client_name: string;
  /** The tool set it signed in for; `null` for one this hub no longer serves. */
  profile: string | null;
  /** ISO 8601, UTC: when it finished signing in. */
  signed_in_at: string;
  /** Issue #589, ISO 8601, UTC: its last request to this tool set; `null`
   * until it makes one after signing in. */
  last_used_at?: string | null;
  /** SPEC-703: whether the owner let this app manage palaia on this tool set. */
  manages_palaia?: boolean;
  /** The hosts its redirect addresses are on: which cloud app it is. */
  redirect_hosts?: string[];
}

/** SPEC-703: the scope that lets a connection manage palaia. */
export const MANAGE_PALAIA_SCOPE = "hub:admin";

/** SPEC-703: one admin tool call, as `GET /api/admin/journal` lists it.
 * Mirrors `palaia_hub.admin.journal.JournalEntry`. */
export interface AdminJournalEntry {
  id: number;
  /** ISO 8601, UTC. */
  at: string;
  tool: string;
  connection: {
    kind: "token" | "oauth";
    id: string;
    name: string;
    profile: string | null;
    via_cloud_entry: boolean;
  };
  /** The arguments, secrets replaced by `[hidden]`. */
  arguments: Record<string, unknown>;
  outcome: "done" | "preview" | "failed";
  message: string;
}

export interface AdminJournalPage {
  entries: AdminJournalEntry[];
  /** Pass as `before` for the next older page; `null` at the end. */
  next_before: number | null;
}

export interface CreatedToken {
  info: TokenInfo;
  /** Shown once — the caller must display it now, it cannot be recovered
   * from the store afterward. */
  token: string;
}

/** SPEC-305's profile editor — opt-in on the hub (present only when a
 * `DynamicGateway` is attached to `create_app`, same reasoning as the
 * types above for why this is hand-written rather than generated). Mirrors
 * `palaia_hub.gateway.api.GatewayProfileOut`. */
export interface GatewayProfile {
  path: string;
  label: string | null;
  vaults: string[];
  stash: boolean;
  /** Whether the profile carries the Telegram tools (issue 411). What it
   * may send is the Telegram screen's grants, default-deny. */
  telegram: boolean;
  hidden_tools: string[];
  semantic_routing: boolean;
  tool_count: number;
  /** External servers (SPEC-302) this profile mounts, by key. */
  upstreams: string[];
  managed: boolean;
  /** Which generation of this connection is current (SPEC-705). Deleted and
   * created again under the same path, it is a new connection with a new
   * one; a credential grant names the generation it was given to. */
  generation?: string | null;
}

/** SPEC-302's external-server registry, as the profile editor reads it to
 * offer upstream-server checkboxes (SPEC-304 follow-up) — mirrors
 * `palaia_hub.upstream.api.UpstreamOut`. */
export interface GatewayUpstream {
  key: string;
  kind: "http" | "stdio";
  display_name: string;
  namespace: string;
  enabled: boolean;
  target: string;
  profiles: string[];
  up: boolean;
  status: string;
  checked_at: number | null;
  tools: string[];
  secret_names: string[];
  tool_renames: Record<string, string>;
  /** SPEC-706: the sign-in of a server that uses one. */
  sign_in?: UpstreamSignIn | null;
  /** It answered the last check with a refusal (401 or 403). */
  sign_in_refused?: boolean;
}

/** `palaia_hub.gateway.api.GatewayToolOut`. */
export interface GatewayTool {
  name: string;
  description: string | null;
  hidden: boolean;
}

/** `palaia_hub.gateway.api.RenameSanitizationOut`. */
export interface RenameSanitization {
  action: string;
  requested: string;
  applied: string;
}

/** `palaia_hub.gateway.api.GatewayVaultOut`. */
export interface GatewayVaultIdentity {
  key: string;
  name: string;
  purpose: string;
  tool_renames: Record<string, string>;
  namespace: string;
  sanitized: RenameSanitization[];
}

/** SPEC-201's webhook management surface — opt-in on the hub (present only
 * when a `hook_store` is given to `create_app`), same reasoning as the
 * token types above for why this is hand-written rather than generated. */
/** `GET /api/timezone`: the zone every schedule is read in. */
export interface HubTimezone {
  /** The chosen zone, `null` while the server's own applies. */
  timezone: string | null;
  /** The zone in use, by name. */
  zone: string;
  /** The time there, with its offset. */
  now: string;
}

export interface HookInfo {
  id: string;
  url: string;
  events: string[];
  enabled: boolean;
  created_at: string;
  /** Why the last delivery did not work, null when it did (issue 1389). */
  failure?: string | null;
}

export interface CreatedHook {
  info: HookInfo;
  /** Shown once — signs every delivery; cannot be recovered afterward. */
  secret: string;
}

export interface DeadLetter {
  id: number;
  hook_id: string;
  event_id: string;
  event_name: string;
  attempts: number;
  last_error: string;
  created_at: string;
}

/** SPEC-307's automations editor — opt-in on the hub (present only when an
 * `automation_store` is given to `create_app`), hand-written for the same
 * reason the hooks/token types above are. */
export type ConditionOp = "equals" | "contains" | "prefix";

export interface ConditionClause {
  field: string;
  op: ConditionOp;
  value: string;
}

export interface MemoryWriteAction {
  kind: "memory_write";
  vault: string;
  what_it_concerns_template: string;
  why_keep_template: string;
  content_template: string;
  source_template?: string | null;
}

export interface StashSetAction {
  kind: "stash_set";
  namespace: string;
  key_template: string;
  value_template: string;
}

export interface NotificationAction {
  kind: "notification";
  title_template: string;
  body_template?: string;
}

/** Issue 1103: hand the event to an agent target (`TargetInfo`, below). */
export interface TargetAction {
  kind: "target";
  target: string;
  text_template: string;
  max_calls_per_hour: number;
}

/** Issue 1103: start a run of a palaia agent with the event as its input. */
export interface AgentAction {
  kind: "agent";
  agent: string;
  text_template: string;
}

/** Issue 1103: send a message through palaia's messenger. */
export interface MessengerAction {
  kind: "messenger";
  to: string;
  message_type: TelegramMessageType;
  urgency: TelegramUrgency;
  subject_template: string;
  body_template: string;
}

export type AutomationAction =
  | MemoryWriteAction
  | StashSetAction
  | NotificationAction
  | TargetAction
  | AgentAction
  | MessengerAction;

export interface AutomationInfo {
  id: string;
  name: string;
  trigger_event: string;
  condition: ConditionClause[];
  action: AutomationAction;
  enabled: boolean;
  created_at: string;
  /** Why the last delivery did not work, null when it did (issue 1389). */
  failure?: string | null;
}

/** Issue 1103's agent targets — the outside agents and services palaia hands
 * work to. Hand-written like the Telegram types: mirrors
 * `palaia_hub.targets.models`. No field here can carry a credential: a
 * target names the secrets that hold its token or key (`*_secret`), the
 * value goes to `storeSecret`. */
export type TargetKind =
  "http" | "claude_routine" | "claude_managed_agent" | "chatgpt_workspace_agent";

export type TargetSessionMode = "per_conversation" | "new" | "fixed";

export type HttpMethod = "POST" | "PUT" | "PATCH" | "GET";

/** A header an HTTP target sends: a plain value, or a stored secret. */
/** A header to send. The hub answers both `value` and `secret` for every
 * header, the unused one `null`; a request names only the one it uses. */
export type TargetHeader =
  | { name: string; value: string; secret?: null }
  | { name: string; secret: string; prefix?: string; value?: null };

interface TargetBase {
  name: string;
  label?: string | null;
  enabled: boolean;
  max_calls_per_hour: number;
}

export interface HttpTarget extends TargetBase {
  kind: "http";
  method: HttpMethod;
  url?: string | null;
  url_secret?: string | null;
  headers: TargetHeader[];
  body_template: string;
  content_type: string;
  private_network: boolean;
  retry: boolean;
  timeout_seconds: number;
}

export interface ClaudeRoutineTarget extends TargetBase {
  kind: "claude_routine";
  routine_id: string;
  token_secret: string;
}

export interface ClaudeManagedAgentTarget extends TargetBase {
  kind: "claude_managed_agent";
  api_key_secret: string;
  agent_id: string;
  agent_version?: number | null;
  environment_id: string;
  session: TargetSessionMode;
  session_id?: string | null;
  reply_timeout_seconds: number;
}

export interface ChatGptWorkspaceAgentTarget extends TargetBase {
  kind: "chatgpt_workspace_agent";
  trigger_id: string;
  token_secret: string;
  conversation: TargetSessionMode;
  conversation_key?: string | null;
}

export type TargetConfig =
  | HttpTarget
  | ClaudeRoutineTarget
  | ClaudeManagedAgentTarget
  | ChatGptWorkspaceAgentTarget;

export interface TargetCapabilities {
  kind: TargetKind;
  /** Whether the target's answer can come back into a Telegram chat. */
  can_reply: boolean;
  retry: string;
  new_run_per_call: boolean;
}

export interface TargetInfo {
  target: TargetConfig;
  capabilities: TargetCapabilities;
  /** Secrets the target names that are not stored (yet). */
  missing_secrets: string[];
  /** What is wrong with a target loaded from a file it is not valid in
   * (issue 1196): it is switched off and never called until it is saved
   * valid again. `null` for a valid target. */
  problem?: string | null;
}

export interface TargetTestResult {
  ok: boolean;
  detail: string;
  target: string;
  kind: TargetKind;
  link: string | null;
  reply: string | null;
  retryable: boolean;
  limited: boolean;
}

/** SPEC-710's agent rules — opt-in on the hub (the router is mounted only
 * when an `agent_rules_service` is given to `create_app`), hand-written like
 * the target types above. Mirrors `palaia_hub.agent_rules.models` and the
 * bodies and answers in `palaia_hub.agent_rules.routes`. Every write needs
 * the signed-in owner (403 otherwise); a refused change is a 400 with a
 * plain `detail` (a briefing over the budget names the app, the project
 * and the length). */
export type AgentRuleKind = "always" | "situational";

export type AgentHookEvent =
  | "session_start"
  | "user_prompt"
  | "pre_tool_use"
  | "post_tool_use"
  | "stop"
  | "session_end";

/** When and by whom: `owner` or the account's name (dashboard sign-in),
 * `admin-tool:<connection>`, `import:<…>`. `at` is ISO 8601 UTC. */
export interface AgentRulesStamp {
  at: string;
  by: string;
}

export type AgentRulesChange = "created" | "edited" | "removed" | "restored";

/** One past version of a rule or an agent text (newest first from the
 * history routes). */
export interface AgentRulesVersion {
  version: number;
  at: string;
  by: string;
  change: AgentRulesChange;
  /** For a restore: which version it brought back. */
  restored_from: number | null;
  /** The fields as they were: a rule's `RULE_FIELDS`, a text's `body`. */
  snapshot: Record<string, unknown>;
}

export interface AgentRule {
  id: string;
  text: string;
  kind: AgentRuleKind;
  when: string | null;
  recall: string | null;
  /** `null`: every project (and none). */
  project: string | null;
  /** `[]`: every app. */
  apps: string[];
  /** Rules of less specific levels this one replaces where it applies. */
  overrides: string[];
  reason: string;
  /** `YYYY-MM-DD` or `null`. */
  review_by: string | null;
  enabled: boolean;
  removed: boolean;
  order: number;
  version: number;
  created: AgentRulesStamp;
  updated: AgentRulesStamp;
}

/** A rule as `GET /api/agent-rules` lists it. */
export interface AgentRuleRow extends AgentRule {
  /** `review_by` is today or earlier. */
  review_due: boolean;
}

/** `PUT`/`POST /api/agent-rules/rules` (`RuleBody`). A `PUT` replaces every
 * field: send the whole rule, not only the changed one. */
export interface AgentRuleInput {
  text: string;
  kind: AgentRuleKind;
  when: string | null;
  recall: string | null;
  project: string | null;
  apps: string[];
  overrides: string[];
  reason: string;
  review_by: string | null;
  enabled: boolean;
  /** Left out: a new rule goes last, a changed one keeps its place. */
  order?: number | null;
}

export interface AgentText {
  body: string;
  version: number;
  updated: AgentRulesStamp | null;
}

export interface AgentProject {
  id: string;
  name: string;
  /** Normalised `host/owner/repo`. */
  remotes: string[];
  paths: string[];
  text: AgentText;
  version: number;
  created: AgentRulesStamp;
  updated: AgentRulesStamp;
}

/** `PUT /api/agent-rules/projects/{id}` (`ProjectBody`). */
export interface AgentProjectInput {
  name: string;
  remotes: string[];
  paths: string[];
}

export interface AgentHook {
  id: string;
  name: string;
  event: AgentHookEvent;
  matcher: string;
  command: string;
  timeout_s: number;
  apps: string[];
  enabled: boolean;
  removed: boolean;
  version: number;
  /** What a computer approves: sha256 over event, matcher, command, timeout. */
  sha: string;
  created: AgentRulesStamp;
  updated: AgentRulesStamp;
}

/** `POST`/`PUT /api/agent-rules/hooks` (`HookBody`). */
export interface AgentHookInput {
  name: string;
  event: AgentHookEvent;
  matcher: string;
  command: string;
  timeout_s: number;
  apps: string[];
  enabled: boolean;
}

export interface AgentRulesSettings {
  briefing_max_chars: number;
  /** The general rules as a short digest in every connection's server
   * instructions. */
  instructions_digest: boolean;
}

/** One app of the catalog: how the briefing reaches it, and the hook
 * events it has (empty for an app that runs no hooks). */
export interface AgentRulesApp {
  id: string;
  name: string;
  channel: "hook" | "instructions";
  hook_events: AgentHookEvent[];
}

/** `GET /api/agent-rules`: everything but the version histories. */
export interface AgentRulesOverview {
  revision: number;
  settings: AgentRulesSettings;
  limits: { briefing_min: number; briefing_max: number };
  longest_briefing: { chars: number; app: string; project: string | null };
  rules: AgentRuleRow[];
  projects: AgentProject[];
  global_text: AgentText;
  hooks: AgentHook[];
  apps: AgentRulesApp[];
}

/** `POST /api/agent-rules/import`: `apply: false` lists the rules the text
 * holds (`rules`), `apply: true` adds them all or none (`rule_ids`). */
export interface AgentRulesImportResult {
  applied: boolean;
  rule_ids: string[];
  rules: string[];
}

/** `POST /api/agent-rules/preview`. */
export interface AgentRulesPreview {
  app: string;
  project: string | null;
  briefing: string;
  chars: number;
  budget: number;
  /** Ids of rules the defensive cut left out. */
  left_out: string[];
  /** palaia's block in the app's user-level instruction file, markers included. */
  user_file_block: string | null;
  /** palaia's block in a project's instruction file; `null` without a project. */
  project_file_block: string | null;
}

export type AgentFileState =
  | "in_sync"
  | "changed"
  | "removed"
  | "paused"
  | "damaged"
  | "declined"
  | "error";

export type AgentHookState = "approved" | "waiting" | "not_supported" | "changed" | "damaged" | "error";

/** What the `palaia` program on a computer last reported (SPEC-710
 * "Device endpoints"); kept by the hub as it came, so every field may be
 * missing on an older or broken program. */
export interface AgentDeviceReport {
  revision?: number | null;
  apps?: { app: string; mode: "hook" | "file"; files: boolean }[];
  files?: {
    slot: string;
    level: "user" | "project";
    apps: string[];
    repo?: string | null;
    /** Home-relative, e.g. `~/.codex/AGENTS.md`. */
    path: string;
    state: AgentFileState;
    detail?: string | null;
  }[];
  hooks?: {
    id: string;
    app: string;
    approved_version: number | null;
    pending_version: number | null;
    state: AgentHookState;
    /** Why, for `error`. */
    detail?: string;
  }[];
}

/** `GET /api/agent-rules/devices`: every signed-in computer. */
export interface AgentDevice {
  id: string;
  name: string;
  platform: string;
  stopped: boolean;
  /** ISO 8601 UTC of the last report, `null` before `palaia agents setup`. */
  reported_at: string | null;
  report: AgentDeviceReport | null;
}

/** `POST …/devices/{id}/stop` and `…/resume` answer the device's entry. */
export interface AgentDeviceEntry {
  stopped: boolean;
  report: AgentDeviceReport | null;
  reported_at: string | null;
}

/** SPEC-704's palaia agents — opt-in on the hub (present only when an
 * `agent_service` is given to `create_app`), hand-written like the
 * automation types above. */
export interface AgentTelegramChat {
  bot: string;
  chat: string;
}

export interface AgentScriptStep {
  name: string;
  script: string;
  image?: string | null;
  network?: boolean;
  timeout_seconds?: number;
}

export interface AgentLimits {
  max_run_seconds: number;
  max_runs_per_day: number;
  /** `null`: the default where the model allows a turn limit. */
  max_turns: number | null;
  monthly_budget_usd: number;
  max_proactive_messages_per_day: number;
}

/** `script_only`: the script steps are the whole run, no model (#1090). */
export type AgentMode = "model" | "script_only";

/** What a person sets about an agent (create, preview). */
export interface AgentSpecIn {
  purpose: string;
  instructions: string;
  mode?: AgentMode;
  model?: Record<string, unknown> | null;
  tools?: {
    memory?: string | null;
    stash?: boolean;
    telegram?: boolean;
    /** A handle of its own in palaia's messenger, `agent-<name>` (#1086). */
    messenger?: boolean;
    addons?: string[];
  };
  triggers?: {
    schedule?: string[];
    events?: { event: string; condition?: ConditionClause[] }[];
  };
  steps?: AgentScriptStep[];
  reports_to?: { telegram?: AgentTelegramChat[]; dashboard?: boolean };
  limits?: Partial<AgentLimits>;
  timezone?: string | null;
  enabled?: boolean;
}

export interface AgentDefinition {
  name: string;
  purpose: string;
  instructions: string;
  mode: AgentMode;
  model: Record<string, unknown> | null;
  tools: {
    memory: string | null;
    stash: boolean;
    telegram: boolean;
    messenger: boolean;
    addons: string[];
  };
  triggers: {
    schedule: string[];
    events: { event: string; condition: ConditionClause[] }[];
  };
  steps: AgentScriptStep[];
  reports_to: { telegram: AgentTelegramChat[]; dashboard: boolean };
  limits: AgentLimits;
  timezone: string | null;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export type AgentRunOutcome = "ok" | "failed" | "timeout" | "limit" | "skipped" | "running";

export interface AgentRun {
  id: number;
  agent: string;
  trigger: "schedule" | "event" | "message" | "manual" | "test";
  trigger_detail: string;
  started_at: string;
  finished_at: string | null;
  duration_seconds: number;
  outcome: AgentRunOutcome;
  detail: string;
  tools_called: string[];
  messages_sent: number;
  proactive_messages: number;
  cost_usd: number;
  test: boolean;
}

/** One agent as the Agents screen shows it. */
export interface AgentView {
  agent: AgentDefinition;
  running: boolean;
  queued: number;
  last_run: AgentRun | null;
  /** Switched on, and its last three runs all failed (issue 1288). */
  failing: boolean;
  next_run: string | null;
  telegram_chats: AgentTelegramChat[];
  /** Its handle in palaia's messenger, when it has the messenger (#1086). */
  messenger_handle: string | null;
  model: Record<string, unknown> | null;
  spent_this_month_usd: number;
  summary: string;
}

export interface AgentToolsAvailable {
  memories: string[];
  addons: string[];
  built_in: Record<string, string>;
  telegram_chats_routed: { bot: string; chat: string; agents: string[] }[];
  note: string;
}

export interface AgentTestResult {
  run: AgentRun;
  messages: { bot: string; chat: string; text: string }[];
}

export type DeliveryStatus =
  | "pending"
  | "delivered"
  | "dead"
  | "condition_not_matched"
  | "unclear"
  | "not_run";

export interface DeliveryLogEntry {
  id: number;
  automation_id: string;
  event_id: string;
  event_name: string;
  status: DeliveryStatus;
  attempts: number;
  last_error: string;
  created_at: string;
  test: boolean;
}

/** SPEC-307's notification center — opt-in on the hub. */
export interface NotificationRecord {
  id: number;
  title: string;
  body: string;
  source: string;
  created_at: string;
  read: boolean;
  /** The dashboard page it is about, if there is one. */
  link?: string | null;
}

/** SPEC-303/304's marketplace — opt-in on the hub (present only when a
 * `market_service` is given to `create_app`), hand-written for the same
 * reason the other opt-in surfaces above are. Mirrors
 * `palaia_hub.market.models.MarketEntry`. */
export type MarketEntryKind =
  "remote" | "container" | "mcpb" | "skill" | "plugin";
/** `official`: palaia's own add-ons, from its signed catalog — the only ones
 * palaia vouches for; `curated`: the add-on list this server follows;
 * `manual`: added here by hand. The official MCP registry is no source
 * (owner decision 2026-12-12, SPEC-303). */
export type MarketProvenance = "official" | "curated" | "manual";
export type MarketSourceType = "image" | "url";

export interface MarketSourceLocator {
  type: MarketSourceType;
  value: string;
}

/** A `config_schema` property (SPEC-304 deliverable #2's fixed subset).
 * `type: "secret"` is palaia's own extension, not a JSON Schema primitive
 * — the one signal the form renderer needs to route a value to the
 * secret store instead of a plain field. `format: "path"` on a string
 * marks a declared container mount. */
export interface MarketConfigProperty {
  type?: "string" | "number" | "boolean" | "secret";
  title?: string;
  /** One or two sentences under the field. */
  description?: string;
  /** What the field starts with in the install form. */
  default?: string | number | boolean;
  enum?: string[];
  /** `ordered-list`: one comma-separated string of `options` values, in the
   * order the owner put them (SPEC-304). */
  format?: string;
  options?: MarketConfigOption[];
}

/** One choice of an `ordered-list` setting; `secret` names the key field
 * the choice uses, or several (a key and its secret), shown with it. */
export interface MarketConfigOption {
  value: string;
  title?: string;
  description?: string;
  secret?: string | string[];
}

export interface MarketConfigSchema {
  type?: "object";
  properties?: Record<string, MarketConfigProperty>;
  required?: string[];
}

export interface MarketEntry {
  id: string;
  name: string;
  one_liner: string;
  kind: MarketEntryKind;
  source: MarketSourceLocator;
  config_schema: MarketConfigSchema | null;
  permissions: string[];
  /** Where a container add-on serves MCP (ADR-008); absent for other kinds. */
  container?: {
    port: number;
    path: string;
    web_port: number | null;
    /** What it may use, when it asks for more than palaia's 1 GB (issue 1351). */
    memory_mb?: number | null;
  } | null;
  maintainer: string;
  /** Reviewed by palaia: only ever true for palaia's official add-ons. */
  verified: boolean;
  provenance: MarketProvenance;
  /** What the add-on keeps on this server, in a few words. */
  data_note?: string | null;
  /** Only in search results, for an entry added by hand: names this version
   * of it, for removing exactly the one shown (SPEC-303). */
  revision?: string | null;
}

/** Where palaia's official add-ons come from (issue 409). Mirrors
 * `palaia_hub.market.official.OfficialCatalogStatus`: `online` loaded and
 * signature-checked on the last check, `saved` the last copy loaded online,
 * `bundled` the catalog that came with this palaia version. */
export interface OfficialCatalogStatus {
  source: "online" | "saved" | "bundled";
  generated_at: string;
  /** Whether the last check found a catalog that passed. */
  ok: boolean;
  checked_at: string;
  /** Why the last check failed, per address, in the hub's English. */
  problem: string;
  address: string;
  /** Add-ons kept at this release's version: their newer one needs a newer palaia. */
  held_back: string[];
  summary: string;
}

/** An entry added by hand that is not offered, because a listed add-on uses
 * its id by now; the owner can still remove it. */
export interface HiddenMarketEntry {
  entry: MarketEntry;
  /** The name of the listed add-on the id stands for. */
  hidden_by: string;
  /** Names this entry when it is removed. */
  revision: string;
}

export interface MarketSearchResult {
  entries: MarketEntry[];
  hidden?: HiddenMarketEntry[];
  stale: boolean;
  notes: Record<string, string>;
  /** `null` when the search left palaia's own add-ons out. */
  catalog?: OfficialCatalogStatus | null;
}

/** What installing an entry would actually run or connect to (issue 349) —
 * the consent screen shows it before asking, and the token the hub issues
 * is bound to `plan_hash`: an install whose plan no longer matches is
 * refused with a 409. The hash covers the target, the permissions, which
 * settings are secrets and who stands behind the listing, so the consent
 * screen renders all of them from here. */
export interface PlanPreview {
  /** The listing this plan was made from: its origin, review and texts. */
  entry: MarketEntry;
  kind: "http" | "container";
  /** `http`: the address the hub will connect to. */
  url: string | null;
  /** `container`: the image that will be pulled and run. */
  image: string | null;
  /** The permissions the entry declares. */
  permissions: string[];
  /** The settings form to show. */
  config_schema: MarketConfigSchema | null;
  /** SPEC-706: the server asks for a sign-in, which follows the install. */
  sign_in?: boolean;
  plan_hash: string;
}

/** SPEC-706: one outside server's sign-in — mirrors
 * `palaia_hub.upstream.oauth_api.SignInStateOut`. Never a token. */
export interface UpstreamSignIn {
  key: string;
  state: "signed_in" | "sign_in_needed" | "step_up_needed";
  issuer: string | null;
  /** The scopes granted. */
  scopes: string[];
  /** Scopes the server asked for that were not granted. */
  step_up_scopes: string[];
  expires_at: number | null;
  /** `pre-registered` (a client ID the owner entered) or `dynamic`. */
  client: string | null;
  detail: string;
  /** Everyone using this server's tools through palaia acts as the owner. */
  acts_as_owner: boolean;
}

/** How the browser comes back from the service: to this dashboard, which
 * completes the sign-in; to the hub's public address, where
 * `finishUpstreamSignIn` picks it up; or to an address nothing listens at,
 * which the owner pastes. */
export type UpstreamSignInReturn = "dashboard" | "public" | "paste";

/** `palaia_hub.upstream.oauth_api.SignInOptionsOut`. */
export interface UpstreamSignInOptions {
  key: string;
  issuer: string;
  resource: string;
  offered_scopes: string[];
  default_scopes: string[];
  registration: "pre-registered" | "dynamic" | "needs-client";
  redirect_uri: string;
  /** The address to register a client with when the service does not take
   * `redirect_uri`. */
  paste_redirect_uri: string;
  return_via: UpstreamSignInReturn;
}

/** The issuer and resource from `UpstreamSignInOptions` the owner saw and
 * confirms by starting a sign-in or saving a client. */
export type UpstreamSignInSeen = Pick<UpstreamSignInOptions, "issuer" | "resource">;

/** `palaia_hub.upstream.oauth_api.SignInStartOut`. */
export interface UpstreamSignInStart {
  authorization_url: string;
  redirect_uri: string;
  return_via: UpstreamSignInReturn;
  expires_at: number;
}

/** `palaia_hub.upstream.oauth_api.SignInFinishOut`. */
export interface UpstreamSignInFinish {
  /** The browser has not come back yet: ask again. */
  waiting: boolean;
  sign_in: UpstreamSignIn;
}

/** `palaia_hub.market.addon_memory.AddonMemoryOut`: bytes. */
export interface AddonMemory {
  used: number;
  limit: number;
  /** Close to its limit. */
  high: boolean;
  /** When the server last ended a part of it for lack of memory. */
  ran_out_at: number | null;
}

/** `GET /api/memory-use` (issue 1350). */
export interface MemoryUse {
  /** `null` where the system does not say. */
  server: { total: number; available: number; low: boolean } | null;
  /** The disk palaia writes to with the least room left. Missing on an older hub. */
  disk?: { total: number; free: number; low: boolean } | null;
  /** The running container add-ons, the largest first. */
  addons: (AddonMemory & { upstream_key: string; name: string })[] | null;
}

export interface ConsentToken {
  token: string;
  expires_at: number;
  preview: PlanPreview;
}

export interface InstalledAddon {
  upstream_key: string;
  entry_id: string;
  name: string;
  kind: MarketEntryKind;
  provenance: MarketProvenance;
  installed_ref: string;
  current_ref: string | null;
  update_available: boolean;
  up: boolean;
  /** Issue 1355: its container was started a moment ago and does not answer
   * yet. Absent on an older hub. */
  starting?: boolean;
  status: string;
  profiles: string[];
  installed_at: number;
  /** Whether the add-on has a screen the dashboard can show (issue 493). */
  screen: boolean;
  /** The settings it was installed with, by environment name, and how each
   * is kept — names only, never a value (rc16 review H4.2). */
  settings: Record<string, "plain" | "secret">;
  /** SPEC-706: the sign-in of an add-on that uses one. */
  sign_in?: UpstreamSignIn | null;
  /** Issue 844: the settings form of the installed version; `null` when the
   * hub does not know it (an older install whose listing changed). */
  config_schema?: MarketConfigSchema | null;
  /** The plain settings' current values, by field name. Never a secret. */
  config?: Record<string, string>;
  /** The secret fields that hold a saved value, by field name. */
  secrets_set?: string[];
  /** Issue 1204: the way a running container add-on reaches the internet,
   * as its health check reports it; `null` when it reports none. */
  route?: AddonRoute | null;
  /** How many tools it offers while connected; `null` when not connected. */
  tool_count?: number | null;
  /** What the add-on keeps on this server, in a few words. */
  data_note?: string | null;
  /** What a running container add-on uses of its memory. */
  memory?: AddonMemory | null;
}

/** The data of a removed add-on, kept for a later install. */
export interface KeptAddonData {
  addon_key: string;
  /** Empty when palaia does not know which add-on left the data. */
  entry_id: string;
  name: string;
  removed_at: number;
  /** Names this removal, and no later one of the same add-on. */
  removal_id: string;
}

/** Issue 1204: an add-on's route, in the add-on's own words (plain text). */
export interface AddonRoute {
  route: "direct" | "proxy" | "tailscale";
  target?: string | null;
  /** `null` with the direct route, or when the add-on did not say. */
  state?: "starting" | "reachable" | "unreachable" | null;
  detail?: string | null;
  checked_at?: string | null;
}

/** A one-time ticket that opens one WebSocket under `/api/` (issue 493). */
export interface WebSocketTicket {
  ticket: string;
  expires_in: number;
}

/** SPEC-402/403/405's session directory and messenger — opt-in on the hub
 * (present only when `directory_service`/`messenger_service` are given to
 * `create_app`), hand-written for the same reason the token/hook/
 * automation types above are: the generator runs `create_app(HubConfig())`
 * with neither wired, so the schema never sees these routes. Mirrors
 * `palaia_hub.directory.models`/`palaia_hub.messenger.models`. */
export type SessionStatus = "active" | "idle" | "stale";

export interface SessionRecord {
  handle: string;
  scope: string;
  host: string;
  platform: string;
  agent_kind: string;
  model: string;
  status: SessionStatus;
  capabilities: string[];
  registered_at: number;
  last_seen_at: number;
  ttl_seconds: number;
}

export interface SessionListResult {
  sessions: SessionRecord[];
}

export interface DeregisterResult {
  handle: string;
  deregistered: boolean;
}

export type MessageType =
  "request" | "inform" | "question" | "handoff" | "broadcast";
export type Urgency = "low" | "normal" | "high";
export type DeliveryState = "pending" | "delivered" | "acked";

/** An envelope with its body withheld, plus delivery state — the shape
 * every messenger listing route returns (`palaia_hub.messenger.models.
 * EnvelopeMetadata`). `from` is a reserved-looking name in the wire shape
 * (mirroring the Python model's own `from_`/`from` split) but a perfectly
 * ordinary TypeScript property key. */
export interface EnvelopeMetadata {
  id: string;
  type: MessageType;
  from: string;
  to: string;
  recipient: string;
  subject: string;
  urgency: Urgency;
  expects_reply: boolean;
  refs: string[];
  reply_to: string | null;
  created_at: number;
  expires_at: number;
  state: DeliveryState;
  body_bytes: number;
}

export interface MessageFlowsResult {
  flows: EnvelopeMetadata[];
}

export interface ThreadMetadataResult {
  root_id: string;
  flows: EnvelopeMetadata[];
}

/** The envelope shape a send actually returns (with a body, unlike the
 * metadata-only listing shapes above) — mirrors
 * `palaia_hub.messenger.models.Envelope`. */
export interface Envelope {
  id: string;
  type: MessageType;
  from: string;
  to: string;
  subject: string;
  urgency: Urgency;
  expects_reply: boolean;
  body: string;
  refs: string[];
  reply_to: string | null;
  created_at: number;
  expires_at: number;
}

export interface SendResult {
  envelopes: Envelope[];
  recipients: string[];
  broadcast_query: string | null;
}

export interface EndConversationResult {
  root_id: string;
  expired: EnvelopeMetadata[];
}

/** One envelope copy **with** its body — the owner's read (mirrors
 * `palaia_hub.messenger.models.InboxItem`/`EnvelopeDetailResult`). The one
 * shape the Agents screen fetches on expanding a message row (deliverable
 * #1: "metadata first, body on expand — owner-only surface"). */
export interface InboxItem {
  envelope: Envelope;
  recipient: string;
  state: DeliveryState;
  delivered_at: number | null;
  acked_at: number | null;
}

export interface EnvelopeDetailResult {
  item: InboxItem;
}

/** SPEC-705's Devices screen and confirm page — hand-written like the
 * Telegram types above; mirrors `palaia_hub.devices.api`. No field here can
 * carry a device key or a device code: the hub never sends either to the
 * dashboard. Times are epoch seconds. */
export interface DeviceRow {
  id: string;
  name: string;
  /** `<os>-<arch>`, e.g. `darwin-arm64`. */
  platform: string;
  signed_in_at: number;
  last_used_at: number | null;
}

export type DeviceSignInState = "pending" | "approved" | "denied" | "used";

export interface DeviceSignIn {
  /** `ABCD-EFGH`, as the device shows it. */
  user_code: string;
  name: string;
  platform: string;
  requested_at: number;
  expires_at: number;
  state: DeviceSignInState;
}

export interface DevicesView {
  devices: DeviceRow[];
  pending: DeviceSignIn[];
  /** "Add a device": one line per system, for this hub's address. */
  add: { hub_url: string; unix: string; windows: string };
}

/** Issue 439's Telegram panel and issue 463's editor — hand-written for
 * the same reason as the directory/messenger types above. Mirrors
 * `palaia_hub.telegram.dashboard_api` and the `BotCheck`/`RecentMessage`/
 * `TelegramDestination`/`TelegramGrant` models in
 * `palaia_hub.telegram.models`. No field here can carry a token or a
 * message's text — the hub's models have none. A bot names the secret its
 * token is filed under; the token itself goes to `storeSecret`. */
export type TelegramTransport = "polling" | "webhook";

export interface TelegramPollingState {
  running: boolean;
  last_ok_at: number | null;
  last_error: string | null;
  last_error_at: number | null;
  consecutive_failures: number;
}

export interface TelegramBotCheck {
  ok: boolean;
  username: string | null;
  checked_at: number;
  error: string | null;
}

export interface TelegramBotStatus {
  key: string;
  /** The configured label, or the key when there is none. */
  label: string;
  /** The configured label itself; `null` when there is none. */
  configured_label: string | null;
  transport: TelegramTransport;
  enabled: boolean;
  /** The secret-store name the token is filed under — never the token. */
  token_secret: string;
  /** Webhook bots only: the name of the secret Telegram echoes. */
  webhook_secret: string | null;
  token_stored: boolean;
  /** Webhook bots only; `null` for a polling bot. */
  webhook_secret_stored: boolean | null;
  /** `null` for a webhook bot or a switched-off one. */
  polling: TelegramPollingState | null;
  last_update_at: number | null;
  last_check: TelegramBotCheck | null;
}

export type TelegramDestinationKind =
  "messenger" | "inbox" | "event" | "agent" | "session" | "target";

export type TelegramMessageType =
  "request" | "inform" | "question" | "handoff" | "broadcast";

export type TelegramUrgency = "low" | "normal" | "high";

/** Where a rule sends a message, as configured. */
export interface TelegramDestination {
  kind: TelegramDestinationKind;
  /** `messenger`: the recipient handle or broadcast query. */
  to?: string | null;
  message_type?: TelegramMessageType;
  urgency?: TelegramUrgency;
  /** `inbox`: the vault whose inbox it lands in. */
  vault?: string | null;
  /** `event`: a label carried as `data.label`. */
  label?: string | null;
  /** `agent` (SPEC-704): the palaia agents this chat talks to; with
   * several, a message names one with `@name`. */
  agents?: string[] | null;
  /** `session` (issue 494): the channel name a Claude Code session listens
   * under. */
  session?: string | null;
  /** Issue 494: the tool set whose Claude Code session receives. */
  profile?: string | null;
  /** `target` (issue 1103): the agent target's name. */
  target?: string | null;
  /** `target`: the most calls this rule makes per hour. */
  max_calls_per_hour?: number;
}

export interface TelegramRoute {
  bot: string;
  /** A numeric chat id, a public `@name`, or `*` for every chat. */
  chat: string;
  kind: TelegramDestinationKind;
  /** `messenger:<to>`, `inbox:<vault>`, `event`, `agent:<names>` or
   * `session:<profile>/<name>`. */
  destination: string;
  /** The destination as configured, for the editor. */
  target: TelegramDestination;
  /** Issue 1083: the Telegram user ids the rule delivers from; empty for
   * everyone in the chat. Absent from a hub older than that. */
  senders?: number[];
}

/** A rule as the editor sends it. */
export interface TelegramRouteInput {
  bot: string;
  chat: string;
  destination: TelegramDestination;
  senders?: number[];
}

/** What one MCP profile may send to. `*` = every one; `[]` = none. */
export interface TelegramGrant {
  profile: string;
  bots: string[];
  chats: string[];
}

export interface TelegramBotInput {
  key: string;
  label?: string | null;
  transport?: TelegramTransport;
  enabled?: boolean;
  token_secret?: string | null;
  webhook_secret?: string | null;
}

export interface TelegramBotPatch {
  label?: string | null;
  transport?: TelegramTransport;
  enabled?: boolean;
  token_secret?: string | null;
  webhook_secret?: string | null;
}

export interface TelegramRecentMessage {
  at: number;
  bot: string;
  chat_id: number;
  chat_type: string;
  chat_username: string | null;
  message_id: number;
  text_chars: number;
  routed: boolean;
  destination: string | null;
  delivered: boolean;
  detail: string;
  /** A dropped message only: the chat keys a rule could have used. */
  candidates: string[] | null;
}

/** One open Claude Code channel (issue 494) — `palaia_hub.telegram.channels.
 * ChannelSessionInfo`. No secret, no message text. */
export interface TelegramChannelSession {
  name: string;
  handle: string;
  profile: string;
  host: string;
  scope: string;
  opened_at: number;
  last_seen_at: number;
  /** Whether a rule naming this channel would deliver right now. */
  listening: boolean;
  queued: number;
}

export interface TelegramStatus {
  bots: TelegramBotStatus[];
  routes: TelegramRoute[];
  grants: TelegramGrant[];
  /** Newest first. */
  recent: TelegramRecentMessage[];
  /** Vaults an inbox rule can deliver into right now. */
  vaults: string[];
  /** Whether a messenger rule has a messenger to deliver to. */
  messenger: boolean;
  /** Whether a session rule has a session directory to deliver through. */
  session_routing: boolean;
  /** Open Claude Code channels, newest first. */
  sessions: TelegramChannelSession[];
  /** Rules and bots the config accepts but this hub cannot serve. */
  warnings: string[];
  /** Whether the editor can save (false only without a config.yaml). */
  editable: boolean;
}

/** Issue 438's backup screen — hand-written like `UpdateCheckResponse`:
 * the routes return `dict[str, Any]`, and the committed schema predates
 * them. Mirrors `palaia_hub.backup_api` (the list), `BackupTarget.describe`
 * and `palaia_hub.backup_schedule.TargetRunRecord`/`BackupScheduler.status`.
 * Times are seconds since the epoch. No field carries anything from inside
 * an archive. */
export interface BackupLastRun {
  finished_at: number;
  ok: boolean;
  trigger: "manual" | "schedule";
  artifact: string | null;
  bytes_written: number | null;
  pruned: number;
  duration_seconds: number | null;
  /** Why a failed run failed, in the hub's own words. */
  reason: string | null;
}

export interface BackupTargetInfo {
  name: string;
  kind: string;
  destination: string;
  carries_full_archive: boolean;
  secret_safe: boolean;
  /** Local-directory targets only: how many archives it keeps. */
  keep_last?: number | null;
  running: boolean;
  last_run: BackupLastRun | null;
}

export interface BackupSchedule {
  interval_hours: number;
  /** `null` while a scheduled pass is running. */
  next_run_at: number | null;
  last_pass_at: number | null;
  running: boolean;
}

export interface BackupTargetsResponse {
  targets: BackupTargetInfo[];
  /** `null` when `backup.interval_hours` is not set. */
  schedule: BackupSchedule | null;
  /** SPEC-705: whether a backup password is set (archives are encrypted). */
  password_set?: boolean;
}

/** SPEC-705: what the hub says about the backup password — whether one is
 * set and since when, never the password or a key. */
export interface BackupPasswordStatus {
  set: boolean;
  set_at: string | null;
}

/** Issue 438: a vault pushed to a git repository the owner names. Mirrors
 * `palaia_hub.vault_remote.VaultRemotes.describe`. The token is write-only:
 * the hub only ever says whether one is stored. */
export interface VaultPushRecord {
  ok: boolean;
  trigger: "manual" | "schedule";
  finished_at: number;
  /** The pushed commit, on success. */
  commit: string | null;
  /** Why a failed push failed, in the hub's words (no token in it). */
  reason: string | null;
}

export interface VaultRemoteInfo {
  vault: string;
  /** `false` for a push left behind by a vault that no longer exists. */
  registered: boolean;
  remote: {
    url: string;
    branch: string;
    username: string;
    has_token: boolean;
  } | null;
  /** Issue 986: an older secret both this copy and a connected tool named;
   * palaia uses it for neither until the owner says whose it is. */
  legacy_secret?: string | null;
  pushing: boolean;
  last_push: VaultPushRecord | null;
}

export interface VaultRemotesResponse {
  vaults: VaultRemoteInfo[];
}

export interface VaultRemoteRequest {
  url: string;
  branch?: string;
  username?: string;
  /** Leave out to keep the stored token. */
  token?: string;
}

/** `POST /api/backup/targets/{name}/run` — `BackupRun.to_json`. */
export interface BackupRunResult {
  target: string;
  kind: string;
  destination: string;
  artifact: string;
  bytes_written: number;
  pruned: string[];
  duration_seconds: number;
}

/**
 * SPEC-701: the AI tools on the palaia server (Claude Code, Codex,
 * Antigravity, Grok Build), reached through the host helper. Hand-written
 * against the implementation contract: the routes are mounted only where
 * the helper's socket exists, so the generated schema does not have them.
 */
export type AiToolName = "claude" | "codex" | "agy" | "grok";
export type AiToolState =
  | "not_installed"
  | "signed_out"
  | "sign_in_unknown"
  | "signed_in"
  | "cannot_confine"
  | "checking"
  | "check_incomplete";

export interface AiToolRow {
  tool: AiToolName;
  label: string;
  state: AiToolState;
  found: boolean;
  path: string | null;
  version: string | null;
  signed_in: boolean | null;
  plan: string | null;
  confinement: "passed" | "failed" | "pending";
  confinement_reason: string | null;
  can_sign_out: boolean;
  sign_in_hint: string | null;
  /** Claude Code asks for 4 GB of RAM and this server has less. */
  ram_warning: boolean;
  /** Why the tool's network route can't be used now; palaia then starts
   * none of its programs (SPEC-709). */
  route_error: string | null;
  /** Whether the helper keeps the tool on its network route (Landlock);
   * `null` on the direct route or while the route can't be used. */
  route_enforced: boolean | null;
  /** Why the route isn't enforced, in the helper's words. */
  route_enforcement_reason: string | null;
}

export interface AiToolsHelper {
  version: string;
  user: string;
  arch: string;
  glibc: string | null;
  mem_mb: number;
}

/** Securing the server moved the AI tools to palaia's own user (issue
 * 826): their sign-ins stayed with the account they ran as before. */
export interface AiToolsMoved {
  /** The account the tools ran as before. */
  from_user: string;
  /** In `AiToolsView`: the tools still to install or sign in to. From
   * `GET /api/ai-tools/moved`: every tool that account had. */
  tools: AiToolName[];
}

export interface AiToolsView {
  /** False where this install has no helper (compose and store installs,
   * or the installer's option was declined). */
  available: boolean;
  reason: string | null;
  helper: AiToolsHelper | null;
  tools: AiToolRow[];
  /** Set while tools a move left behind still need installing or signing in. */
  moved?: AiToolsMoved | null;
  /** How palaia was installed (`PALAIA_INSTALL`), so the unavailable hint
   * names the fix that fits: on a Raspberry Pi its own update or a restart. */
  install?: "installer" | "pi" | "docker" | null;
}

/** One line of an install's streamed answer. */
export type AiToolInstallLine =
  | { type: "output"; text: string }
  | { type: "exit"; code: number }
  | { type: "error"; code?: string; detail?: string };

export type ModelChoice = "none" | "tool" | "api";
export type ModelProviderId = "anthropic" | "openai" | "gemini" | "xai" | "openai_compatible";

export interface ModelApiSettings {
  provider: ModelProviderId;
  model: string;
  base_url: string | null;
  monthly_limit_usd: number;
  price_input_per_mtok: number | null;
  price_output_per_mtok: number | null;
}

export interface ModelProvider {
  id: ModelProviderId;
  label: string;
  default_model: string;
  needs_base_url: boolean;
  /** The secret-store name the provider's API key goes under. */
  key_secret: string;
  default_price_input_per_mtok: number | null;
  default_price_output_per_mtok: number | null;
}

export interface ModelUsage {
  month: string;
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  runs: number;
  limit_reached: boolean;
}

/** SPEC-702: what the person decides about tidying up a memory. */
export type ConsolidationAnswer = "off" | "suggest" | "auto";
/** `unset` behaves like `off` until somebody answers. */
export type ConsolidationMode = "unset" | ConsolidationAnswer;
export type ConsolidationScheduleKind = "off" | "daily" | "weekly";

export interface ConsolidationSchedule {
  kind: ConsolidationScheduleKind;
  /** "HH:MM" in the hub's time zone. */
  time: string;
  /** 0 = Monday .. 6 = Sunday; only for `weekly`, else `null`. */
  weekday: number | null;
}

/** `palaia_hub` consolidation settings of one memory (SPEC-702 "Settings"). */
export interface ConsolidationSettings {
  mode: ConsolidationMode;
  /** Run once when an import into this memory finishes. */
  after_import: boolean;
  schedule: ConsolidationSchedule;
  /** In automatic mode, also change notes a person last edited. */
  include_human_notes: boolean;
  /** 1..500. */
  max_changes_per_run: number;
  /** `null`: the model chosen in Settings › Model. */
  runner: string | null;
}

export interface ConsolidationRunnerOption {
  /** `null`: "The model from Settings > Model". */
  value: string | null;
  label: string;
}

export type ConsolidationOp =
  | "merge"
  | "move"
  | "retitle"
  | "append"
  | "replace_body"
  | "retire"
  | "proposal";

export interface ConsolidationChange {
  /** 0-based within the run. */
  index: number;
  op: ConsolidationOp;
  /** Permalinks of the notes the change touched. */
  targets: string[];
  /** The model's reason, shown as given. */
  reason: string;
  /** e.g. "Merged “Rate limits (old)” into “Rate limits”" (in the language of the request). */
  summary: string;
  undone: boolean;
  undone_at: string | null;
}

export interface ConsolidationCounts {
  merged: number;
  moved: number;
  retitled: number;
  superseded: number;
  appended: number;
  rewritten: number;
  proposals: number;
  left: number;
  rejected: number;
}

/** A group of notes a run looked at and left as it was. */
export interface ConsolidationLeft {
  notes: { path: string; permalink: string; title: string; checksum: string }[];
  /** The model's words; empty when it gave none or `rejected`. */
  reason: string;
  /** The model had a plan that did not pass the hub's checks. */
  rejected: boolean;
}

export interface ConsolidationRun {
  id: string;
  vault: string;
  trigger: "manual" | "schedule" | "import";
  mode: "suggest" | "auto";
  state: "running" | "finished" | "failed" | "stopped";
  /** ISO, UTC "Z". */
  started_at: string;
  finished_at: string | null;
  /** Which model judged. */
  model: string;
  /** One line, in English, for AI apps; the page says `counts` itself. */
  summary: string;
  counts: ConsolidationCounts;
  /** In the language of the request. */
  error: string | null;
  /** How many groups the run found and how many of them it judged; the
   * others wait for the next run. Both 0 for a run of an earlier palaia. */
  found: number;
  judged: number;
  /** What the run left as it was; empty in the list answer, like `changes`. */
  left: ConsolidationLeft[];
  /** The memory's identity when the run started; a memory created anew
   * under the same name has another one (the run never touches it). */
  memory_id?: string | null;
  /** Empty in the list answer; the run's own answer carries them. */
  changes: ConsolidationChange[];
}

/** `GET`/`PUT /api/vaults/{vault}/consolidation`. */
export interface ConsolidationStatus {
  vault: string;
  settings: ConsolidationSettings;
  /** `mode` is not `unset`. */
  answered: boolean;
  running: boolean;
  /** A model is chosen (Settings › Model); without one a run judges nothing. */
  model_active: boolean;
  model_label: string;
  runner_options: ConsolidationRunnerOption[];
  /** Plain-language reason runs are paused (e.g. a spending limit). */
  paused: string | null;
  last_run: ConsolidationRun | null;
}

/** `GET`/`PUT /api/model`: which model the curator and consolidation use. */
export interface ModelView {
  choice: ModelChoice;
  tool: AiToolName | null;
  api: (ModelApiSettings & { has_key: boolean }) | null;
  providers: ModelProvider[];
  /** `null` when the hub cannot read its spending record (`model_usage.json`). */
  usage: ModelUsage | null;
  /** `curator.runner_command` is set in config.yaml and wins. */
  runner_override: boolean;
  curator_active: boolean;
}

export type ModelUpdate =
  | { choice: "none" }
  | { choice: "tool"; tool: AiToolName }
  | { choice: "api"; api: ModelApiSettings };

/** Base URL for API calls. Empty string = same-origin (the hub serves the
 * dashboard build itself, per this SPEC's static-serving deliverable), so
 * this only needs a value in local dev against a hub on another port. */
const API_BASE = import.meta.env.VITE_API_BASE ?? "";

export class ApiError extends Error {
  readonly path: string;
  readonly status: number;
  readonly body: unknown;

  constructor(path: string, status: number, body: unknown) {
    super(`${path} responded ${status}`);
    this.name = "ApiError";
    this.path = path;
    this.status = status;
    this.body = body;
  }
}

/**
 * SPEC-401 deliverable #3: the hub requires this header on every
 * state-changing call under `/api/*`, carrying the value of the cookie its
 * sign-in flow set (a double-submit pair — see
 * `palaia_hub.admin_session`). Read fresh per request rather than cached at
 * module load: signing in replaces the cookie, and a value cached from
 * before that would be stale for the rest of the page's life.
 */
const CSRF_COOKIE = "palaia_oauth_csrf";
/** Its name over http (`palaia_hub.security.cookie_names`). */
const HTTP_CSRF_COOKIE = "palaia_http_csrf";
const CSRF_HEADER = "X-Palaia-CSRF";

/** Methods the hub lets through with no token, because they change nothing. */
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

function readCookie(name: string): string {
  // `document.cookie` is a single "a=1; b=2" string; the session cookie
  // itself is HttpOnly and deliberately invisible here.
  for (const part of document.cookie.split(";")) {
    const [key, ...rest] = part.trim().split("=");
    if (key === name) return decodeURIComponent(rest.join("="));
  }
  return "";
}

/** Every token this browser holds. Behind a proxy that does not say it speaks
 * https, only the hub knows which of the two counts. */
function csrfToken(): string {
  return [readCookie(HTTP_CSRF_COOKIE), readCookie(CSRF_COOKIE)].filter(Boolean).join(",");
}

/** One redirect per page life, however many calls fail at once. */
let signInRedirectStarted = false;

/** Test seam: forget that a redirect already happened. */
export function resetSignInRedirect(): void {
  signInRedirectStarted = false;
}

/**
 * Send the browser to the hub's one sign-in door, and come back here.
 *
 * `signInUrl` comes from the hub's own 401 body, so the password form and
 * the identity-provider start are handled by the same code path (the hub
 * decides which one exists). The screen the operator was on travels along as
 * `next`, which is why a session expiring mid-use costs one redirect and
 * not their place in the app.
 */
function redirectToSignIn(signInUrl: string): void {
  if (signInRedirectStarted) return;
  signInRedirectStarted = true;
  const next = `${window.location.pathname}${window.location.search}`;
  window.location.assign(`${signInUrl}?next=${encodeURIComponent(next)}`);
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  /** A file sent as the body itself, with its own content type, instead of
   * JSON (the import's zip, issue 739). */
  upload?: { data: Blob; contentType: string };
  /** Set false for a call with no response body to parse (a 204 DELETE). */
  expectJson?: boolean;
  /** Issue 384: lets a screen cancel a request its next keystroke made stale. */
  signal?: AbortSignal;
}

function detailOf(body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  return typeof detail === "string" ? detail : "";
}

function signInUrlFrom(body: unknown): string | null {
  if (typeof body !== "object" || body === null) return null;
  const candidate = (body as { sign_in_url?: unknown }).sign_in_url;
  return typeof candidate === "string" && candidate ? candidate : null;
}

/** Turn a refused call into an `ApiError` carrying the hub's JSON body; a
 * 401 that names the sign-in page sends the browser there. */
async function failWith(path: string, response: Response): Promise<never> {
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    body = "";
  }
  if (response.status === 401) {
    const signInUrl = signInUrlFrom(body);
    if (signInUrl) redirectToSignIn(signInUrl);
  }
  // Every call fails alike at an address palaia does not know, so the whole
  // page says what to do (`components/UnknownAddress.tsx`).
  if (response.status === 421) reportUnknownAddress(detailOf(body));
  throw new ApiError(path, response.status, body);
}

/** `POST` with no body and read the answer as JSON lines (an AI tool's
 * install streams its output, SPEC-701). */
async function postForLines(path: string, onLine: (line: unknown) => void): Promise<void> {
  // Every write is JSON, `{}` where the route takes no input: the hub refuses
  // any other POST under /api/ (security/cross_site.py).
  const headers: Record<string, string> = {
    Accept: "application/x-ndjson",
    "Accept-Language": browserLocale(),
    "Content-Type": "application/json",
  };
  const token = csrfToken();
  if (token) headers[CSRF_HEADER] = token;
  const response = await fetch(`${API_BASE}${path}`, { method: "POST", headers, body: "{}" });
  if (!response.ok) await failWith(path, response);
  await readLines(response, onLine);
}

/** Hand each JSON line of `response` to `onLine` as it arrives. */
async function readLines(response: Response, onLine: (line: unknown) => void): Promise<void> {
  let buffer = "";
  const take = (final: boolean) => {
    const parts = buffer.split("\n");
    buffer = final ? "" : (parts.pop() ?? "");
    for (const part of parts) if (part.trim()) onLine(JSON.parse(part));
  };
  const reader = response.body?.getReader();
  if (!reader) {
    buffer = await response.text();
    take(true);
    return;
  }
  const decoder = new TextDecoder();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    take(false);
  }
  buffer += decoder.decode();
  take(true);
}

async function request<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  // The hub answers in the page's language (issue 718): its errors and
  // problems are texts the dashboard shows as they come.
  const headers: Record<string, string> = {
    Accept: "application/json",
    "Accept-Language": browserLocale(),
  };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (options.upload) headers["Content-Type"] = options.upload.contentType;
  if (!SAFE_METHODS.has(method)) {
    const token = csrfToken();
    if (token) headers[CSRF_HEADER] = token;
  }
  const response = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    ...(options.signal ? { signal: options.signal } : {}),
    ...(options.upload
      ? { body: options.upload.data }
      : options.body === undefined
        ? {}
        : { body: JSON.stringify(options.body) }),
  });
  if (!response.ok) await failWith(path, response);
  if (options.expectJson === false) return undefined as T;
  return (await response.json()) as T;
}

function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  return request<T>(path, { signal });
}

/** A file the hub served: its bytes and the name it suggested, if any. */
export interface DownloadedFile {
  blob: Blob;
  filename: string | null;
}

function filenameFrom(disposition: string | null): string | null {
  if (!disposition) return null;
  const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(disposition);
  return match ? decodeURIComponent(match[1]) : null;
}

/**
 * Fetch a file through the same door as every JSON call (issue 382): a
 * plain `<a href>` to a gated endpoint saved the gate's JSON refusal as
 * the download, and a raw `fetch` skipped the 401 → sign-in redirect the
 * rest of the dashboard relies on.
 */
async function requestBlob(path: string): Promise<DownloadedFile> {
  const response = await fetch(`${API_BASE}${path}`);
  if (!response.ok) await failWith(path, response);
  const headers: Headers | undefined = response.headers;
  return {
    blob: await response.blob(),
    filename: filenameFrom(headers?.get?.("content-disposition") ?? null),
  };
}

function postJson<T>(
  path: string,
  body: unknown,
  signal?: AbortSignal,
): Promise<T> {
  return request<T>(path, { method: "POST", body, signal });
}

function patchJson<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, { method: "PATCH", body });
}

function putJson<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, { method: "PUT", body });
}

function deleteRequest(path: string): Promise<void> {
  return request<void>(path, { method: "DELETE", expectJson: false });
}

function deleteJson<T>(path: string): Promise<T> {
  return request<T>(path, { method: "DELETE" });
}

/** One path segment (a vault key, a profile path, an id): percent-encoded
 * so a `#`, `?` or `/` in the value cannot rewrite the request (issue 399). */
function seg(value: string | number): string {
  return encodeURIComponent(String(value));
}

/** Where an add-on's screen answers: a WebSocket that opens only with a
 * ticket from `api.issueWebSocketTicket` for this same path (issue 493). */
export function addonScreenPath(upstreamKey: string): string {
  return `/api/market/installed/${seg(upstreamKey)}/screen`;
}

/** Where an AI tool's sign-in terminal answers (SPEC-701): a WebSocket that
 * opens only with a ticket from `api.issueWebSocketTicket` for this same path. */
export function aiToolTerminalPath(tool: string): string {
  return `/api/ai-tools/${seg(tool)}/terminal`;
}

/** A permalink is a `/`-joined path — each segment encoded, the slashes kept. */
function permalinkPath(permalink: string): string {
  return permalink.split("/").map(encodeURIComponent).join("/");
}

function queryString(
  params: Record<string, string | number | undefined>,
): string {
  const entries = Object.entries(params).filter(
    ([, value]) => value !== undefined && value !== "",
  );
  if (entries.length === 0) return "";
  const search = new URLSearchParams(
    entries.map(([key, value]) => [key, String(value)]),
  );
  return `?${search.toString()}`;
}

/** Issue 384: the shell's mode indicator, the sidebar and Home all ask for
 * `/api/info` on mount. One request answers everyone asking at the same
 * moment; the next call after it settles fetches afresh, so nothing goes
 * stale. */
let infoInFlight: Promise<InfoResponse> | null = null;

/** SPEC-705: `/api/credentials` (`palaia_hub.credentials.api`). Hand-written
 * like the Telegram types: the schema generator's hub has no credential
 * service. No field here can carry a credential's value: the one place a
 * value travels is `setCredentialValue`'s request body, and nothing returns
 * it. */
export interface CredentialField {
  key: string;
  label: string;
}

export interface CredentialRule {
  id: string;
  method: string;
  path_prefix: string;
  action: "allow" | "block" | "limit";
  per_day: number | null;
  used_today: number;
}

export type CredentialRuleInput = Omit<CredentialRule, "used_today" | "id"> & {
  id?: string;
};

export interface CredentialGrant {
  kind: "device" | "profile";
  id: string;
  /** For an AI app connection: the generation of it this grant is for. */
  generation?: string | null;
}

export interface Credential {
  name: string;
  purpose: string;
  preset: string;
  fields: CredentialField[];
  hosts: string[];
  path_prefixes: string[];
  /** Whether it may be sent to a host on a private network (the owner's own service). */
  private_network: boolean;
  headers: { name: string; template: string }[];
  query_param: string | null;
  env: { name: string; placeholder: string }[];
  rules: CredentialRule[];
  grants: CredentialGrant[];
  paused: boolean;
  size_limit_mb: number;
  has_value: boolean;
  value_set_at: number | null;
  created_at: number;
  updated_at: number;
  dashboard_url: string;
}

export interface CredentialPreset {
  id: string;
  label: string;
  description: string;
  fields: CredentialField[];
  hosts: string[] | null;
  /** The header the key goes into; `null` for the query-parameter preset. */
  header: string | null;
  editable_header: boolean;
  /** The URL query parameter the key goes into; `null` for header presets. */
  query_param: string | null;
  editable_query_param: boolean;
  editable_env: boolean;
  env: string[];
}

export interface CredentialDevice {
  id: string;
  name: string;
  platform: string;
}

export interface CredentialsOverview {
  credentials: Credential[];
  presets: CredentialPreset[];
  devices: CredentialDevice[];
  backup_password_set: boolean;
  backup_password_url: string;
  max_size_limit_mb: number;
}

export interface CreateCredentialRequest {
  name: string;
  preset: string;
  purpose?: string;
  hosts?: string[];
  path_prefixes?: string[];
  header_name?: string;
  query_param?: string;
  env?: string[];
  size_limit_mb?: number;
  private_network?: boolean;
}

export type UpdateCredentialRequest = Partial<Omit<CreateCredentialRequest, "name" | "preset">>;

export interface CredentialJournalEntry {
  ts: number;
  credential: string;
  caller_kind: string;
  caller_id: string;
  caller_name: string;
  method: string;
  host: string;
  path: string;
  status: number | null;
  outcome: "used" | "refused" | "failed";
  reason: string;
  bytes_sent: number;
  bytes_received: number;
  via: "device" | "mcp";
}

/**
 * SPEC-709 (issue 1242): how everything palaia runs reaches the internet —
 * directly, through the owner's proxy, or through an exit node of the
 * owner's tailnet — server-wide, with an override per component.
 * Generated, since `/api/network` is mounted unconditionally. Every string
 * the hub sends (names, targets, details, addresses) is plain text.
 */
export type NetworkSettings = components["schemas"]["NetworkRouteOut"];
/** `PUT /api/network`: replaces the settings (never the secrets). A
 * component without an entry in `overrides` uses the server-wide route. */
export type NetworkSettingsUpdate = components["schemas"]["NetworkRouteIn"];
export type NetworkComponent = components["schemas"]["NetworkComponentOut"];
export type NetworkRoute = NetworkComponent["effective"];
/** A component's own choice; `default` follows the server-wide route. */
export type NetworkOverride = NetworkComponent["override"];
/** `GET /api/network/status` and `POST /api/network/check`. */
export type NetworkStatus = components["schemas"]["NetworkStatusOut"];
/** The proxy's or the exit node's state as the route gateway sees it. */
export type NetworkRouteState = components["schemas"]["RouteStateOut"];
export type NetworkComponentStatus = components["schemas"]["ComponentStatusOut"];
export type NetworkComponentState = NetworkComponentStatus["state"];

/** The secret-store names of the network route's two secrets (SPEC-709). */
export const NETWORK_PROXY_PASSWORD_SECRET = "network-proxy-password";
export const NETWORK_TAILSCALE_AUTH_KEY_SECRET = "network-tailscale-auth-key";

export const api = {
  health: () => getJson<HealthResponse>("/api/health"),
  info: (): Promise<InfoResponse> => {
    if (!infoInFlight) {
      infoInFlight = getJson<InfoResponse>("/api/info").finally(() => {
        infoInFlight = null;
      });
    }
    return infoInFlight;
  },
  /** SPEC-501: "up to date" / "update available" / "could not check", plus
   * per-deployment guidance for the dashboard's update banner. Checks the
   * registry on every call — "Check now" is this call again. */
  updateCheck: () => getJson<UpdateCheckResponse>("/api/update/check"),
  /** The update channel, the host updater (if any), a request it has not
   * finished, and how the last update went. */
  updateStatus: () => getJson<UpdateStatus>("/api/update/status"),
  // ---- the hub's time zone (issue 1365) ----
  hubTimezone: () => getJson<HubTimezone>("/api/timezone"),
  setHubTimezone: (timezone: string | null) =>
    putJson<HubTimezone>("/api/timezone", { timezone }),

  /** "Releases only" (`stable`) or "Test versions too" (`beta`). */
  setUpdateChannel: (channel: UpdateChannel) =>
    putJson<UpdateStatus>("/api/update/channel", { update_channel: channel }),
  /** Ask the host updater to install `version`; refused with 409 and an
   * `UpdateRefusal` detail. */
  requestUpdateInstall: (version: string) =>
    postJson<UpdateInstallResult>("/api/update/install", { version }),

  // ---- SPEC-401: the admin session ----
  /** Who is signed in on this browser, and whether this hub requires it.
   *
   * A hub whose gate is off answers 200 with `signed_in: false`, so a 401
   * here means one thing only — this hub requires a session and this
   * browser has none — and it redirects like any other call. That is what
   * makes the shell bounce straight to the sign-in page even on a screen
   * whose own data happens to come from a sign-in-free endpoint. */
  session: () => request<SessionState>("/api/session"),
  /** End the session and drop its cookies. Not under `/api/*`: signing out
   * is part of the sign-in flow itself, which lives at `/oauth/logout`.
   *
   * Carries the double-submit token like every other state-changing call:
   * SPEC-502 put one on `/oauth/logout` too, because it sits outside the
   * `/api/*` prefix the session middleware covers and was therefore the one
   * state-changing surface any page on the internet could trigger. */
  signOut: () => {
    const headers: Record<string, string> = { Accept: "application/json" };
    const token = csrfToken();
    if (token) headers[CSRF_HEADER] = token;
    return fetch(`${API_BASE}/oauth/logout`, {
      method: "POST",
      headers,
    }).then((response) => {
      if (!response.ok)
        throw new ApiError("/oauth/logout", response.status, undefined);
    });
  },
  /** Same-origin URL for the SSE stream — passed straight to `EventSource`
   * by `useEventStream` (./events.ts), never fetched with `fetch`. */
  eventsUrl: () => `${API_BASE}/api/events`,
  /** SPEC-604: same-origin URL for the "Back up" download — a plain `<a
   * href download>` in `Home.tsx`, never fetched with `fetch`. It is a
   * `GET`, so no CSRF token is needed (`SAFE_METHODS` above); the browser
   * navigation carries the session cookie the same way any same-origin GET
   * does, and the admin gate answers 401 (redirecting to sign-in) exactly
   * like it would for a fetch call if that session is missing. */
  backupUrl: () => `${API_BASE}/api/backup`,
  /** The archive itself, fetched like every other call (issue 382). */
  downloadBackup: () => requestBlob("/api/backup"),
  /** Issue 438: the folders this hub writes its backup into by itself,
   * how each one's last run went, and the schedule if there is one. */
  listBackupTargets: () =>
    getJson<BackupTargetsResponse>("/api/backup/targets"),
  /** Write one backup into that folder now. 409 while one is already being
   * written; 500 with the reason when the folder could not take it. */
  runBackupTarget: (name: string) =>
    postJson<BackupRunResult>(`/api/backup/targets/${seg(name)}/run`, {}),
  /** SPEC-705: whether a backup password is set. */
  backupPassword: () => getJson<BackupPasswordStatus>("/api/backup/password"),
  /** SPEC-705: the first backup password. 409 when one is set. */
  setBackupPassword: (password: string) =>
    putJson<BackupPasswordStatus>("/api/backup/password", { password }),
  /** SPEC-705: a new password for the same key; 400 when the current one is wrong. */
  changeBackupPassword: (currentPassword: string, newPassword: string) =>
    postJson<BackupPasswordStatus>("/api/backup/password/change", {
      current_password: currentPassword,
      new_password: newPassword,
    }),
  /** SPEC-705: a lost password, replaced by a new key for new backups only. */
  replaceBackupPassword: (newPassword: string) =>
    postJson<BackupPasswordStatus>("/api/backup/password/replace", {
      new_password: newPassword,
    }),
  /** Issue 438: every vault and the git repository it is pushed to, if any.
   * 404 on a hub without a secret store (nowhere to keep the token). */
  listVaultRemotes: () =>
    getJson<VaultRemotesResponse>("/api/backup/vault-remotes"),
  /** Set or change where a vault is pushed. 422 with the fix for a bad URL. */
  saveVaultRemote: (vault: string, body: VaultRemoteRequest) =>
    putJson<VaultRemoteInfo>(`/api/backup/vault-remotes/${seg(vault)}`, body),
  /** Stop pushing a vault; the hub deletes its token. */
  removeVaultRemote: (vault: string) =>
    deleteJson<{ removed: string }>(`/api/backup/vault-remotes/${seg(vault)}`),
  /** Issue 986: say whose the older secret is — this copy's token, or the
   * connected tool's key. */
  decideLegacySecret: (vault: string, useFor: "push" | "connector") =>
    postJson<VaultRemoteInfo>(`/api/backup/vault-remotes/${seg(vault)}/legacy-secret`, {
      use_for: useFor,
    }),
  /** Push now. 409 while that vault is already being pushed; 500 with the
   * reason when the repository refused. */
  pushVault: (vault: string) =>
    postJson<VaultPushRecord & { vault: string }>(
      `/api/backup/vault-remotes/${seg(vault)}/push`,
      {},
    ),
  /** Any hub-served file by its dashboard-relative path — the Claude
   * Desktop bundle, for one. */
  downloadFile: (path: string) => requestBlob(path),

  // ---- SPEC-110: wizard + memory explorer ----
  listVaults: () => getJson<VaultSummary[]>("/api/vaults"),
  recentActivity: (limit = 20) =>
    getJson<RecentChange[]>(`/api/vaults/recent-activity?limit=${limit}`),
  createVault: (body: {
    key: string;
    purpose?: string;
    path?: string;
    template?: boolean;
    ephemeral?: boolean;
    ttl_days?: number;
  }) => postJson<VaultSummary>("/api/vaults", body),
  /** Copy chosen notes of a vault into another one. 409 names the note
   * that already exists there; nothing is copied then. */
  promoteNotes: (vaultKey: string, body: { target: string; notes: string[] }) =>
    postJson<PromoteResult>(`/api/vaults/${seg(vaultKey)}/promote`, body),
  /** Close a temporary memory; `confirm` must repeat its name. */
  closeVault: (vaultKey: string, confirm: string) =>
    postJson<CloseVaultResult>(`/api/vaults/${seg(vaultKey)}/close`, {
      confirm,
    }),
  /** Delete everything in a memory and start it anew, empty; `confirm` must
   * repeat its name. */
  resetVault: (vaultKey: string, confirm: string) =>
    postJson<VaultSummary>(`/api/vaults/${seg(vaultKey)}/reset`, { confirm }),
  /** Each note by its permalink or, to mean exactly one file, by its path.
   * `not_deleted`: their files could not be deleted. */
  deleteNotes: (vaultKey: string, permalinks: string[]) =>
    postJson<{ deleted: number; not_deleted: string[] }>(
      `/api/vaults/${seg(vaultKey)}/notes/delete`,
      { permalinks },
    ),
  /** `not_moved`: the folder already has a file of that name, or theirs is
   * gone or cannot be moved. */
  moveNotes: (vaultKey: string, permalinks: string[], folder: string) =>
    postJson<{ moved: number; not_moved: string[] }>(`/api/vaults/${seg(vaultKey)}/notes/move`, {
      permalinks,
      folder,
    }),
  listNotes: (vaultKey: string, folder = "") =>
    getJson<ListedNote[]>(
      `/api/vaults/${seg(vaultKey)}/notes${queryString({ folder })}`,
    ),
  readNote: (vaultKey: string, permalink: string) =>
    getJson<NoteRecord>(
      `/api/vaults/${seg(vaultKey)}/notes/${permalinkPath(permalink)}`,
    ),
  noteHistory: (vaultKey: string, permalink: string) =>
    getJson<CommitSummary[]>(
      `/api/vaults/${seg(vaultKey)}/notes/${permalinkPath(permalink)}/history`,
    ),
  noteGraph: (vaultKey: string, permalink: string) =>
    getJson<LocalGraph>(
      `/api/vaults/${seg(vaultKey)}/notes/${permalinkPath(permalink)}/graph`,
    ),
  search: (vaultKey: string, q: string, signal?: AbortSignal) =>
    getJson<SearchHit[]>(
      `/api/vaults/${seg(vaultKey)}/search${queryString({ q, limit: 50 })}`,
      signal,
    ),
  inboxStatus: (vaultKey: string) =>
    getJson<InboxStatus>(`/api/vaults/${seg(vaultKey)}/inbox_status`),
  /** The review queue's dashboard mirror (SPEC-208, issue 375): the same
   * proposals and the same decision the review-queue app makes in a client. */
  listReviewQueue: (vaultKey: string) =>
    getJson<ReviewQueueResult>(`/api/vaults/${seg(vaultKey)}/review`),
  decideReview: (
    vaultKey: string,
    permalink: string,
    decision: "approved" | "rejected",
  ) =>
    postJson<ReviewDecideResult>(
      `/api/vaults/${seg(vaultKey)}/review/${permalinkPath(permalink)}/decision`,
      { decision },
    ),
  indexStatus: (vaultKey: string) =>
    getJson<IndexStatus>(`/api/vaults/${seg(vaultKey)}/index_status`),
  /** Issue 739: the import screen's choices — sources and upload cap. */
  importSources: () => getJson<ImportSources>("/api/vaults/import-sources"),
  /** Issue 782: the memory's import jobs, newest first. */
  importJobs: (vaultKey: string) =>
    getJson<ImportJob[]>(`/api/vaults/${seg(vaultKey)}/import/jobs`),
  /** Issue 782: a new import of one file (a zip or one export file). 413 over
   * the cap, 507 when the hub's disk has no room for it. */
  createImportJob: (
    vaultKey: string,
    body: {
      source: string;
      filename: string;
      size: number;
      /** `File.lastModified`: the time a single export file keeps as its own. */
      last_modified?: number;
      exported_at?: string;
    },
  ) => postJson<ImportJob>(`/api/vaults/${seg(vaultKey)}/import/jobs`, body),
  /** Issue 1301: the connected servers an import of `source` could read. */
  liveServers: (source: string) =>
    getJson<LiveServer[]>(`/api/import/live-servers${queryString({ source })}`),
  /** Issue 1301: a new import that reads `server` instead of a file; its
   * preview reads the whole service first. The access key goes to the hub
   * once and never comes back. */
  createLiveImportJob: (
    vaultKey: string,
    body: { source: string } & LiveFrom,
  ) =>
    postJson<ImportJob>(`/api/vaults/${seg(vaultKey)}/import/live`, body),
  /** Issue 1340: another access key for an import that still reads its
   * service; its next preview goes on where the last one stopped. */
  replaceImportKey: (jobId: string, access_key: string) =>
    putJson<ImportJob>(`/api/import/jobs/${seg(jobId)}/access-key`, { access_key }),
  /** Issue 782: one chunk of the upload at `offset`. 409 carries the job,
   * whose `upload_received` says where the upload stands. */
  uploadImportChunk: (jobId: string, offset: number, chunk: Blob) =>
    request<ImportJob>(`/api/import/jobs/${seg(jobId)}/upload${queryString({ offset })}`, {
      method: "PUT",
      upload: { data: chunk, contentType: "application/octet-stream" },
    }),
  importJob: (jobId: string) => getJson<ImportJob>(`/api/import/jobs/${seg(jobId)}`),
  /** Issue 921: the chunks of the upload the hub holds, each with its CRC-32. */
  importJobUpload: (jobId: string) =>
    getJson<ImportUpload>(`/api/import/jobs/${seg(jobId)}/upload`),
  /** Issue 782: start the preview (it runs on the hub; poll the job).
   * `memory` moves the import to another memory first. */
  previewImportJob: (jobId: string, change: { source?: string; memory?: string } = {}) =>
    postJson<ImportJob>(
      `/api/import/jobs/${seg(jobId)}/preview${queryString(change)}`,
      {},
    ),
  /** Issue 782: start the import (it runs on the hub, also with the browser closed). */
  startImportJob: (jobId: string, consolidation?: ConsolidationAnswer) =>
    postJson<ImportJob>(
      `/api/import/jobs/${seg(jobId)}/start${queryString({ consolidation })}`,
      {},
    ),
  importJobReport: (jobId: string, kind: "preview" | "apply") =>
    getJson<ImportReport>(`/api/import/jobs/${seg(jobId)}/report${queryString({ kind })}`),
  cancelImportJob: (jobId: string) =>
    request<ImportJob>(`/api/import/jobs/${seg(jobId)}`, { method: "DELETE" }),

  // ---- SPEC-504: the local-only first-run funnel ----
  funnelStatus: () => getJson<FunnelStatus>("/api/funnel/status"),

  // ---- issue #1201: the Overview's one-time notices ----
  notices: () => getJson<Notices>("/api/notices"),
  dismissNotice: (key: NoticeKey, value: string) =>
    putJson<Notices>(`/api/notices/${seg(key)}`, { value }),

  // ---- issue 342: the wizard's owner-account step ----
  /** Whether this hub has its one owner account. 404 on a hub with no
   * sign-in server at all — the wizard reads that as "nothing to set up". */
  ownerAccount: () => getJson<OwnerAccountState>("/api/auth/owner"),
  /** Create the owner account — accepted only while none exists (409
   * after) — and sign this browser in with it. */
  createOwnerAccount: (body: { username: string; password: string }) =>
    postJson<OwnerAccountState>("/api/auth/owner", body),

  // ---- SPEC-305: the tool-profile editor ----
  listGatewayProfiles: () => getJson<GatewayProfile[]>("/api/gateway/profiles"),
  listGatewayProfileTools: (profilePath: string) =>
    getJson<GatewayTool[]>(`/api/gateway/profiles/${seg(profilePath)}/tools`),
  createGatewayProfile: (body: {
    path: string;
    label?: string | null;
    vaults?: string[];
    stash?: boolean;
    telegram?: boolean;
    hidden_tools?: string[];
    semantic_routing?: boolean;
    upstreams?: string[];
  }) => postJson<GatewayProfile>("/api/gateway/profiles", body),
  updateGatewayProfile: (
    profilePath: string,
    body: {
      label?: string | null;
      vaults?: string[];
      stash?: boolean;
      telegram?: boolean;
      hidden_tools?: string[];
      semantic_routing?: boolean;
      upstreams?: string[];
    },
  ) =>
    patchJson<GatewayProfile>(
      `/api/gateway/profiles/${seg(profilePath)}`,
      body,
    ),
  deleteGatewayProfile: (profilePath: string) =>
    deleteRequest(`/api/gateway/profiles/${seg(profilePath)}`),
  listGatewayVaults: () =>
    getJson<GatewayVaultIdentity[]>("/api/gateway/vaults"),
  updateGatewayVault: (
    vaultKey: string,
    body: {
      name?: string;
      purpose?: string;
      tool_renames?: Record<string, string>;
    },
  ) =>
    patchJson<GatewayVaultIdentity>(
      `/api/gateway/vaults/${seg(vaultKey)}`,
      body,
    ),
  // SPEC-302's registry, read here so the profile editor (SPEC-304 follow-up)
  // can offer an upstream-server checkbox next to the vault checkboxes.
  listGatewayUpstreams: () =>
    getJson<GatewayUpstream[]>("/api/gateway/upstreams"),
  /** SPEC-302: connect an outside server; without `profiles` no AI app gets
   * its tools. */
  connectGatewayUpstream: (upstream: {
    key: string;
    kind: "http";
    display_name: string;
    url: string;
    auth?: { secret_name: string };
    oauth?: { scopes?: string[] };
  }) => postJson<GatewayUpstream>("/api/gateway/upstreams", { upstream }),
  disconnectGatewayUpstream: (key: string) =>
    deleteRequest(`/api/gateway/upstreams/${seg(key)}`),
  /** Ask the server now whether it answers, and for its tools. */
  probeGatewayUpstream: (key: string) =>
    postJson<GatewayUpstream>(`/api/gateway/upstreams/${seg(key)}/probe`, {}),

  // ---- SPEC-108's token surface, consumed here for "connected clients" ----
  listTokens: () => getJson<TokenInfo[]>("/api/auth/tokens"),
  /** Memory lookups and saves per client over the last `days` days; 404 on
   * a hub that does not count them. */
  tokenUsage: (days = 7) =>
    getJson<ClientUsage[]>(`/api/auth/tokens/usage?days=${days}`),
  createToken: (body: {
    name: string;
    profile: string;
    scopes?: string[];
    /** SPEC-703: also let this connection manage palaia. */
    manage_palaia?: boolean;
  }) => postJson<CreatedToken>("/api/auth/tokens", { scopes: [], ...body }),
  /** SPEC-703: let an access key manage palaia, or take that back. */
  setTokenManagesPalaia: (tokenId: string, allowed: boolean) =>
    postJson<TokenInfo>(`/api/auth/tokens/${seg(tokenId)}/admin`, { allowed }),
  revokeToken: (tokenId: string) =>
    deleteRequest(`/api/auth/tokens/${seg(tokenId)}`),
  /** Issue #703: the apps signed in through the browser; 404 on a hub
   * without a sign-in server, where nothing can be signed in. */
  listSignIns: () => getJson<SignedInApp[]>("/api/auth/sign-ins"),
  /** Issue #703: sign an app out of one tool set — its sign-ins there are
   * revoked, so it cannot renew them. */
  revokeSignIn: (clientId: string, profile: string) =>
    postJson<{ revoked: number }>("/api/auth/sign-ins/revoke", {
      client_id: clientId,
      profile,
    }),
  /** SPEC-703: let a signed-in app manage palaia on one tool set, or take
   * that back. Taking back applies at once; allowing reaches the app at its
   * next token refresh. */
  setSignInManagesPalaia: (clientId: string, profile: string, allowed: boolean) =>
    postJson<{ sign_ins: number; allowed: boolean }>("/api/auth/sign-ins/admin", {
      client_id: clientId,
      profile,
      allowed,
    }),
  /** SPEC-703: what AI apps did as palaia's admin, newest first. */
  adminJournal: (before?: number | null) =>
    getJson<AdminJournalPage>(
      `/api/admin/journal?limit=50${before ? `&before=${before}` : ""}`,
    ),

  // ---- SPEC-201's webhook surface ----
  listHooks: () => getJson<HookInfo[]>("/api/hooks"),
  createHook: (body: { url: string; events?: string[] }) =>
    postJson<CreatedHook>("/api/hooks", body),
  setHookEnabled: (hookId: string, enabled: boolean) =>
    patchJson<HookInfo>(`/api/hooks/${seg(hookId)}`, { enabled }),
  deleteHook: (hookId: string) => deleteRequest(`/api/hooks/${seg(hookId)}`),
  hookDeadLetters: (hookId: string) =>
    getJson<DeadLetter[]>(`/api/hooks/${seg(hookId)}/dead_letters`),

  // ---- SPEC-704's palaia agents ----
  listAgents: () => getJson<AgentView[]>("/api/agents"),
  agentToolsAvailable: () => getJson<AgentToolsAvailable>("/api/agents/_tools"),
  /** `update`: what a change would make of the agent; else a new one. */
  previewAgent: (name: string, changes: AgentSpecIn, update = false) =>
    postJson<{ summary: string }>("/api/agents/_preview", { name, update, changes }),
  /** A field left out stays as it is; one that is sent is replaced whole. */
  updateAgent: (name: string, changes: AgentSpecIn) =>
    putJson<AgentView>(`/api/agents/${seg(name)}`, changes),
  createAgent: (name: string, spec: AgentSpecIn) =>
    postJson<AgentView>("/api/agents", { name, ...spec }),
  setAgentEnabled: (name: string, enabled: boolean) =>
    patchJson<AgentView>(`/api/agents/${seg(name)}`, { enabled }),
  deleteAgent: (name: string) => deleteRequest(`/api/agents/${seg(name)}`),
  runAgent: (name: string) =>
    postJson<{ state: string }>(`/api/agents/${seg(name)}/run`, {}),
  testAgent: (name: string, message?: string) =>
    postJson<AgentTestResult>(`/api/agents/${seg(name)}/test`, {
      message: message || null,
    }),
  agentRuns: (name: string) => getJson<AgentRun[]>(`/api/agents/${seg(name)}/runs`),

  // ---- issue 1103: agent targets ----
  listTargets: () => getJson<TargetInfo[]>("/api/targets"),
  createTarget: (target: TargetConfig) =>
    postJson<TargetInfo>("/api/targets", { target }),
  /** Name and kind cannot change. */
  replaceTarget: (name: string, target: TargetConfig) =>
    putJson<TargetInfo>(`/api/targets/${seg(name)}`, { target }),
  setTargetEnabled: (name: string, enabled: boolean) =>
    patchJson<TargetInfo>(`/api/targets/${seg(name)}`, { enabled }),
  /** 409 with a plain `detail` while an automation or Telegram rule uses it. */
  deleteTarget: (name: string) => deleteRequest(`/api/targets/${seg(name)}`),
  testTarget: (name: string, text?: string) =>
    postJson<TargetTestResult>(
      `/api/targets/${seg(name)}/test`,
      text ? { text } : {},
    ),

  // ---- SPEC-710: agent rules (404 when the hub has no agent rules) ----
  agentRules: () => getJson<AgentRulesOverview>("/api/agent-rules"),
  createAgentRule: (body: AgentRuleInput) =>
    postJson<AgentRule>("/api/agent-rules/rules", body),
  /** Replaces every field of the rule (also to switch it on or off). */
  updateAgentRule: (id: string, body: AgentRuleInput) =>
    putJson<AgentRule>(`/api/agent-rules/rules/${seg(id)}`, body),
  /** Marks the rule removed; it stays restorable from its history. */
  removeAgentRule: (id: string) => deleteJson<AgentRule>(`/api/agent-rules/rules/${seg(id)}`),
  agentRuleHistory: (id: string) =>
    getJson<AgentRulesVersion[]>(`/api/agent-rules/rules/${seg(id)}/history`),
  restoreAgentRule: (id: string, version: number) =>
    postJson<AgentRule>(`/api/agent-rules/rules/${seg(id)}/restore`, { version }),
  importAgentRules: (body: {
    text: string;
    kind?: AgentRuleKind;
    when?: string | null;
    project?: string | null;
    apps?: string[];
    apply: boolean;
  }) => postJson<AgentRulesImportResult>("/api/agent-rules/import", body),
  createAgentProject: (body: AgentProjectInput & { id: string }) =>
    postJson<AgentProject>("/api/agent-rules/projects", body),
  updateAgentProject: (id: string, body: AgentProjectInput) =>
    putJson<AgentProject>(`/api/agent-rules/projects/${seg(id)}`, body),
  /** 409 with a plain `detail` naming the rules that still point at it. */
  deleteAgentProject: (id: string) => deleteRequest(`/api/agent-rules/projects/${seg(id)}`),
  setGlobalAgentText: (body: string) =>
    putJson<AgentText>("/api/agent-rules/texts/global", { body }),
  setProjectAgentText: (projectId: string, body: string) =>
    putJson<AgentText>(`/api/agent-rules/texts/projects/${seg(projectId)}`, { body }),
  /** `key` is `global` or `project:<id>`. */
  agentTextHistory: (key: string) =>
    getJson<AgentRulesVersion[]>(`/api/agent-rules/texts/${seg(key)}/history`),
  restoreAgentText: (key: string, version: number) =>
    postJson<AgentText>(`/api/agent-rules/texts/${seg(key)}/restore`, { version }),
  createAgentHook: (body: AgentHookInput) =>
    postJson<AgentHook>("/api/agent-rules/hooks", body),
  /** Replaces every field of the hook (also to switch it on or off). */
  updateAgentHook: (id: string, body: AgentHookInput) =>
    putJson<AgentHook>(`/api/agent-rules/hooks/${seg(id)}`, body),
  deleteAgentHook: (id: string) => deleteJson<AgentHook>(`/api/agent-rules/hooks/${seg(id)}`),
  /** A field left out stays as it is. */
  setAgentRulesSettings: (body: Partial<AgentRulesSettings>) =>
    putJson<AgentRulesSettings>("/api/agent-rules/settings", body),
  previewAgentRules: (app: string, project: string | null) =>
    postJson<AgentRulesPreview>("/api/agent-rules/preview", { app, project }),
  agentRuleDevices: () => getJson<AgentDevice[]>("/api/agent-rules/devices"),
  /** palaia takes out everything it put on that computer at its next sync. */
  stopAgentRulesOnDevice: (id: string) =>
    postJson<AgentDeviceEntry>(`/api/agent-rules/devices/${seg(id)}/stop`, {}),
  resumeAgentRulesOnDevice: (id: string) =>
    postJson<AgentDeviceEntry>(`/api/agent-rules/devices/${seg(id)}/resume`, {}),

  // ---- SPEC-307's automations editor ----
  listAutomations: () => getJson<AutomationInfo[]>("/api/automations"),
  createAutomation: (body: {
    name: string;
    trigger_event: string;
    action: AutomationAction;
    condition?: ConditionClause[];
  }) =>
    postJson<AutomationInfo>("/api/automations", { condition: [], ...body }),
  updateAutomation: (
    automationId: string,
    body: {
      name?: string;
      trigger_event?: string;
      action?: AutomationAction;
      condition?: ConditionClause[];
    },
  ) => putJson<AutomationInfo>(`/api/automations/${seg(automationId)}`, body),
  setAutomationEnabled: (automationId: string, enabled: boolean) =>
    patchJson<AutomationInfo>(`/api/automations/${seg(automationId)}`, {
      enabled,
    }),
  deleteAutomation: (automationId: string) =>
    deleteRequest(`/api/automations/${seg(automationId)}`),
  automationDeliveries: (automationId: string) =>
    getJson<DeliveryLogEntry[]>(
      `/api/automations/${seg(automationId)}/deliveries`,
    ),
  testFireAutomation: (
    automationId: string,
    data: Record<string, unknown> = {},
  ) =>
    postJson<DeliveryLogEntry>(
      `/api/automations/${seg(automationId)}/test_fire`,
      {
        data,
      },
    ),

  // ---- SPEC-307's notification center ----
  listNotifications: (unreadOnly = false) =>
    getJson<NotificationRecord[]>(
      `/api/notifications${queryString({ unread_only: unreadOnly ? "true" : undefined })}`,
    ),
  unreadNotificationCount: () =>
    getJson<{ count: number }>("/api/notifications/unread_count"),
  markNotificationRead: (notificationId: number) =>
    postJson<NotificationRecord>(
      `/api/notifications/${seg(notificationId)}/read`,
      {},
    ),
  markAllNotificationsRead: () =>
    postJson<{ status: string }>("/api/notifications/read_all", {}),

  // ---- SPEC-205: the exposure wizard ----
  mode: () => getJson<ModeStatus>("/api/mode"),
  changeMode: (body: ModeChangeRequest) =>
    postJson<ModeStatus>("/api/mode", body),
  exposure: () => getJson<ExposureStatus>("/api/exposure"),
  tunnelGuidance: (
    body: {
      kind: "tailscale" | "cloudflared";
      local_port?: number;
      hostname?: string;
      /** The mode being set up; the hub otherwise answers for the configured one. */
      mode?: "cloud" | "open";
    },
    signal?: AbortSignal,
  ) => postJson<TunnelGuidance>("/api/exposure/tunnel", body, signal),
  selfTest: (publicUrl: string) =>
    postJson<SelfTestResult>("/api/exposure/selftest", {
      public_url: publicUrl,
    }),
  setupStatus: (signal?: AbortSignal) =>
    getJson<SetupStatus>("/api/setup", signal),
  updateSetup: (body: SetupUpdate) => putJson<SetupStatus>("/api/setup", body),
  restartHub: () => postJson<{ restarting: boolean }>("/api/hub/restart", {}),

  // ---- SPEC-303/304: the marketplace ----
  searchMarket: (q = "", source?: MarketProvenance, signal?: AbortSignal) =>
    getJson<MarketSearchResult>(
      `/api/market/search${queryString({ q, source })}`,
      signal,
    ),
  getMarketEntry: (entryId: string) =>
    getJson<MarketEntry>(`/api/market/entry/${seg(entryId)}`),
  /** Load palaia's official catalog (and the reviewed list, if any) again now. */
  refreshMarketCatalog: () =>
    postJson<{ status: string; catalog?: OfficialCatalogStatus | null }>(
      "/api/market/curated/refresh",
      {},
    ),
  createManualMarketEntry: (body: {
    id: string;
    name: string;
    one_liner: string;
    kind: MarketEntryKind;
    source: MarketSourceLocator;
    config_schema?: MarketConfigSchema | null;
    permissions?: string[];
    maintainer: string;
  }) => postJson<MarketEntry>("/api/market/manual", body),
  /** What an install would run or connect to, derived before anything
   * happens (issue 349) — the consent screen renders it. */
  getMarketPlan: (entryId: string) =>
    getJson<PlanPreview>(`/api/market/entry/${seg(entryId)}/plan`),
  /** The consent screen's own POST (SPEC-304 deliverable #3) — the token
   * it returns is what `installMarketEntry` below must be given; there is
   * no install path that skips this call. */
  issueMarketConsent: (entryId: string) =>
    postJson<ConsentToken>(`/api/market/entry/${seg(entryId)}/consent`, {}),
  installMarketEntry: (
    entryId: string,
    body: {
      consent_token: string;
      config?: Record<string, string | number | boolean>;
      profiles?: string[];
      display_name?: string | null;
    },
  ) =>
    postJson<InstalledAddon>(`/api/market/entry/${seg(entryId)}/install`, body),
  memoryUse: () => getJson<MemoryUse>("/api/memory-use"),
  listInstalledAddons: () => getJson<InstalledAddon[]>("/api/market/installed"),
  installedAddonRoute: (upstreamKey: string) =>
    getJson<{ route?: AddonRoute | null }>(
      `/api/market/installed/${seg(upstreamKey)}/route`,
    ),
  issueWebSocketTicket: (path: string) =>
    postJson<WebSocketTicket>("/api/ws-tickets", { path }),
  /** ADR-008: an update runs the newly pinned image only with a consent
   * token from `issueMarketConsent` for the add-on's entry. */
  updateInstalledAddon: (upstreamKey: string, consentToken: string) =>
    postJson<InstalledAddon>(
      `/api/market/installed/${seg(upstreamKey)}/update`,
      { consent_token: consentToken },
    ),
  /** Issue 844: new settings for an installed add-on, without a reinstall.
   * A secret left empty keeps its saved value; `clear` removes values. */
  changeAddonSettings: (
    upstreamKey: string,
    body: { config: Record<string, string | number | boolean>; clear: string[] },
  ) =>
    postJson<InstalledAddon>(
      `/api/market/installed/${seg(upstreamKey)}/settings`,
      body,
    ),
  /** Remove an add-on; its data stays unless `deleteData`. */
  /** `installedAt` names the installation the owner was shown: the hub
   * refuses with a 409 when the add-on was installed again since. */
  uninstallAddon: (upstreamKey: string, installedAt: number, deleteData = false) =>
    deleteRequest(
      `/api/market/installed/${seg(upstreamKey)}${queryString({
        installed_at: String(installedAt),
        delete_data: deleteData ? "true" : undefined,
      })}`,
    ),
  listKeptAddonData: () => getJson<KeptAddonData[]>("/api/market/kept-data"),
  /** `removalId` names the removal whose data the owner was shown (409 when
   * another one took its place). */
  deleteKeptAddonData: (addonKey: string, removalId: string) =>
    deleteRequest(
      `/api/market/kept-data/${seg(addonKey)}${queryString({ removal_id: removalId })}`,
    ),
  removeManualMarketEntry: (entryId: string, revision: string) =>
    deleteRequest(`/api/market/manual/${seg(entryId)}${queryString({ revision })}`),

  // ---- SPEC-706: signing in to outside servers ----
  getUpstreamSignIn: (key: string) =>
    getJson<UpstreamSignIn>(`/api/gateway/upstreams/${seg(key)}/sign-in`),
  getUpstreamSignInOptions: (key: string) =>
    postJson<UpstreamSignInOptions>(`/api/gateway/upstreams/${seg(key)}/sign-in/options`, {}),
  /** `seen` is the issuer and resource the owner was shown: the hub refuses
   * with a 409 when the server now names another. `paste` asks for the
   * return address the owner pastes, whatever else the hub has. */
  startUpstreamSignIn: (
    key: string,
    scopes: string[],
    seen: UpstreamSignInSeen,
    paste = false,
  ) =>
    postJson<UpstreamSignInStart>(`/api/gateway/upstreams/${seg(key)}/sign-in/start`, {
      scopes,
      issuer: seen.issuer,
      resource: seen.resource,
      paste,
    }),
  completeUpstreamSignIn: (key: string, address: string) =>
    postJson<UpstreamSignIn>(`/api/gateway/upstreams/${seg(key)}/sign-in/complete`, {
      address,
    }),
  /** `expiresAt`, from the start, says which sign-in the dashboard waits for. */
  finishUpstreamSignIn: (key: string, expiresAt: number) =>
    postJson<UpstreamSignInFinish>(`/api/gateway/upstreams/${seg(key)}/sign-in/finish`, {
      expires_at: expiresAt,
    }),
  setUpstreamSignInClient: (
    key: string,
    clientId: string,
    clientSecret: string | null,
    seen: UpstreamSignInSeen,
    paste = false,
  ) =>
    putJson<UpstreamSignIn>(`/api/gateway/upstreams/${seg(key)}/sign-in/client`, {
      client_id: clientId,
      client_secret: clientSecret,
      paste,
      issuer: seen.issuer,
      resource: seen.resource,
    }),
  removeUpstreamSignInClient: (key: string) =>
    deleteRequest(`/api/gateway/upstreams/${seg(key)}/sign-in/client`),
  signOutOfUpstream: (key: string) =>
    deleteRequest(`/api/gateway/upstreams/${seg(key)}/sign-in`),

  // ---- SPEC-402/405: the session directory ----
  listSessions: (params: { status?: SessionStatus; platform?: string } = {}) =>
    getJson<SessionListResult>(`/api/directory/${queryString(params)}`),
  querySessions: (scopeContains: string) =>
    getJson<SessionListResult>(
      `/api/directory/query${queryString({ scope_contains: scopeContains })}`,
    ),
  /** Owner control (SPEC-405 deliverable #2): deregister a session with no
   * secret. Idempotent — an already-gone handle answers
   * `deregistered: false`, not an error. */
  deregisterSession: (handle: string) =>
    postJson<DeregisterResult>(`/api/directory/${seg(handle)}/deregister`, {}),

  // ---- SPEC-403/405: the messenger ----
  messageFlows: (
    params: {
      handle?: string;
      type?: MessageType;
      state?: DeliveryState;
      limit?: number;
    } = {},
  ) => getJson<MessageFlowsResult>(`/api/messenger/${queryString(params)}`),
  messageThread: (envelopeId: string) =>
    getJson<ThreadMetadataResult>(`/api/messenger/threads/${seg(envelopeId)}`),
  /** The owner's body-bearing read (deliverable #1: "body on expand") —
   * the one route on this mirror that ever returns a body. */
  envelopeDetail: (envelopeId: string) =>
    getJson<EnvelopeDetailResult>(
      `/api/messenger/envelopes/${seg(envelopeId)}`,
    ),
  /** Owner control (SPEC-405 deliverable #2): compose and send as the
   * owner. No handle/secret in the body — the owner has neither; the
   * signed-in session and its CSRF token are the proof of identity. */
  sendAsOwner: (body: {
    type?: MessageType;
    to: string;
    subject: string;
    body?: string;
    urgency?: Urgency;
    expects_reply?: boolean;
    refs?: string[];
    reply_to?: string | null;
    ttl_seconds?: number | null;
  }) => postJson<SendResult>("/api/messenger/send", body),
  /** Owner control (SPEC-405 deliverable #2): end a conversation — expires
   * the thread's still-undelivered envelopes. */
  endConversation: (envelopeId: string) =>
    postJson<EndConversationResult>(
      `/api/messenger/threads/${seg(envelopeId)}/end`,
      {},
    ),

  // ---- issue 439: the Telegram panel ----
  /** Answered from the hub's memory — never reaches Telegram, so the panel
   * can refetch it on every `telegram.*` event. 404 only from a hub older
   * than issue 463, which mounted the panel only with a `telegram:`
   * section. */
  // SPEC-705: credentials. Values go in through `setCredentialValue` only.
  credentials: () => getJson<CredentialsOverview>("/api/credentials"),
  createCredential: (body: CreateCredentialRequest) =>
    postJson<Credential>("/api/credentials", body),
  updateCredential: (name: string, body: UpdateCredentialRequest) =>
    patchJson<Credential>(`/api/credentials/${seg(name)}`, body),
  setCredentialValue: (name: string, values: Record<string, string>) =>
    putJson<Credential>(`/api/credentials/${seg(name)}/value`, { values }),
  setCredentialGrants: (name: string, grants: CredentialGrant[]) =>
    putJson<Credential>(`/api/credentials/${seg(name)}/grants`, { grants }),
  setCredentialRules: (name: string, rules: CredentialRuleInput[]) =>
    putJson<Credential>(`/api/credentials/${seg(name)}/rules`, { rules }),
  setCredentialPaused: (name: string, paused: boolean) =>
    putJson<Credential>(`/api/credentials/${seg(name)}/paused`, { paused }),
  deleteCredential: (name: string) => deleteRequest(`/api/credentials/${seg(name)}`),
  credentialJournal: (limit = 100) =>
    getJson<CredentialJournalEntry[]>(`/api/credentials/journal?limit=${limit}`),
  telegramStatus: () => getJson<TelegramStatus>("/api/telegram/status"),
  /** The panel's one outbound call: ask Telegram whether this bot's token
   * works. A refused token is a 200 with `last_check.ok === false`. */
  checkTelegramBot: (key: string) =>
    postJson<TelegramBotStatus>(`/api/telegram/bots/${seg(key)}/check`, {}),
  // ---- issue 463: the Telegram editor. Every write answers with the
  // whole status, already applied to the running hub and saved. ----
  createTelegramBot: (body: TelegramBotInput) =>
    postJson<TelegramStatus>("/api/telegram/bots", body),
  updateTelegramBot: (key: string, body: TelegramBotPatch) =>
    patchJson<TelegramStatus>(`/api/telegram/bots/${seg(key)}`, body),
  deleteTelegramBot: (key: string) =>
    deleteJson<TelegramStatus>(`/api/telegram/bots/${seg(key)}`),
  createTelegramRoute: (body: TelegramRouteInput) =>
    postJson<TelegramStatus>("/api/telegram/routes", body),
  replaceTelegramRoute: (bot: string, chat: string, body: TelegramRouteInput) =>
    putJson<TelegramStatus>(
      `/api/telegram/routes/${seg(bot)}/${seg(chat)}`,
      body,
    ),
  deleteTelegramRoute: (bot: string, chat: string) =>
    deleteJson<TelegramStatus>(`/api/telegram/routes/${seg(bot)}/${seg(chat)}`),
  putTelegramGrant: (
    profile: string,
    body: { bots: string[]; chats: string[] },
  ) => putJson<TelegramStatus>(`/api/telegram/grants/${seg(profile)}`, body),
  deleteTelegramGrant: (profile: string) =>
    deleteJson<TelegramStatus>(`/api/telegram/grants/${seg(profile)}`),
  // ---- SPEC-701: AI tools on the palaia server, and the model choice ----
  aiTools: () => getJson<AiToolsView>("/api/ai-tools"),
  /** Detect again, skipping the helper's cache ("Check again"). */
  refreshAiTools: () => postJson<AiToolsView>("/api/ai-tools/refresh", {}),
  /** The installer's note on a move of the tools (issue 826), read without
   * asking the helper; `null` when nothing moved. */
  aiToolsMoved: () => getJson<AiToolsMoved | null>("/api/ai-tools/moved"),
  /** Run the tool's official installer; its output arrives line by line. */
  installAiTool: (tool: AiToolName, onLine: (line: AiToolInstallLine) => void) =>
    postForLines(`/api/ai-tools/${seg(tool)}/install`, (line) =>
      onLine(line as AiToolInstallLine),
    ),
  aiToolSignOut: (tool: AiToolName) =>
    postJson<{ ok: boolean; code: number }>(`/api/ai-tools/${seg(tool)}/sign-out`, {}),
  /** The sign-in terminal's address with its one-time ticket: this page's
   * origin, `wss:` under https. */
  aiToolTerminalUrl: (tool: AiToolName, ticket: string) => {
    const base = new URL(API_BASE || window.location.origin, window.location.href);
    const scheme = base.protocol === "https:" ? "wss:" : "ws:";
    const path = aiToolTerminalPath(tool);
    return `${scheme}//${base.host}${path}?ticket=${encodeURIComponent(ticket)}`;
  },
  model: () => getJson<ModelView>("/api/model"),
  /** 409 with a plain reason when the tool is not usable or the key is missing. */
  updateModel: (body: ModelUpdate) => putJson<ModelView>("/api/model", body),
  /** SPEC-702: a memory's consolidation settings and state. */
  getConsolidation: (vaultKey: string, signal?: AbortSignal) =>
    getJson<ConsolidationStatus>(`/api/vaults/${seg(vaultKey)}/consolidation`, signal),
  /** 400 with a plain sentence for `unset` or an invalid value. */
  putConsolidation: (vaultKey: string, settings: ConsolidationSettings) =>
    putJson<ConsolidationStatus>(`/api/vaults/${seg(vaultKey)}/consolidation`, settings),
  /** Starts a run (202). 409 when the mode is off/unset or a run is going. */
  runConsolidation: (vaultKey: string) =>
    postJson<ConsolidationRun>(`/api/vaults/${seg(vaultKey)}/consolidation/run`, {}),
  /** The journal, newest first, without the runs' changes. */
  listConsolidationRuns: (vaultKey: string, limit = 20, signal?: AbortSignal) =>
    getJson<ConsolidationRun[]>(
      `/api/vaults/${seg(vaultKey)}/consolidation/runs${queryString({ limit })}`,
      signal,
    ),
  /** One run with its changes. */
  getConsolidationRun: (runId: string, signal?: AbortSignal) =>
    getJson<ConsolidationRun>(`/api/consolidation/runs/${seg(runId)}`, signal),
  /** Undo a whole run. 409 names the later change in the way; nothing changed then. */
  undoConsolidationRun: (runId: string) =>
    postJson<ConsolidationRun>(`/api/consolidation/runs/${seg(runId)}/undo`, {}),
  /** Undo one change of a run (409 as above). */
  undoConsolidationChange: (runId: string, index: number) =>
    postJson<ConsolidationRun>(
      `/api/consolidation/runs/${seg(runId)}/changes/${seg(index)}/undo`,
      {},
    ),
  /** SPEC-705: signed-in devices, sign-ins waiting for the owner, and the
   * "Add a device" lines. */
  devices: () => getJson<DevicesView>("/api/devices"),
  /** Sign a device out at once; its key is refused from the next request. */
  revokeDevice: (id: string) => deleteRequest(`/api/devices/${seg(id)}`),
  /** The confirm page: one sign-in by the code the device shows. */
  deviceSignIn: (code: string) => getJson<DeviceSignIn>(`/api/devices/sign-ins/${seg(code)}`),
  approveDeviceSignIn: (code: string) =>
    postJson<DeviceSignIn>(`/api/devices/sign-ins/${seg(code)}/approve`, {}),
  denyDeviceSignIn: (code: string) =>
    postJson<DeviceSignIn>(`/api/devices/sign-ins/${seg(code)}/deny`, {}),
  /** The write-only secret store (SPEC-302): the one place a credential
   * travels inbound. The answer confirms *that* it was stored, never what. */
  storeSecret: (name: string, value: string) =>
    putJson<{ name: string; created_at: number; updated_at: number }>(
      `/api/secrets/${seg(name)}`,
      { value },
    ),
  /** Remove a stored secret (404 when there is none under that name). The
   * network route's two credentials belong to an address, so removing one
   * needs the `revision` of the settings it was shown with; 409 when those
   * have changed since. */
  deleteSecret: (name: string, revision?: string) =>
    deleteRequest(
      `/api/secrets/${seg(name)}${revision === undefined ? "" : `?revision=${encodeURIComponent(revision)}`}`,
    ),
  /** Removes the secret only when nothing on the hub (an agent target, an
   * external server, a Telegram bot, …) is configured to read it; a 409
   * names what still does, and the secret stays. */
  deleteUnusedSecret: (name: string) => deleteRequest(`/api/secrets/${seg(name)}?only_unused=true`),

  // ---- SPEC-709: the network route ----
  network: () => getJson<NetworkSettings>("/api/network"),
  /** Replaces the settings and applies them; 422 with a `detail` naming
   * the field when a route in use lacks it, or when an address changes and
   * nothing says what becomes of its stored credential; 409 when `revision`
   * is not the current one. */
  putNetwork: (body: NetworkSettingsUpdate) => putJson<NetworkSettings>("/api/network", body),
  networkStatus: () => getJson<NetworkStatus>("/api/network/status"),
  /** Probes every route and component now. */
  checkNetwork: () => postJson<NetworkStatus>("/api/network/check", {}),
};
