import type { ConfigVersionDetail, PlatformSettingsDetail } from "../types";

export interface VersionScoresChartProps {
  versions: ConfigVersionDetail[];
  settings: PlatformSettingsDetail | null;
}

interface ScoredPoint {
  version: number;
  label: string;
  accuracy: number;
  grade: number | null;
  isCurrent: boolean;
  status: string;
}

const CHART_WIDTH = 680;
const CHART_HEIGHT = 240;
const PAD_LEFT = 54;
const PAD_RIGHT = 54;
const PAD_TOP = 24;
const PAD_BOTTOM = 38;
const PLOT_W = CHART_WIDTH - PAD_LEFT - PAD_RIGHT;
const PLOT_H = CHART_HEIGHT - PAD_TOP - PAD_BOTTOM;

function xForIndex(idx: number, total: number): number {
  if (total <= 1) return PAD_LEFT + PLOT_W / 2;
  return PAD_LEFT + (idx / (total - 1)) * PLOT_W;
}

function yForAccuracy(acc: number): number {
  const clamped = Math.max(0, Math.min(1, acc));
  return PAD_TOP + (1 - clamped) * PLOT_H;
}

function yForGrade(grade: number): number {
  const clamped = Math.max(0, Math.min(3, grade));
  return PAD_TOP + (1 - clamped / 3) * PLOT_H;
}

function buildPolyline(coords: { x: number; y: number }[]): string {
  return coords.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
}

export function VersionScoresChart({
  versions,
  settings,
}: Readonly<VersionScoresChartProps>) {
  const points: ScoredPoint[] = [...versions]
    .sort((a, b) => a.version - b.version)
    .filter((v) => v.held_out_scores?.accuracy !== null && v.held_out_scores)
    .map((v) => ({
      version: v.version,
      label: `v${String(v.version)}`,
      accuracy: v.held_out_scores?.accuracy ?? 0,
      grade: v.held_out_scores?.grade ?? null,
      isCurrent: v.is_current,
      status: v.status,
    }));

  const accObjective = settings?.objective_accuracy ?? 0.6;
  const gradeObjective = settings?.objective_grade ?? 1.0;

  if (points.length === 0) {
    return (
      <section className="panel" aria-label="Held-Out Score Trend">
        <div className="panel-header">
          <div>
            <h3>Held-Out Performance Trend</h3>
            <p className="brand-subtitle">
              Tracks held-out exact accuracy and explanation grade across
              evaluated configuration versions.
            </p>
          </div>
        </div>
        <p className="accent-callout">
          No held-out round evaluations recorded yet. Start an improvement round
          to baseline v1 and plot version trends.
        </p>
      </section>
    );
  }

  const accCoords = points.map((p, idx) => ({
    x: xForIndex(idx, points.length),
    y: yForAccuracy(p.accuracy),
    point: p,
  }));
  const gradeCoords = points
    .map((p, idx) =>
      p.grade !== null
        ? {
            x: xForIndex(idx, points.length),
            y: yForGrade(p.grade),
            point: p,
          }
        : null,
    )
    .filter((item): item is { x: number; y: number; point: ScoredPoint } =>
      Boolean(item),
    );

  const accFloorY = yForAccuracy(accObjective);
  const gradeFloorY = yForGrade(gradeObjective);

  return (
    <section className="panel" aria-label="Held-Out Score Trend">
      <div className="panel-header">
        <div>
          <h3>Held-Out Performance Trend</h3>
          <p className="brand-subtitle">
            Whole-set round evaluations across configuration versions (left:
            Accuracy %, right: Explanation Grade 0–3).
          </p>
        </div>
        <div className="chart-legend" aria-label="Chart legend">
          <span className="chart-legend-item">
            <span className="legend-dot legend-dot-emerald" />
            Accuracy (obj {Math.round(accObjective * 100)}%)
          </span>
          <span className="chart-legend-item">
            <span className="legend-dot legend-dot-cyan" />
            Grade (obj {gradeObjective.toFixed(2)})
          </span>
        </div>
      </div>

      <div className="trend-chart-wrap">
        <svg
          className="trend-chart-svg"
          viewBox={`0 0 ${String(CHART_WIDTH)} ${String(CHART_HEIGHT)}`}
          role="img"
          aria-label="Held-out accuracy and judge grade across configuration versions"
        >
          {[0, 0.25, 0.5, 0.75, 1].map((tick) => {
            const y = yForAccuracy(tick);
            return (
              <g key={tick}>
                <line
                  x1={PAD_LEFT}
                  x2={CHART_WIDTH - PAD_RIGHT}
                  y1={y}
                  y2={y}
                  className="chart-grid-line"
                />
                <text
                  x={PAD_LEFT - 8}
                  y={y + 4}
                  textAnchor="end"
                  className="chart-axis-label mono-num"
                >
                  {Math.round(tick * 100)}%
                </text>
                <text
                  x={CHART_WIDTH - PAD_RIGHT + 8}
                  y={y + 4}
                  textAnchor="start"
                  className="chart-axis-label mono-num"
                >
                  {(tick * 3).toFixed(1)}
                </text>
              </g>
            );
          })}

          <line
            x1={PAD_LEFT}
            x2={CHART_WIDTH - PAD_RIGHT}
            y1={accFloorY}
            y2={accFloorY}
            className="chart-floor-emerald"
          />
          <line
            x1={PAD_LEFT}
            x2={CHART_WIDTH - PAD_RIGHT}
            y1={gradeFloorY}
            y2={gradeFloorY}
            className="chart-floor-cyan"
          />

          {accCoords.length > 1 ? (
            <polyline
              fill="none"
              points={buildPolyline(accCoords)}
              className="chart-line-emerald"
            />
          ) : null}

          {gradeCoords.length > 1 ? (
            <polyline
              fill="none"
              points={buildPolyline(gradeCoords)}
              className="chart-line-cyan"
            />
          ) : null}

          {accCoords.map((c) => (
            <g key={`acc-${String(c.point.version)}`}>
              <circle
                cx={c.x}
                cy={c.y}
                r={c.point.isCurrent ? 6 : 4.5}
                className="chart-dot-emerald"
              >
                <title>
                  {c.point.label}: Accuracy{" "}
                  {(c.point.accuracy * 100).toFixed(1)}% ({c.point.status})
                </title>
              </circle>
              <text
                x={c.x}
                y={CHART_HEIGHT - 12}
                textAnchor="middle"
                className="chart-axis-label mono-num"
              >
                {c.point.label}
              </text>
            </g>
          ))}

          {gradeCoords.map((c) => (
            <circle
              key={`grd-${String(c.point.version)}`}
              cx={c.x}
              cy={c.y}
              r={c.point.isCurrent ? 5.5 : 4}
              className="chart-dot-cyan"
            >
              <title>
                {c.point.label}: Grade{" "}
                {c.point.grade !== null ? c.point.grade.toFixed(2) : "—"} / 3.0
              </title>
            </circle>
          ))}
        </svg>
      </div>
    </section>
  );
}
