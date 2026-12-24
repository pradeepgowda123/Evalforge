import React, { useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { AlertTriangle, Play, Sparkles } from "lucide-react";
import { toast } from "sonner";
import {
  Badge,
  Button,
  Input,
  Label,
  MockJudgeBanner,
  PageHeader,
  Panel,
  Select,
  Textarea,
} from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { formatDurationSec } from "@/lib/utils";

const SECONDS_PER_JUDGE_METRIC: Record<string, number> = {
  mock: 0.05,
  ollama: 45,
  openai: 2.5,
  gemini: 2.5,
};

const SAMPLE_DEMO_OUTPUTS = [
  {
    case_id: "rag-01",
    answer: "RAG combines retrieval and generation. It always guarantees correct answers.",
    retrieved_sources: ["doc-rag-intro"],
    retrieved_context: ["RAG combines information retrieval with text generation."],
    latency_ms: 180,
    tokens: 95,
    cost_usd: 0.0002,
  },
  {
    case_id: "rag-02",
    answer: "Chunking splits large documents into smaller passages so embeddings capture focused semantics.",
    retrieved_sources: ["doc-chunking"],
    retrieved_context: [
      "Chunking splits large documents into smaller passages so embeddings capture focused semantics.",
    ],
    latency_ms: 150,
    tokens: 75,
    cost_usd: 0.0001,
  },
  {
    case_id: "rag-03",
    answer: "Cosine similarity measures the angle between two embedding vectors to rank semantic closeness.",
    retrieved_sources: ["doc-vectors"],
    retrieved_context: [
      "Cosine similarity measures the angle between two embedding vectors to rank semantic closeness.",
    ],
    latency_ms: 145,
    tokens: 80,
    cost_usd: 0.0002,
  },
  {
    case_id: "rag-04",
    answer: "Hybrid search combines dense vector similarity with sparse BM25 keyword matching.",
    retrieved_sources: ["doc-hybrid"],
    retrieved_context: [
      "Hybrid search combines dense vector similarity with sparse BM25 keyword matching.",
    ],
    latency_ms: 165,
    tokens: 88,
    cost_usd: 0.0002,
  },
  {
    case_id: "rag-05",
    answer: "The Transformer architecture was introduced in 2020 in Attention Is All You Need.",
    retrieved_sources: ["doc-transformer"],
    retrieved_context: [
      "The Transformer architecture was introduced in 2017 in the paper Attention Is All You Need.",
    ],
    latency_ms: 190,
    tokens: 92,
    cost_usd: 0.0002,
  },
];

export function NewEvaluationPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();

  const [projectId, setProjectId] = useState(params.get("project") || "");
  const [datasetId, setDatasetId] = useState("");
  const [versionId, setVersionId] = useState("");
  const [runName, setRunName] = useState("");

  const [targetType, setTargetType] = useState<"imported" | "llm" | "http">("imported");
  const [importedJson, setImportedJson] = useState("[]");
  const [endpointUrl, setEndpointUrl] = useState("http://localhost:8001/api/v1/chat");
  const [targetProvider, setTargetProvider] = useState("ollama");
  const [targetModel, setTargetModel] = useState("qwen2.5:3b");
  const [staticPayloadJson, setStaticPayloadJson] = useState("{}");
  const [fieldMappingJson, setFieldMappingJson] = useState(
    JSON.stringify(
      { answer: "answer", sources: "retrieved_sources", context: "retrieved_context" },
      null,
      2
    )
  );

  const [selectedMetrics, setSelectedMetrics] = useState<string[]>([
    "faithfulness",
    "answer_correctness",
    "answer_relevancy",
    "retrieval",
  ]);
  const [thresholds, setThresholds] = useState<Record<string, string>>({});

  const [judgeType, setJudgeType] = useState<"mock" | "ollama" | "openai" | "gemini">("mock");
  const [judgeModel, setJudgeModel] = useState("mock-deterministic-v1");
  const [judgeHost, setJudgeHost] = useState("http://localhost:11434");
  const [isDemo, setIsDemo] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const projectsQ = useQuery({
    queryKey: ["projects"],
    queryFn: () => api.listProjects(100, 0),
  });
  const activeProjectId = projectId || projectsQ.data?.items[0]?.id || "";

  const datasetsQ = useQuery({
    queryKey: ["datasets", activeProjectId],
    queryFn: () => api.listDatasets(activeProjectId, 100, 0),
    enabled: Boolean(activeProjectId),
  });
  const activeDatasetId = datasetId || datasetsQ.data?.items[0]?.id || "";

  const versionsQ = useQuery({
    queryKey: ["dataset-versions", activeDatasetId],
    queryFn: () => api.listDatasetVersions(activeDatasetId),
    enabled: Boolean(activeDatasetId),
  });
  const versions = versionsQ.data || [];
  const activeVersionId =
    versionId && versions.some((v) => v.id === versionId)
      ? versionId
      : versions[0]?.id || "";
  const activeVersion = versions.find((v) => v.id === activeVersionId);

  const metricsQ = useQuery({
    queryKey: ["metrics"],
    queryFn: api.metrics,
  });
  const allMetrics = metricsQ.data?.items || [];

  const judgeMetricCount = useMemo(
    () =>
      selectedMetrics.filter((name) => allMetrics.find((m) => m.name === name)?.requires_judge)
        .length,
    [selectedMetrics, allMetrics]
  );

  const estSeconds =
    (activeVersion?.row_count || 0) *
    judgeMetricCount *
    (SECONDS_PER_JUDGE_METRIC[judgeType] || 10);

  async function applyTechVaultPreset() {
    try {
      const preset = await api.techvaultPreset();
      setTargetType("http");
      setEndpointUrl(preset.endpoint_url);
      setStaticPayloadJson(JSON.stringify(preset.static_payload, null, 2));
      setFieldMappingJson(JSON.stringify(preset.field_mapping, null, 2));
      toast.success("Loaded TechVault POST /api/v1/chat preset");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to load preset");
    }
  }

  const submitMut = useMutation({
    mutationFn: async () => {
      setFormError(null);
      if (!activeProjectId || !activeVersionId) {
        throw new Error("Select a project and dataset version.");
      }
      if (selectedMetrics.length === 0) {
        throw new Error("Select at least one metric.");
      }

      const metric_thresholds: Record<string, number> = {};
      for (const m of selectedMetrics) {
        const raw = thresholds[m];
        if (raw !== undefined && raw.trim() !== "") {
          const parsed = Number(raw);
          if (Number.isNaN(parsed)) throw new Error(`Invalid threshold for ${m}`);
          metric_thresholds[m] = parsed;
        }
      }

      let modelConfigId: string | null = null;
      let importedOutputs: Array<Record<string, unknown>> | null = null;

      if (targetType === "imported") {
        const parsed = JSON.parse(importedJson || "[]");
        if (!Array.isArray(parsed)) throw new Error("Imported outputs must be a JSON array");
        importedOutputs = parsed;
      } else if (targetType === "llm") {
        const mc = await api.createModelConfig({
          project_id: activeProjectId,
          name: `llm-${targetProvider}-${targetModel}`,
          target_type: "llm",
          provider: targetProvider,
          model_name: targetModel,
        });
        modelConfigId = mc.id;
      } else if (targetType === "http") {
        const mc = await api.createModelConfig({
          project_id: activeProjectId,
          name: `http-${new Date().toISOString().slice(11, 19)}`,
          target_type: "http",
          provider: "http",
          endpoint_url: endpointUrl.trim(),
          config_json: {
            static_payload: JSON.parse(staticPayloadJson || "{}"),
            field_mapping: JSON.parse(fieldMappingJson || "{}"),
            timeout_s: 120,
          },
        });
        modelConfigId = mc.id;
      }

      return api.createRun({
        project_id: activeProjectId,
        dataset_version_id: activeVersionId,
        name: runName.trim() || undefined,
        model_config_id: modelConfigId,
        metrics: selectedMetrics,
        metric_thresholds,
        judge: {
          judge_type: judgeType,
          judge_model: judgeModel.trim() || null,
          judge_host: judgeType === "ollama" ? judgeHost.trim() : null,
        },
        imported_outputs: importedOutputs,
        is_demo: isDemo,
      });
    },
    onSuccess: (run) => {
      toast.success(`Run ${run.name} queued`);
      navigate(`/evaluations/${run.id}`);
    },
    onError: (err) => {
      const msg = err instanceof ApiError ? err.message : (err as Error).message;
      setFormError(msg);
      toast.error(msg);
    },
  });

  function toggleMetric(name: string) {
    setSelectedMetrics((prev) =>
      prev.includes(name) ? prev.filter((m) => m !== name) : [...prev, name]
    );
  }

  return (
    <div>
      <PageHeader
        title="New evaluation run"
        subtitle="Configure target, metrics, judge, and budget limits. Runs execute asynchronously via Celery."
      />

      <form
        onSubmit={(e) => {
          e.preventDefault();
          submitMut.mutate();
        }}
        className="grid gap-5 lg:grid-cols-3"
      >
        <div className="space-y-4 lg:col-span-2">
          {/* Dataset selection */}
          <Panel className="space-y-3 p-4">
            <h2 className="text-xs font-medium uppercase tracking-wide text-zinc-400">
              1. Dataset & version
            </h2>
            <div className="grid gap-3 sm:grid-cols-3">
              <div>
                <Label>Project</Label>
                <Select
                  value={activeProjectId}
                  onChange={(e) => {
                    setProjectId(e.target.value);
                    setDatasetId("");
                    setVersionId("");
                  }}
                >
                  {(projectsQ.data?.items || []).map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </Select>
              </div>
              <div>
                <Label>Dataset</Label>
                <Select
                  value={activeDatasetId}
                  onChange={(e) => {
                    setDatasetId(e.target.value);
                    setVersionId("");
                  }}
                >
                  {(datasetsQ.data?.items || []).map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name}
                    </option>
                  ))}
                </Select>
              </div>
              <div>
                <Label>Version</Label>
                <Select value={activeVersionId} onChange={(e) => setVersionId(e.target.value)}>
                  {versions.map((v) => (
                    <option key={v.id} value={v.id}>
                      v{v.version_number} ({v.row_count} cases)
                    </option>
                  ))}
                </Select>
              </div>
            </div>
            <div>
              <Label>Run name (optional)</Label>
              <Input
                value={runName}
                onChange={(e) => setRunName(e.target.value)}
                placeholder="e.g. techvault-basic-qwen7b"
              />
            </div>
          </Panel>

          {/* Target */}
          <Panel className="space-y-3 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xs font-medium uppercase tracking-wide text-zinc-400">
                2. Target system
              </h2>
              <Button type="button" size="sm" onClick={applyTechVaultPreset}>
                <Sparkles className="h-3 w-3" />
                Load TechVault preset
              </Button>
            </div>

            <div className="flex flex-wrap gap-2">
              {(["imported", "http", "llm"] as const).map((t) => (
                <button
                  key={t}
                  type="button"
                  onClick={() => setTargetType(t)}
                  className={`rounded-md border px-3 py-1.5 text-xs font-medium ${
                    targetType === t
                      ? "border-zinc-500 bg-zinc-800 text-zinc-100"
                      : "border-zinc-800 bg-zinc-950 text-zinc-400 hover:text-zinc-200"
                  }`}
                >
                  {t === "imported"
                    ? "Imported outputs (JSON)"
                    : t === "http"
                    ? "External HTTP endpoint"
                    : "Built-in LLM"}
                </button>
              ))}
            </div>

            {targetType === "imported" && (
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Label>Imported TargetOutputs JSON array</Label>
                  <Button
                    type="button"
                    size="sm"
                    onClick={() => {
                      setImportedJson(JSON.stringify(SAMPLE_DEMO_OUTPUTS, null, 2));
                      toast.success("Loaded sample outputs for rag-01..rag-05 (sample data)");
                    }}
                  >
                    Load sample outputs
                  </Button>
                </div>
                <p className="text-[11px] text-zinc-400">
                  Sample data matches seeded <code className="text-zinc-300">rag_basics_demo</code>{" "}
                  (<code>rag-01..rag-05</code>) and includes deliberate failures for demoing failure analysis.
                </p>
                <Textarea
                  rows={6}
                  className="font-mono text-[11px]"
                  value={importedJson}
                  onChange={(e) => setImportedJson(e.target.value)}
                  placeholder='[{"case_id":"rag-01","answer":"...","retrieved_sources":["doc"],"retrieved_context":["..."]}]'
                />
              </div>
            )}

            {targetType === "llm" && (
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <Label>Provider</Label>
                  <Select value={targetProvider} onChange={(e) => setTargetProvider(e.target.value)}>
                    <option value="ollama">ollama</option>
                    <option value="openai">openai</option>
                    <option value="gemini">gemini</option>
                  </Select>
                </div>
                <div>
                  <Label>Model</Label>
                  <Input value={targetModel} onChange={(e) => setTargetModel(e.target.value)} />
                </div>
              </div>
            )}

            {targetType === "http" && (
              <div className="space-y-3">
                <div>
                  <Label>Endpoint URL</Label>
                  <Input
                    value={endpointUrl}
                    onChange={(e) => setEndpointUrl(e.target.value)}
                    placeholder="http://localhost:8001/api/v1/chat"
                  />
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <Label>Static request payload (JSON)</Label>
                    <Textarea
                      rows={5}
                      className="font-mono text-[11px]"
                      value={staticPayloadJson}
                      onChange={(e) => setStaticPayloadJson(e.target.value)}
                    />
                  </div>
                  <div>
                    <Label>Response field mapping (JSON)</Label>
                    <Textarea
                      rows={5}
                      className="font-mono text-[11px]"
                      value={fieldMappingJson}
                      onChange={(e) => setFieldMappingJson(e.target.value)}
                    />
                  </div>
                </div>
              </div>
            )}
          </Panel>

          {/* Metrics */}
          <Panel className="space-y-3 p-4">
            <h2 className="text-xs font-medium uppercase tracking-wide text-zinc-400">
              3. Metrics & thresholds
            </h2>
            <div className="grid gap-2 sm:grid-cols-2">
              {allMetrics.map((m) => {
                const checked = selectedMetrics.includes(m.name);
                return (
                  <div
                    key={m.name}
                    className={`flex items-center justify-between gap-2 rounded-md border px-2.5 py-2 text-xs ${
                      checked ? "border-zinc-600 bg-zinc-900/70" : "border-zinc-800 bg-zinc-950"
                    }`}
                  >
                    <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleMetric(m.name)}
                        className="rounded border-zinc-700 bg-zinc-950"
                      />
                      <span className="truncate font-mono text-zinc-200">{m.name}</span>
                      {m.requires_judge && <Badge tone="warn">judge</Badge>}
                    </label>
                    {checked && (
                      <Input
                        type="number"
                        step="0.01"
                        className="h-6 w-16 px-1.5 text-right font-mono text-[11px]"
                        placeholder={String(m.default_threshold)}
                        value={thresholds[m.name] ?? ""}
                        onChange={(e) =>
                          setThresholds((prev) => ({ ...prev, [m.name]: e.target.value }))
                        }
                        title="Override threshold"
                      />
                    )}
                  </div>
                );
              })}
            </div>
          </Panel>
        </div>

        {/* Right column: Judge & Budget */}
        <div className="space-y-4">
          <Panel className="space-y-3 p-4">
            <h2 className="text-xs font-medium uppercase tracking-wide text-zinc-400">
              4. Judge & budget
            </h2>
            <div>
              <Label>Judge provider</Label>
              <Select
                value={judgeType}
                onChange={(e) => {
                  const v = e.target.value as "mock" | "ollama" | "openai" | "gemini";
                  setJudgeType(v);
                  setJudgeModel(
                    v === "mock"
                      ? "mock-deterministic-v1"
                      : v === "ollama"
                      ? "qwen2.5:7b"
                      : v === "openai"
                      ? "gpt-4o-mini"
                      : "gemini-1.5-flash"
                  );
                }}
              >
                <option value="mock">mock (deterministic, no API keys)</option>
                <option value="ollama">ollama (local CPU/GPU)</option>
                <option value="openai">openai (env OPENAI_API_KEY)</option>
                <option value="gemini">gemini (env GEMINI_API_KEY)</option>
              </Select>
            </div>

            <div>
              <Label>Judge model</Label>
              <Input value={judgeModel} onChange={(e) => setJudgeModel(e.target.value)} />
            </div>

            {judgeType === "ollama" && (
              <div>
                <Label>Ollama host</Label>
                <Input value={judgeHost} onChange={(e) => setJudgeHost(e.target.value)} />
              </div>
            )}

            <label className="flex items-center gap-2 text-xs text-zinc-400">
              <input
                type="checkbox"
                checked={isDemo}
                onChange={(e) => setIsDemo(e.target.checked)}
              />
              Enforce small demo budget cap (&lt;= 5 cases)
            </label>

            <MockJudgeBanner judgeType={judgeType} />

            {judgeType === "ollama" && activeVersion && judgeMetricCount > 0 && (
              <div className="flex items-start gap-2 rounded-md border border-amber-900/60 bg-amber-950/25 p-2.5 text-[11px] text-amber-200">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                <div>
                  <div className="font-medium text-amber-300">Slow CPU judge estimate</div>
                  <div className="tabular-nums text-amber-200/80">
                    {activeVersion.row_count} cases × {judgeMetricCount} judge metrics ≈{" "}
                    {formatDurationSec(estSeconds)} on CPU (~45s/call). Use Cancel to stop between
                    cases if needed.
                  </div>
                </div>
              </div>
            )}

            {formError && (
              <div
                role="alert"
                className="rounded-md border border-rose-900/70 bg-rose-950/40 p-2.5 text-xs text-rose-300"
              >
                {formError}
              </div>
            )}

            <Button
              type="submit"
              variant="primary"
              size="lg"
              className="w-full"
              disabled={submitMut.isPending || !activeVersionId}
            >
              <Play className="h-3.5 w-3.5" />
              {submitMut.isPending ? "Submitting run…" : "Start evaluation"}
            </Button>
          </Panel>
        </div>
      </form>
    </div>
  );
}
