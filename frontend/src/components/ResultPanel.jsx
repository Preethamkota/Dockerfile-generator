import { formatBytes } from "../lib/format.js";
import { criticalGaps, stageLabel } from "../lib/pipeline.js";
import CodeBlock from "./CodeBlock.jsx";
import Icon from "./Icon.jsx";
import styles from "./ResultPanel.module.css";
import { CopyButton } from "./ui.jsx";

function Summary({ result }) {
  const summary = result.summary || {};
  const image = result.image_validation || {};

  const rows = [
    ["Language", summary.language],
    ["Framework", summary.framework],
    ["Runtime", summary.runtime_version && `${summary.language} ${summary.runtime_version}`],
    ["Start command", summary.start_command, true],
    ["Port", summary.port],
    ["Base image", summary.base_image, true],
    ["Builder image", summary.builder_image, true],
    ["Runs as", image.user, true],
    ["Image size", image.size_bytes != null ? formatBytes(image.size_bytes) : null],
  ].filter(([, value]) => value != null && value !== "");

  return (
    <section className={styles.card}>
      <h3 className={styles.cardTitle}>What we detected</h3>
      <dl className={styles.facts}>
        {rows.map(([label, value, code]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{code ? <code>{value}</code> : value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function RunCard({ result }) {
  if (!result.run_instructions) return null;

  return (
    <section className={`${styles.card} ${styles.runCard}`}>
      <div className={styles.cardHeader}>
        <h3 className={styles.cardTitle}>Run it</h3>
        <CopyButton text={result.run_instructions} />
      </div>
      <pre className={styles.commands}>
        {result.run_instructions.split("\n").map((line) => (
          <span key={line}>
            <span className={styles.prompt} aria-hidden="true">
              ${" "}
            </span>
            {line}
            {"\n"}
          </span>
        ))}
      </pre>
      {result.build_context && result.build_context !== "." && (
        <p className={styles.small}>
          Build from the <code>{result.build_context}</code> folder of your project.
        </p>
      )}
    </section>
  );
}

function EnvCard({ variables }) {
  if (!variables?.length) return null;

  return (
    <section className={styles.card}>
      <h3 className={styles.cardTitle}>Environment variables</h3>
      <p className={styles.small}>Provide these at run time. They are never baked into the image.</p>
      <ul className={styles.envList}>
        {variables.map((variable) => (
          <li key={variable.name}>
            <code>{variable.name}</code>
            <span className={styles.tags}>
              {variable.is_secret && (
                <span className={styles.tag} data-tone="secret">
                  <Icon name="lock" size={12} /> secret
                </span>
              )}
              <span className={styles.tag} data-tone={variable.required ? "required" : "optional"}>
                {variable.required ? "required" : "optional"}
              </span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function NotesCard({ result }) {
  const items = [
    ...(result.warnings || []).map((text) => ["warn", text]),
    ...(result.runtime_requirements || []).map((text) => ["info", `Needs at run time — ${text}`]),
    ...(result.other_components || []).map((text) => ["info", `Also found: ${text} (not containerized)`]),
    ...(result.notes || []).map((text) => ["info", text]),
  ];

  if (result.smoke_test?.status === "running") {
    items.unshift(["ok", "Container started and kept running in a sandboxed test"]);
  }

  if (!items.length) return null;

  return (
    <section className={styles.card}>
      <h3 className={styles.cardTitle}>Notes</h3>
      <ul className={styles.notes}>
        {items.map(([tone, text]) => (
          <li key={text} data-tone={tone}>
            <Icon name={tone === "warn" ? "alert" : tone === "ok" ? "check" : "sparkle"} size={16} />
            <span>{text}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Failure({ result }) {
  const gaps = criticalGaps(result);
  const unsupported =
    gaps.some((gap) => gap.includes("not supported")) || /not supported/.test(result.reason || "");

  return (
    <div className={styles.failure}>
      <section className={styles.errorCard} role="alert">
        <span className={styles.errorIcon}>
          <Icon name="alert" size={26} />
        </span>
        <div>
          <h3 className={styles.errorTitle}>
            {unsupported ? "This project isn't supported yet" : "We couldn't produce a working Dockerfile"}
          </h3>
          <p className={styles.errorReason}>{result.reason}</p>
          {result.failed_stage && (
            <p className={styles.small}>
              Stopped at: <strong>{stageLabel(result.failed_stage)}</strong>
              {result.attempts_used > 0 && ` · ${result.attempts_used} build attempt${result.attempts_used > 1 ? "s" : ""}`}
            </p>
          )}
          {gaps.length > 0 && (
            <ul className={styles.gaps}>
              {gaps.map((gap) => (
                <li key={gap}>{gap}</li>
              ))}
            </ul>
          )}
        </div>
      </section>

      {result.last_dockerfile && (
        <CodeBlock
          title="Last attempted Dockerfile"
          files={[{ name: "Dockerfile (last attempt)", content: result.last_dockerfile, language: "dockerfile" }]}
        />
      )}
    </div>
  );
}

export default function ResultPanel({ result }) {
  if (result.status !== "success") return <Failure result={result} />;

  return (
    <div className={styles.success}>
      <div className={styles.main}>
        <CodeBlock
          files={[
            { name: "Dockerfile", content: result.dockerfile, language: "dockerfile" },
            { name: ".dockerignore", content: result.dockerignore, language: "text" },
          ]}
        />
        <RunCard result={result} />
      </div>
      <aside className={styles.side}>
        <Summary result={result} />
        <EnvCard variables={result.environment_variables} />
        <NotesCard result={result} />
      </aside>
    </div>
  );
}
