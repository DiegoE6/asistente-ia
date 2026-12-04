import { describe, expect, it } from "vitest";

import { bandCenter, niceTicks, scaleY } from "./chart-scale";

describe("niceTicks", () => {
  it("redondea el tope a un paso limpio", () => {
    expect(niceTicks(0.0137)).toEqual([0, 0.005, 0.01, 0.015]);
    expect(niceTicks(9200)).toEqual([0, 2500, 5000, 7500, 10000]);
    expect(niceTicks(4)).toEqual([0, 1, 2, 3, 4]);
  });

  it("sin datos devuelve un eje mínimo", () => {
    expect(niceTicks(0)).toEqual([0, 1]);
  });
});

describe("posiciones", () => {
  it("centra cada banda y escala desde abajo", () => {
    expect(bandCenter(0, 4, 400)).toBe(50);
    expect(scaleY(5, 10, 200)).toBe(100);
    expect(scaleY(3, 0, 200)).toBe(200);
  });
});
