"use client";

import { ArrowUp, Square } from "lucide-react";
import { useRef, useState, type FormEvent, type KeyboardEvent } from "react";

const MAX_CHARS = 4000;

export function Composer({
  busy,
  blockedReason,
  onSend,
  onStop,
}: {
  busy: boolean;
  /** Si hay una orden esperando aprobación, no se puede preguntar (la API respondería 409). */
  blockedReason?: string;
  onSend: (question: string) => void;
  onStop: () => void;
}) {
  const [text, setText] = useState("");
  const area = useRef<HTMLTextAreaElement>(null);
  const empty = text.trim() === "";
  const blocked = Boolean(blockedReason);

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (busy || blocked || empty) return;
    onSend(text.trim());
    setText("");
    if (area.current) area.current.style.height = "";
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    // Enter envía; Shift+Enter hace salto de línea. No se envía mientras se compone un acento (IME).
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  }

  function autosize() {
    const el = area.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }

  return (
    <form onSubmit={submit} className="panel flex items-end gap-2 p-2 shadow-[var(--shadow)]">
      <label htmlFor="pregunta" className="sr-only">
        Tu pregunta
      </label>
      <textarea
        id="pregunta"
        ref={area}
        rows={1}
        value={text}
        maxLength={MAX_CHARS}
        onChange={(e) => {
          setText(e.target.value);
          autosize();
        }}
        onKeyDown={onKeyDown}
        placeholder={blockedReason ?? "Pregunta por un equipo, una alarma o una falla…"}
        disabled={blocked}
        aria-describedby="pregunta-ayuda"
        className="max-h-[200px] min-h-10 flex-1 resize-none bg-transparent px-2 py-2 leading-6 text-text placeholder:text-muted focus-visible:outline-none disabled:opacity-70"
      />
      <span id="pregunta-ayuda" className="sr-only">
        Enter para enviar, Shift más Enter para un salto de línea.
      </span>
      {busy ? (
        <button type="button" onClick={onStop} className="btn btn-outline size-10 min-h-0 shrink-0 p-0" aria-label="Detener la respuesta">
          <Square aria-hidden className="size-4 fill-current" />
        </button>
      ) : (
        <button type="submit" className="btn btn-primary size-10 min-h-0 shrink-0 p-0" disabled={empty || blocked} aria-label="Enviar pregunta">
          <ArrowUp aria-hidden className="size-5" />
        </button>
      )}
    </form>
  );
}
