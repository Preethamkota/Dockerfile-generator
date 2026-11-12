export function timeAgo(value, now = Date.now()) {
  if (!value) return "";

  const seconds = Math.max(0, Math.round((now - new Date(value).getTime()) / 1000));

  if (seconds < 45) return "just now";
  if (seconds < 90) return "1 min ago";

  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;

  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;

  const days = Math.round(hours / 24);
  if (days < 30) return `${days} d ago`;

  return new Date(value).toLocaleDateString();
}

export function formatDuration(seconds) {
  if (seconds == null) return "—";
  if (seconds < 1) return "<1 s";
  if (seconds < 60) return `${Math.round(seconds)} s`;

  const minutes = Math.floor(seconds / 60);
  const rest = Math.round(seconds % 60);
  return rest ? `${minutes} min ${rest} s` : `${minutes} min`;
}

export function formatBytes(bytes) {
  if (bytes == null) return "—";
  if (bytes < 1024) return `${bytes} B`;

  const units = ["KB", "MB", "GB"];
  let value = bytes / 1024;
  let unit = 0;

  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }

  return `${value < 10 ? value.toFixed(1) : Math.round(value)} ${units[unit]}`;
}

const LABELS = {
  dependency_install: "Dependency install failed",
  missing_file: "Missing file",
  base_image: "Base image problem",
  compilation: "Compilation error",
  command_not_found: "Command not found",
  network: "Network error",
  timeout: "Build timed out",
  permission: "Permission denied",
  dockerfile_syntax: "Dockerfile syntax error",
  image_validation: "Image check failed",
  runtime_startup: "Container failed to start",
  docker_unavailable: "Docker unavailable",
  disk_space: "Out of disk space",
  context_error: "Build context error",
  unknown: "Build failed",
};

export function errorCategoryLabel(category) {
  return LABELS[category] || (category ? category.replaceAll("_", " ") : "Build failed");
}

export function download(filename, text) {
  const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
