import Icon from "./Icon.jsx";
import styles from "./RotatingBadge.module.css";

// Circular rotating text with a center action (first reference).
export default function RotatingBadge({ text, label, onClick }) {
  return (
    <button type="button" className={styles.badge} onClick={onClick} aria-label={label}>
      <svg viewBox="0 0 120 120" className={styles.ring} aria-hidden="true">
        <defs>
          <path id="badge-circle" d="M60 60m-44 0a44 44 0 1 1 88 0a44 44 0 1 1-88 0" />
        </defs>
        <circle cx="60" cy="60" r="58" className={styles.outline} />
        <text className={styles.text}>
          <textPath href="#badge-circle" textLength="272">
            {text}
          </textPath>
        </text>
      </svg>
      <span className={styles.center}>
        <Icon name="arrowDown" size={22} strokeWidth={2} />
      </span>
    </button>
  );
}
