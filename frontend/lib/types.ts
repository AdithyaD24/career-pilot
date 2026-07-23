export type JobStatus = "saved" | "applied" | "interview" | "offer" | "rejected";
export type WorkMode = "remote" | "hybrid" | "onsite";

export interface Job {
  id: number;
  company: string;
  role: string;
  location: string;
  work_mode: WorkMode;
  status: JobStatus;
  min_ctc: number;
  max_ctc: number;
  skills: string[];
  source_url: string;
  notes: string;
  follow_up_on: string | null;
  match_score: number;
  created_at: string;
}

export interface Analytics {
  total: number;
  active: number;
  interviews: number;
  offers: number;
  average_match: number;
  pipeline: Record<JobStatus, number>;
}

