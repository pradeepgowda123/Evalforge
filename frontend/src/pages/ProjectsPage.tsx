import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, ArrowUpRight } from "lucide-react";
import { toast } from "sonner";
import {
  Button,
  CopyId,
  EmptyState,
  Input,
  Label,
  PageHeader,
  Panel,
  Skeleton,
} from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { formatAbsoluteTime, formatRelativeTime } from "@/lib/utils";

export function ProjectsPage() {
  const qc = useQueryClient();
  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");

  const projectsQ = useQuery({
    queryKey: ["projects"],
    queryFn: () => api.listProjects(100, 0),
  });

  const createMut = useMutation({
    mutationFn: () => api.createProject({ name: name.trim(), description: description.trim() }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["projects"] });
      setName("");
      setDescription("");
      setShowCreate(false);
      toast.success("Project created");
    },
    onError: (err) => {
      toast.error(err instanceof ApiError ? err.message : "Failed to create project");
    },
  });

  const projects = projectsQ.data?.items || [];

  return (
    <div>
      <PageHeader
        title="Projects"
        subtitle="Isolated evaluation workspaces scoped to your organization."
        actions={
          <Button variant="primary" onClick={() => setShowCreate((v) => !v)}>
            <Plus className="h-3.5 w-3.5" />
            New project
          </Button>
        }
      />

      {showCreate && (
        <Panel className="mb-5 p-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!name.trim()) return;
              createMut.mutate();
            }}
            className="grid gap-3 sm:grid-cols-3"
          >
            <div>
              <Label htmlFor="proj-name">Name</Label>
              <Input
                id="proj-name"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="TechVault K8s RAG"
              />
            </div>
            <div>
              <Label htmlFor="proj-desc">Description</Label>
              <Input
                id="proj-desc"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Optional scope or target system"
              />
            </div>
            <div className="flex items-end gap-2">
              <Button type="submit" variant="primary" disabled={createMut.isPending}>
                {createMut.isPending ? "Creating…" : "Create"}
              </Button>
              <Button type="button" variant="ghost" onClick={() => setShowCreate(false)}>
                Cancel
              </Button>
            </div>
          </form>
        </Panel>
      )}

      {projectsQ.isLoading ? (
        <div className="space-y-2">
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
          <Skeleton className="h-10 w-full" />
        </div>
      ) : projectsQ.isError ? (
        <div className="rounded-md border border-rose-900/60 bg-rose-950/30 p-4 text-xs text-rose-300">
          Failed to load projects: {(projectsQ.error as Error).message}
        </div>
      ) : projects.length === 0 ? (
        <EmptyState
          title="No projects yet"
          description="Create a project to upload datasets, run evaluations, and track regression alerts."
          action={
            <Button variant="primary" onClick={() => setShowCreate(true)}>
              <Plus className="h-3.5 w-3.5" />
              Create first project
            </Button>
          }
        />
      ) : (
        <Panel className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-zinc-800 text-[11px] uppercase tracking-wide text-zinc-500">
                <th className="px-4 py-2.5 font-medium">Name</th>
                <th className="px-4 py-2.5 font-medium">Description</th>
                <th className="px-4 py-2.5 font-medium">ID</th>
                <th className="px-4 py-2.5 font-medium">Created</th>
                <th className="px-4 py-2.5 text-right font-medium">Open</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-800/60">
              {projects.map((p) => (
                <tr key={p.id} className="hover:bg-zinc-900/50">
                  <td className="px-4 py-2.5 font-medium text-zinc-100">
                    <Link to={`/projects/${p.id}`} className="hover:underline">
                      {p.name}
                    </Link>
                  </td>
                  <td className="max-w-md truncate px-4 py-2.5 text-zinc-400">
                    {p.description || "—"}
                  </td>
                  <td className="px-4 py-2.5">
                    <CopyId value={p.id} />
                  </td>
                  <td
                    className="px-4 py-2.5 tabular-nums text-zinc-500"
                    title={formatAbsoluteTime(p.created_at)}
                  >
                    {formatRelativeTime(p.created_at)}
                  </td>
                  <td className="px-4 py-2.5 text-right">
                    <Link
                      to={`/projects/${p.id}`}
                      className="inline-flex items-center gap-1 text-zinc-300 hover:text-white"
                    >
                      View
                      <ArrowUpRight className="h-3 w-3" />
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      )}
    </div>
  );
}
