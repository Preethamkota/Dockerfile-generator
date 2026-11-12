import { useHealth } from "../hooks/useProjects.js";
import Icon from "./Icon.jsx";
import styles from "./NavBar.module.css";
import { Pill } from "./ui.jsx";

function Indicator({ icon, label, ok }) {
  const state = ok == null ? "checking" : ok ? "online" : "offline";

  return (
    <span className={styles.indicator} data-state={state} title={`${label}: ${state}`}>
      <Icon name={icon} size={17} />
      <span className="visually-hidden">
        {label} {state}
      </span>
    </span>
  );
}

export function Logo() {
  return (
    <a href="#/" className={styles.brand} aria-label="Dockerfile Generator home">
      <span className={styles.mark}>
        <svg viewBox="0 0 40 40" width="40" height="40" aria-hidden="true">
          <circle cx="20" cy="20" r="18.5" fill="none" stroke="currentColor" strokeWidth="1.6" />
          <g fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round">
            <path d="M11 16.5 20 12l9 4.5-9 4.5z" />
            <path d="M11 16.5v8L20 29l9-4.5v-8" />
            <path d="M20 21v8" />
          </g>
        </svg>
      </span>
      <span className={styles.wordmark}>
        Dockerfile<span>Generator</span>
      </span>
    </a>
  );
}

export default function NavBar({ onSection }) {
  const health = useHealth();
  const reachable = health ? health.status === "ok" : null;

  const links = [
    ["generate", "Generate"],
    ["projects", "Projects"],
    ["how", "How it works"],
  ];

  return (
    <header className={styles.bar}>
      <nav className={`page ${styles.inner}`} aria-label="Main">
        <Logo />

        <ul className={styles.links}>
          {links.map(([id, label]) => (
            <li key={id}>
              <button type="button" onClick={() => onSection(id)}>
                {label}
              </button>
            </li>
          ))}
          <li>
            <a href="/docs" target="_blank" rel="noreferrer">
              API docs
            </a>
          </li>
        </ul>

        <div className={styles.actions}>
          <Indicator icon="box" label="Docker" ok={reachable === null ? null : reachable && health.docker_available} />
          <Indicator
            icon="database"
            label={health?.persistence === "memory" ? "Storage (in memory)" : "PostgreSQL"}
            ok={reachable}
          />
          <Pill variant="sage" onClick={() => onSection("generate")}>
            New project
          </Pill>
        </div>
      </nav>
    </header>
  );
}
