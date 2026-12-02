import { Fragment, type ReactNode } from "react";

/**
 * Renders model output safely (no dangerouslySetInnerHTML): paragraphs, bullet
 * lists, **bold**, and [S1] citation markers as clickable chips.
 */
export function AnswerText({ text, onCite }: { text: string; onCite: (label: string) => void }) {
  const blocks = text.split(/\n{2,}/);
  return (
    <div className="answer-text">
      {blocks.map((block, bi) => {
        const lines = block.split("\n");
        const isList = lines.every((l) => /^\s*([-*•]|\d+[.)])\s+/.test(l) || l.trim() === "") ||
          (lines.length > 1 && lines.slice(1).every((l) => /^\s*([-*•]|\d+[.)])\s+/.test(l)));
        if (isList) {
          const [first, ...rest] = lines;
          const leadIsItem = /^\s*([-*•]|\d+[.)])\s+/.test(first);
          const items = leadIsItem ? lines : rest;
          return (
            <Fragment key={bi}>
              {!leadIsItem && <p>{inline(first, onCite)}</p>}
              <ul>
                {items.filter((l) => l.trim()).map((l, li) => (
                  <li key={li} className={/^\s{2,}/.test(l) ? "nested" : undefined}>
                    {inline(l.replace(/^\s*([-*•]|\d+[.)])\s+/, ""), onCite)}
                  </li>
                ))}
              </ul>
            </Fragment>
          );
        }
        return <p key={bi}>{lines.map((l, li) => <Fragment key={li}>{li > 0 && <br />}{inline(l, onCite)}</Fragment>)}</p>;
      })}
    </div>
  );
}

function inline(text: string, onCite: (label: string) => void): ReactNode[] {
  const parts = text.split(/(\[S\d+\]|\*\*[^*]+\*\*)/g);
  return parts.map((p, i) => {
    const cite = p.match(/^\[(S\d+)\]$/);
    if (cite) {
      return (
        <button key={i} className="cite-chip" onClick={() => onCite(cite[1])} title={`Show source ${cite[1]}`}>
          {cite[1]}
        </button>
      );
    }
    if (/^\*\*[^*]+\*\*$/.test(p)) return <strong key={i}>{p.slice(2, -2)}</strong>;
    return <Fragment key={i}>{p}</Fragment>;
  });
}
