import React from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Play, Upload } from "lucide-react";
import {
  Badge,
  Button,
  CopyId,
  EmptyState,
  PageHeader,
  Panel,
  Skeleton,
  StatusBadge,
} from "@/components/ui";
import { api } from "@/lib/api";
import { formatAbsoluteTime, formatPct, formatRelativeTime, formatScore } from "@/lib/utils";

export function ProjectDetailPage() {
  const { projectId } = useParams<{ projectId: string }>();

  const projectQ = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => api.getProject(projectId!),
    enabled: Boolean(projectId),
  });
  const datasetsQ = useQuery({
    queryKey: ["datasets", projectId],
    queryFn: () => api.listDatasets(projectId, 100, 0),
    enabled: Boolean(projectId),
  });
  const runsQ = useQuery({
    queryKey: ["runs", projectId],
    queryFn: () => api.listRuns(projectId, 100, 0),
    enabled: Boolean(projectId),
  });
  const alertsQ = useQuery({
    queryKey: ["alerts", projectId],
    queryFn: () => api.listAlerts(projectId),
    enabled: Boolean(projectId),
  });

  if (projectQ.isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-48 w-full" />
      </div>
    );
  }
  if (projectQ.isError || !projectQ.data) {
    return (
      <div className="rounded-md border border-rose-900/60 bg-rose-950/30 p-4 text-xs text-rose-300">
        Project not found or inaccessible.
      </div>
    );
  }

  const project = projectQ.data;
  const datasets = datasetsQ.data?.items || [];
  const runs = runsQ.data?.items || [];
  const alerts = alertsQ.data || [];

  const trendData = [...runs]
    .reverse()
    .filter((r) => r.overall_score !== null && r.status === "completed")
    .map((r) => ({
      name: r.name || r.id.slice(0, 6),
      overall: r.overall_score,
      passRate: r.pass_rate ?? 0,
      judge: r.judge_type,
    }));

  return (
    <div>
      <PageHeader
        title={project.name}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <span>{project.description || "No description"}</span>
            <CopyId value={project.id} />
          </span>
        }
        actions={
          <>
            <Link to={`/datasets?project=${project.id}`}>
              <Button variant="secondary">
                <Upload className="h-3.5 w-3.5" />
                Upload dataset
              </Button>
            </Link>
            <Link to={`/evaluations/new?project=${project.id}`}>
              <Button variant="primary">
                <Play className="h-3.5 w-3.5" />
                New evaluation
              </Button>
            </Link>
          </>
        }
      />

      {/* Summary strip */}
      <div className="mb-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Panel className="px-3.5 py-2.5">
          <div className="text-[11px] uppercase tracking-wide text-zinc-500">Datasets</div>
          <div className="mt-1 text-xl font-semibold tabular-nums">{datasets.length}</div>
        </Panel>
        <Panel className="px-3.5 py-2.5">
          <div className="text-[11px] uppercase tracking-wide text-zinc-500">Runs</div>
          <div className="mt-1 text-xl font-semibold tabular-nums">{runs.length}</div>
        </Panel>
        <Panel className="px-3.5 py-2.5">
          <div className="text-[11px] uppercase tracking-wide text-zinc-500">Latest score</div>
          <div className="mt-1 text-xl font-semibold tabular-nums">
            {formatScore(runs[0]?.overall_score)}
          </div>
        </Panel>
        <Panel className="px-3.5 py-2.5">
          <div className="text-[11px] uppercase tracking-wide text-zinc-500">Regression alerts</div>
          <div className="mt-1 text-xl font-semibold tabular-nums">{alerts.length}</div>
        </Panel>
      </div>

      {/* Quality trend */}
      {trendData.length > 0 && (
        <Panel className="mb-5 p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-xs font-medium uppercase tracking-wide text-zinc-400">
              Quality trend (overall score)
            </h2>
            <span className="text-[11px] text-zinc-500">
              Completed runs only — verify judge type per run
            </span>
          </div>
          <div className="h-52 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={trendData}>
                <CartesianGrid stroke="#27272a" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" stroke="#71717a" fontSize={11} tickLine={false} />
                <YAxis domain={[0, 1]} stroke="#71717a" fontSize={11} tickLine={false} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0f0f12",
                    borderColor: "#27272a",
                    fontSize: 12,
                  }}
                />
                <Line
                  type="monotone"
                  dataKey="overall"
                  stroke="#e4e4e7"
                  strokeWidth={2}
                  dot={{ r: 3, fill: "#e4e4e7" }}
                  name="Overall score"
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Panel>
      )}

      <div className="grid gap-5 lg:grid-cols-3">
        {/* Runs table */}
        <div className="lg:col-span-2">
          <h2 className="mb-2 text-xs font-medium uppercase tracking-wide text-zinc-400">
            Evaluation runs
          </h2>
          {runs.length === 0 ? (
            <EmptyState
              title="No evaluation runs yet"
              description="Upload a dataset and launch an evaluation to compare quality across targets and prompts."
              action={
                <Link to={`/evaluations/new?project=${project.id}`}>
                  <Button variant="primary">New evaluation</Button>
                </Link>
              }
            />
          ) : (
            <Panel className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-zinc-800 text-[11px] uppercase tracking-wide text-zinc-500">
                    <th className="px-3 py-2 font-medium">Run</th>
                    <th className="px-3 py-2 font-medium">Status</th>
                    <th className="px-3 py-2 font-medium">Judge</th>
                    <th className="px-3 py-2 text-right font-medium">Score</th>
                    <th className="px-3 py-2 text-right font-medium">Pass rate</th>
                    <th className="px-3 py-2 text-right font-medium">When</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-800/60">
                  {runs.map((r) => (
                    <tr key={r.id} className="hover:bg-zinc-900/50">
                      <td className="px-3 py-2">
                        <Link
                          to={`/evaluations/${r.id}`}
                          className="font-medium text-zinc-100 hover:underline"
                        >
                          {r.name}
                        </Link>
                        {r.is_baseline && (
                          <Badge tone="neutral" className="ml-1.5">
                            baseline
                          </Badge>
                        )}
                      </td>
                      <td className="px-3 py-2">
                        <StatusBadge status={r.status} />
                      </td>
                      <td className="px-3 py-2">
                        <Badge tone={r.judge_type === "mock" ? "warn" : "neutral"}>
                          {r.judge_type}
                        </Badge>
                      </td>
                      <td className="px-3 py-2 text-right tabular-nums">
                        {formatScore(r.overall_score)}
                      </td>
                      <td className="px-3 py-2 text-right tabular-nums">
                        {formatPct(r.pass_rate)}
                      </td>
                      <td
                        className="px-3 py-2 text-right tabular-nums text-zinc-500"
                        title={formatAbsoluteTime(r.created_at)}
                      >
                        {formatRelativeTime(r.created_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
          )}
        </div>

        {/* Datasets sidebar */}
        <div>
          <h2 className="mb-2 text-xs font-medium uppercase tracking-wide text-zinc-400">
            Datasets
          </h2>
          {datasets.length === 0 ? (
            <EmptyState
              title="No datasets"
              description="Upload CSV, JSON, or JSONL test cases."
            />
          ) : (
            <Panel className="divide-y divide-zinc-800/60">
              {datasets.map((d) => (
                <div key={d.id} className="flex items-center justify-between px-3 py-2.5 text-xs">
                  <div className="min-w-0">
                    <Link
                      to={`/datasets?project=${project.id}&dataset=${d.id}`}
                      className="block truncate font-medium text-zinc-200 hover:underline"
                    >
                      {d.name}
                    </Link>
                    <div className="text-[11px] text-zinc-500">v{d.latest_version_number}</div>
                  </div>
                  <CopyId value={d.id} />
                </div>
              ))}
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}
