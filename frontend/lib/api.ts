import type { Analytics, Job, JobStatus } from "./types";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    ...options,
    headers: { "Content-Type": "application/json", ...options?.headers },
    cache: "no-store"
  });
  if (!response.ok) {
    throw new Error(`Request failed with status ${response.status}`);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

export const getJobs = () => request<Job[]>("/api/jobs");
export const getAnalytics = () => request<Analytics>("/api/analytics");
export const updateStatus = (id: number, status: JobStatus) =>
  request<Job>(`/api/jobs/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ status })
  });

