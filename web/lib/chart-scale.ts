// Escalas de las gráficas SVG de Métricas (sin biblioteca): ticks redondos y posiciones.

/** Tope "redondo" del eje (1, 2, 2.5 o 5 por una potencia de 10) y sus ticks desde 0. */
export function niceTicks(max: number, count = 4): number[] {
  if (!(max > 0)) return [0, 1];
  const rough = max / count;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= rough) ?? 10 * power;
  const top = Math.ceil(max / step) * step;
  const ticks: number[] = [];
  for (let i = 0; i <= Math.round(top / step); i++) ticks.push(Number((i * step).toPrecision(12)));
  return ticks;
}

/** Posición x del centro de la banda `index` de `n` bandas en `width`. */
export function bandCenter(index: number, n: number, width: number): number {
  return ((index + 0.5) * width) / n;
}

/** Valor -> y (0 abajo). */
export function scaleY(value: number, top: number, height: number): number {
  return top > 0 ? height - (value / top) * height : height;
}
