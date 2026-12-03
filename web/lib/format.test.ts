import { describe, expect, it } from "vitest";

import { citationNumber, linkCitations } from "./citations";
import { formatBytes, formatCell, formatUsd } from "./format";
import { photoForManual, photoForType } from "./labels";

describe("linkCitations", () => {
  it("convierte solo las marcas con cita conocida", () => {
    expect(linkCitations("Falla [1] y [2][3].", new Set([1, 3]))).toBe(
      "Falla [\\[1\\]](#cita-1) y [2][\\[3\\]](#cita-3).",
    );
  });

  it("no toca código ni enlaces", () => {
    expect(linkCitations("`a[1]` y [1](http://x)", new Set([1]))).toBe("`a[1]` y [1](http://x)");
  });

  it("lee el número del enlace", () => {
    expect(citationNumber("#cita-12")).toBe(12);
    expect(citationNumber("https://x")).toBeNull();
  });
});

describe("formatos es-MX", () => {
  it("costo en dólares con decimales suficientes", () => {
    expect(formatUsd(0.005742)).toBe("$0.005742 USD");
    expect(formatUsd(0.0016)).toBe("$0.0016 USD");
  });

  it("bytes y celdas", () => {
    expect(formatBytes(2048)).toBe("2 KB");
    expect(formatCell(null)).toBe("—");
    expect(formatCell(1234.5)).toBe("1,234.5");
  });
});

describe("fotos", () => {
  it("por tipo de equipo y por manual", () => {
    expect(photoForType("Torre de enfriamiento").src).toContain("chiller");
    expect(photoForType("Molino").src).toContain("banda");
    expect(photoForManual(null, "halverd-hx-90-extruder-manual.pdf").src).toContain("extrusora");
    expect(photoForManual(null, "otro.pdf").src).toContain("panel-control");
  });
});
