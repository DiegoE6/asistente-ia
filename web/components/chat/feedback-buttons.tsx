"use client";

import { ExternalLink, ThumbsDown, ThumbsUp } from "lucide-react";
import { useState } from "react";

import { errorMessage, postJson } from "@/lib/api";

// Visor de trazas (opcional): si está definido, cada respuesta enlaza a su traza en Phoenix.
const PHOENIX_URL = process.env.NEXT_PUBLIC_PHOENIX_URL;

type Vote = 1 | -1;

/** 👍/👎 de una respuesta, ligado a su trace id. Volver a votar reemplaza el voto. */
export function FeedbackButtons({ traceId, conversationId }: { traceId: string; conversationId: string | null }) {
  const [vote, setVote] = useState<Vote | null>(null);
  const [askComment, setAskComment] = useState(false);
  const [comment, setComment] = useState("");
  const [status, setStatus] = useState<"idle" | "sending" | "saved" | "error">("idle");
  const [error, setError] = useState<string | null>(null);

  async function send(value: Vote, text: string | null) {
    setStatus("sending");
    setError(null);
    try {
      await postJson("/v1/feedback", {
        trace_id: traceId,
        valor: value,
        conversacion_id: conversationId,
        comentario: text,
      });
      setVote(value);
      setStatus("saved");
    } catch (err) {
      setError(errorMessage(err));
      setStatus("error");
    }
  }

  function choose(value: Vote) {
    if (value === -1) {
      setAskComment(true);
      void send(-1, null);
    } else {
      setAskComment(false);
      setComment("");
      void send(1, null);
    }
  }

  const base = "inline-flex size-7 items-center justify-center rounded-md border transition-colors disabled:opacity-50";
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
      <span>¿Te sirvió?</span>
      <button
        type="button"
        aria-label="Me sirvió"
        aria-pressed={vote === 1}
        disabled={status === "sending"}
        onClick={() => choose(1)}
        className={`${base} ${vote === 1 ? "border-ok text-ok" : "border-line hover:text-text"}`}
      >
        <ThumbsUp aria-hidden className="size-3.5" />
      </button>
      <button
        type="button"
        aria-label="No me sirvió"
        aria-pressed={vote === -1}
        disabled={status === "sending"}
        onClick={() => choose(-1)}
        className={`${base} ${vote === -1 ? "border-fail text-fail" : "border-line hover:text-text"}`}
      >
        <ThumbsDown aria-hidden className="size-3.5" />
      </button>
      {status === "saved" && !askComment && <span role="status">Gracias, quedó registrado.</span>}
      {status === "error" && <span role="alert" className="text-fail">{error}</span>}
      {PHOENIX_URL && (
        <a
          href={`${PHOENIX_URL.replace(/\/$/, "")}/redirects/traces/${traceId}`}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1 underline underline-offset-2 hover:text-text"
        >
          Ver traza <ExternalLink aria-hidden className="size-3" />
        </a>
      )}
      {askComment && (
        <form
          className="flex w-full max-w-[68ch] gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            void send(-1, comment.trim() || null).then(() => setAskComment(false));
          }}
        >
          <label className="sr-only" htmlFor={`comentario-${traceId}`}>
            Qué estuvo mal
          </label>
          <input
            id={`comentario-${traceId}`}
            value={comment}
            maxLength={500}
            onChange={(e) => setComment(e.target.value)}
            placeholder="Opcional: qué estuvo mal (dato equivocado, sin cita…)"
            className="min-w-0 flex-1 rounded-md border border-line bg-inset px-2 py-1 text-sm text-text placeholder:text-muted"
          />
          <button type="submit" disabled={status === "sending"} className="rounded-md border border-line px-2 py-1 text-text-2 hover:text-text">
            Enviar
          </button>
        </form>
      )}
    </div>
  );
}
