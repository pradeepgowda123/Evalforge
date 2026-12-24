import React from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { Toaster } from "sonner";
import { AppShell } from "@/components/AppShell";
import { AuthProvider, useAuth } from "@/lib/auth";
import { AuthPage } from "@/pages/AuthPage";
import { DatasetsPage } from "@/pages/DatasetsPage";
import { ExperimentsPage } from "@/pages/ExperimentsPage";
import { MetricsPage } from "@/pages/MetricsPage";
import { NewEvaluationPage } from "@/pages/NewEvaluationPage";
import { ProjectDetailPage } from "@/pages/ProjectDetailPage";
import { ProjectsPage } from "@/pages/ProjectsPage";
import { RunDetailPage } from "@/pages/RunDetailPage";

function ProtectedRoutes() {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#09090b] text-xs text-zinc-500">
        Loading workspace…
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  return <AppShell />;
}

export default function App() {
  return (
    <AuthProvider>
      <Toaster theme="dark" position="bottom-right" richColors />
      <Routes>
        <Route path="/login" element={<AuthPage />} />
        <Route element={<ProtectedRoutes />}>
          <Route path="/" element={<Navigate to="/projects" replace />} />
          <Route path="/projects" element={<ProjectsPage />} />
          <Route path="/projects/:projectId" element={<ProjectDetailPage />} />
          <Route path="/datasets" element={<DatasetsPage />} />
          <Route path="/evaluations/new" element={<NewEvaluationPage />} />
          <Route path="/evaluations/:runId" element={<RunDetailPage />} />
          <Route path="/experiments" element={<ExperimentsPage />} />
          <Route path="/metrics" element={<MetricsPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/projects" replace />} />
      </Routes>
    </AuthProvider>
  );
}
