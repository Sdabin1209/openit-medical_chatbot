import { Fragment, useEffect, useId, useRef, type ReactNode } from "react";
import type { QuestionnairePage } from "../api/types";
import { toBlocks, type FieldView, type Part, type Unit } from "./layout";
import "./questionnaire.css";

const BLANK_MARK = "( )";

interface Props {
  page: QuestionnairePage;
  /** Keys of the fields that just changed. */
  highlight: Set<string>;
  /** Scroll the current item into view (the conversation screen, not the result). */
  showCurrent: boolean;
}

function Blank({ text }: { text: string }) {
  return <span className="blank">{text === "" ? BLANK_MARK : text}</span>;
}

/** A numeric field: the blanks fill the label's `( )` in order, or follow the label when it has none. */
function NumberField({ field }: { field: FieldView }) {
  if (field.blanks.length === 0) {
    // Old data versions, or a value out of range: the server's own text for it.
    return <>{field.display ?? ""}</>;
  }
  const pieces = field.label.split(BLANK_MARK);
  if (pieces.length === 1) {
    return (
      <>
        {field.label}{" "}
        {field.blanks.map((blank, index) => (
          <Fragment key={index}>
            {index > 0 && " "}
            <Blank text={blank} />
          </Fragment>
        ))}
      </>
    );
  }
  return (
    <>
      {pieces.map((piece, index) => (
        <Fragment key={index}>
          {piece}
          {index < pieces.length - 1 && <Blank text={field.blanks[index] ?? ""} />}
        </Fragment>
      ))}
      {field.blanks.slice(pieces.length - 1).map((blank, index) => (
        <Fragment key={`extra${index}`}>
          {" "}
          <Blank text={blank} />
        </Fragment>
      ))}
    </>
  );
}

function Options({ field }: { field: FieldView }) {
  return (
    <span className="options">
      {field.options.map((option) => (
        <span key={option.code} className="option" data-selected={option.selected ? "true" : "false"}>
          <span className="check">{option.selected ? "☑" : "☐"}</span>
          <span className="option-text">{option.display}</span>
        </span>
      ))}
    </span>
  );
}

function FieldBody({ field }: { field: FieldView }) {
  const hasOptions = field.options.length > 0;
  const numeric = field.kind === "integer" || field.kind === "decimal";
  let body: ReactNode;
  if (hasOptions) body = <Options field={field} />;
  else if (numeric && field.value !== null) body = <NumberField field={field} />;
  else body = field.display;
  return (
    <>
      {body}
      {field.blank_reason_text !== null && <span className="reason">{field.blank_reason_text}</span>}
    </>
  );
}

/** A field in a cell, marked when it just changed. A numeric field carries its label with the blanks. */
function FieldCell({ field, highlight, showLabel }: { field: FieldView; highlight: Set<string>; showLabel: boolean }) {
  const numericWithValue = (field.kind === "integer" || field.kind === "decimal") && field.blanks.length > 0;
  const body = <FieldBody field={field} />;
  const inner = highlight.has(field.key) ? <mark className="changed">{body}</mark> : body;
  return (
    <span className="field">
      {showLabel && !numericWithValue && <span className="field-label">{field.label} </span>}
      {inner}
    </span>
  );
}

function UnitHeader({ unit }: { unit: Unit }) {
  return (
    <th scope="row">
      {unit.label}
      {unit.applicabilityText !== null && <span className="applicability">{unit.applicabilityText}</span>}
    </th>
  );
}

function rowClass(unit: Unit): string | undefined {
  return unit.applicability === "enabled" ? undefined : "dimmed";
}

function PartTable({ part, current, highlight }: { part: Part; current: string | null; highlight: Set<string> }) {
  if (part.kind === "table") {
    return (
      <table className="grid">
        <thead>
          <tr>
            <td />
            {part.columns.map((column, index) => (
              <th key={index} scope="col">
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {part.units.map((unit) => (
            <tr
              key={unit.key}
              className={rowClass(unit)}
              data-current={unit.itemId === current ? "true" : undefined}
            >
              <UnitHeader unit={unit} />
              {unit.fields.map((field) => (
                <td key={field.key}>
                  <FieldCell field={field} highlight={highlight} showLabel={false} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    );
  }
  return (
    <table className="grid">
      <tbody>
        {part.units.map((unit) => (
          <tr
            key={unit.key}
            className={rowClass(unit)}
            data-current={unit.itemId === current ? "true" : undefined}
          >
            <UnitHeader unit={unit} />
            <td>
              {unit.fields.map((field) => (
                <FieldCell key={field.key} field={field} highlight={highlight} showLabel={unit.fields.length > 1} />
              ))}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function QuestionnaireForm({ page, highlight, showCurrent }: Props) {
  const root = useRef<HTMLElement>(null);
  const id = useId();
  const sections = toBlocks(page);

  useEffect(() => {
    if (!showCurrent) return;
    const row = root.current?.querySelector("[data-current='true']");
    if (!row || typeof row.scrollIntoView !== "function") return;
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    row.scrollIntoView({ block: "nearest", behavior: reduced ? "auto" : "smooth" });
  }, [showCurrent, page.current_item]);

  return (
    <article className="paper" ref={root}>
      <h2 className="paper-title">{page.title}</h2>
      {sections.map((section) => (
        <section key={section.id} aria-labelledby={`${id}-${section.id}`} className="paper-section">
          <h3 id={`${id}-${section.id}`}>{section.title}</h3>
          {section.entries.map((entry, index) =>
            entry.type === "note" ? (
              <p key={index} className="note">
                {entry.text}
              </p>
            ) : (
              <div key={index} className="block">
                <p className="block-number">{entry.prefix}</p>
                <div className="block-parts">
                  {entry.parts.map((part, partIndex) => (
                    <PartTable key={partIndex} part={part} current={page.current_item} highlight={highlight} />
                  ))}
                </div>
              </div>
            ),
          )}
        </section>
      ))}
    </article>
  );
}
