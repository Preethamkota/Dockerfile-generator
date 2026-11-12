import Icon from "./Icon.jsx";
import styles from "./HowItWorks.module.css";
import { Pill } from "./ui.jsx";

const STEPS = [
  {
    icon: "file",
    title: "Analyze",
    text: "Files, languages, frameworks and entry points are detected from the code. The LLM reads it to fill the gaps, separating facts from guesses.",
  },
  {
    icon: "sparkle",
    title: "Plan",
    text: "Runtime version, install and start commands, ports and environment variables are resolved, and missing information is flagged before anything is built.",
  },
  {
    icon: "box",
    title: "Build & verify",
    text: "The Dockerfile is built with Docker in an isolated context and started in a locked-down container. Only images that run are accepted.",
  },
  {
    icon: "refresh",
    title: "Repair",
    text: "If a build fails, the LLM reads the real error log and fixes the Dockerfile. At most three attempts, every one recorded.",
  },
];

function Motif() {
  return (
    <svg className={styles.motif} viewBox="0 0 400 400" aria-hidden="true">
      <g fill="none" stroke="currentColor" strokeWidth="14">
        <circle cx="200" cy="200" r="70" />
        <path d="M200 40c60 50 60 110 0 160c-60-50-60-110 0-160z" />
        <path d="M360 200c-50 60-110 60-160 0c50-60 110-60 160 0z" />
        <path d="M200 360c-60-50-60-110 0-160c60 50 60 110 0 160z" />
        <path d="M40 200c50-60 110-60 160 0c-50 60-110 60-160 0z" />
      </g>
    </svg>
  );
}

export default function HowItWorks({ onStart }) {
  return (
    <section className={styles.section} id="how" aria-labelledby="how-title">
      <div className={`page ${styles.inner}`}>
        <div className={styles.copy}>
          <span className="eyebrow">How it works</span>
          <h2 id="how-title" className={styles.title}>
            Ship Every Project
            <br />
            With Confidence
          </h2>
          <p className={styles.text}>
            A Dockerfile is only useful if it builds. Every result here has been built and
            started for real, with secrets kept out of the image and the build sandboxed.
          </p>
          <div className={styles.ctaRow}>
            <Pill variant="sage" icon="upload" onClick={onStart}>
              Upload a project
            </Pill>
            <div className={styles.stacks}>
              <span className={styles.stackDots} aria-hidden="true">
                <span>Py</span>
                <span>ex</span>
                <span>Sb</span>
              </span>
              <span>
                <strong>3 stacks</strong>
                <br />
                Python · Express · Spring Boot
              </span>
            </div>
          </div>
        </div>

        <div className={styles.steps}>
          <Motif />
          <ol>
            {STEPS.map((step, index) => (
              <li key={step.title} className={styles.step}>
                <span className={styles.stepIcon}>
                  <Icon name={step.icon} size={22} />
                </span>
                <span className={styles.stepNumber}>0{index + 1}</span>
                <h3>{step.title}</h3>
                <p>{step.text}</p>
              </li>
            ))}
          </ol>
        </div>
      </div>
    </section>
  );
}
