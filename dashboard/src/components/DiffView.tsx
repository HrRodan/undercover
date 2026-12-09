import { type ReactNode, useMemo, useState } from "react";
import type { DiffLine, TextDiffDetail } from "../types";
import { SemanticBadge } from "./StatusBadge";

export interface DiffMetadataChange {
  label: string;
  before: string;
  after: string;
}

export interface DiffViewProps {
  title: string;
  diff: TextDiffDetail;
  metadataChanges?: DiffMetadataChange[];
  defaultChangesOnly?: boolean;
}

interface SidePair {
  key: string;
  left: DiffLine | null;
  right: DiffLine | null;
}

function filterChangedContext(lines: DiffLine[], radius = 2): DiffLine[] {
  const keepIndices = new Set<number>();
  lines.forEach((line, idx) => {
    if (line.line_type !== "context") {
      for (
        let i = Math.max(0, idx - radius);
        i <= Math.min(lines.length - 1, idx + radius);
        i += 1
      ) {
        keepIndices.add(i);
      }
    }
  });
  return lines.filter((_, idx) => keepIndices.has(idx));
}

function pairSideBySide(lines: DiffLine[]): SidePair[] {
  const pairs: SidePair[] = [];
  let idx = 0;
  while (idx < lines.length) {
    const line = lines[idx];
    if (line.line_type === "context") {
      pairs.push({ key: `ctx-${String(idx)}`, left: line, right: line });
      idx += 1;
      continue;
    }
    const removes: DiffLine[] = [];
    const adds: DiffLine[] = [];
    while (idx < lines.length && lines[idx].line_type === "remove") {
      removes.push(lines[idx]);
      idx += 1;
    }
    while (idx < lines.length && lines[idx].line_type === "add") {
      adds.push(lines[idx]);
      idx += 1;
    }
    const count = Math.max(removes.length, adds.length);
    for (let k = 0; k < count; k += 1) {
      pairs.push({
        key: `chg-${String(idx)}-${String(k)}`,
        left: removes[k] ?? null,
        right: adds[k] ?? null,
      });
    }
  }
  return pairs;
}

function lineMarker(lineType: DiffLine["line_type"]): string {
  if (lineType === "add") return "+";
  if (lineType === "remove") return "-";
  return " ";
}

function UnifiedTable({ lines }: Readonly<{ lines: DiffLine[] }>) {
  return (
    <div className="diff-scroll">
      <table className="diff-table">
        <tbody>
          {lines.map((line, idx) => (
            <tr
              key={`${line.line_type}-${String(line.old_line ?? "n")}-${String(line.new_line ?? "n")}-${String(idx)}`}
              className={`diff-row diff-${line.line_type}`}
            >
              <td className="diff-lineno mono-num">
                {line.old_line !== null ? String(line.old_line) : ""}
              </td>
              <td className="diff-lineno mono-num">
                {line.new_line !== null ? String(line.new_line) : ""}
              </td>
              <td className="diff-marker mono-num">
                {lineMarker(line.line_type)}
              </td>
              <td className="diff-text">{line.text}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function cellToneClass(line: DiffLine | null): string {
  if (!line) return "diff-empty";
  return `diff-${line.line_type}`;
}

function SideBySideTable({ lines }: Readonly<{ lines: DiffLine[] }>) {
  const pairs = useMemo(() => pairSideBySide(lines), [lines]);
  return (
    <div className="diff-scroll">
      <table className="diff-table diff-split-table">
        <thead>
          <tr>
            <th scope="col" className="diff-lineno">
              Old
            </th>
            <th scope="col">Before</th>
            <th scope="col" className="diff-lineno">
              New
            </th>
            <th scope="col">After</th>
          </tr>
        </thead>
        <tbody>
          {pairs.map((pair) => {
            const leftTone = cellToneClass(pair.left);
            const rightTone = cellToneClass(pair.right);
            return (
              <tr key={pair.key}>
                <td className={`diff-lineno mono-num ${leftTone}`}>
                  {pair.left?.old_line != null
                    ? String(pair.left.old_line)
                    : ""}
                </td>
                <td className={`diff-text ${leftTone}`}>
                  {pair.left?.text ?? ""}
                </td>
                <td className={`diff-lineno mono-num ${rightTone}`}>
                  {pair.right?.new_line != null
                    ? String(pair.right.new_line)
                    : ""}
                </td>
                <td className={`diff-text ${rightTone}`}>
                  {pair.right?.text ?? ""}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function DiffView({
  title,
  diff,
  metadataChanges = [],
  defaultChangesOnly = true,
}: Readonly<DiffViewProps>) {
  const [layout, setLayout] = useState<"unified" | "split">("unified");
  const [changesOnly, setChangesOnly] = useState(defaultChangesOnly);

  const hasTextChanges = diff.added_lines > 0 || diff.removed_lines > 0;
  const visibleLines = useMemo(() => {
    if (!hasTextChanges) return [];
    return changesOnly ? filterChangedContext(diff.lines) : diff.lines;
  }, [diff.lines, changesOnly, hasTextChanges]);

  let diffBody: ReactNode;
  if (!hasTextChanges) {
    diffBody = (
      <p className="brand-subtitle diff-empty-msg">
        No text changes between these versions.
      </p>
    );
  } else if (layout === "unified") {
    diffBody = <UnifiedTable lines={visibleLines} />;
  } else {
    diffBody = <SideBySideTable lines={visibleLines} />;
  }

  return (
    <div className="diff-container" role="region" aria-label={title}>
      <div className="diff-toolbar">
        <div className="diff-title-group">
          <strong>{title}</strong>
          <span className="diff-stat-add mono-num">
            +{String(diff.added_lines)}
          </span>
          <span className="diff-stat-remove mono-num">
            -{String(diff.removed_lines)}
          </span>
        </div>

        <div className="diff-controls">
          <button
            type="button"
            className={`filter-pill ${changesOnly ? "active" : ""}`}
            aria-pressed={changesOnly}
            onClick={() => {
              setChangesOnly((prev) => !prev);
            }}
          >
            Changes only
          </button>
          <button
            type="button"
            className={`filter-pill ${layout === "unified" ? "active" : ""}`}
            aria-pressed={layout === "unified"}
            onClick={() => {
              setLayout("unified");
            }}
          >
            Unified
          </button>
          <button
            type="button"
            className={`filter-pill ${layout === "split" ? "active" : ""}`}
            aria-pressed={layout === "split"}
            onClick={() => {
              setLayout("split");
            }}
          >
            Side-by-Side
          </button>
        </div>
      </div>

      {metadataChanges.length > 0 ? (
        <div className="diff-meta-strip">
          {metadataChanges.map((item) => {
            const changed = item.before !== item.after;
            return (
              <div key={item.label} className="diff-meta-chip">
                <span className="meta-label">{item.label}</span>
                {changed ? (
                  <span className="mono-num">
                    <span className="diff-meta-old">{item.before}</span> -&gt;{" "}
                    <span className="diff-meta-new">{item.after}</span>
                  </span>
                ) : (
                  <span className="mono-num">{item.after}</span>
                )}
                {changed ? (
                  <SemanticBadge label="Changed" variant="amber" />
                ) : null}
              </div>
            );
          })}
        </div>
      ) : null}

      {diffBody}
    </div>
  );
}
