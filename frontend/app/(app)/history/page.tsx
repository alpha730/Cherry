import { History } from "lucide-react";
import { EmptyState, PageHeader } from "@/components/empty-state";

export default function HistoryPage() {
  return (
    <>
      <PageHeader title="History" subtitle="How each product's Cherry Score changes over time." />
      <EmptyState icon={History} title="No history yet"
                  body="Once a product has been audited more than once, its score history appears here." />
    </>
  );
}
