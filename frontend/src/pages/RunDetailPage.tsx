import React, { useEffect, useMemo, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { BookmarkCheck, StopCircle, X } from "lucide-react";
import { toast } from "sonner";
import {
  Badge,
  Button,
  CopyId,
  EmptyState,
  Label,
  MockJudgeBanner,
  PageHeader,
  Panel,
  Select,
  Skeleton,
  StatusBadge,
} from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import type { FailureAnalysisItem, TestResult } from "@/lib/types";
import { useRunStream } from "@/lib/useRunStream";
import {
  formatAbsoluteTime,
  formatDurationSec,
  formatMs,
  formatPct,
  formatRelativeTime,
  formatScore,
} from "@/lib/utils";

const TERMINAL_STATES = new Set(["completed", "failed", "cancelled"]);

export function RunDetailPage() {
  const { runId } = useParams<{ runId: string }>();
  const qc = useQueryClient();

  const [statusFilter, setStatusFilter] = useState<"all" | "passed" | "failed">("all");
  const [metricFilter, setMetricFilter] = useState<string>("all");
  const [selectedCase, setSelectedCase] = useState<TestResult | null>(null);
  const [nowMs, setNowMs] = useState(Date.now());
  const closeDrawerBtnRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (!selectedCase) return;
    closeDrawerBtnRef.current?.focus();
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setSelectedCase(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [selectedCase]);

  const runQ = useQuery({
    queryKey: ["run", runId],
    queryFn: () => api.getRun(runId!),
    enabled: Boolean(runId),
    // Polling fallback alongside SSE reconnect
    refetchInterval: (query) => {
      const st = query.state.data?.status;
      return st && TERMINAL_STATES.has(st) ? false : 2000;
    },
  });

  const run = runQ.data;
  const isActive = Boolean(run && !TERMINAL_STATES.has(run.status));
  const { event: sseEvent, connected: sseConnected } = useRunStream(runId, isActive);

  useEffect(() => {
    if (!sseEvent) return;
    qc.invalidateQueries({ queryKey: ["run", runId] });
    qc.invalidateQueries({ queryKey: ["run-results", runId] });
    if (TERMINAL_STATES.has(sseEvent.status)) {
      qc.invalidateQueries({ queryKey: ["run-failures", runId] });
    }
  }, [sseEvent, qc, runId]);

  useEffect(() => {
    if (!isActive) return;
    const t = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(t);
  }, [isActive]);

  const resultsQ = useQuery({
    queryKey: ["run-results", runId],
    queryFn: () => api.getRunResults(runId!, 500, 0),
    enabled: Boolean(runId),
    refetchInterval: isActive ? 3000 : false,
  });

  const failuresQ = useQuery({
    queryKey: ["run-failures", runId],
    queryFn: () => api.getRunFailures(runId!),
    enabled: Boolean(runId),
  });

  const cancelMut = useMutation({
    mutationFn: () => api.cancelRun(runId!),
    onSuccess: () => {
      toast.info("Cancelling… will stop after current case");
      qc.invalidateQueries({ queryKey: ["run", runId] });
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.message : "Cancel failed"),
  });

  const baselineMut = useMutation({
    mutationFn: () => api.setBaseline(runId!),
    onSuccess: () => {
      toast.success("Marked as project baseline");
      qc.invalidateQueries({ queryKey: ["run", runId] });
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.message : "Failed to set baseline"),
  });

  const results = resultsQ.data?.items || [];
  const failuresByCase = useMemo(() => {
    const map = new Map<string, FailureAnalysisItem[]>();
    for (const f of failuresQ.data || []) {
      const list = map.get(f.case_external_id) || [];
      list.push(f);
      map.set(f.case_external_id, list);
    }
    return map;
  }, [failuresQ.data]);

  const metricNames = useMemo(
    () => Object.keys(run?.aggregates || {}),
    [run?.aggregates]
  );

  const filteredResults = useMemo(() => {
    return results.filter((tr) => {
      if (statusFilter === "passed" && !tr.overall_passed) return false;
      if (statusFilter === "failed" && tr.overall_passed) return false;
      if (metricFilter !== "all") {
        const m = tr.metrics.find((x) => x.metric === metricFilter);
        if (!m || m.passed || m.skipped) return false;
      }
      return true;
    });
  }, [results, statusFilter, metricFilter]);

  const latencyChartData = useMemo(
    () =>
      results
        .filter((r) => r.latency_ms !== null)
        .map((r) => ({ caseId: r.case_external_id, latency_ms: Math.round(r.latency_ms || 0) })),
    [results]
  );

  if (runQ.isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-72" />
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Skeleton className="h-20" />
          <Skeleton className="h-20" />
          <Skeleton className="h-20" />
          <Skeleton className="h-20" />
        </div>
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }
  if (runQ.isError || !run) {
    return (
      <div className="rounded-md border border-rose-900/60 bg-rose-950/30 p-4 text-xs text-rose-300">
        Failed to load evaluation run.
      </div>
    );
  }

  const completed = sseEvent?.completed_cases ?? run.completed_cases;
  const total = sseEvent?.total_cases ?? run.total_cases;
  const pct = total > 0 ? Math.min(100, Math.round((completed / total) * 100)) : 0;
  const startMs = run.started_at ? new Date(run.started_at).getTime() : new Date(run.created_at).getTime();
  const endMs = run.completed_at ? new Date(run.completed_at).getTime() : nowMs;
  const elapsedSec = Math.max(0, (endMs - startMs) / 1000);

  return (
    <div className="space-y-5">
      <PageHeader
        title={run.name}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <StatusBadge status={run.status} />
            <Badge tone={run.judge_type === "mock" ? "warn" : "neutral"}>
              {run.judge_type}:{run.judge_model}
            </Badge>
            {run.is_baseline && <Badge>baseline</Badge>}
            <span>run:</span>
            <CopyId value={run.id} />
            <span>hash:</span>
            <CopyId value={run.config_hash} length={10} />
            <span title={formatAbsoluteTime(run.created_at)}>
              {formatRelativeTime(run.created_at)}
            </span>
          </span>
        }
        actions={
          <>
            {isActive && (
              <Button
                variant="danger"
                onClick={() => cancelMut.mutate()}
                disabled={run.cancel_requested || cancelMut.isPending}
              >
                <StopCircle className="h-3.5 w-3.5" />
                {run.cancel_requested ? "Cancelling… will stop after current case" : "Cancel run"}
              </Button>
            )}
            {run.status === "completed" && !run.is_baseline && (
              <Button
                variant="secondary"
                onClick={() => baselineMut.mutate()}
                disabled={baselineMut.isPending}
              >
                <BookmarkCheck className="h-3.5 w-3.5" />
                Set baseline
              </Button>
            )}
          </>
        }
      />

      <MockJudgeBanner judgeType={run.judge_type} warning={run.warning} />

      {/* Progress strip when active or recently cancelled */}
      {(isActive || run.cancel_requested) && (
        <Panel className="p-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex items-center gap-2">
              <span className="font-medium text-zinc-200">
                {run.cancel_requested
                  ? "Cancelling… will stop after current case"
                  : `Evaluating ${completed} / ${total} cases (${pct}%)`}
              </span>
              <Badge tone={sseConnected ? "pass" : "neutral"}>
                {sseConnected ? "SSE live" : "polling fallback"}
              </Badge>
            </div>
            <span className="font-mono tabular-nums text-zinc-400">
              elapsed {formatDurationSec(elapsedSec)}
            </span>
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-zinc-800">
            <div
              className="h-full bg-zinc-200 transition-all duration-300"
              style={{ width: `${pct}%` }}
            />
          </div>
        </Panel>
      )}

      {run.error_message && (
        <div className="rounded-md border border-rose-900/70 bg-rose-950/30 p-3 text-xs text-rose-300">
          {run.error_message}
        </div>
      )}

      {/* Overall + Metric cards (null-safe) */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 lg:grid-cols-6">
        <Panel className="px-3.5 py-3">
          <div className="text-[11px] uppercase tracking-wide text-zinc-500">Overall</div>
          <div className="mt-1 text-2xl font-semibold tabular-nums text-zinc-100">
            {formatScore(run.overall_score)}
          </div>
          <div className="mt-0.5 text-[11px] text-zinc-500">
            {run.overall_score === null ? "Pending / N/A" : `pass ${formatPct(run.pass_rate)}`}
          </div>
        </Panel>

        <Panel className="px-3.5 py-3">
          <div className="text-[11px] uppercase tracking-wide text-zinc-500">Cases</div>
          <div className="mt-1 text-2xl font-semibold tabular-nums text-zinc-100">
            {completed}/{total}
          </div>
          <div className="mt-0.5 font-mono text-[11px] text-zinc-500">
            {formatDurationSec(elapsedSec)}
          </div>
        </Panel>

        {metricNames.map((name) => {
          const agg = run.aggregates[name];
          return (
            <Panel key={name} className="px-3.5 py-3">
              <div className="truncate font-mono text-[11px] text-zinc-400">{name}</div>
              <div className="mt-1 text-2xl font-semibold tabular-nums text-zinc-100">
                {formatScore(agg?.mean)}
              </div>
              <div className="mt-0.5 text-[11px] tabular-nums text-zinc-500">
                pass {formatPct(agg?.pass_rate)} · v{agg?.version}
              </div>
            </Panel>
          );
        })}
      </div>

      {/* Latency chart */}
      {latencyChartData.length > 0 && (
        <Panel className="p-4">
          <h2 className="mb-3 text-xs font-medium uppercase tracking-wide text-zinc-400">
            Per-case latency (ms)
          </h2>
          <div className="h-44 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={latencyChartData}>
                <CartesianGrid stroke="#27272a" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="caseId" stroke="#71717a" fontSize={11} tickLine={false} />
                <YAxis stroke="#71717a" fontSize={11} tickLine={false} />
                <Tooltip
                  cursor={{ fill: "rgba(255,255,255,0.04)" }}
                  contentStyle={{
                    backgroundColor: "#0f0f12",
                    borderColor: "#27272a",
                    fontSize: 12,
                  }}
                />
                <Bar dataKey="latency_ms" fill="#a1a1aa" radius={[2, 2, 0, 0]} name="Latency (ms)" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>
      )}

      {/* Per-case table */}
      <div>
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xs font-medium uppercase tracking-wide text-zinc-400">
            Case results ({filteredResults.length})
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            <Select
              className="w-32"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as "all" | "passed" | "failed")}
            >
              <option value="all">All statuses</option>
              <option value="passed">Passed</option>
              <option value="failed">Failed</option>
            </Select>
            <Select
              className="w-44"
              value={metricFilter}
              onChange={(e) => setMetricFilter(e.target.value)}
            >
              <option value="all">Failed metric: any</option>
              {metricNames.map((m) => (
                <option key={m} value={m}>
                  Failed: {m}
                </option>
              ))}
            </Select>
          </div>
        </div>

        {results.length === 0 ? (
          <EmptyState
            title="No case results yet"
            description="Results appear here incrementally as the worker completes each case."
          />
        ) : (
          <Panel className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-zinc-800 text-[11px] uppercase tracking-wide text-zinc-500">
                  <th className="px-3 py-2 font-medium">Case</th>
                  <th className="px-3 py-2 font-medium">Question</th>
                  <th className="px-3 py-2 font-medium">Verdict</th>
                  <th className="px-3 py-2 font-medium">Metrics</th>
                  <th className="px-3 py-2 text-right font-medium">Latency</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-800/60">
                {filteredResults.map((tr) => (
                  <tr
                    key={tr.id}
                    onClick={() => setSelectedCase(tr)}
                    className="cursor-pointer hover:bg-zinc-900/60"
                  >
                    <td className="whitespace-nowrap px-3 py-2 font-mono text-zinc-300">{tr.case_external_id}</td>
                    <td className="max-w-md truncate px-3 py-2 text-zinc-100">{tr.question}</td>
                    <td className="px-3 py-2">
                      <Badge tone={tr.overall_passed ? "pass" : "fail"}>
                        {tr.overall_passed ? "pass" : "fail"}
                      </Badge>
                    </td>
                    <td className="px-3 py-2">
                      <div className="flex flex-wrap gap-1">
                        {tr.metrics.map((m) => (
                          <Badge
                            key={m.metric}
                            tone={m.skipped ? "neutral" : m.passed ? "pass" : "fail"}
                          >
                            {m.metric}: {formatScore(m.score, 2)}
                          </Badge>
                        ))}
                      </div>
                    </td>
                    <td className="px-3 py-2 text-right font-mono tabular-nums text-zinc-400">
                      {formatMs(tr.latency_ms)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        )}
      </div>

      {/* Failure-analysis drawer (code-review style) */}
      {selectedCase && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-black/70"
          onClick={() => setSelectedCase(null)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label={`Failure analysis for ${selectedCase.case_external_id}`}
            className="h-full w-full max-w-2xl overflow-y-auto border-l border-zinc-800 bg-[#0f0f12] p-5"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-4 flex items-start justify-between border-b border-zinc-800 pb-3">
              <div>
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs text-zinc-400">
                    {selectedCase.case_external_id}
                  </span>
                  <Badge tone={selectedCase.overall_passed ? "pass" : "fail"}>
                    {selectedCase.overall_passed ? "pass" : "fail"}
                  </Badge>
                </div>
                <h3 className="mt-1 text-sm font-semibold text-zinc-100">
                  {selectedCase.question}
                </h3>
              </div>
              <button
                ref={closeDrawerBtnRef}
                onClick={() => setSelectedCase(null)}
                className="rounded p-1 text-zinc-400 hover:bg-zinc-800 hover:text-zinc-100"
                aria-label="Close drawer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="space-y-4 text-xs">
              <MockJudgeBanner judgeType={run.judge_type} warning={run.warning} />

              {selectedCase.target_error && (
                <div className="rounded border border-rose-900/70 bg-rose-950/30 p-3 font-mono text-[11px] text-rose-300">
                  target_error: {selectedCase.target_error}
                </div>
              )}

              {/* Diff-like expected vs actual */}
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <Label>Reference (expected)</Label>
                  <div className="rounded border border-emerald-900/50 bg-emerald-950/15 p-2.5 text-zinc-200">
                    {selectedCase.reference || "—"}
                  </div>
                </div>
                <div>
                  <Label>Target answer (actual)</Label>
                  <div className="rounded border border-zinc-800 bg-zinc-950 p-2.5 text-zinc-100">
                    {selectedCase.answer || "—"}
                  </div>
                </div>
              </div>

              {/* Suggestions from failure analysis */}
              {(failuresByCase.get(selectedCase.case_external_id) || []).length > 0 && (
                <div className="rounded border border-amber-900/50 bg-amber-950/20 p-3">
                  <Label className="text-amber-300">Suggested remediation</Label>
                  <ul className="list-inside list-disc space-y-1 text-amber-100/90">
                    {Array.from(
                      new Set(
                        (failuresByCase.get(selectedCase.case_external_id) || []).map(
                          (f) => f.suggestion
                        )
                      )
                    ).map((s, i) => (
                      <li key={i}>{s}</li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Claim-by-claim evidence */}
              <div className="space-y-3">
                <Label>Metrics & claim-by-claim evidence</Label>
                {selectedCase.metrics.map((m) => (
                  <div key={m.metric} className="rounded border border-zinc-800 bg-zinc-950 p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono font-medium text-zinc-100">
                        {m.metric} <span className="text-zinc-500">v{m.version}</span>
                      </span>
                      <div className="flex items-center gap-2">
                        <span className="font-mono tabular-nums text-zinc-300">
                          {formatScore(m.score)} / thr {m.threshold}
                        </span>
                        <Badge tone={m.skipped ? "neutral" : m.passed ? "pass" : "fail"}>
                          {m.skipped ? "skipped" : m.passed ? "pass" : "fail"}
                        </Badge>
                      </div>
                    </div>
                    <div className="mt-1 text-[11px] text-zinc-400">{m.explanation}</div>
                    {m.evidence.length > 0 && (
                      <div className="mt-2 divide-y divide-zinc-800/70 rounded border border-zinc-800 bg-[#0c0c0f] font-mono text-[11px]">
                        {m.evidence.map((ev, i) => (
                          <div key={i} className="space-y-0.5 p-2">
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-zinc-200">{ev.claim}</span>
                              <Badge
                                tone={
                                  ev.verdict === "supported" || ev.verdict === "matched" || ev.verdict === "pass" || ev.verdict === "relevant"
                                    ? "pass"
                                    : ev.verdict === "contradicted" || ev.verdict === "wrong" || ev.verdict === "miss" || ev.verdict === "fail"
                                    ? "fail"
                                    : "warn"
                                }
                              >
                                {ev.verdict}
                              </Badge>
                            </div>
                            {ev.detail && <div className="text-zinc-500">{ev.detail}</div>}
                            {ev.source && <div className="text-zinc-600">source: {ev.source}</div>}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>

              {/* Retrieved context */}
              <div>
                <Label>
                  Retrieved context ({(selectedCase.retrieved_context || selectedCase.context).length})
                </Label>
                <div className="space-y-2">
                  {(selectedCase.retrieved_context.length
                    ? selectedCase.retrieved_context
                    : selectedCase.context
                  ).map((c, i) => (
                    <pre
                      key={i}
                      className="whitespace-pre-wrap rounded border border-zinc-800 bg-zinc-950 p-2.5 font-mono text-[11px] text-zinc-300"
                    >
                      {c}
                    </pre>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
