import type { AnalysisResult, HealthStatus, JobEvent, SkillDoc } from "./types";

let cachedToken = "";

export async function fetchHealth(): Promise<HealthStatus> {
  const res = await fetch("/api/health");
  if (!res.ok) throw new Error("Backend health check failed.");
  return res.json();
}

export async function ensureSession(): Promise<string> {
  if (cachedToken) return cachedToken;
  const res = await fetch("/api/session", { credentials: "include" });
  if (!res.ok) throw new Error("Unable to establish secure app session.");
  const data = await res.json();
  cachedToken = data.session_token;
  return cachedToken;
}

export async function fetchActiveSkill(): Promise<SkillDoc> {
  const token = await ensureSession();
  const res = await fetch("/api/skill", {
    headers: { "X-App-Session": token },
    credentials: "include",
  });
  if (!res.ok) throw new Error("Unable to load active skill.");
  return res.json();
}

export function uploadVideoForAnalysis(
  file: File,
  model: string,
  onUploadProgress: (pct: number) => void,
): Promise<string> {
  return new Promise((resolve, reject) => {
    ensureSession()
      .then((token) => {
        const xhr = new XMLHttpRequest();
        xhr.open("POST", "/api/analyze", true);
        xhr.withCredentials = true;
        xhr.setRequestHeader("X-App-Session", token);

        xhr.upload.onprogress = (ev) => {
          if (ev.lengthComputable) {
            onUploadProgress(Math.round((ev.loaded / ev.total) * 100));
          }
        };

        xhr.onload = () => {
          if (xhr.status >= 200 && xhr.status < 300) {
            const parsed = JSON.parse(xhr.responseText);
            resolve(parsed.job_id);
          } else {
            let detail = `Upload failed (${xhr.status})`;
            try {
              detail = JSON.parse(xhr.responseText).detail || detail;
            } catch {
              // ignore non-JSON body
            }
            if (xhr.status === 401) cachedToken = "";
            reject(new Error(detail));
          }
        };

        xhr.onerror = () => reject(new Error("Network error during upload."));
        const form = new FormData();
        form.append("file", file);
        form.append("model", model);
        xhr.send(form);
      })
      .catch(reject);
  });
}

export async function subscribeJobEvents(
  jobId: string,
  onEvent: (ev: JobEvent) => void,
  onConnectionError: (msg: string) => void,
): Promise<() => void> {
  const token = await ensureSession();
  const url = `/api/jobs/${encodeURIComponent(jobId)}/events?token=${encodeURIComponent(token)}`;
  const source = new EventSource(url, { withCredentials: true });
  let closedCleanly = false;

  const eventNames: JobEvent["type"][] = [
    "stage",
    "progress",
    "warning",
    "step",
    "thinking",
    "complete",
    "error",
  ];

  for (const name of eventNames) {
    source.addEventListener(name, (raw) => {
      try {
        const parsed: JobEvent = JSON.parse((raw as MessageEvent).data);
        onEvent(parsed);
        if (name === "complete" || name === "error") {
          closedCleanly = true;
          source.close();
        }
      } catch {
        // ignore malformed event chunk
      }
    });
  }

  source.onerror = () => {
    if (!closedCleanly) {
      onConnectionError("Lost connection to live processing stream.");
      source.close();
    }
  };

  return () => {
    closedCleanly = true;
    source.close();
  };
}

export async function fetchJobResult(jobId: string): Promise<AnalysisResult> {
  const token = await ensureSession();
  const res = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/result`, {
    headers: { "X-App-Session": token },
    credentials: "include",
  });
  if (!res.ok) throw new Error(`Failed to fetch results (${res.status})`);
  const data = await res.json();
  if (data.status === "failed") throw new Error(data.error || "Analysis failed.");
  if (!data.result) throw new Error("Results not ready yet.");
  return data.result;
}

export async function fetchAuthorizedVideoUrl(jobId: string): Promise<string> {
  const token = await ensureSession();
  const res = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/video`, {
    headers: { "X-App-Session": token },
    credentials: "include",
  });
  if (!res.ok) throw new Error("Failed to load normalized video stream.");
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}
