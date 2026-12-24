import React from "react";
import { useQuery } from "@tanstack/react-query";
import { Badge, PageHeader, Panel, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";

export function MetricsPage() {
  const q = useQuery({
    queryKey: ["metrics"],
    queryFn: api.metrics,
  });

  const items = q.data?.items || [];

  return (
    <div>
      <PageHeader
        title="Metrics registry"
        subtitle="Live catalog served from evalforge_engine.registry — versions, thresholds, and input contracts."
      />

      {q.isLoading ? (
        <div className="space-y-2">
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
        </div>
      ) : q.isError ? (
        <div className="rounded-md border border-rose-900/60 bg-rose-950/30 p-4 text-xs text-rose-300">
          Failed to load metrics: {(q.error as Error).message}
        </div>
      ) : (
        <Panel className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-zinc-800 text-[11px] uppercase tracking-wide text-zinc-500">
                <th className="px-4 py-2.5 font-medium">Metric</th>
                <th className="px-4 py-2.5 font-medium">Version</th>
                <th className="px-4 py-2.5 font-medium">Type</th>
                <th className="px-4 py-2.5 font-medium">Default threshold</th>
                <th className="px-4 py-2.5 font-medium">Required inputs</th>
                <th className="px-4 py-2.5 font-medium">Definition</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-800/60">
              {items.map((m) => (
                <tr key={m.name} className="hover:bg-zinc-900/40">
                  <td className="px-4 py-2.5 font-mono font-medium text-zinc-100">{m.name}</td>
                  <td className="px-4 py-2.5 font-mono text-zinc-400">v{m.version}</td>
                  <td className="px-4 py-2.5">
                    <Badge tone={m.requires_judge ? "warn" : "neutral"}>
                      {m.requires_judge ? "judge" : "deterministic"}
                    </Badge>
                  </td>
                  <td className="px-4 py-2.5 font-mono tabular-nums text-zinc-300">
                    {m.higher_is_better ? ">=" : "<="} {m.default_threshold}
                  </td>
                  <td className="px-4 py-2.5 font-mono text-[11px] text-zinc-400">
                    {m.required_inputs.length ? m.required_inputs.join(", ") : "optional"}
                  </td>
                  <td className="max-w-md px-4 py-2.5 text-zinc-400">{m.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      )}
    </div>
  );
}
