import React, { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Search, Upload, X } from "lucide-react";
import { toast } from "sonner";
import {
  Badge,
  Button,
  CopyId,
  EmptyState,
  Input,
  Label,
  PageHeader,
  Panel,
  Select,
  Skeleton,
} from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import type { RowError, TestCase } from "@/lib/types";
import { formatAbsoluteTime, formatRelativeTime } from "@/lib/utils";

export function DatasetsPage() {
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const projectParam = params.get("project") || "";
  const datasetParam = params.get("dataset") || "";

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [uploadName, setUploadName] = useState("");
  const [uploadDesc, setUploadDesc] = useState("");
  const [isDraft, setIsDraft] = useState(false);
  const [lastErrors, setLastErrors] = useState<RowError[]>([]);
  const [lastSummary, setLastSummary] = useState<{ accepted: number; rejected: number } | null>(null);

  const [selectedVersionId, setSelectedVersionId] = useState<string>("");
  const [search, setSearch] = useState("");
  const [activeCase, setActiveCase] = useState<TestCase | null>(null);

  const projectsQ = useQuery({
    queryKey: ["projects"],
    queryFn: () => api.listProjects(100, 0),
  });
  const activeProjectId = projectParam || projectsQ.data?.items[0]?.id || "";

  const datasetsQ = useQuery({
    queryKey: ["datasets", activeProjectId],
    queryFn: () => api.listDatasets(activeProjectId || undefined, 100, 0),
  });
  const datasets = datasetsQ.data?.items || [];
  const activeDatasetId = datasetParam || datasets[0]?.id || "";

  const versionsQ = useQuery({
    queryKey: ["dataset-versions", activeDatasetId],
    queryFn: () => api.listDatasetVersions(activeDatasetId),
    enabled: Boolean(activeDatasetId),
  });
  const versions = versionsQ.data || [];
  const currentVersionId =
    selectedVersionId && versions.some((v) => v.id === selectedVersionId)
      ? selectedVersionId
      : versions[0]?.id || "";
  const currentVersion = versions.find((v) => v.id === currentVersionId);

  const casesQ = useQuery({
    queryKey: ["test-cases", currentVersionId],
    queryFn: () => api.listTestCases(currentVersionId, 500, 0),
    enabled: Boolean(currentVersionId),
  });

  const filteredCases = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = casesQ.data?.items || [];
    if (!q) return list;
    return list.filter(
      (c) =>
        c.external_id.toLowerCase().includes(q) ||
        c.question.toLowerCase().includes(q) ||
        (c.reference || "").toLowerCase().includes(q)
    );
  }, [casesQ.data, search]);

  const uploadMut = useMutation({
    mutationFn: async () => {
      if (!selectedFile) throw new Error("Choose a CSV, JSON, or JSONL file first");
      if (!activeProjectId) throw new Error("Create or select a project first");
      const fd = new FormData();
      fd.append("project_id", activeProjectId);
      fd.append("name", uploadName.trim() || selectedFile.name.replace(/\.(jsonl|json|csv)$/i, ""));
      fd.append("description", uploadDesc.trim());
      fd.append("is_draft", String(isDraft));
      fd.append("file", selectedFile);
      return api.uploadDataset(fd);
    },
    onSuccess: (res) => {
      setLastErrors(res.errors || []);
      setLastSummary({ accepted: res.accepted_rows, rejected: res.rejected_rows });
      qc.invalidateQueries({ queryKey: ["datasets"] });
      qc.invalidateQueries({ queryKey: ["dataset-versions"] });
      setParams({ project: activeProjectId, dataset: res.dataset.id });
      setSelectedVersionId(res.version.id);
      setSelectedFile(null);
      setUploadName("");
      setUploadDesc("");
      if (res.rejected_rows > 0) {
        toast.warning(`Uploaded ${res.accepted_rows} valid rows; ${res.rejected_rows} rows rejected`);
      } else {
        toast.success(`Uploaded ${res.accepted_rows} test cases (v${res.version.version_number})`);
      }
    },
    onError: (err) => {
      toast.error(err instanceof ApiError ? err.message : (err as Error).message);
    },
  });

  const shownErrors =
    lastErrors.length > 0 ? lastErrors : currentVersion?.validation_errors || [];

  return (
    <div>
      <PageHeader
        title="Datasets"
        subtitle="Immutable versioned test sets validated by evalforge_engine.load_dataset."
      />

      {/* Upload panel */}
      <Panel className="mb-5 p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xs font-medium uppercase tracking-wide text-zinc-400">
            Upload dataset (CSV, JSON, or JSONL)
          </h2>
          <div className="flex items-center gap-2">
            <Label htmlFor="ds-proj" className="mb-0">
              Project
            </Label>
            <Select
              id="ds-proj"
              className="w-48"
              value={activeProjectId}
              onChange={(e) => {
                setParams({ project: e.target.value });
                setSelectedVersionId("");
              }}
            >
              {(projectsQ.data?.items || []).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </Select>
          </div>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            uploadMut.mutate();
          }}
          className="grid gap-3 md:grid-cols-12"
        >
          <div className="md:col-span-5">
            <label
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                const f = e.dataTransfer.files?.[0];
                if (f) setSelectedFile(f);
              }}
              className={`flex h-20 cursor-pointer flex-col items-center justify-center rounded-md border border-dashed px-3 text-center text-xs transition-colors ${
                dragActive
                  ? "border-zinc-400 bg-zinc-800/40"
                  : "border-zinc-700 bg-zinc-950 hover:border-zinc-500"
              }`}
            >
              <Upload className="mb-1 h-4 w-4 text-zinc-400" />
              <span className="text-zinc-300">
                {selectedFile ? selectedFile.name : "Drop CSV / JSON / JSONL or click to browse"}
              </span>
              <input
                type="file"
                accept=".csv,.json,.jsonl"
                className="hidden"
                onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
              />
            </label>
          </div>

          <div className="space-y-2 md:col-span-4">
            <Input
              placeholder="Dataset name (optional)"
              value={uploadName}
              onChange={(e) => setUploadName(e.target.value)}
            />
            <Input
              placeholder="Description (optional)"
              value={uploadDesc}
              onChange={(e) => setUploadDesc(e.target.value)}
            />
          </div>

          <div className="flex flex-col justify-between gap-2 md:col-span-3">
            <label className="flex items-center gap-2 text-xs text-zinc-400">
              <input
                type="checkbox"
                checked={isDraft}
                onChange={(e) => setIsDraft(e.target.checked)}
                className="rounded border-zinc-700 bg-zinc-950"
              />
              Create as editable draft
            </label>
            <Button
              type="submit"
              variant="primary"
              disabled={!selectedFile || !activeProjectId || uploadMut.isPending}
              className="w-full"
            >
              {uploadMut.isPending ? "Validating & uploading…" : "Upload version"}
            </Button>
          </div>
        </form>

        {/* Per-row validation summary & errors */}
        {(lastSummary || shownErrors.length > 0) && (
          <div className="mt-4 rounded-md border border-amber-900/60 bg-amber-950/20 p-3 text-xs">
            <div className="flex items-center gap-2 font-medium text-amber-300">
              <AlertCircle className="h-3.5 w-3.5" />
              {lastSummary
                ? `Accepted ${lastSummary.accepted} rows, rejected ${lastSummary.rejected} rows`
                : `Validation errors in v${currentVersion?.version_number}: ${shownErrors.length} rejected rows`}
            </div>
            {shownErrors.length > 0 && (
              <div className="mt-2 max-h-40 overflow-y-auto rounded border border-zinc-800 bg-zinc-950 font-mono text-[11px]">
                <table className="w-full text-left">
                  <thead className="border-b border-zinc-800 text-zinc-500">
                    <tr>
                      <th className="px-2.5 py-1">Row</th>
                      <th className="px-2.5 py-1">Reason</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-zinc-800/60">
                    {shownErrors.map((err, i) => (
                      <tr key={i}>
                        <td className="px-2.5 py-1 tabular-nums text-amber-300">
                          {err.row_number}
                        </td>
                        <td className="px-2.5 py-1 text-zinc-300">{err.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </Panel>

      {/* Browser */}
      {datasetsQ.isLoading ? (
        <Skeleton className="h-48 w-full" />
      ) : datasets.length === 0 ? (
        <EmptyState
          title="No datasets in this project"
          description="Upload a CSV, JSON, or JSONL file above to create version 1."
        />
      ) : (
        <div className="grid gap-5 lg:grid-cols-4">
          {/* Dataset & version list */}
          <div className="space-y-4">
            <Panel className="divide-y divide-zinc-800/60">
              <div className="px-3 py-2 text-[11px] font-medium uppercase tracking-wide text-zinc-500">
                Datasets
              </div>
              {datasets.map((d) => (
                <button
                  key={d.id}
                  onClick={() => {
                    setParams({ project: activeProjectId, dataset: d.id });
                    setSelectedVersionId("");
                    setLastErrors([]);
                    setLastSummary(null);
                  }}
                  className={`flex w-full items-center justify-between px-3 py-2 text-left text-xs ${
                    d.id === activeDatasetId ? "bg-zinc-800/70 text-zinc-100" : "text-zinc-400 hover:bg-zinc-900"
                  }`}
                >
                  <span className="truncate font-medium">{d.name}</span>
                  <span className="font-mono text-[11px] text-zinc-500">v{d.latest_version_number}</span>
                </button>
              ))}
            </Panel>

            <Panel className="divide-y divide-zinc-800/60">
              <div className="px-3 py-2 text-[11px] font-medium uppercase tracking-wide text-zinc-500">
                Versions
              </div>
              {versions.map((v) => (
                <button
                  key={v.id}
                  onClick={() => {
                    setSelectedVersionId(v.id);
                    setLastErrors([]);
                    setLastSummary(null);
                  }}
                  className={`block w-full px-3 py-2 text-left text-xs ${
                    v.id === currentVersionId ? "bg-zinc-800/70 text-zinc-100" : "text-zinc-400 hover:bg-zinc-900"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-medium">v{v.version_number}</span>
                    <div className="flex items-center gap-1">
                      {v.is_draft && <Badge tone="warn">draft</Badge>}
                      <span className="tabular-nums text-[11px] text-zinc-500">{v.row_count} rows</span>
                    </div>
                  </div>
                  <div
                    className="mt-0.5 text-[11px] text-zinc-500"
                    title={formatAbsoluteTime(v.created_at)}
                  >
                    {formatRelativeTime(v.created_at)}
                  </div>
                </button>
              ))}
            </Panel>
          </div>

          {/* Test cases table */}
          <div className="lg:col-span-3">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <div className="relative w-full max-w-xs">
                <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-zinc-500" />
                <Input
                  placeholder="Search id, question, reference…"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  className="pl-8"
                />
              </div>
              {currentVersion && (
                <div className="flex items-center gap-2 text-[11px] text-zinc-500">
                  <span>hash:</span>
                  <CopyId value={currentVersion.version_hash} length={12} />
                  {currentVersion.raw_file_hash && (
                    <>
                      <span>file:</span>
                      <CopyId value={currentVersion.raw_file_hash} length={10} />
                    </>
                  )}
                </div>
              )}
            </div>

            {casesQ.isLoading ? (
              <Skeleton className="h-48 w-full" />
            ) : (
              <Panel className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-zinc-800 text-[11px] uppercase tracking-wide text-zinc-500">
                      <th className="px-3 py-2 font-medium">ID</th>
                      <th className="px-3 py-2 font-medium">Question</th>
                      <th className="px-3 py-2 font-medium">Sources</th>
                      <th className="px-3 py-2 font-medium">Reference</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-zinc-800/60">
                    {filteredCases.map((tc) => (
                      <tr
                        key={tc.id}
                        onClick={() => setActiveCase(tc)}
                        className="cursor-pointer hover:bg-zinc-900/60"
                      >
                        <td className="whitespace-nowrap px-3 py-2 font-mono text-zinc-300">{tc.external_id}</td>
                        <td className="max-w-md truncate px-3 py-2 text-zinc-100">{tc.question}</td>
                        <td className="max-w-[180px] truncate px-3 py-2 font-mono text-[11px] text-zinc-400">
                          {tc.expected_sources.join(", ") || "—"}
                        </td>
                        <td className="max-w-xs truncate px-3 py-2 text-zinc-400">
                          {tc.reference || "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {filteredCases.length === 0 && (
                  <div className="px-4 py-8 text-center text-xs text-zinc-500">
                    No matching test cases.
                  </div>
                )}
              </Panel>
            )}
          </div>
        </div>
      )}

      {/* Case detail drawer */}
      {activeCase && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Test case detail"
          className="fixed inset-0 z-50 flex justify-end bg-black/60"
          onClick={() => setActiveCase(null)}
        >
          <div
            className="h-full w-full max-w-lg overflow-y-auto border-l border-zinc-800 bg-[#0f0f12] p-5"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-4 flex items-center justify-between border-b border-zinc-800 pb-3">
              <div>
                <div className="font-mono text-xs text-zinc-400">{activeCase.external_id}</div>
                <div className="text-sm font-semibold text-zinc-100">Test case detail</div>
              </div>
              <button
                onClick={() => setActiveCase(null)}
                className="rounded p-1 text-zinc-400 hover:bg-zinc-800 hover:text-zinc-100"
                aria-label="Close drawer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="space-y-4 text-xs">
              <div>
                <Label>Question</Label>
                <div className="rounded border border-zinc-800 bg-zinc-950 p-2.5 text-zinc-100">
                  {activeCase.question}
                </div>
              </div>
              <div>
                <Label>Reference answer</Label>
                <div className="rounded border border-zinc-800 bg-zinc-950 p-2.5 text-zinc-300">
                  {activeCase.reference || "—"}
                </div>
              </div>
              <div>
                <Label>Expected sources</Label>
                <div className="rounded border border-zinc-800 bg-zinc-950 p-2.5 font-mono text-[11px] text-zinc-300">
                  {activeCase.expected_sources.length ? activeCase.expected_sources.join("\n") : "—"}
                </div>
              </div>
              <div>
                <Label>Context ({activeCase.context.length})</Label>
                <div className="space-y-2">
                  {activeCase.context.length === 0 ? (
                    <div className="text-zinc-500">No context attached</div>
                  ) : (
                    activeCase.context.map((c, idx) => (
                      <pre
                        key={idx}
                        className="whitespace-pre-wrap rounded border border-zinc-800 bg-zinc-950 p-2.5 font-mono text-[11px] text-zinc-300"
                      >
                        {c}
                      </pre>
                    ))
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
