import { useState } from "react";

import { timeAgo } from "../lib/format.js";
import ContainerArt from "./ContainerArt.jsx";
import styles from "./Hero.module.css";
import RotatingBadge from "./RotatingBadge.jsx";
import UploadBar, { isArchive } from "./UploadBar.jsx";
import { ArrowTile, Pill, StatusChip } from "./ui.jsx";

const STACKS = [
  { key: "python", label: "Python", short: "Py", tone: "teal" },
  { key: "express", label: "Express", short: "ex", tone: "sand" },
  { key: "spring", label: "Spring Boot", short: "Sb", tone: "sage" },
];

function StackOrbs() {
  return (
    <div className={styles.orbs} role="img" aria-label="Supported stacks: Python, Express, Spring Boot">
      {STACKS.map((stack, index) => (
        <span key={stack.key} className={styles.orb} data-tone={stack.tone} data-index={index}>
          {stack.short}
        </span>
      ))}
    </div>
  );
}

function LatestCard({ project, onOpen }) {
  return (
    <article className={styles.latest}>
      <div className={styles.latestText}>
        <span className="eyebrow">Latest build</span>
        {project ? (
          <>
            <h3 className={styles.latestName}>{project.name}</h3>
            <div className={styles.latestMeta}>
              <StatusChip status={project.status} />
              <span>{timeAgo(project.created_at)}</span>
            </div>
          </>
        ) : (
          <>
            <h3 className={styles.latestName}>Nothing yet</h3>
            <p className={styles.latestHint}>Your builds appear here</p>
          </>
        )}
      </div>
      {project && (
        <ArrowTile
          size="small"
          label={`Open ${project.name}`}
          onClick={() => onOpen(project.project_id)}
        />
      )}
    </article>
  );
}

export default function Hero({ projects, onCreated, onOpen, onSection }) {
  const [file, setFile] = useState(null);
  const [dragging, setDragging] = useState(false);

  const completed = projects?.filter((project) => project.status === "completed").length;

  function onDrop(event) {
    event.preventDefault();
    setDragging(false);
    const dropped = event.dataTransfer.files?.[0];
    if (dropped && isArchive(dropped)) setFile(dropped);
  }

  return (
    <section className={`page ${styles.section}`} id="generate" aria-labelledby="hero-title">
      <div className={styles.frame}>
        {/* Left panel */}
        <div className={styles.left}>
          <span className="eyebrow">AI Dockerfile generator</span>

          <h1 id="hero-title" className={styles.title}>
            <span className={styles.titleLine}>We dockerize</span>
            <span className={styles.titlePill}>your code</span>
          </h1>

          <p className={styles.lead}>
            Upload a Python, Express or Spring Boot project. We analyze it, write the
            Dockerfile, build it with Docker and repair it until it works.
          </p>

          <div className={styles.ctaRow}>
            <Pill variant="outline" onClick={() => onSection("projects")}>
              Explore builds
            </Pill>
            <Pill variant="sage" icon="upload" onClick={() => document.getElementById("upload")?.scrollIntoView({ block: "center" })}>
              Upload project
            </Pill>
          </div>

          <div className={styles.statsWrap}>
            <div className={styles.stats}>
              <div className={styles.statTop}>
                <dl className={styles.stat}>
                  <dd>3</dd>
                  <dt>Stacks supported</dt>
                </dl>
                <StackOrbs />
              </div>
              <div className={styles.statRow}>
                <dl className={styles.stat}>
                  <dd>
                    3<span>max</span>
                  </dd>
                  <dt>Build attempts</dt>
                </dl>
                <dl className={styles.stat}>
                  <dd>{completed ?? "—"}</dd>
                  <dt>Verified builds</dt>
                </dl>
              </div>
            </div>
            <ArrowTile
              className={styles.statsArrow}
              label="See how it works"
              onClick={() => onSection("how")}
            />
          </div>
        </div>

        {/* Right panel */}
        <div
          className={styles.right}
          data-dragging={dragging || undefined}
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget)) setDragging(false);
          }}
          onDrop={onDrop}
        >
          <div className={styles.notch}>
            <ArrowTile icon="arrowUpLeft" size="large" label="View recent builds" onClick={() => onSection("projects")} />
          </div>

          <svg className={styles.bands} viewBox="0 0 800 640" preserveAspectRatio="none" aria-hidden="true">
            <path d="M120 -40 C 160 260, 520 300, 860 120" />
            <path d="M-40 420 C 260 300, 600 330, 860 470" />
          </svg>

          <div className={styles.badge}>
            <RotatingBadge
              text="Upload • Analyze • Build • Verify • "
              label="Jump to upload"
              onClick={() => document.getElementById("upload")?.scrollIntoView({ block: "center" })}
            />
          </div>

          <div className={styles.latestWrap}>
            <LatestCard project={projects?.[0]} onOpen={onOpen} />
          </div>

          <ContainerArt className={styles.art} />

          <div className={styles.uploadWrap}>
            <UploadBar file={file} onFile={setFile} onCreated={onCreated} />
          </div>

          {dragging && (
            <div className={styles.dropHint} aria-hidden="true">
              Drop your archive to upload
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
