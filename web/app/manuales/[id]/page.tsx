import { Suspense } from "react";

import { ManualViewer } from "@/components/manuals/manual-viewer";
import { Loading } from "@/components/ui/states";

// El visor lee el id y ?pagina= en el navegador; va en <Suspense> por Cache Components.
export default function Page() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-6xl px-3 py-6 sm:px-5">
          <Loading label="Cargando manual…" />
        </div>
      }
    >
      <ManualViewer />
    </Suspense>
  );
}
