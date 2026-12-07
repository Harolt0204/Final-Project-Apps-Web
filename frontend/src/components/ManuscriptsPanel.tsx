import { useEffect, useState, type FormEvent } from "react";
import { api, type ManuscriptVersion, type ThesisDetail, type User } from "../api";

const MAX_PDF_BYTES = 10 * 1024 * 1024;
const UPLOAD_STAGES = ["TOPIC_APPROVED", "THESIS_I", "THESIS_II"];
const dateFormat = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short" });

export default function ManuscriptsPanel({
  thesis,
  user,
  onChanged,
}: {
  thesis: ThesisDetail;
  user: User;
  onChanged: () => void;
}) {
  const { thesis_id: thesisId, status } = thesis;
  const [versions, setVersions] = useState<ManuscriptVersion[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [downloading, setDownloading] = useState<number | null>(null);
  const isOwner = user.role === "student" && user.student_id === thesis.student.student_id;
  const canUpload = isOwner && UPLOAD_STAGES.includes(status);
  const hasApprovedTopic = status !== "PROPOSED" && status !== "REJECTED";

  useEffect(() => {
    if (!hasApprovedTopic) return;
    let active = true;
    api.manuscripts(thesisId)
      .then((items) => { if (active) setVersions(items); })
      .catch((e: Error) => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [thesisId, status, hasApprovedTopic]);

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const file = new FormData(form).get("file");
    setError(null);
    if (!(file instanceof File) || !file.name.toLowerCase().endsWith(".pdf")) {
      setError("Choose a PDF manuscript.");
      return;
    }
    if (file.size > MAX_PDF_BYTES) {
      setError("The PDF must be 10 MB or smaller.");
      return;
    }
    setUploading(true);
    try {
      const version = await api.uploadManuscript(thesisId, file);
      setVersions((items) => [version, ...(items ?? [])]);
      form.reset();
      onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setUploading(false);
    }
  }

  async function download(version: ManuscriptVersion) {
    setError(null);
    setDownloading(version.version_id);
    try {
      const blob = await api.downloadManuscript(thesisId, version.version_id);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = version.filename;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setDownloading(null);
    }
  }

  return (
    <section className="panel">
      <h2>Manuscript</h2>
      {!hasApprovedTopic && <p className="muted">Manuscript uploads open once the topic is approved.</p>}
      {isOwner && status === "IN_REVIEW" && (
        <p className="muted">Uploads reopen if coordination returns the manuscript for changes.</p>
      )}
      {canUpload && (
        <form className="form-grid" onSubmit={upload}>
          <label className="full">
            Manuscript PDF (up to 10 MB)
            <input name="file" type="file" accept=".pdf,application/pdf" required disabled={uploading} />
          </label>
          <div className="actions full">
            <button type="submit" className="button button-small" disabled={uploading || versions === null}>
              {uploading ? "Uploading…" : "Upload new version"}
            </button>
          </div>
        </form>
      )}
      {error && <p className="notice notice-error" role="alert">{error}</p>}
      {hasApprovedTopic && !error && versions === null && <p className="muted">Loading versions…</p>}
      {hasApprovedTopic && versions?.length === 0 && <p className="muted">No manuscript versions available.</p>}
      {hasApprovedTopic && versions && versions.length > 0 && (
        <div className="table-wrap">
          <table className="grid compact">
            <thead>
              <tr><th>Version</th><th>File</th><th>Uploaded</th><th>Status</th><th>Download</th></tr>
            </thead>
            <tbody>
              {versions.map((version, index) => (
                <tr key={version.version_id}>
                  <td>{version.version_number}</td>
                  <td>{version.filename}</td>
                  <td>{dateFormat.format(new Date(version.created_at))}</td>
                  <td>
                    {version.submitted_at === null ? "Draft" : status === "IN_REVIEW" && index === 0 ? "In review" : "Submitted"}
                  </td>
                  <td>
                    <button
                      type="button"
                      className="button button-secondary button-small"
                      disabled={downloading !== null}
                      aria-label={`Download manuscript version ${version.version_number}`}
                      onClick={() => download(version)}
                    >
                      {downloading === version.version_id ? "Downloading…" : "Download PDF"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
