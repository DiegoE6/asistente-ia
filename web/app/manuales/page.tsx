import type { Metadata } from "next";

import { ManualsPage } from "@/components/manuals/manuals-page";

export const metadata: Metadata = { title: "Manuales" };

export default function Page() {
  return <ManualsPage />;
}
