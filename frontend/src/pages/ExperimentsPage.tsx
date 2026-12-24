import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AlertTriangle, GitCompare } from "lucide-react";
import { toast } from "sonner";
import {
  Badge,
  Button,
  CopyId,
  EmptyState,
  Input,
  Label,
  MockJudgeBanner,
  PageHeader,
  Panel,
  Select,
} from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { formatAbsoluteTime, formatRelativeTime, formatScore } from "@/lib/utils";

export function ExperimentsPage() {
  const qc = useQueryClient();
  const [projectId, setProjectId] = useState("");
  const [baselineId, setBaselineId] = useState("");
  const [candidateId, setCandidateId] = useState("");
  const [name, setName] = useState("candidate-vs-baseline");
  const [tolerance, setTolerance] = useState("0.02");

  const projectsQ = useQuery({
    queryKey: ["projects"],
    queryFn: () => api.listProjects(100, 0),
  });
  const activeProjectId = projectId || projectsQ.data?.items[0]?.id || "";

  const runsQ = useQuery({
    queryKey: ["runs", activeProjectId],
    queryFn: () => api.listRuns(activeProjectId, 100, 0),
    enabled: Boolean(activeProjectId),
  });
  const completedRuns = (runsQ.data?.items || []).filter((r) => r.status === "completed");

  const experimentsQ = useQuery({
    queryKey: ["experiments", activeProjectId],
    queryFn: () => api.listExperiments(activeProjectId),
    enabled: Boolean(activeProjectId),
  });
  const alertsQ = useQuery({
    queryKey: ["alerts", activeProjectId],
    queryFn: () => api.listAlerts(activeProjectId),
    enabled: Boolean(activeProjectId),
  });

  const compareMut = useMutation({
    mutationFn: () =>
      api.compareRuns({
        project_id: activeProjectId,
        baseline_run_id: baselineId,
        candidate_run_id: candidateId,
        name: name.trim() || "comparison",
        tolerance: Number(tolerance) || 0.02,
        create_alerts_on_regression: true,
      }),
    onSuccess: (exp) => {
      qc.invalidateQueries({ queryKey: ["experiments", activeProjectId] });
      qc.invalidateQueries({ queryKey: ["alerts", activeProjectId] });
      if (exp.passed) toast.success("No regression detected");
      else toast.warning("Regression detected — alert created");
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.message : "Comparison failed"),
  });

  const experiments = experimentsQ.data || [];
  const alerts = alertsQ.data || [];
  const latestExp = experiments[0];
  const deltaEntries = Object.values(latestExp?.comparison?.metric_deltas || {});
  const chartData = deltaEntries.map((d) => ({
    metric: d.metric,
    baseline: d.baseline_mean ?? 0,
    candidate: d.candidate_mean ?? 0,
  }));

  return (
    <div className="space-y-5">
      <PageHeader
        title="Experiments & regressions"
        subtitle="Compare completed runs using evalforge_engine.compare_runs and track regression alerts."
        actions={
          <Select
            className="w-52"
            value={activeProjectId}
            onChange={(e) => {
              setProjectId(e.target.value);
              setBaselineId("");
              setCandidateId("");
            }}
          >
            {(projectsQ.data?.items || []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </Select>
        }
      />

      {/* Compare form */}
      <Panel className="p-4">
        <h2 className="mb-3 text-xs font-medium uppercase tracking-wide text-zinc-400">
          Compare baseline vs candidate
        </h2>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!baselineId || !candidateId) return;
            compareMut.mutate();
          }}
          className="grid gap-3 md:grid-cols-12"
        >
          <div className="md:col-span-3">
            <Label>Baseline run</Label>
            <Select value={baselineId} onChange={(e) => setBaselineId(e.target.value)} required>
              <option value="">Select baseline…</option>
              {completedRuns.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name} ({r.judge_type}, {formatScore(r.overall_score, 2)})
                </option>
              ))}
            </Select>
          </div>
          <div className="md:col-span-3">
            <Label>Candidate run</Label>
            <Select value={candidateId} onChange={(e) => setCandidateId(e.target.value)} required>
              <option value="">Select candidate…</option>
              {completedRuns.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name} ({r.judge_type}, {formatScore(r.overall_score, 2)})
                </option>
              ))}
            </Select>
          </div>
          <div className="md:col-span-2">
            <Label>Name</Label>
            <Input value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="md:col-span-2">
            <Label>Tolerance</Label>
            <Input
              type="number"
              step="0.01"
              min="0"
              max="1"
              value={tolerance}
              onChange={(e) => setTolerance(e.target.value)}
            />
          </div>
          <div className="flex items-end md:col-span-2">
            <Button
              type="submit"
              variant="primary"
              className="w-full"
              disabled={!baselineId || !candidateId || compareMut.isPending}
            >
              <GitCompare className="h-3.5 w-3.5" />
              Compare
            </Button>
          </div>
        </form>
      </Panel>

      {/* Latest comparison chart & delta table */}
      {latestExp && (
        <div className="space-y-4">
          {latestExp.judge_warning && (
            <MockJudgeBanner judgeType="mock" warning={latestExp.judge_warning} />
          )}

          <div className="grid gap-5 lg:grid-cols-2">
            <Panel className="p-4">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-xs font-medium uppercase tracking-wide text-zinc-400">
                  {latestExp.name}
                </h2>
                <Badge tone={latestExp.passed ? "pass" : "fail"}>
                  {latestExp.passed ? "passed" : "regression"}
                </Badge>
              </div>
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData}>
                    <CartesianGrid stroke="#27272a" strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="metric" stroke="#71717a" fontSize={11} tickLine={false} interval={0} />
                    <YAxis domain={[0, 1]} stroke="#71717a" fontSize={11} tickLine={false} />
                    <Tooltip
                      cursor={{ fill: "rgba(255,255,255,0.04)" }}
                      contentStyle={{
                        backgroundColor: "#0f0f12",
                        borderColor: "#27272a",
                        fontSize: 12,
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Bar dataKey="baseline" fill="#52525b" name="Baseline" radius={[2, 2, 0, 0]} />
                    <Bar dataKey="candidate" fill="#e4e4e7" name="Candidate" radius={[2, 2, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Panel>

            <Panel className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-zinc-800 text-[11px] uppercase tracking-wide text-zinc-500">
                    <th className="px-3 py-2 font-medium">Metric</th>
                    <th className="px-3 py-2 text-right font-medium">Baseline</th>
                    <th className="px-3 py-2 text-right font-medium">Candidate</th>
                    <th className="px-3 py-2 text-right font-medium">Delta</th>
                    <th className="px-3 py-2 font-medium">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-800/60">
                  {deltaEntries.map((d) => (
                    <tr key={d.metric}>
                      <td className="px-3 py-2 font-mono text-zinc-200">{d.metric}</td>
                      <td className="px-3 py-2 text-right font-mono tabular-nums text-zinc-400">
                        {formatScore(d.baseline_mean)}
                      </td>
                      <td className="px-3 py-2 text-right font-mono tabular-nums text-zinc-100">
                        {formatScore(d.candidate_mean)}
                      </td>
                      <td
                        className={`px-3 py-2 text-right font-mono tabular-nums ${
                          d.regressed
                            ? "text-rose-400"
                            : d.delta && d.delta > 0
                            ? "text-emerald-400"
                            : "text-zinc-400"
                        }`}
                      >
                        {d.delta === null ? "—" : `${d.delta >= 0 ? "+" : ""}${d.delta.toFixed(4)}`}
                      </td>
                      <td className="px-3 py-2">
                        <Badge tone={d.regressed ? "fail" : "pass"}>
                          {d.regressed ? "regressed" : "ok"}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
          </div>
        </div>
      )}

      {/* Regression alerts */}
      <div>
        <h2 className="mb-2 text-xs font-medium uppercase tracking-wide text-zinc-400">
          Regression alerts ({alerts.length})
        </h2>
        {alerts.length === 0 ? (
          <EmptyState
            title="No regression alerts"
            description="When a candidate run drops below the baseline beyond tolerance, an alert is created here."
          />
        ) : (
          <Panel className="divide-y divide-zinc-800/60">
            {alerts.map((a) => (
              <div key={a.id} className="flex flex-wrap items-start justify-between gap-3 p-3 text-xs">
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <AlertTriangle className="h-3.5 w-3.5 text-rose-400" />
                    <Badge tone={a.severity === "critical" ? "fail" : "warn"}>{a.severity}</Badge>
                    <span className="font-medium text-zinc-100">{a.alert_type}</span>
                    <span
                      className="text-[11px] text-zinc-500"
                      title={formatAbsoluteTime(a.created_at)}
                    >
                      {formatRelativeTime(a.created_at)}
                    </span>
                  </div>
                  <div className="text-zinc-300">{a.message}</div>
                  <div className="flex flex-wrap items-center gap-2 text-[11px] text-zinc-500">
                    {a.run_id && (
                      <Link
                        to={`/evaluations/${a.run_id}`}
                        className="text-zinc-300 underline underline-offset-2 hover:text-white"
                      >
                        Inspect candidate run
                      </Link>
                    )}
                    <CopyId value={a.id} />
                  </div>
                </div>
              </div>
            ))}
          </Panel>
        )}
      </div>
    </div>
  );
}
