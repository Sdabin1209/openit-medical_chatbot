/** How the form draws one field's answer: check marks, filled blanks, a value, a blank reason. */
import { Fragment, type ReactNode } from "react";
import type { FieldView } from "./layout";

const BLANK_MARK = "( )";

function Blank({ text }: { text: string }) {
  return <span className="blank">{text === "" ? BLANK_MARK : text}</span>;
}

const isNumeric = (field: FieldView): boolean => field.kind === "integer" || field.kind === "decimal";

/**
 * A numeric field: the blanks fill the label's `( )` in order, or follow the label when it has none.
 * In a table cell the column header is the label, so a label without a blank is left out.
 */
function NumberField({ field, inCell }: { field: FieldView; inCell: boolean }) {
  const pieces = field.label.split(BLANK_MARK);
  const blanks = field.blanks.map((blank, index) => (
    <Fragment key={index}>
      {index > 0 && " "}
      <Blank text={blank} />
    </Fragment>
  ));
  if (pieces.length === 1) {
    return (
      <>
        {!inCell && <>{field.label} </>}
        {blanks}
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
          <span className="check" aria-hidden="true">
            {option.selected ? "☑" : "☐"}
          </span>
          <span className="option-text">{option.display}</span>
          {option.selected && <span className="visually-hidden">선택됨</span>}
        </span>
      ))}
    </span>
  );
}

function FieldBody({ field, inCell }: { field: FieldView; inCell: boolean }) {
  let body: ReactNode;
  if (field.options.length > 0) body = <Options field={field} />;
  else if (isNumeric(field) && field.blanks.length > 0) body = <NumberField field={field} inCell={inCell} />;
  else if (field.value !== null) body = field.display;
  else if (isNumeric(field)) body = inCell && !field.label.includes(BLANK_MARK) ? null : field.label;
  else body = null;
  return (
    <>
      {body}
      {field.blank_reason_text !== null && <span className="reason">{field.blank_reason_text}</span>}
    </>
  );
}

/** A field in a cell, marked when it just changed. A numeric field carries its own label with its blanks. */
export function FieldCell({
  field,
  highlight,
  inCell,
  showLabel,
}: {
  field: FieldView;
  highlight: Set<string>;
  inCell: boolean;
  showLabel: boolean;
}) {
  const body = <FieldBody field={field} inCell={inCell} />;
  const inner = highlight.has(field.key) ? <mark className="changed">{body}</mark> : body;
  const ownLabel = isNumeric(field) && (field.blanks.length > 0 || field.value === null);
  return (
    <span className="field">
      {showLabel && !ownLabel && <span className="field-label">{field.label}</span>}
      {inner}
    </span>
  );
}
