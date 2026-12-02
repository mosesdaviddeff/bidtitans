import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, apiBlob, getToken, setToken } from "./api.js";

const Ctx = createContext(null);
export const useApp = () => useContext(Ctx);

export function tailoredResume(bidder, job) {
  const mine = bidder.skills.split(",").map((s) => s.trim());
  const match = job.skills.filter((s) => mine.some((m) => m.toLowerCase() === s.toLowerCase()));
  const rest = mine.filter((m) => !match.some((s) => s.toLowerCase() === m.toLowerCase()));
  return {
    name: bidder.name,
    contact: `${bidder.email} | ${bidder.location}`,
    summary: `Engineer applying for ${job.title} at ${job.company}, strongest in ${match.join(", ") || mine.slice(0, 3).join(", ")}.`,
    skills: [...match, ...rest],
    match,
  };
}

export function Providers({ children }) {
  const [user, setUser] = useState(null);
  const [bidders, setBidders] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");

  const reportError = useCallback((reason) => {
    setError(reason instanceof Error ? reason.message : "The request failed.");
  }, []);

  const refresh = async (activeUser, jobParams = {}) => {
    const [nextJobs, nextBidders] = await Promise.all([
      api("/jobs", { method: "GET", params: jobParams }),
      activeUser.role === "admin" ? api("/bidders") : Promise.resolve([activeUser]),
    ]);
    setJobs(nextJobs);
    setBidders(nextBidders);
  };

  useEffect(() => {
    if (!getToken()) {
      setReady(true);
      return;
    }
    api("/auth/me")
      .then(async (activeUser) => {
        setUser(activeUser);
        await refresh(activeUser);
      })
      .catch((reason) => {
        setToken(null);
        setUser(null);
        setBidders([]);
        setJobs([]);
        reportError(reason);
      })
      .finally(() => setReady(true));
  }, []);

  const run = useCallback(async (action) => {
    setError("");
    try {
      return await action();
    } catch (reason) {
      reportError(reason);
      return null;
    }
  }, [reportError]);

  const getJobsPerDay = useCallback(
    () => run(() => api("/reports/jobs-per-day")),
    [run],
  );

  const authenticate = (path, credentials) => run(async () => {
    const result = await api(path, { method: "POST", body: JSON.stringify(credentials) });
    setToken(result.token);
    setUser(result.user);
    try {
      await refresh(result.user);
    } catch (reason) {
      setToken(null);
      setUser(null);
      throw reason;
    }
    return true;
  });

  const value = {
    user, bidders, jobs, ready, error, clearError: () => setError(""),
    login: (email, password) => authenticate("/auth/login", { email, password }),
    signup: (name, email, password) => authenticate("/auth/signup", { name, email, password }),
    googleLogin: (credential) => authenticate("/auth/google", { credential }),
    acceptAdminInvitation: (token, password) => authenticate(
      "/auth/accept-admin-invitation",
      { token, password },
    ),
    acceptBidderInvitation: (token, password) => authenticate("/auth/accept-bidder-invitation", { token, password }),
    logout: () => {
      setToken(null);
      setUser(null);
      setBidders([]);
      setJobs([]);
      setError("");
    },
    refreshJobs: () => run(async () => {
      const latestJobs = await api("/jobs");
      setJobs(latestJobs);
      return true;
    }),
    allocate: (ids, bidderId) => run(async () => {
      const updated = await api("/jobs/allocate", {
        method: "POST",
        body: JSON.stringify({ ids, bidderId: bidderId || null }),
      });
      setJobs((current) => current.map((job) => updated.find((item) => item.id === job.id) || job));
    }),
    setStatus: (id, status) => run(async () => {
      const updated = await api(`/jobs/${id}`, { method: "PATCH", body: JSON.stringify({ status }) });
      setJobs((current) => current.map((job) => job.id === id ? updated : job));
    }),
    markCannotApply: (ids, reason) => run(async () => {
      const updated = await api("/jobs/cannot-apply", {
        method: "POST",
        body: JSON.stringify({ ids, reason }),
      });
      setJobs((current) => current.map((job) => updated.find((item) => item.id === job.id) || job));
      return updated;
    }),
    setProof: (id, file, proofDetails = {}) => run(async () => {
      const body = new FormData();
      body.append("file", file);
      body.append("resume_document_id", proofDetails.resumeDocumentId || "");
      body.append("notes", proofDetails.notes || "");
      const updated = await api(`/jobs/${id}/proof`, { method: "POST", body });
      setJobs((current) => current.map((job) => job.id === id ? updated : job));
      return updated;
    }),
    recordResumeDownload: (id) => run(async () => {
      const updated = await api(`/jobs/${id}/resume-download`, { method: "POST" });
      setJobs((current) => current.map((job) => job.id === id ? updated : job));
      return updated;
    }),
    getJobsPerDay,
    review: (id, state) => run(async () => {
      const body = new FormData();
      body.append("state", state);
      const updated = await api(`/jobs/${id}/review`, { method: "POST", body });
      setJobs((current) => current.map((job) => job.id === id ? updated : job));
    }),
    getProof: (id) => run(() => apiBlob(`/jobs/${id}/proof`)),
    changePassword: (currentPassword, newPassword) => run(async () => {
      await api("/auth/password", {
        method: "PUT",
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      });
      return true;
    }),
    saveBidder: (bidder) => run(async () => {
      const updated = await api(`/bidders/${bidder.id}`, {
        method: "PUT",
        body: JSON.stringify({
          titles: bidder.titles || "",
          minSalary: Number(bidder.minSalary || 0),
          location: bidder.location || "",
          skills: bidder.skills || "",
          profileData: bidder.profileData || {},
          password: bidder.password || undefined,
        }),
      });
      setBidders((current) => current.map((item) => item.id === updated.id ? updated : item));
      if (user && user.id === updated.id) {
        setUser(updated);
      }
      return updated;
    }),
    deleteBidder: (bidderId) => run(async () => {
      await api(`/bidders/${bidderId}`, { method: "DELETE" });
      setBidders((current) => current.filter((bidder) => bidder.id !== bidderId));
      setJobs((current) => current.map((job) => (
        job.assignedTo === bidderId ? { ...job, assignedTo: null } : job
      )));
      return true;
    }),
    createBidder: (bidderData) => run(async () => {
      const created = await api("/bidders", {
        method: "POST",
        body: JSON.stringify({
          ...bidderData,
          minSalary: Number(bidderData.minSalary || 0),
          profileData: bidderData.profileData || {},
        }),
      });
      setBidders((current) => [...current, created].sort((a, b) => a.name.localeCompare(b.name)));
      return created;
    }),
    createBidderInvitation: (bidderData) => run(() => api("/bidder-invitations", {
      method: "POST",
      body: JSON.stringify({
        ...bidderData,
        minSalary: Number(bidderData.minSalary || 0),
        profileData: bidderData.profileData || {},
      }),
    })),
    runScrape: (filters, boardUrls = []) => run(async () => {
      const added = await api("/scrape", {
        method: "POST",
        body: JSON.stringify({ ...filters, boardUrls }),
      });
      const refreshedIds = new Set(added.map((job) => job.id));
      setJobs((current) => [...added, ...current.filter((job) => !refreshedIds.has(job.id))]);
    }),
    addManualJobLinks: (urls) => run(async () => {
      const result = await api("/admin/manual-job-links", {
        method: "POST",
        body: JSON.stringify({ urls }),
      });
      const addedIds = new Set(result.added.map((job) => job.id));
      setJobs((current) => [
        ...result.added,
        ...current.filter((job) => !addedIds.has(job.id)),
      ]);
      return result;
    }),
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
