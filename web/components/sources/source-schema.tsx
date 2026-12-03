"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";

import { ErrorNotice, Loading } from "@/components/ui/states";
import { formatCell, formatInt } from "@/lib/format";
import type { SourceSchema } from "@/lib/types";
import { useApi } from "@/lib/use-api";

export function SourceSchemaView() {
  const { id } = useParams<{ id: string }>();
  const schema = useApi<SourceSchema>(`/v1/fuentes/${id}/esquema`);

  return (
    <div className="mx-auto w-full max-w-6xl px-3 py-6 sm:px-5">
      <div className="mb-5 flex items-center gap-3">
        <Link href="/fuentes" className="btn btn-ghost size-9 min-h-0 p-0" aria-label="Volver a fuentes">
          <ArrowLeft aria-hidden className="size-4" />
        </Link>
        <div className="min-w-0">
          <h1 className="truncate text-xl font-semibold">{schema.data?.nombre ?? "Esquema"}</h1>
          <p className="text-sm text-text-2">Tablas, columnas y una muestra de filas, leídas en solo lectura.</p>
        </div>
      </div>
      {schema.loading && !schema.data && <Loading />}
      {schema.error && (
        <ErrorNotice title={schema.status === 404 ? "No existe esa base" : "No se pudo leer el esquema"} message={schema.error} onRetry={schema.reload} />
      )}
      <div className="space-y-5">
        {schema.data?.tablas.map((table) => {
          const columns = table.columnas.map((c) => c.nombre);
          return (
            <section key={table.nombre} className="panel overflow-hidden" aria-labelledby={`t-${table.nombre}`}>
              <header className="flex flex-wrap items-baseline gap-3 border-b border-line px-4 py-3">
                <h2 id={`t-${table.nombre}`} className="font-mono font-medium text-cyan">
                  {table.nombre}
                </h2>
                <span className="font-mono text-xs text-text-2">{formatInt(table.num_filas)} filas</span>
              </header>
              <div className="flex flex-wrap gap-1.5 px-4 py-3">
                {table.columnas.map((c) => (
                  <span key={c.nombre} className="plate font-mono">
                    {c.nombre}
                    <span className="text-muted">{c.tipo || "?"}</span>
                  </span>
                ))}
              </div>
              {table.muestra.length > 0 && (
                <div className="overflow-x-auto border-t border-line">
                  <table className="w-full border-collapse font-mono text-xs">
                    <caption className="sr-only">Muestra de {table.nombre}</caption>
                    <thead className="bg-raised">
                      <tr>
                        {columns.map((c) => (
                          <th key={c} scope="col" className="px-3 py-1.5 text-left font-medium text-text-2">
                            {c}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {table.muestra.map((row, i) => (
                        <tr key={i} className="border-t border-line">
                          {columns.map((c) => (
                            <td key={c} className="max-w-xs truncate px-3 py-1.5 whitespace-nowrap" title={formatCell(row[c])}>
                              {formatCell(row[c])}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          );
        })}
      </div>
    </div>
  );
}
