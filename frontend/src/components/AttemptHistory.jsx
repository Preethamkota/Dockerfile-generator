import { errorCategoryLabel, formatDuration } from "../lib/format.js";
import styles from "./AttemptHistory.module.css";
import { StatusChip } from "./ui.jsx";

function Attempt({ attempt }) {
  const analysis = attempt.error_analysis;
  const correction = attempt.correction;
  const repaired = attempt.generated_by === "llm_repair";

  return (
    <li className={styles.item} data-status={attempt.status}>
      <span className={styles.marker} aria-hidden="true">
        {attempt.attempt_number}
      </span>

      <article className={styles.card}>
        <header className={styles.header}>
          <h3 className={styles.title}>Attempt {attempt.attempt_number}</h3>
          <StatusChip status={attempt.status === "success" ? "success" : "failed"} />
          <span className={styles.source} data-repair={repaired || undefined}>
            {repaired ? "AI repair" : "Template"}
          </span>
          <span className={styles.duration}>{formatDuration(attempt.duration_seconds)}</span>
        </header>

        {correction && (
          <div className={styles.correction}>
            <p>
              <strong>Diagnosis:</strong> {correction.diagnosis}
            </p>
            {correction.changes?.length > 0 && (
              <ul>
                {correction.changes.map((change) => (
                  <li key={change}>{change}</li>
                ))}
              </ul>
            )}
          </div>
        )}

        {analysis && (
          <div className={styles.error}>
            <strong>{errorCategoryLabel(analysis.category)}</strong>
            <span>{analysis.summary}</span>
          </div>
        )}

        {attempt.warnings?.length > 0 && (
          <ul className={styles.warnings}>
            {attempt.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        )}

        <div className={styles.details}>
          {attempt.dockerfile && (
            <details>
              <summary>Dockerfile</summary>
              <pre>{attempt.dockerfile}</pre>
            </details>
          )}
          {(analysis?.excerpt || attempt.logs_tail) && (
            <details>
              <summary>Build log</summary>
              <pre>{analysis?.excerpt || attempt.logs_tail}</pre>
            </details>
          )}
        </div>
      </article>
    </li>
  );
}

export default function AttemptHistory({ history }) {
  const attempts = history?.attempts || [];

  if (!attempts.length) return null;

  return (
    <section aria-labelledby="history-title" className={styles.section}>
      <div className={styles.heading}>
        <h2 id="history-title" className={styles.sectionTitle}>
          Build history
        </h2>
        <p className={styles.small}>
          Every attempt is recorded. Failed builds are diagnosed by the LLM and retried, up to three times.
        </p>
      </div>
      <ol className={styles.list}>
        {attempts.map((attempt) => (
          <Attempt key={attempt.attempt_number} attempt={attempt} />
        ))}
      </ol>
    </section>
  );
}
