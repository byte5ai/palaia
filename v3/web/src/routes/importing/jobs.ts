/**
 * What the import page asks about a job's upload: whether a file continues
 * it, and where it stands.
 */
import type { ImportJob } from "../../lib/api/client";
import { ApiError, api } from "../../lib/api/client";
import { crc32 } from "../../lib/crc32";

/** Whether `chosen` continues `job`: an open job that was never started,
 * for the same file (name, size, modification date), whose received bytes
 * are the file's (issues 921, 957), and that can take `source`. */
export async function continues(job: ImportJob, chosen: File, source: string): Promise<boolean> {
  if (
    job.state !== "open" ||
    job.upload_name !== chosen.name ||
    job.upload_size !== chosen.size ||
    job.upload_last_modified !== chosen.lastModified ||
    (job.source !== source && job.staged && !job.staged_all)
  ) {
    return false;
  }
  if (job.upload_received === 0) return true;
  const held = await api.importJobUpload(job.id);
  let covered = 0;
  for (const chunk of held.chunks) {
    if (chunk.offset !== covered) return false;
    const bytes = await chosen.slice(chunk.offset, chunk.offset + chunk.length).arrayBuffer();
    if (crc32(new Uint8Array(bytes)) !== chunk.crc32) return false;
    covered += chunk.length;
  }
  return covered === held.received;
}

/** An upload the browser stopped sending half-way. */
export function uploadCut(job: ImportJob): boolean {
  if (job.transport !== "upload") return false;
  return job.state === "open" && !job.staged && job.upload_received < job.upload_size;
}

/** The job a 409 to an upload chunk carries, if it carries one. */
export function conflictJob(err: unknown): ImportJob | null {
  if (!(err instanceof ApiError) || err.status !== 409) return null;
  const body = err.body as { job?: ImportJob } | undefined;
  return body?.job ?? null;
}
