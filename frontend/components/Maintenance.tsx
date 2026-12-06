import { Wrench } from "lucide-react";
import type { Maintenance as Maint } from "@/lib/types";
import { maintenanceTone } from "@/lib/ui";
import { Badge, Card, CardHeader } from "./primitives";

export function Maintenance({ data }: { data: Maint | null }) {
  return (
    <Card className="flex h-full flex-col">
      <CardHeader
        title="Predictive maintenance"
        right={
          data ? (
            <div className="flex items-center gap-2">
              <Badge tone="neutral">Priority {data.priority}</Badge>
              <Badge tone={maintenanceTone(data.status)}>{data.status}</Badge>
            </div>
          ) : null
        }
      />
      {data ? (
        <ul className="flex flex-col gap-2.5 p-4">
          {data.actions.map((a, i) => (
            <li key={i} className="flex gap-2.5 text-[13px] leading-relaxed text-ink-2">
              <Wrench size={14} className="mt-[3px] shrink-0 text-ink-faint" aria-hidden />
              <span>{a}</span>
            </li>
          ))}
        </ul>
      ) : (
        <div className="m-4 h-32 animate-pulseDot rounded-[8px] bg-canvas" aria-hidden />
      )}
    </Card>
  );
}
