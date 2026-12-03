import Image from "next/image";

import type { Photo } from "@/lib/labels";

interface DuotoneProps {
  photo: Photo;
  /** Tamaño que ocupa en pantalla, para que next/image elija el ancho de la imagen. */
  sizes: string;
  className?: string;
  priority?: boolean;
  /** Decorativa: el texto de al lado ya dice lo mismo. */
  decorative?: boolean;
}

/** Foto en duotono cian/grafito. El contenedor fija el tamaño (aspect-ratio o alto) y la imagen lo
 *  llena, así el espacio queda reservado antes de que cargue y no salta el contenido. */
export function DuotonePhoto({ photo, sizes, className = "", priority, decorative }: DuotoneProps) {
  return (
    <div className={`duotone ${className}`}>
      <Image
        src={photo.src}
        alt={decorative ? "" : photo.alt}
        fill
        sizes={sizes}
        priority={priority}
        className="object-cover"
        style={photo.focus ? { objectPosition: photo.focus } : undefined}
      />
    </div>
  );
}
