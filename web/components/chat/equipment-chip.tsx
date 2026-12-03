"use client";

import { DuotonePhoto } from "@/components/ui/photo";
import { photoForType } from "@/lib/labels";
import { useEquipment } from "@/lib/use-equipment";

/** Chip del equipo del turno: miniatura de su tipo, código y línea/área. Si el código no existe en la
 *  base activa (o la base no tiene tabla de equipos), no se muestra. */
export function EquipmentChip({ sourceId, codes }: { sourceId: string | null; codes: string[] }) {
  const equipment = useEquipment(sourceId, codes);
  if (!equipment) return null;
  const place = [equipment.linea, equipment.area].filter((v, i, all) => v && all.indexOf(v) === i);

  return (
    <div className="trace-enter inline-flex max-w-full items-center gap-2.5 rounded-md border border-line bg-panel py-1 pr-3 pl-1">
      <DuotonePhoto photo={photoForType(equipment.tipo)} sizes="56px" className="h-9 w-14 shrink-0 rounded" decorative />
      <div className="min-w-0">
        <p className="flex items-baseline gap-2 leading-5">
          <span className="font-mono text-sm font-medium text-cyan">{equipment.codigo}</span>
          <span className="truncate text-sm text-text-2">{equipment.nombre ?? equipment.tipo}</span>
        </p>
        {place.length > 0 && (
          <p className="flex flex-wrap gap-1">
            {place.map((p) => (
              <span key={p} className="plate">
                {p}
              </span>
            ))}
          </p>
        )}
      </div>
    </div>
  );
}
