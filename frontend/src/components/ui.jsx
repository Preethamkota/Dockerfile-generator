import { useState } from "react";

import Icon from "./Icon.jsx";
import styles from "./ui.module.css";

export function ArrowTile({ icon = "arrowDownRight", size, label, href, onClick, className = "" }) {
  const classes = [
    styles.tile,
    size === "small" && styles.tileSmall,
    size === "large" && styles.tileLarge,
    className,
  ]
    .filter(Boolean)
    .join(" ");

  const iconSize = size === "small" ? 18 : size === "large" ? 30 : 24;

  if (href) {
    return (
      <a className={classes} href={href} aria-label={label}>
        <Icon name={icon} size={iconSize} strokeWidth={2} />
      </a>
    );
  }

  return (
    <button type="button" className={classes} onClick={onClick} aria-label={label}>
      <Icon name={icon} size={iconSize} strokeWidth={2} />
    </button>
  );
}

export function Pill({ variant = "sage", size, icon, children, className = "", ...props }) {
  const classes = [
    styles.pill,
    variant === "sage" && styles.pillSage,
    variant === "outline" && styles.pillOutline,
    variant === "ghost" && styles.pillGhost,
    size === "small" && styles.pillSmall,
    className,
  ]
    .filter(Boolean)
    .join(" ");

  const Tag = props.href ? "a" : "button";

  return (
    <Tag className={classes} type={Tag === "button" ? "button" : undefined} {...props}>
      {icon && <Icon name={icon} size={size === "small" ? 16 : 18} />}
      {children}
    </Tag>
  );
}

const STATUS = {
  uploaded: ["idle", "Uploaded"],
  running: ["run", "Running"],
  completed: ["ok", "Completed"],
  failed: ["err", "Failed"],
  interrupted: ["warn", "Interrupted"],
  success: ["ok", "Success"],
};

export function StatusChip({ status }) {
  const [tone, label] = STATUS[status] || ["idle", status || "Unknown"];

  return (
    <span className={styles.chip} data-tone={tone}>
      {label}
    </span>
  );
}

export function CopyButton({ text, label = "Copy", variant = "ghost" }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      setCopied(false);
    }
  }

  return (
    <Pill
      variant={variant}
      size="small"
      icon={copied ? "check" : "copy"}
      onClick={copy}
      className={copied ? styles.copyDone : ""}
      aria-live="polite"
    >
      {copied ? "Copied" : label}
    </Pill>
  );
}

// Decorative arrow tile for use inside other interactive elements.
export function ArrowGlyph({ icon = "arrowDownRight", size, className = "" }) {
  const classes = [
    styles.tile,
    size === "small" && styles.tileSmall,
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <span className={classes} aria-hidden="true">
      <Icon name={icon} size={size === "small" ? 18 : 24} strokeWidth={2} />
    </span>
  );
}
