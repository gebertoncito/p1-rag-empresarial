import DocumentsView from "./documents-view";

// Ver app/(app)/chat/page.tsx: el guard de sesión vive en el layout cliente, por
// lo que la ruta se excluye de la validación de navegación instantánea.
export const instant = false;

export default function Page() {
  return <DocumentsView />;
}
