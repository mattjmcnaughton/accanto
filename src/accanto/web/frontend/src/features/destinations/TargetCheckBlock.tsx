import { type TargetCheck, targetSummary } from "../../lib/targets";
import "./records.css";

/** A dated target's on-track check, as the server computed it (TDD 29). */
export function TargetCheckBlock({ check }: { check: TargetCheck }) {
  const { heading, chip, lines } = targetSummary(check);
  return (
    <div className="rec-target">
      <p className="rec-target-head">
        <strong>{heading}</strong>
        {chip && <span className={`chip ${chip[1]}`}>{chip[0]}</span>}
      </p>
      {lines.map((line) => (
        <span key={line} className="cap">
          {line}
        </span>
      ))}
    </div>
  );
}
