// Marcas de cita [n] dentro de la respuesta.

/** Convierte las marcas [n] con cita conocida en enlaces Markdown `#cita-n`, que el componente de
 *  Markdown dibuja como botones. Las marcas sin cita (todavía no llega el evento `citas`, o el
 *  número no existe) se quedan como texto. No toca bloques de código. */
export function linkCitations(markdown: string, known: Set<number>): string {
  if (known.size === 0) return markdown;
  return markdown
    .split(/(```[\s\S]*?```|`[^`\n]*`)/g)
    .map((part, i) => {
      if (i % 2 === 1) return part; // código: se deja igual
      return part.replace(/\[(\d{1,3})\](?!\()/g, (whole, n: string) =>
        known.has(Number(n)) ? `[\\[${n}\\]](#cita-${n})` : whole,
      );
    })
    .join("");
}

export function citationNumber(href: string | undefined): number | null {
  const match = href?.match(/^#cita-(\d+)$/);
  return match ? Number(match[1]) : null;
}
