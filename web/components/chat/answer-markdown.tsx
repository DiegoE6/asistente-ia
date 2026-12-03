"use client";

import { memo, useMemo } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

import { citationNumber, linkCitations } from "@/lib/citations";
import type { Citation } from "@/lib/types";

interface AnswerProps {
  text: string;
  citations: Citation[];
  onCite: (citation: Citation) => void;
}

/** Respuesta en Markdown con tablas (GFM). Las marcas [n] con cita se vuelven botones que abren el
 *  panel de la cita. react-markdown no interpreta HTML crudo, así que el texto del modelo no puede
 *  inyectar etiquetas. */
export const AnswerMarkdown = memo(function AnswerMarkdown({ text, citations, onCite }: AnswerProps) {
  const byNumber = useMemo(() => new Map(citations.map((c) => [c.numero, c])), [citations]);
  const markdown = useMemo(() => linkCitations(text, new Set(byNumber.keys())), [text, byNumber]);

  const components = useMemo<Components>(
    () => ({
      a({ href, children }) {
        const n = citationNumber(href);
        const citation = n === null ? undefined : byNumber.get(n);
        if (citation) {
          return (
            <button
              type="button"
              data-cite
              onClick={() => onCite(citation)}
              className="mx-px inline-flex translate-y-[-1px] items-center rounded border border-cyan/50 bg-cyan/10 px-1 align-baseline font-mono text-[0.8em] leading-tight text-cyan hover:bg-cyan/20"
              aria-label={`Cita ${citation.numero}: ${citation.manual}, página ${citation.pagina}`}
            >
              {citation.numero}
            </button>
          );
        }
        return (
          <a href={href} target="_blank" rel="noreferrer noopener">
            {children}
          </a>
        );
      },
    }),
    [byNumber, onCite],
  );

  return (
    <div className="prose-answer">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {markdown}
      </ReactMarkdown>
    </div>
  );
});
