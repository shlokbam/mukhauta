import { createContext, useContext, type ReactNode } from "react";
import type { Segment } from "./api";

/** Pointing at a value on one side lights up its partner on the other. */
export const Pointed = createContext<{ label: string | null; point: (label: string | null) => void }>({
  label: null,
  point: () => {},
});

function Marked({ label, real, children }: { label: string; real?: boolean; children: ReactNode }) {
  const pointed = useContext(Pointed);
  return (
    <mark
      className={`${real ? "real" : "label"} ${pointed.label === label ? "lit" : ""}`}
      onMouseEnter={() => pointed.point(label)}
      onMouseLeave={() => pointed.point(null)}
    >
      {children}
    </mark>
  );
}

export const Label = ({ name }: { name: string }) => <Marked label={name}>{name.replace(/_(\d+)$/, " $1").replace("_", " ")}</Marked>;

/** Text for the AI's side: labels become chips. */
export function Masked({ text }: { text: string }) {
  return text.split(/<([A-Z_]+_\d+)>/).map((part, i) => (i % 2 ? <Label key={i} name={part} /> : part));
}

/** Text for the user's side: real values are underlined. */
export function Real({ segments }: { segments: Segment[] }) {
  return segments.map((s, i) => {
    if (!s.label) return s.text;
    if (!s.type) return <Label key={i} name={s.label} />;
    return <Marked key={i} label={s.label} real>{s.text}</Marked>;
  });
}
