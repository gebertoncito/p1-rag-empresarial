import ChatView from "./chat-view";

// El layout de `(app)` es un Client Component que muestra un spinner mientras
// restaura la sesión, así que este segmento no puede prerenderizarse. Marcarlo
// como `instant = false` lo excluye de la validación de navegación instantánea
// y de la del shell estático de Cache Components.
export const instant = false;

export default function Page() {
  return <ChatView />;
}
