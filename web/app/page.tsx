import { Suspense } from "react";

import { ChatPage } from "@/components/chat/chat-page";

// El chat lee ?c=<id> con useSearchParams. Con Cache Components ese componente va dentro de un
// <Suspense>: Next prerenderiza el resto de la página y el chat se dibuja en el navegador.
export default function Home() {
  return (
    <div className="flex h-[calc(100dvh-3.5rem)] min-h-0">
      <Suspense fallback={<p className="m-auto text-sm text-muted">Cargando chat…</p>}>
        <ChatPage />
      </Suspense>
    </div>
  );
}
