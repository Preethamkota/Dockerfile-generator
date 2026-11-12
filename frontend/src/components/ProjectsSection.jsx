import { timeAgo } from "../lib/format.js";
import Icon from "./Icon.jsx";
import styles from "./ProjectsSection.module.css";
import { ArrowGlyph, StatusChip } from "./ui.jsx";

export default function ProjectsSection({ projects, error, onOpen }) {
  return (
    <section className={styles.section} id="projects" aria-labelledby="projects-title">
      <div className="page">
        <header className={styles.header}>
          <div>
            <span className="eyebrow">Recent builds</span>
            <h2 id="projects-title" className={styles.title}>
              Every project, <em>verified</em> by a real build
            </h2>
          </div>
          <p className={styles.intro}>
            Each Dockerfile below was built with Docker and started before it was marked
            complete. Open one to see the result, the attempts and any fixes the AI made.
          </p>
        </header>

        {error && (
          <p className={styles.notice} role="alert">
            <Icon name="alert" size={18} /> {error.message}
          </p>
        )}

        {!error && projects === null && (
          <div className={styles.skeletons} aria-busy="true">
            {[0, 1, 2].map((index) => (
              <div key={index} className={styles.skeleton} />
            ))}
          </div>
        )}

        {projects?.length === 0 && (
          <div className={styles.empty}>
            <Icon name="box" size={28} />
            <p>No projects yet. Upload an archive above to create the first one.</p>
          </div>
        )}

        {projects?.length > 0 && (
          <ul className={styles.grid}>
            {projects.map((project) => (
              <li key={project.project_id}>
                <button type="button" className={styles.card} onClick={() => onOpen(project.project_id)}>
                  <div className={styles.cardTop}>
                    <StatusChip status={project.status} />
                    <span className={styles.time}>{timeAgo(project.created_at)}</span>
                  </div>
                  <h3 className={styles.name}>{project.name}</h3>
                  <p className={styles.meta}>
                    {project.file_count != null ? `${project.file_count} files` : "Archive"}
                    <span aria-hidden="true"> · </span>
                    <code>{project.project_id.slice(0, 8)}</code>
                  </p>
                  {project.status === "failed" && project.error && (
                    <p className={styles.error}>{project.error}</p>
                  )}
                  <ArrowGlyph size="small" className={styles.cardArrow} />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
