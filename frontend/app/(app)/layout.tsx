import { Suspense } from "react";
import { AppShell } from "@/components/app-shell";
import { Skeleton } from "@/components/ui/skeleton";

// The shell reads the pathname / route params (request-time data), so with Cache Components it
// must render inside a Suspense boundary.
export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<div className="flex min-h-screen items-center justify-center"><Skeleton className="h-6 w-40" /></div>}>
      <AppShell>{children}</AppShell>
    </Suspense>
  );
}
