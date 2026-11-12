// Isometric stack of shipping containers, drawn from simple box data.

const SCALE = 30;
const COS = Math.cos(Math.PI / 6);

const PALETTES = {
  navy: { top: "#344157", right: "#19202c", left: "#252f3f", line: "rgba(255,255,255,0.09)" },
  teal: { top: "#b7e5e2", right: "#6fbdb9", left: "#8fd0cd", line: "rgba(25,32,44,0.14)" },
  sage: { top: "#9aac96", right: "#5c6e5a", left: "#72866f", line: "rgba(25,32,44,0.16)" },
  sand: { top: "#efe9e3", right: "#c9c0b7", left: "#ddd6cf", line: "rgba(25,32,44,0.12)" },
};

// x, y, z, width (x), depth (y), height (z), palette
const BOXES = [
  [0, 0, 0, 6, 2.2, 2.2, "navy"],
  [0, 2.5, 0, 6, 2.2, 2.2, "teal"],
  [0, 0, 2.2, 6, 2.2, 2.2, "sage"],
  [0, 2.5, 2.2, 6, 2.2, 2.2, "navy"],
  [6.3, 2.5, 0, 2.2, 4.4, 2.2, "sand"],
  [0.8, 0.4, 4.4, 2.2, 4.3, 2.2, "navy"],
  [3.4, 0.4, 4.4, 2.2, 4.3, 2.2, "teal"],
];

function project([x, y, z]) {
  return [(x - y) * COS * SCALE, (x + y) * 0.5 * SCALE - z * SCALE];
}

function points(corners) {
  return corners.map((corner) => project(corner).join(",")).join(" ");
}

function ribs(start, end, count, height) {
  const lines = [];

  for (let i = 1; i < count; i += 1) {
    const t = i / count;
    const x = start[0] + (end[0] - start[0]) * t;
    const y = start[1] + (end[1] - start[1]) * t;
    const [x1, y1] = project([x, y, start[2] + 0.15]);
    const [x2, y2] = project([x, y, start[2] + height - 0.15]);
    lines.push([x1, y1, x2, y2]);
  }

  return lines;
}

function Box({ box }) {
  const [x, y, z, w, d, h, paletteName] = box;
  const palette = PALETTES[paletteName];

  const top = [[x, y, z + h], [x + w, y, z + h], [x + w, y + d, z + h], [x, y + d, z + h]];
  const right = [[x + w, y, z], [x + w, y + d, z], [x + w, y + d, z + h], [x + w, y, z + h]];
  const left = [[x, y + d, z], [x + w, y + d, z], [x + w, y + d, z + h], [x, y + d, z + h]];

  const leftRibs = ribs([x, y + d, z], [x + w, y + d, z], Math.round(w * 3), h);
  const rightRibs = ribs([x + w, y, z], [x + w, y + d, z], Math.round(d * 3), h);

  return (
    <g>
      <polygon points={points(top)} fill={palette.top} />
      <polygon points={points(right)} fill={palette.right} />
      <polygon points={points(left)} fill={palette.left} />
      {[...leftRibs, ...rightRibs].map(([x1, y1, x2, y2], index) => (
        <line key={index} x1={x1} y1={y1} x2={x2} y2={y2} stroke={palette.line} strokeWidth="1.4" />
      ))}
    </g>
  );
}

export default function ContainerArt({ className }) {
  // Back-to-front: lower layers first, then by distance to the viewer.
  const ordered = [...BOXES].sort((a, b) => a[2] - b[2] || a[0] + a[1] - (b[0] + b[1]));

  const corners = BOXES.flatMap(([x, y, z, w, d, h]) =>
    [
      [x, y, z], [x + w, y, z], [x, y + d, z], [x + w, y + d, z],
      [x, y, z + h], [x + w, y, z + h], [x, y + d, z + h], [x + w, y + d, z + h],
    ].map(project),
  );

  const xs = corners.map(([px]) => px);
  const ys = corners.map(([, py]) => py);
  const pad = 12;
  const viewBox = [
    Math.min(...xs) - pad,
    Math.min(...ys) - pad,
    Math.max(...xs) - Math.min(...xs) + pad * 2,
    Math.max(...ys) - Math.min(...ys) + pad * 2,
  ].join(" ");

  return (
    <svg viewBox={viewBox} className={className} role="img" aria-label="Stack of shipping containers">
      {ordered.map((box, index) => (
        <Box key={index} box={box} />
      ))}
    </svg>
  );
}
