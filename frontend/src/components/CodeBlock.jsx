import { useState } from "react";

import { download } from "../lib/format.js";
import styles from "./CodeBlock.module.css";
import { CopyButton, Pill } from "./ui.jsx";

const KEYWORDS = new Set([
  "FROM", "RUN", "CMD", "LABEL", "EXPOSE", "ENV", "ADD", "COPY", "ENTRYPOINT",
  "VOLUME", "USER", "WORKDIR", "ARG", "ONBUILD", "STOPSIGNAL", "HEALTHCHECK", "SHELL", "AS",
]);

const TOKEN = /("[^"]*"|'[^']*'|--[\w-]+(?:=\S*)?|\$\{?\w+\}?|\b[A-Z]+\b)/g;

// Minimal Dockerfile highlighter producing React nodes (no HTML strings).
function highlight(line, highlightKeywords) {
  if (line.trimStart().startsWith("#")) {
    return <span className={styles.comment}>{line}</span>;
  }

  const parts = [];
  let last = 0;

  for (const match of line.matchAll(TOKEN)) {
    const [token] = match;
    const index = match.index;

    let className = null;

    if (token.startsWith('"') || token.startsWith("'")) className = styles.string;
    else if (token.startsWith("--")) className = styles.flag;
    else if (token.startsWith("$")) className = styles.variable;
    else if (highlightKeywords && KEYWORDS.has(token)) className = styles.keyword;

    if (!className) continue;

    if (index > last) parts.push(line.slice(last, index));
    parts.push(
      <span key={index} className={className}>
        {token}
      </span>,
    );
    last = index + token.length;
  }

  if (last < line.length) parts.push(line.slice(last));

  return parts;
}

/**
 * files: [{ name, content, language }] shown as tabs.
 */
export default function CodeBlock({ files, title }) {
  const available = files.filter((file) => file.content);
  const [active, setActive] = useState(0);
  const file = available[Math.min(active, available.length - 1)];

  if (!file) return null;

  const lines = file.content.replace(/\n$/, "").split("\n");
  const isDockerfile = file.language === "dockerfile";

  return (
    <section className={styles.block} aria-label={title || file.name}>
      <header className={styles.toolbar}>
        <div className={styles.tabs} role="tablist">
          {available.map((item, index) => (
            <button
              key={item.name}
              type="button"
              role="tab"
              aria-selected={item === file}
              className={styles.tab}
              onClick={() => setActive(index)}
            >
              {item.name}
            </button>
          ))}
        </div>
        <div className={styles.actions}>
          <CopyButton text={file.content} />
          <Pill variant="ghost" size="small" icon="download" onClick={() => download(file.name, file.content)}>
            Download
          </Pill>
        </div>
      </header>

      <pre className={styles.pre} tabIndex={0}>
        <code>
          {lines.map((line, index) => (
            <span key={index} className={styles.line}>
              <span className={styles.number} aria-hidden="true">
                {index + 1}
              </span>
              <span>{isDockerfile ? highlight(line, true) : line || " "}</span>
              {"\n"}
            </span>
          ))}
        </code>
      </pre>
    </section>
  );
}
