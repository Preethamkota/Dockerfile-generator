import { PHASES, activityText, phaseStates } from "../lib/pipeline.js";
import Icon from "./Icon.jsx";
import styles from "./PipelineProgress.module.css";

const STATE_TEXT = {
  done: "complete",
  active: "in progress",
  failed: "failed",
  paused: "interrupted",
  pending: "not started",
};

export default function PipelineProgress({ status, failedStage }) {
  const states = phaseStates(status, failedStage);
  const attempts = status?.attempts_used ?? 0;
  const maxAttempts = status?.max_attempts ?? 3;
  const building = status?.status === "running" && states[3] === "active";

  return (
    <section className={styles.card} aria-labelledby="progress-title">
      <header className={styles.header}>
        <div>
          <h2 id="progress-title" className={styles.title}>
            Pipeline
          </h2>
          <p className={styles.activity} aria-live="polite">
            {activityText(status)}
          </p>
        </div>
        <div className={styles.attempts} aria-label={`Build attempt ${attempts} of ${maxAttempts}`}>
          <span className={styles.attemptsLabel}>Build attempts</span>
          <span className={styles.attemptDots}>
            {Array.from({ length: maxAttempts }, (_, index) => (
              <span
                key={index}
                data-state={
                  index < attempts ? "used" : building && index === attempts ? "current" : "free"
                }
              />
            ))}
          </span>
        </div>
      </header>

      <ol className={styles.track}>
        {PHASES.map((phase, index) => (
          <li key={phase.key} className={styles.phase} data-state={states[index]}>
            <span className={styles.node}>
              {states[index] === "done" && <Icon name="check" size={18} strokeWidth={2.4} />}
              {states[index] === "failed" && <Icon name="close" size={16} strokeWidth={2.4} />}
              {states[index] === "paused" && <Icon name="alert" size={16} strokeWidth={2.2} />}
              {(states[index] === "active" || states[index] === "pending") && (
                <span className={styles.nodeNumber}>{index + 1}</span>
              )}
            </span>
            <span className={styles.phaseText}>
              <strong>{phase.label}</strong>
              <span>{phase.detail}</span>
              <span className="visually-hidden">— {STATE_TEXT[states[index]]}</span>
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}
