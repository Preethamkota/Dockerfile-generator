import { useState } from "react";

import AttemptHistory from "../components/AttemptHistory.jsx";
import Icon from "../components/Icon.jsx";
import PipelineProgress from "../components/PipelineProgress.jsx";
import ResultPanel from "../components/ResultPanel.jsx";
import { ArrowTile, Pill, StatusChip } from "../components/ui.jsx";
import { useProject } from "../hooks/useProject.js";
import { api } from "../lib/api.js";
import { timeAgo } from "../lib/format.js";
import styles from "./ProjectPage.module.css";

function Actions({ id, status, onDone }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function run(action) {
    setBusy(true);
    setError(null);
    try {
      await action(id);
      onDone();
    } catch (caught) {
      setError(caught.message);
    } finally {
      setBusy(false);
    }
  }

  const state = status?.status;

  return (
    <div className={styles.actions}>
      {state === "interrupted" && (
        <Pill variant="sage" icon="play" disabled={busy} onClick={() => run(api.resume)}>
          Resume
        </Pill>
      )}
      {state === "uploaded" && (
        <Pill variant="sage" icon="sparkle" disabled={busy} onClick={() => run(api.analyze)}>
          Generate Dockerfile
        </Pill>
      )}
      {(state === "completed" || state === "failed") && (
        <Pill variant="outline" icon="refresh" disabled={busy} onClick={() => run(api.analyze)}>
          Run again
        </Pill>
      )}
      {error && (
        <p className={styles.actionError} role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

export default function ProjectPage({ id }) {
  const { status, result, history, error, refresh } = useProject(id);

  if (error?.status === 404) {
    return (
      <div className={`page ${styles.page}`}>
        <div className={styles.missing}>
          <Icon name="box" size={30} />
          <h1>Project not found</h1>
          <p>It may have been removed, or the link is incomplete.</p>
          <Pill variant="sage" href="#/">
            Back to start
          </Pill>
        </div>
      </div>
    );
  }

  const running = status?.status === "running";

  return (
    <div className={`page ${styles.page}`}>
      <header className={styles.frame}>
        <div className={styles.headerPanel}>
          <a href="#/" className={styles.back}>
            <Icon name="arrowLeft" size={16} /> All projects
          </a>
          <span className="eyebrow">Project</span>
          <h1 className={styles.name}>{status?.name || "Loading…"}</h1>
          <div className={styles.meta}>
            {status && <StatusChip status={status.status} />}
            {status?.updated_at && <span>Updated {timeAgo(status.updated_at)}</span>}
            <span>
              ID <code>{id.slice(0, 12)}</code>
            </span>
          </div>
        </div>

        <div className={styles.sidePanel}>
          <ArrowTile
            icon="arrowUpLeft"
            size="large"
            label="Back to all projects"
            href="#/"
            className={styles.backTile}
          />
          <div className={styles.sideText}>
            {running && (
              <p>
                Building in the background. You can leave this page — progress is saved and
                will be here when you return.
              </p>
            )}
            {status?.status === "completed" && <p>Your Dockerfile was built and started successfully.</p>}
            {status?.status === "failed" && <p>The run finished without a working Dockerfile. Details below.</p>}
            {status?.status === "interrupted" && (
              <p>This run stopped unexpectedly. Resume it from its last saved step.</p>
            )}
            {status?.status === "uploaded" && <p>The archive is uploaded and ready to analyze.</p>}
          </div>
          <Actions id={id} status={status} onDone={refresh} />
        </div>
      </header>

      {error && error.status !== 404 && (
        <p className={styles.connection} role="alert">
          <Icon name="alert" size={16} /> {error.message} Retrying…
        </p>
      )}

      <PipelineProgress status={status} failedStage={result?.failed_stage} />

      {result && <ResultPanel result={result} />}

      <AttemptHistory history={history} />
    </div>
  );
}
