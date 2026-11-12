import { useId, useRef, useState } from "react";

import { api } from "../lib/api.js";
import { formatBytes } from "../lib/format.js";
import Icon from "./Icon.jsx";
import styles from "./UploadBar.module.css";

const ACCEPTED = [".zip", ".tar.gz", ".tgz", ".tar"];

export function isArchive(file) {
  const name = file?.name?.toLowerCase() || "";
  return ACCEPTED.some((suffix) => name.endsWith(suffix));
}

// Upload form styled after the reference's search bar. Uploads the archive,
// starts the analysis and hands the project id to onCreated.
export default function UploadBar({ file, onFile, onCreated }) {
  const [name, setName] = useState("");
  const [phase, setPhase] = useState(null);
  const [error, setError] = useState(null);
  const input = useRef(null);
  const fileId = useId();
  const nameId = useId();

  function choose(selected) {
    if (!selected) return;
    if (!isArchive(selected)) {
      setError("Choose a .zip, .tar.gz or .tgz archive");
      return;
    }
    setError(null);
    onFile(selected);
  }

  async function submit(event) {
    event.preventDefault();

    if (!file) {
      input.current?.click();
      return;
    }

    setError(null);

    try {
      setPhase("Uploading…");
      const project = await api.upload(file, name);
      setPhase("Starting analysis…");
      await api.analyze(project.project_id);
      onCreated(project.project_id);
    } catch (caught) {
      setError(caught.message);
      setPhase(null);
    }
  }

  const busy = phase !== null;

  return (
    <form className={styles.bar} onSubmit={submit} id="upload">
      <div className={styles.field}>
        <label className={styles.label} htmlFor={fileId}>
          Project archive
        </label>
        <button
          id={fileId}
          type="button"
          className={styles.control}
          onClick={() => input.current?.click()}
          disabled={busy}
        >
          <Icon name="file" size={18} />
          <span className={file ? styles.value : styles.placeholder}>
            {file ? file.name : "Choose .zip or .tar.gz"}
          </span>
          {file && <span className={styles.meta}>{formatBytes(file.size)}</span>}
          <Icon name="chevronDown" size={18} className={styles.chevron} />
        </button>
        <input
          ref={input}
          type="file"
          accept={ACCEPTED.join(",")}
          className="visually-hidden"
          tabIndex={-1}
          onChange={(event) => choose(event.target.files?.[0])}
        />
      </div>

      <div className={styles.field}>
        <label className={styles.label} htmlFor={nameId}>
          Project name
        </label>
        <div className={styles.control}>
          <input
            id={nameId}
            className={styles.input}
            placeholder="Optional"
            maxLength={100}
            value={name}
            onChange={(event) => setName(event.target.value)}
            disabled={busy}
          />
        </div>
      </div>

      <div className={styles.submitField}>
        <span className={styles.label} aria-hidden="true">
          {busy ? phase : "Generate"}
        </span>
        <button
          type="submit"
          className={styles.submit}
          disabled={busy}
          aria-label={file ? "Upload and generate Dockerfile" : "Choose a project archive"}
        >
          {busy ? <span className={styles.spinner} /> : <Icon name="sparkle" size={22} />}
        </button>
      </div>

      {error && (
        <p className={styles.error} role="alert">
          <Icon name="alert" size={16} />
          {error}
        </p>
      )}
    </form>
  );
}

export { ACCEPTED };
