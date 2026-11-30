import { redirect } from "next/navigation";

// Landing page is Phase 4. Until then the root goes straight into the app (auth guard decides).
export default function Home() {
  redirect("/products");
}
