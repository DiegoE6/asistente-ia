import { Suspense } from "react";

import { SourceSchemaView } from "@/components/sources/source-schema";
import { Loading } from "@/components/ui/states";

export default function Page() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-6xl px-3 py-6 sm:px-5">
          <Loading label="Cargando esquema…" />
        </div>
      }
    >
      <SourceSchemaView />
    </Suspense>
  );
}
