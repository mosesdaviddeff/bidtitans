import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useApp, tailoredResume } from "./store.jsx";
import { api } from "./api.js";
import { buildTailoredResumeData } from "./resumeData.js";
import { generateDocxResume } from "./resumeDocx.js";
import { ProfileWizard } from "./ProfileWizard.jsx";
import { GoogleSignInButton } from "./adminAuth.jsx";

const STATUS = { not_applied: ["Not applied", "n"], applied: ["Applied", "g"], cannot_apply: ["Cannot apply", "r"] };

function localDateInputValue(date = new Date()) {
  if (Number.isNaN(date.getTime())) return "";
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

function ResumeDownloadButton({ bidder, job, label = "Download DOCX resume" }) {
  const { user, recordResumeDownload } = useApp();
  const [error, setError] = useState("");
  const [isDownloading, setIsDownloading] = useState(false);
  const download = async () => {
    setError("");
    setIsDownloading(true);
    try {
      await generateDocxResume(bidder, job);
      if (user.role === "bidder") {
        const recorded = await recordResumeDownload(job.id);
        if (!recorded) throw new Error("Resume was created, but its download status could not be recorded.");
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not generate the DOCX resume.");
    } finally {
      setIsDownloading(false);
    }
  };

  return (
    <div className="grid" style={{ gap: 4 }}>
      <button className="btn dark" type="button" disabled={isDownloading} onClick={download}>
        {isDownloading ? "Creating DOCX..." : label}
      </button>
      {error && <span role="alert" className="b r">{error}</span>}
    </div>
  );
}

function LoginShowcase() {
  return (
    <section className="login-showcase" aria-label="BidTitans">
      <div className="login-showcase-shade" />
      <div className="login-showcase-content">
        <div className="login-brand">
          <span className="login-brand-mark">BT</span>
          <span>BIDTITANS<span className="login-brand-period">.</span></span>
        </div>
        <div className="login-pitch">
          <span className="login-eyebrow"><span /> BUILT FOR THE BIG WINS</span>
          <h2>Make your next move <span>count.</span></h2>
          <p>
            One place to manage bidder profiles, match with opportunities,
            and keep every application moving forward.
          </p>
        </div>
        <div className="login-showcase-footer">
          <span className="login-footer-line" />
          <span>YOUR WORK. YOUR MOMENT. YOUR WIN.</span>
        </div>
      </div>
    </section>
  );
}

export function LoginLayout({ children }) {
  return (
    <main className="login-page">
      <LoginShowcase />
      <section className="login-panel">
        <div className="login-panel-inner">
          <div className="login-mobile-brand">
            <span className="login-brand-mark">BT</span>
            <span>BIDTITANS<span className="login-brand-period">.</span></span>
          </div>
          {children}
          <div className="login-secure-note">
            <span className="login-secure-icon" aria-hidden="true">
              <svg viewBox="0 0 20 20" fill="none">
                <path d="M10 2.5 16 5v4.7c0 3.6-2.5 6.2-6 7.8-3.5-1.6-6-4.2-6-7.8V5l6-2.5Z" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
                <path d="m7.7 9.8 1.5 1.5 3.2-3.4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </span>
            <span>Secure access to your BidTitans workspace</span>
          </div>
        </div>
      </section>
    </main>
  );
}

export function Login() {
  const { login, ready, error, clearError } = useApp();
  const nav = useNavigate();
  const [mode, setMode] = useState("signin"); // "signin" | "forgot"
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [forgotMsg, setForgotMsg] = useState("");
  const [forgotError, setForgotError] = useState("");
  const [devLink, setDevLink] = useState("");
  const [loading, setLoading] = useState(false);
  const [adminSetupAvailable, setAdminSetupAvailable] = useState(false);
  const [setupStatusError, setSetupStatusError] = useState("");

  useEffect(() => {
    let active = true;
    api("/auth/setup-status")
      .then(({ available }) => {
        if (active) setAdminSetupAvailable(available);
      })
      .catch((reason) => {
        if (active) setSetupStatusError(reason instanceof Error ? reason.message : "Could not check administrator setup.");
      });
    return () => { active = false; };
  }, []);

  const submit = async (e) => {
    e.preventDefault();
    clearError();
    setForgotMsg("");
    setForgotError("");
    setDevLink("");

    if (mode === "forgot") {
      setLoading(true);
      try {
        const res = await api("/auth/forgot-password", {
          method: "POST",
          body: JSON.stringify({ email }),
        });
        setForgotMsg(res.message);
        if (res.devLink) setDevLink(res.devLink);
      } catch (err) {
        setForgotError(err.message || "Failed to process reset request.");
      } finally {
        setLoading(false);
      }
      return;
    }

    const success = await login(email, pw);
    if (success) nav("/");
  };

  if (!ready) return <div className="main mut">Restoring session…</div>;

  return (
    <LoginLayout>
      <div className="login-form-heading">
        <span className="login-form-kicker">{mode === "forgot" ? "ACCOUNT SUPPORT" : "WELCOME BACK"}</span>
        <h1>{mode === "forgot" ? "Admin recovery" : "Sign in"}</h1>
        <p>
          {mode === "forgot"
            ? "Enter your administrator email to receive a password reset link."
            : "Sign in to pick up where your next big opportunity begins."}
        </p>
      </div>

      <form className="login-form" onSubmit={submit}>
        {error && (
          <div role="alert" className="login-alert login-alert-error">
            <span>{error}</span>
            <button type="button" onClick={clearError}>Dismiss</button>
          </div>
        )}

        {forgotError && (
          <div role="alert" className="login-alert login-alert-error">{forgotError}</div>
        )}

        {forgotMsg && (
          <div role="status" className="login-alert login-alert-success">
            <span>{forgotMsg}</span>
            {devLink && (
              <a href={devLink}>Open reset password link (Local Dev) <span aria-hidden="true">→</span></a>
            )}
          </div>
        )}

        <label className="login-field">
          <span>Email address</span>
          <input
            className="in"
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@example.com"
            autoComplete="email"
          />
        </label>

        {mode !== "forgot" && (
          <label className="login-field">
            <span className="login-password-label">
              Password
              <button
                type="button"
                onClick={() => { setMode("forgot"); clearError(); setForgotMsg(""); }}
              >
                Forgot password?
              </button>
            </span>
            <input
              className="in"
              type="password"
              required
              minLength={8}
              value={pw}
              onChange={(e) => setPw(e.target.value)}
              placeholder="Enter your password"
              autoComplete="current-password"
            />
          </label>
        )}

        <button className="btn dark login-submit" type="submit" disabled={loading}>
          {loading
            ? "Processing..."
            : mode === "forgot"
            ? "Send admin reset link"
            : <>Sign in <span aria-hidden="true">→</span></>}
        </button>

        {mode === "forgot" ? (
          <button
            className="login-back"
            type="button"
            onClick={() => { setMode("signin"); clearError(); setForgotMsg(""); setDevLink(""); }}
          >
            <span aria-hidden="true">←</span> Back to sign in
          </button>
        ) : (
          <p className="login-bidder-note">
            <strong>Bidder account?</strong> Your administrator creates your profile and shares a one-time sign-up link. Bidder accounts cannot reset passwords.
          </p>
        )}
      </form>

      {mode === "signin" && <GoogleSignInButton />}
      {mode === "signin" && adminSetupAvailable && (
        <Link className="login-setup-link" to="/setup-admin">First time here? Set up the first administrator</Link>
      )}
      {mode === "signin" && setupStatusError && (
        <p className="login-setup-error" role="status">Could not check first-time setup: {setupStatusError}</p>
      )}
    </LoginLayout>
  );
}

export function AdminSetup() {
  const { signup, error, clearError } = useApp();
  const nav = useNavigate();
  const [available, setAvailable] = useState(null);
  const [statusError, setStatusError] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let active = true;
    api("/auth/setup-status")
      .then(({ available: canSetup }) => {
        if (active) setAvailable(canSetup);
      })
      .catch((reason) => {
        if (active) {
          setStatusError(reason instanceof Error ? reason.message : "Could not check administrator setup.");
          setAvailable(false);
        }
      });
    return () => { active = false; };
  }, []);

  const submit = async (e) => {
    e.preventDefault();
    clearError();
    setLoading(true);
    try {
      if (await signup(name, email, password)) nav("/");
    } finally {
      setLoading(false);
    }
  };

  return (
    <LoginLayout>
      <div className="login-form-heading">
        <span className="login-form-kicker">ONE-TIME WORKSPACE SETUP</span>
        <h1>Set up admin</h1>
        <p>Create the first administrator account to open your BidTitans workspace.</p>
      </div>

      {available === null && <p className="mut">Checking whether setup is available…</p>}
      {statusError && <div role="alert" className="login-alert login-alert-error">{statusError}</div>}
      {available === false && !statusError && (
        <div className="grid" style={{ gap: 16 }}>
          <div role="status" className="login-alert">Administrator setup is already complete. Request access or ask an existing administrator for an invitation.</div>
          <Link className="login-setup-link" to="/request-admin-access">New admin? Request access</Link>
          <Link className="login-back" to="/login">Back to sign in</Link>
        </div>
      )}
      {available && (
        <form className="login-form" onSubmit={submit}>
          {error && <div role="alert" className="login-alert login-alert-error"><span>{error}</span><button type="button" onClick={clearError}>Dismiss</button></div>}
          <label className="login-field">
            <span>Full name</span>
            <input className="in" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" />
          </label>
          <label className="login-field">
            <span>Email address</span>
            <input className="in" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
          </label>
          <label className="login-field">
            <span>Password</span>
            <input className="in" type="password" required minLength={8} maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" />
          </label>
          <button className="btn dark login-submit" type="submit" disabled={loading}>{loading ? "Creating account…" : <>Create administrator account <span aria-hidden="true">→</span></>}</button>
          <Link className="login-back" to="/login">Back to sign in</Link>
        </form>
      )}
    </LoginLayout>
  );
}

export function AcceptBidderInvitation() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") || "";
  const { acceptBidderInvitation, error, clearError } = useApp();
  const nav = useNavigate();
  const [invitation, setInvitation] = useState(null);
  const [invitationError, setInvitationError] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let active = true;
    if (!token) {
      setInvitationError("This invitation link is missing its token. Ask the administrator for a new link.");
      return () => { active = false; };
    }
    api("/auth/bidder-invitation", { params: { token } })
      .then((details) => {
        if (active) setInvitation(details);
      })
      .catch((reason) => {
        if (active) setInvitationError(reason instanceof Error ? reason.message : "Could not verify this invitation.");
      });
    return () => { active = false; };
  }, [token]);

  const submit = async (e) => {
    e.preventDefault();
    clearError();
    if (!invitation?.passwordProvided && password !== confirmPassword) {
      setInvitationError("Passwords do not match.");
      return;
    }
    setInvitationError("");
    setLoading(true);
    try {
      if (await acceptBidderInvitation(
        token,
        invitation?.passwordProvided ? undefined : password,
      )) nav("/");
    } finally {
      setLoading(false);
    }
  };

  return (
    <LoginLayout>
      <div className="login-form-heading">
        <span className="login-form-kicker">BIDTITANS BIDDER INVITATION</span>
        <h1>Join your team</h1>
        <p>Activate the bidder profile prepared for you.</p>
      </div>
      {invitationError && <div role="alert" className="login-alert login-alert-error">{invitationError}</div>}
      {error && <div role="alert" className="login-alert login-alert-error"><span>{error}</span><button type="button" onClick={clearError}>Dismiss</button></div>}
      {!invitation && !invitationError && <p className="mut">Verifying invitation…</p>}
      {invitation && (
        <form className="login-form" onSubmit={submit}>
          <div className="login-invited-identity">
            <strong>{invitation.name}</strong>
            <span>{invitation.email}</span>
            <small>This link expires {new Date(invitation.expiresAt).toLocaleDateString()} and can only be used once.</small>
          </div>
          {invitation.passwordProvided ? (
            <p className="mut">Use the password your administrator gave you when signing in after activation.</p>
          ) : (
            <>
              <label className="login-field">
                <span>Create password</span>
                <input className="in" type="password" required minLength={8} maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" />
              </label>
              <label className="login-field">
                <span>Confirm password</span>
                <input className="in" type="password" required minLength={8} maxLength={128} value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} autoComplete="new-password" />
              </label>
            </>
          )}
          <button className="btn dark login-submit" type="submit" disabled={loading}>{loading ? "Activating account…" : <>Activate account <span aria-hidden="true">→</span></>}</button>
        </form>
      )}
      {!invitation && invitationError && <Link className="login-back" to="/login">Back to sign in</Link>}
    </LoginLayout>
  );
}

export function ResetPassword() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token");
  const nav = useNavigate();
  const [pw, setPw] = useState("");
  const [confirmPw, setConfirmPw] = useState("");
  const [errorMsg, setErrorMsg] = useState("");
  const [success, setSuccess] = useState(false);
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setErrorMsg("");
    if (pw !== confirmPw) {
      setErrorMsg("Passwords do not match.");
      return;
    }
    if (pw.length < 8) {
      setErrorMsg("Password must be at least 8 characters.");
      return;
    }
    setLoading(true);
    try {
      await api("/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({ token, password: pw }),
      });
      setSuccess(true);
    } catch (err) {
      setErrorMsg(err.message || "Failed to reset password.");
    } finally {
      setLoading(false);
    }
  };

  if (!token) {
    return (
      <div style={{ display: "grid", placeItems: "center", minHeight: "100vh", padding: 24 }}>
        <div className="card grid" style={{ width: "100%", maxWidth: 440, padding: 32, gap: 16 }}>
          <h1>Invalid reset link</h1>
          <p className="mut">No password reset token was provided in the link. Please request a new reset link from the login page.</p>
          <Link to="/login" className="btn dark">Back to sign in</Link>
        </div>
      </div>
    );
  }

  return (
    <div style={{ display: "grid", placeItems: "center", minHeight: "100vh", padding: 24 }}>
      <form className="card grid" style={{ width: "100%", maxWidth: 440, padding: 32, gap: 16 }} onSubmit={handleSubmit}>
        <div>
          <h1>Set new password</h1>
          <div className="mut">Create a new password for your account (minimum 8 characters).</div>
        </div>

        {errorMsg && <div role="alert" className="b r">{errorMsg}</div>}

        {success ? (
          <div className="grid" style={{ gap: 16 }}>
            <div role="status" className="b g">
              Your password has been successfully reset! You can now sign in with your new password.
            </div>
            <button className="btn dark" type="button" onClick={() => nav("/login")}>
              Go to sign in
            </button>
          </div>
        ) : (
          <>
            <label className="mut">
              New password
              <input
                className="in"
                type="password"
                required
                minLength={8}
                value={pw}
                onChange={(e) => setPw(e.target.value)}
                placeholder="At least 8 characters"
                autoComplete="new-password"
              />
            </label>

            <label className="mut">
              Confirm new password
              <input
                className="in"
                type="password"
                required
                minLength={8}
                value={confirmPw}
                onChange={(e) => setConfirmPw(e.target.value)}
                placeholder="Repeat your password"
                autoComplete="new-password"
              />
            </label>

            <button className="btn dark" type="submit" disabled={loading}>
              {loading ? "Saving..." : "Save new password"}
            </button>

            <Link to="/login" className="btn" style={{ justifyContent: "center" }}>
              Cancel
            </Link>
          </>
        )}
      </form>
    </div>
  );
}

const jobCols = { gridTemplateColumns: "32px 1.8fr 1fr 1fr 1.3fr 1.5fr 1.1fr .7fr" };
const proofImageTypes = new Set(["image/png", "image/jpeg", "image/webp", "image/gif"]);
const maxProofSize = 10 * 1024 * 1024;

export function Jobs() {
  const { user, jobs, bidders, setStatus, setProof, refreshJobs, markCannotApply } = useApp();
  const bidder = bidders.find((b) => b.id === user.id) || user;
  const [tab, setTab] = useState("jobs"); // 'profile' | 'matched' | 'jobs'
  const [refreshing, setRefreshing] = useState(false);
  const [selectedJobIds, setSelectedJobIds] = useState([]);
  const [cannotApplyJobIds, setCannotApplyJobIds] = useState([]);
  const [cannotApplyReason, setCannotApplyReason] = useState("");
  const [showCannotApplyDialog, setShowCannotApplyDialog] = useState(false);
  const [savingCannotApply, setSavingCannotApply] = useState(false);
  const [proofJobId, setProofJobId] = useState(null);
  const [proofFile, setProofFile] = useState(null);
  const [proofPreviewUrl, setProofPreviewUrl] = useState("");
  const [proofResumeDocumentId, setProofResumeDocumentId] = useState("");
  const [proofNotes, setProofNotes] = useState("");
  const [proofError, setProofError] = useState("");
  const [uploadingProof, setUploadingProof] = useState(false);
  const proofFileInput = useRef(null);
  const todayDate = localDateInputValue();

  // Dropdown Filter States
  const [platformFilter, setPlatformFilter] = useState("all");
  const [sourceFilter, setSourceFilter] = useState("all");
  const [domainFilter, setDomainFilter] = useState("all");
  const [subdomainFilter, setSubdomainFilter] = useState("all");
  const [levelFilter, setLevelFilter] = useState("all");
  const [labelFilter, setLabelFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("not_applied");
  const [q, setQ] = useState("");
  const [startDate, setStartDate] = useState(todayDate);
  const [endDate, setEndDate] = useState(todayDate);
  const [pageSize, setPageSize] = useState("25");
  const [page, setPage] = useState(1);

  const matchFilter = (j) => {
    if (platformFilter !== "all" && (j.platform || "Other / Unknown") !== platformFilter) return false;
    if (sourceFilter !== "all" && (j.source || "").toLowerCase() !== sourceFilter.toLowerCase()) return false;

    // Domain matching
    if (domainFilter !== "all") {
      const text = `${j.title} ${j.skills?.join(" ")}`.toLowerCase();
      if (domainFilter === "Product Engineering" && !text.match(/react|vue|angular|frontend|full stack|web|software|developer|engineer/i)) return false;
      if (domainFilter === "Data and AI" && !text.match(/ai|ml|data|machine learning|python|llm|deep learning|scientist/i)) return false;
      if (domainFilter === "Cloud / Infrastructure" && !text.match(/cloud|aws|devops|docker|kubernetes|infra|terraform|azure|gcp/i)) return false;
      if (domainFilter === "Mobile Engineering" && !text.match(/mobile|ios|android|flutter|react native|swift|kotlin/i)) return false;
      if (domainFilter === "Design & Product" && !text.match(/design|product|figma|ui|ux/i)) return false;
      if (domainFilter === "QA & Testing" && !text.match(/qa|test|automation|quality|cypress|selenium/i)) return false;
    }

    // Subdomain matching
    if (subdomainFilter !== "all") {
      const text = `${j.title} ${j.skills?.join(" ")}`.toLowerCase();
      if (subdomainFilter === "Frontend" && !text.match(/frontend|react|vue|angular|css|html/i)) return false;
      if (subdomainFilter === "Backend" && !text.match(/backend|node|express|django|flask|golang|java|api|fastapi/i)) return false;
      if (subdomainFilter === "Full Stack" && !text.match(/full stack|fullstack/i)) return false;
      if (subdomainFilter === "AI/ML/GenAI" && !text.match(/ai|ml|genai|gpt|pytorch|tensorflow/i)) return false;
      if (subdomainFilter === "DevOps / SRE" && !text.match(/devops|sre|terraform|ci\/cd|pipeline/i)) return false;
      if (subdomainFilter === "Data Engineering" && !text.match(/etl|pipeline|spark|hadoop|warehouse/i)) return false;
      if (subdomainFilter === "iOS / Android" && !text.match(/ios|android|swift|kotlin/i)) return false;
      if (subdomainFilter === "UI/UX Design" && !text.match(/ui|ux|design|wireframe/i)) return false;
    }

    // Level matching
    if (levelFilter !== "all") {
      const title = (j.title || "").toLowerCase();
      if (levelFilter.includes("Junior") && !title.match(/junior|entry|associate|l1/i)) return false;
      if (levelFilter.includes("Mid") && !title.match(/mid|l2/i) && title.match(/senior|lead|principal|staff|junior/i)) return false;
      if (levelFilter.includes("Senior") && !title.match(/senior|sr\b|l3/i)) return false;
      if (levelFilter.includes("Staff") && !title.match(/staff|lead|l4/i)) return false;
      if (levelFilter.includes("Principal") && !title.match(/principal|director|head|l5/i)) return false;
    }

    // Label matching
    if (labelFilter !== "all") {
      const text = `${j.title} ${j.salary} ${j.source} ${j.location || ""}`.toLowerCase();
      if (labelFilter === "Remote" && !j.remote && !text.match(/remote/i)) return false;
      if (labelFilter === "High Salary" && !j.salary?.match(/1\d\d|2\d\d/)) return false;
    }

    // Search query
    if (q) {
      const query = q.toLowerCase();
      const searchable = `${j.title} ${j.company} ${j.location || ""} ${j.source} ${j.platform} ${j.skills?.join(" ")}`.toLowerCase();
      if (!searchable.includes(query)) return false;
    }

    return true;
  };

  const mine = jobs.filter((j) => j.assignedTo === user.id && matchFilter(j));
  const dateFilteredJobs = mine.filter((job) => {
    if (statusFilter !== "all" && job.status !== statusFilter) return false;
    const jobDate = job.createdAt ? localDateInputValue(new Date(job.createdAt)) : "";
    if (!jobDate) return !startDate && !endDate;
    return (!startDate || jobDate >= startDate) && (!endDate || jobDate <= endDate);
  });
  const pageCount = pageSize === "all" ? 1 : Math.max(1, Math.ceil(dateFilteredJobs.length / Number(pageSize)));
  const currentPage = Math.min(page, pageCount);
  const pageJobs = pageSize === "all"
    ? dateFilteredJobs
    : dateFilteredJobs.slice((currentPage - 1) * Number(pageSize), currentPage * Number(pageSize));
  const allPageJobsSelected = pageJobs.length > 0 && pageJobs.every((job) => selectedJobIds.includes(job.id));

  const togglePageSelection = (checked) => {
    const pageIds = new Set(pageJobs.map((job) => job.id));
    setSelectedJobIds((current) => checked
      ? [...new Set([...current, ...pageIds])]
      : current.filter((id) => !pageIds.has(id)));
  };

  const toggleJobSelection = (id) => {
    setSelectedJobIds((current) => current.includes(id)
      ? current.filter((selectedId) => selectedId !== id)
      : [...current, id]);
  };

  const openCannotApplyDialog = (ids, reason = "") => {
    setCannotApplyJobIds(ids);
    setCannotApplyReason(reason);
    setShowCannotApplyDialog(true);
  };

  const openProofDialog = (job) => {
    setProofJobId(job.id);
    setProofFile(null);
    setProofResumeDocumentId(job.proof?.resumeDocumentId || "");
    setProofNotes(job.proof?.notes || "");
    setProofError("");
  };

  const closeProofDialog = () => {
    if (uploadingProof) return;
    setProofJobId(null);
    setProofFile(null);
    setProofResumeDocumentId("");
    setProofNotes("");
    setProofError("");
  };

  const selectProofFile = useCallback((file) => {
    if (!file) return;
    if (!proofImageTypes.has(file.type)) {
      setProofFile(null);
      setProofError("Choose a PNG, JPEG, WebP, or GIF screenshot.");
      return;
    }
    if (file.size > maxProofSize) {
      setProofFile(null);
      setProofError("Screenshot must be 10 MB or smaller.");
      return;
    }
    setProofFile(file);
    setProofError("");
  }, []);

  useEffect(() => {
    if (!proofFile) {
      setProofPreviewUrl("");
      return undefined;
    }
    const url = URL.createObjectURL(proofFile);
    setProofPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [proofFile]);

  const pasteProofScreenshot = useCallback((event) => {
    const imageItem = Array.from(event.clipboardData?.items || [])
      .find((item) => item.kind === "file" && proofImageTypes.has(item.type));
    const file = imageItem?.getAsFile();
    if (file) {
      event.preventDefault();
      selectProofFile(new File([file], file.name || "application-proof.png", { type: file.type }));
    }
  }, [selectProofFile]);

  useEffect(() => {
    if (proofJobId === null) return undefined;
    document.addEventListener("paste", pasteProofScreenshot);
    return () => document.removeEventListener("paste", pasteProofScreenshot);
  }, [proofJobId, pasteProofScreenshot]);

  const submitProof = async (event) => {
    event.preventDefault();
    if (!proofFile || proofJobId === null) {
      setProofError("Add a screenshot before saving the proof.");
      return;
    }
    setUploadingProof(true);
    try {
      const updated = await setProof(proofJobId, proofFile, {
        resumeDocumentId: proofResumeDocumentId,
        notes: proofNotes,
      });
      if (updated) {
        setSelectedJobIds((current) => current.filter((id) => id !== proofJobId));
        setProofJobId(null);
        setProofFile(null);
      }
    } finally {
      setUploadingProof(false);
    }
  };

  useEffect(() => {
    setPage(1);
  }, [platformFilter, sourceFilter, domainFilter, subdomainFilter, levelFilter, labelFilter, statusFilter, q, startDate, endDate, pageSize]);

  const hasActiveFilters =
    platformFilter !== "all" ||
    sourceFilter !== "all" ||
    domainFilter !== "all" ||
    subdomainFilter !== "all" ||
    levelFilter !== "all" ||
    labelFilter !== "all" ||
    statusFilter !== "not_applied" ||
    Boolean(startDate) ||
    Boolean(endDate) ||
    Boolean(q);

  const resetAllFilters = () => {
    setPlatformFilter("all");
    setSourceFilter("all");
    setDomainFilter("all");
    setSubdomainFilter("all");
    setLevelFilter("all");
    setLabelFilter("all");
    setStatusFilter("not_applied");
    setQ("");
    setStartDate("");
    setEndDate("");
  };

  const handleRefreshJobs = async () => {
    setRefreshing(true);
    try {
      await refreshJobs();
    } finally {
      setRefreshing(false);
    }
  };

  const submitCannotApply = async (event) => {
    event.preventDefault();
    setSavingCannotApply(true);
    try {
      const updated = await markCannotApply(cannotApplyJobIds, cannotApplyReason);
      if (updated) {
        setSelectedJobIds((current) => current.filter((id) => !cannotApplyJobIds.includes(id)));
        setShowCannotApplyDialog(false);
        setCannotApplyJobIds([]);
        setCannotApplyReason("");
      }
    } finally {
      setSavingCannotApply(false);
    }
  };

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
        <div>
          <h1 style={{ margin: "0 0 4px" }}>{user.name}</h1>
          <div className="mut">Profile workspace | Owner: {user.ownerEmail || "Administrator unavailable"}</div>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <span className="tag" style={{ background: "var(--royal-soft)", color: "var(--royal)", fontWeight: 600 }}>bidder</span>
          <span className="b g" style={{ fontSize: 12 }}>Connected</span>
        </div>
      </div>

      <div style={{ display: "flex", gap: 10, borderBottom: "1px solid var(--line)", marginBottom: 20 }}>
        <button
          className={`btn ${tab === "profile" ? "dark" : ""}`}
          style={{ borderRadius: "8px 8px 0 0" }}
          onClick={() => setTab("profile")}
        >
          Profile detail
        </button>
        <button
          className={`btn ${tab === "matched" ? "dark" : ""}`}
          style={{ borderRadius: "8px 8px 0 0" }}
          onClick={() => setTab("matched")}
        >
          Matched jobs
        </button>
        <button
          className={`btn ${tab === "jobs" ? "dark" : ""}`}
          style={{ borderRadius: "8px 8px 0 0" }}
          onClick={() => setTab("jobs")}
        >
          Today's Jobs ({dateFilteredJobs.length})
        </button>
      </div>

      {tab === "profile" && <ProfileWizard bidder={bidder} readOnly={true} />}

      {tab === "matched" && (
        <div className="card grid" style={{ padding: 24, gap: 12 }}>
          <h2 style={{ margin: 0 }}>Matched Jobs</h2>
          <div className="mut">Listings aligned with your profile skills and domain expertise.</div>
          {mine.length === 0 ? (
            <p className="mut">No matched jobs yet. Your administrator will allocate jobs matching your profile.</p>
          ) : (
            <div className="grid" style={{ gap: 12, marginTop: 12 }}>
              {mine.map((j) => (
                <div key={j.id} className="card" style={{ padding: 16, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <div>
                    <strong>{j.title}</strong>
                    <div className="mut">{j.company} • {j.location || "Location not listed"}{j.remote ? " • Remote" : ""} • {j.salary} • <span className="tag">{j.platform || "Direct"}</span>{j.listingStatus === "expired" ? " • Expired" : ""}</div>
                    {j.description && <div className="mut" style={{ maxWidth: 720, marginTop: 4 }}>{j.description.slice(0, 240)}</div>}
                  </div>
                  <div style={{ display: "flex", gap: 8 }}>
                    <ResumeDownloadButton bidder={bidder} job={j} />
                    <a className="btn" href={j.url} target="_blank" rel="noreferrer">Open link</a>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {tab === "jobs" && (
        <>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
            <div>
              <h2 style={{ margin: "0 0 4px" }}>Today's Jobs</h2>
              <div className="mut">Jobs pool for {user.name}.</div>
            </div>
            <button className="btn" type="button" onClick={handleRefreshJobs} disabled={refreshing}>
              {refreshing ? "Refreshing..." : "Refresh list"}
            </button>
          </div>
          {/* Multi-Filter Dropdown Toolbar */}
          <div className="card grid" style={{ padding: 16, gap: 12, marginBottom: 16 }}>
            <div className="filter-bar">
              {/* 1. All platforms */}
              <select className="filter-select" aria-label="Filter by platform" value={platformFilter} onChange={(e) => setPlatformFilter(e.target.value)}>
                <option value="all">All platforms</option>
                <option value="Lever">Lever</option>
                <option value="Greenhouse">Greenhouse</option>
                <option value="Workday">Workday</option>
                <option value="Workable">Workable</option>
                <option value="Ashby">Ashby</option>
                <option value="SmartRecruiters">SmartRecruiters</option>
                <option value="Jobvite">Jobvite</option>
                <option value="iCIMS">iCIMS</option>
                <option value="Other / Unknown">Other / Unknown</option>
              </select>

              {/* 2. All sources */}
              <select className="filter-select" aria-label="Filter by source" value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)}>
                <option value="all">All sources</option>
                <option value="Manual">Manual</option>
                <option value="Himalayas">Himalayas</option>
                <option value="Jaabz">Jaabz</option>
                <option value="Hiring Cafe">Hiring Cafe</option>
                <option value="Jooble">Jooble</option>
                <option value="Careerjet">Careerjet</option>
                <option value="Adzuna">Adzuna</option>
                <option value="Greenhouse">Greenhouse</option>
                <option value="Lever">Lever</option>
                <option value="Workable">Workable</option>
                <option value="Workday">Workday</option>
                <option value="Ashby">Ashby</option>
                <option value="SmartRecruiters">SmartRecruiters</option>
                <option value="Jobvite">Jobvite</option>
                <option value="iCIMS">iCIMS</option>
                <option value="LinkedIn">LinkedIn</option>
                <option value="Indeed">Indeed</option>
                <option value="Wellfound">Wellfound</option>
              </select>

              {/* 3. All domains */}
              <select className="filter-select" aria-label="Filter by domain" value={domainFilter} onChange={(e) => setDomainFilter(e.target.value)}>
                <option value="all">All domains</option>
                <option value="Product Engineering">Product Engineering</option>
                <option value="Data and AI">Data and AI</option>
                <option value="Cloud / Infrastructure">Cloud / Infrastructure</option>
                <option value="Mobile Engineering">Mobile Engineering</option>
                <option value="Design & Product">Design & Product</option>
                <option value="QA & Testing">QA & Testing</option>
              </select>

              {/* 4. All subdomains */}
              <select className="filter-select" aria-label="Filter by subdomain" value={subdomainFilter} onChange={(e) => setSubdomainFilter(e.target.value)}>
                <option value="all">All subdomains</option>
                <option value="Full Stack">Full Stack</option>
                <option value="Frontend">Frontend</option>
                <option value="Backend">Backend</option>
                <option value="AI/ML/GenAI">AI/ML/GenAI</option>
                <option value="DevOps / SRE">DevOps / SRE</option>
                <option value="Data Engineering">Data Engineering</option>
                <option value="iOS / Android">iOS / Android</option>
                <option value="UI/UX Design">UI/UX Design</option>
              </select>

              {/* 5. All levels */}
              <select className="filter-select" aria-label="Filter by level" value={levelFilter} onChange={(e) => setLevelFilter(e.target.value)}>
                <option value="all">All levels</option>
                <option value="Junior (L1)">Junior (L1)</option>
                <option value="Mid (L2)">Mid (L2)</option>
                <option value="Senior (L3)">Senior (L3)</option>
                <option value="Staff / Lead (L4)">Staff / Lead (L4)</option>
                <option value="Principal (L5)">Principal (L5)</option>
              </select>

              {/* 6. All labels */}
              <select className="filter-select" aria-label="Filter by label" value={labelFilter} onChange={(e) => setLabelFilter(e.target.value)}>
                <option value="all">All labels</option>
                <option value="Urgent">Urgent</option>
                <option value="Featured">Featured</option>
                <option value="Remote">Remote</option>
                <option value="Easy Apply">Easy Apply</option>
                <option value="High Salary">High Salary</option>
              </select>

              {/* 7. All statuses */}
              <select className="filter-select" aria-label="Filter by status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                <option value="all">All statuses</option>
                <option value="not_applied">Not applied</option>
                <option value="applied">Applied</option>
                <option value="cannot_apply">Cannot apply</option>
              </select>
            </div>

            {/* Search + Reset */}
            <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
              <input
                className="in"
                style={{ minHeight: 38, height: 38 }}
                aria-label="Search"
                placeholder="Search by title, company, skills, or source..."
                value={q}
                onChange={(e) => setQ(e.target.value)}
              />
              {hasActiveFilters && (
                <button
                  type="button"
                  className="btn"
                  style={{ minHeight: 38, height: 38, whiteSpace: "nowrap" }}
                  onClick={resetAllFilters}
                >
                  Reset filters
                </button>
              )}
            </div>
          </div>

          <div className="filter-bar" style={{ justifyContent: "space-between", marginBottom: 12 }}>
            <div className="filter-bar">
              <label className="mut">
                From
                <input
                  className="in"
                  type="date"
                  aria-label="Start date"
                  value={startDate}
                  max={endDate || undefined}
                  onChange={(e) => setStartDate(e.target.value)}
                  style={{ minHeight: 40, height: 40, width: 176, marginLeft: 8 }}
                />
              </label>
              <label className="mut">
                To
                <input
                  className="in"
                  type="date"
                  aria-label="End date"
                  value={endDate}
                  min={startDate || undefined}
                  onChange={(e) => setEndDate(e.target.value)}
                  style={{ minHeight: 40, height: 40, width: 176, marginLeft: 8 }}
                />
              </label>
            </div>
            <label className="mut" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              Jobs per page
              <select
                className="filter-select"
                aria-label="Jobs per page"
                value={pageSize}
                onChange={(e) => setPageSize(e.target.value)}
              >
                <option value="25">25 / page</option>
                <option value="50">50 / page</option>
                <option value="100">100 / page</option>
                <option value="all">All</option>
              </select>
            </label>
          </div>

          <div className="filter-bar" style={{ justifyContent: "space-between", marginBottom: 12, padding: 12, border: "1px solid var(--line)", borderRadius: 12 }}>
            <span className="mut" aria-live="polite">{selectedJobIds.length} selected</span>
            <div className="filter-bar">
              <button
                className="btn"
                type="button"
                disabled={selectedJobIds.length === 0}
                onClick={() => openCannotApplyDialog(selectedJobIds)}
              >
                Cannot apply
              </button>
              <button
                className="btn"
                type="button"
                disabled={selectedJobIds.length === 0}
                onClick={() => setSelectedJobIds([])}
              >
                Clear selection
              </button>
            </div>
          </div>

          {/* Jobs Table */}
          <div className="card">
            <div className="row hd" style={jobCols}>
              <input
                type="checkbox"
                aria-label="Select all jobs on this page"
                checked={allPageJobsSelected}
                onChange={(event) => togglePageSelection(event.target.checked)}
              />
              <span>Job title and company</span>
              <span>Platform & Source</span>
              <span>Salary</span>
              <span>Skills</span>
              <span>Status and proof</span>
              <span>Resume</span>
              <span>Link</span>
            </div>
            {dateFilteredJobs.length === 0 && <div className="row mut">No jobs match the selected filter criteria.</div>}
            {pageJobs.map((j) => (
              <div className="row" style={jobCols} key={j.id}>
                <input
                  type="checkbox"
                  aria-label={`Select ${j.title}`}
                  checked={selectedJobIds.includes(j.id)}
                  onChange={() => toggleJobSelection(j.id)}
                />
                <div>
                  <strong>{j.title}</strong>
                  <div className="mut">{j.company} • {j.location || "Location not listed"}{j.remote ? " • Remote" : ""}{j.listingStatus === "expired" ? " • Expired" : ""}</div>
                  {j.description && <div className="mut" style={{ fontSize: 12, marginTop: 3 }}>{j.description.slice(0, 180)}</div>}
                </div>
                <div>
                  <span className="tag" style={{ background: "var(--royal-soft)", color: "var(--royal)", fontWeight: 600 }}>
                    {j.platform || "Direct"}
                  </span>
                  <div className="mut" style={{ fontSize: 12, marginTop: 2 }}>{j.source}</div>
                </div>
                <span>{j.salary}</span>
                <div>{j.skills.map((s) => <span className="tag" key={s}>{s}</span>)}</div>
                <div className="grid" style={{ gap: 8 }}>
                  <select
                    className="in"
                    aria-label="Set status"
                    value={j.status}
                    onChange={(event) => {
                      if (event.target.value === "cannot_apply") {
                        openCannotApplyDialog([j.id], j.cannotApplyReason || "");
                      } else {
                        setStatus(j.id, event.target.value);
                      }
                    }}
                  >
                    {Object.entries(STATUS).map(([k, [label]]) => <option key={k} value={k}>{label}</option>)}
                  </select>
                  {j.cannotApplyReason && <span className="mut">{j.cannotApplyReason}</span>}
                  {j.proof ? <span className="mut">{j.proof.name} ({j.proof.state})</span> : null}
                  <button className="btn" type="button" onClick={() => openProofDialog(j)}>
                    {j.proof ? "Update proof" : "Upload proof"}
                  </button>
                </div>
                <div className="grid" style={{ gap: 8 }}>
                  <ResumeDownloadButton bidder={bidder} job={j} label="Download DOCX" />
                  <Link to={`/resume/${j.id}`} className="btn">Preview</Link>
                </div>
                <a className="btn" href={j.url} target="_blank" rel="noreferrer">Open</a>
              </div>
            ))}
          </div>
          {showCannotApplyDialog && (
            <div
              style={{ position: "fixed", inset: 0, zIndex: 1000, display: "grid", placeItems: "center", padding: 24, background: "rgba(10, 18, 32, 0.55)" }}
              onMouseDown={(event) => {
                if (event.target === event.currentTarget && !savingCannotApply) setShowCannotApplyDialog(false);
              }}
            >
              <form
                className="card grid"
                role="dialog"
                aria-modal="true"
                aria-labelledby="cannot-apply-title"
                onSubmit={submitCannotApply}
                style={{ width: "100%", maxWidth: 520, padding: 24, gap: 16, boxShadow: "0 20px 60px rgba(0,0,0,.25)" }}
              >
                <div>
                  <h2 id="cannot-apply-title" style={{ margin: "0 0 8px" }}>Mark as cannot apply</h2>
                  <div className="mut">
                    Optional note shared for {cannotApplyJobIds.length} selected {cannotApplyJobIds.length === 1 ? "job" : "jobs"}.
                  </div>
                </div>
                <label className="mut">
                  Why can’t you apply?
                  <textarea
                    className="in"
                    rows={4}
                    maxLength={2000}
                    value={cannotApplyReason}
                    onChange={(event) => setCannotApplyReason(event.target.value)}
                    placeholder="Add a note about why you cannot apply..."
                    style={{ minHeight: 100, padding: 10, marginTop: 6 }}
                  />
                </label>
                <div className="filter-bar" style={{ justifyContent: "flex-end" }}>
                  <button
                    className="btn"
                    type="button"
                    disabled={savingCannotApply}
                    onClick={() => setShowCannotApplyDialog(false)}
                  >
                    Cancel
                  </button>
                  <button className="btn dark" type="submit" disabled={savingCannotApply}>
                    {savingCannotApply ? "Saving..." : "Confirm"}
                  </button>
                </div>
              </form>
            </div>
          )}
          {proofJobId !== null && (
            <div
              style={{ position: "fixed", inset: 0, zIndex: 1000, display: "grid", placeItems: "center", padding: 24, background: "rgba(10, 18, 32, 0.65)" }}
              onMouseDown={(event) => {
                if (event.target === event.currentTarget) closeProofDialog();
              }}
            >
              <form
                className="card grid"
                role="dialog"
                aria-modal="true"
                aria-labelledby="proof-dialog-title"
                onSubmit={submitProof}
                style={{ width: "100%", maxWidth: 480, padding: 24, gap: 12, boxShadow: "0 20px 60px rgba(0,0,0,.25)" }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <h2 id="proof-dialog-title" style={{ margin: 0, fontSize: 18 }}>Upload application proof</h2>
                  <button className="btn" type="button" aria-label="Close upload proof dialog" disabled={uploadingProof} onClick={closeProofDialog}>×</button>
                </div>
                <div className="mut" style={{ fontSize: 12 }}>
                  {jobs.find((job) => job.id === proofJobId)?.title} · {jobs.find((job) => job.id === proofJobId)?.source}
                </div>
                <label className="mut">
                  Resume document ID (optional)
                  <input
                    className="in"
                    value={proofResumeDocumentId}
                    maxLength={120}
                    onChange={(event) => setProofResumeDocumentId(event.target.value)}
                  />
                </label>
                <label className="mut">Screenshot (required)</label>
                <div
                  role="button"
                  tabIndex={0}
                  aria-label="Drop, click to upload, or paste screenshot"
                  onClick={() => proofFileInput.current?.click()}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      proofFileInput.current?.click();
                    }
                  }}
                  onDragOver={(event) => event.preventDefault()}
                  onDrop={(event) => {
                    event.preventDefault();
                    selectProofFile(event.dataTransfer.files[0]);
                  }}
                  style={{
                    minHeight: 72,
                    padding: 12,
                    border: "1px dashed var(--royal)",
                    borderRadius: 8,
                    display: "grid",
                    placeItems: "center",
                    textAlign: "center",
                    cursor: "pointer",
                    background: "var(--royal-soft)",
                  }}
                >
                  {proofPreviewUrl ? (
                    <img src={proofPreviewUrl} alt="Screenshot selected for application proof" style={{ maxWidth: "100%", maxHeight: 180, objectFit: "contain" }} />
                  ) : (
                    <span>Drop, click to upload, or paste screenshot<br /><small>Use Snipping Tool, return here, and press Ctrl+V while this dialog is open.</small></span>
                  )}
                  <input
                    ref={proofFileInput}
                    type="file"
                    accept="image/png,image/jpeg,image/webp,image/gif"
                    hidden
                    onClick={(event) => event.stopPropagation()}
                    onChange={(event) => {
                      selectProofFile(event.target.files[0]);
                      event.target.value = "";
                    }}
                  />
                </div>
                {proofFile && <div className="mut" style={{ fontSize: 12 }}>{proofFile.name}</div>}
                {proofError && <div role="alert" className="b r">{proofError}</div>}
                <label className="mut">
                  Notes (optional)
                  <textarea
                    className="in"
                    rows={3}
                    maxLength={5000}
                    value={proofNotes}
                    onChange={(event) => setProofNotes(event.target.value)}
                    style={{ minHeight: 72, padding: 10, marginTop: 4 }}
                  />
                </label>
                <div className="filter-bar" style={{ justifyContent: "flex-end" }}>
                  <button className="btn" type="button" disabled={uploadingProof} onClick={closeProofDialog}>Cancel</button>
                  <button className="btn dark" type="submit" disabled={uploadingProof || !proofFile}>
                    {uploadingProof ? "Saving..." : "Save"}
                  </button>
                </div>
              </form>
            </div>
          )}
          <div className="filter-bar" style={{ justifyContent: "space-between", marginTop: 12 }}>
            <span className="mut">
              {dateFilteredJobs.length === 0
                ? "No jobs to show"
                : `Showing ${(currentPage - 1) * (pageSize === "all" ? dateFilteredJobs.length : Number(pageSize)) + 1}-${pageSize === "all" ? dateFilteredJobs.length : Math.min(currentPage * Number(pageSize), dateFilteredJobs.length)} of ${dateFilteredJobs.length}`}
            </span>
            {pageSize !== "all" && (
              <div className="filter-bar">
                <button className="btn" type="button" disabled={currentPage <= 1} onClick={() => setPage(currentPage - 1)}>
                  Previous
                </button>
                <span className="mut" aria-live="polite">Page {currentPage} of {pageCount}</span>
                <button className="btn" type="button" disabled={currentPage >= pageCount} onClick={() => setPage(currentPage + 1)}>
                  Next
                </button>
              </div>
            )}
          </div>
        </>
      )}
    </>
  );
}

export function Resume() {
  const { id } = useParams();
  const { user, jobs, bidders } = useApp();
  const job = jobs.find((j) => j.id === Number(id));
  const bidder = bidders.find((b) => b.id === (job?.assignedTo ?? user.id)) || user;
  if (!job) return <p>Job not found.</p>;
  if (!bidder) return <p className="mut">This job needs an assigned bidder profile before a resume can be generated.</p>;

  const tailored = buildTailoredResumeData(bidder, job);
  const mark = (s) => (tailored.matchingSkills.includes(s) ? <span className="hl">{s}</span> : s);

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
        <div>
          <h1>Tailored Resume Preview</h1>
          <div className="mut">Tailored for {job.title} at {job.company}. Highlighted skills match the job.</div>
        </div>
        <ResumeDownloadButton bidder={bidder} job={job} />
      </div>

      <div className="grid" style={{ gridTemplateColumns: "minmax(0,1fr) 280px", alignItems: "start", gap: 20 }}>
        <div className="card grid" style={{ padding: 36, gap: 8, lineHeight: 1.5, fontFamily: "Calibri, Arial, sans-serif" }}>
          <div style={{ textAlign: "center", borderBottom: "2px solid var(--royal)", paddingBottom: 12, marginBottom: 12 }}>
            <div style={{ color: "var(--royal)", fontSize: 26, fontWeight: 700 }}>{tailored.fullName}</div>
            <div style={{ fontSize: 11, fontWeight: 700, marginTop: 12 }}>{tailored.headline}</div>
            <div className="mut" style={{ fontSize: 11, marginTop: 4 }}>
              {[tailored.email, tailored.phone, tailored.location, tailored.linkedin, tailored.portfolio].filter(Boolean).join(" | ")}
            </div>
          </div>
          {tailored.summary && <div style={{ marginTop: 16 }}>
            <strong style={{ fontSize: 14, color: "var(--royal)" }}>Professional Summary</strong>
            <div style={{ marginTop: 4, color: "var(--ink)", fontSize: 14 }}>{tailored.summary}</div>
          </div>}
          {tailored.skillGroups.length > 0 && <div style={{ marginTop: 16 }}>
            <strong style={{ fontSize: 14, color: "var(--royal)" }}>Skills</strong>
            <div className="grid" style={{ gap: 8, marginTop: 4 }}>
              {tailored.skillGroups.map((group) => (
                <div key={group.label} style={{ fontSize: 14 }}>
                  <strong>{group.label} </strong>
                  {group.skills.map((skill, index) => (
                    <span key={skill}>{index ? ", " : ""}{mark(skill)}</span>
                  ))}
                </div>
              ))}
            </div>
          </div>}
          {tailored.experience.length > 0 && <div style={{ marginTop: 16 }}>
            <strong style={{ fontSize: 14, color: "var(--royal)" }}>Professional Experience</strong>
            <div className="grid" style={{ gap: 12, marginTop: 8 }}>
              {tailored.experience.map((exp, idx) => (
                <div key={idx} style={{ fontSize: 14 }}>
                  <strong>{exp.title}</strong>
                  <div><strong>{exp.company}</strong>{exp.location ? ` | ${exp.location}` : ""}</div>
                  {exp.dates && <div>{exp.dates}</div>}
                  <ul style={{ margin: "4px 0 0", paddingLeft: 28 }}>
                    {exp.bullets.map((bullet, bi) => (
                      <li key={bi}>{bullet}</li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          </div>}
          {tailored.education.length > 0 && <div style={{ marginTop: 16 }}>
            <strong style={{ fontSize: 14, color: "var(--royal)" }}>Education</strong>
            <div className="grid" style={{ gap: 8, marginTop: 8 }}>
              {tailored.education.map((education, index) => (
                <div key={index} style={{ fontSize: 14 }}>
                  <strong>{education.degree}</strong>
                  {education.institution && <div><strong>{education.institution}</strong></div>}
                  {education.dateRange && <div><strong>{education.dateRange}</strong></div>}
                </div>
              ))}
            </div>
          </div>}
        </div>

        <div className="card grid" style={{ padding: 20, gap: 12 }}>
          <strong>Actions</strong>
          <ResumeDownloadButton bidder={bidder} job={job} />
          <a className="btn" href={job.url} target="_blank" rel="noreferrer">
            Open job posting
          </a>
          <div className="mut" style={{ fontSize: 12, lineHeight: 1.4 }}>
            The DOCX follows the supplied Word resume layout and is tailored to this job posting.
          </div>
        </div>
      </div>
    </>
  );
}

export function Password() {
  const [done, setDone] = useState(false);
  const { changePassword } = useApp();
  return (
    <>
      <h1>Change password</h1>
      <form className="card grid" style={{ maxWidth: 440, padding: 28, gap: 16, marginTop: 16 }} onSubmit={async (e) => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        const saved = await changePassword(form.get("current"), form.get("next"));
        setDone(Boolean(saved));
      }}>
        <label className="mut">Current password<input className="in" name="current" type="password" required /></label>
        <label className="mut">New password<input className="in" name="next" type="password" required minLength={8} /></label>
        <button className="btn dark" type="submit">Save password</button>
        {done && <div role="status" className="b g">Password saved.</div>}
      </form>
    </>
  );
}

const allocCols = { gridTemplateColumns: "32px 2.2fr 1fr 1fr 1.6fr" };

export function Allocate() {
  const { jobs, bidders, allocate, runScrape, getJobsPerDay } = useApp();
  const [kw, setKw] = useState("full stack, fullstack, software engineer, web developer");
  const [location, setLocation] = useState("");
  const [countryCode, setCountryCode] = useState("");
  const [workplaceType, setWorkplaceType] = useState("any");
  const [postedWithinDays, setPostedWithinDays] = useState("1");
  const [boardUrlsText, setBoardUrlsText] = useState("");
  const [picked, setPicked] = useState([]);
  const [target, setTarget] = useState("");
  const [dateFilter, setDateFilter] = useState(() => localDateInputValue());
  const [jobsPerDay, setJobsPerDay] = useState([]);
  const [dailyTarget] = useState(90);
  const [jobsPerDayLoading, setJobsPerDayLoading] = useState(false);
  const [scraping, setScraping] = useState(false);
  useEffect(() => {
    if (!target && bidders.length) setTarget(bidders[0].id);
  }, [bidders, target]);
  useEffect(() => {
    let mounted = true;
    const load = async () => {
      setJobsPerDayLoading(true);
      try {
        const data = await getJobsPerDay();
        if (mounted && data) setJobsPerDay(data);
      } catch {
        // ignore
      } finally {
        if (mounted) setJobsPerDayLoading(false);
      }
    };
    load();
    return () => { mounted = false; };
  }, [getJobsPerDay]);
  const toggle = (id) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));

  const setFullstackKeywords = () => {
    setKw("full stack, fullstack, software engineer, web developer");
  };

  const todayCount = jobsPerDay.find((d) => {
    const today = new Date().toISOString().split("T")[0];
    return d.day === today;
  })?.count ?? 0;

  const filteredJobs = dateFilter
    ? jobs.filter((j) => j.createdAt && localDateInputValue(new Date(j.createdAt)) === dateFilter)
    : jobs;
  const handleScrape = async () => {
    setScraping(true);
    try {
      await runScrape({
        keywords: kw,
        location,
        countryCode: countryCode.trim() ? countryCode.trim().toLowerCase() : undefined,
        workplaceType,
        postedWithinDays: Number(postedWithinDays),
      }, boardUrlsText.split(/\r?\n/).map((url) => url.trim()).filter(Boolean));
    } finally {
      setScraping(false);
    }
  };
  const allocatableJobs = filteredJobs.filter((job) => job.listingStatus !== "expired");
  const allFilteredJobsSelected = allocatableJobs.length > 0 && allocatableJobs.every((job) => picked.includes(job.id));
  const toggleAllFilteredJobs = () => {
    const filteredJobIds = new Set(allocatableJobs.map((job) => job.id));
    setPicked((current) => allFilteredJobsSelected
      ? current.filter((id) => !filteredJobIds.has(id))
      : [...new Set([...current, ...filteredJobIds])]);
  };

  return (
    <>
      <h1>Scrape and allocate</h1>
      <div className="mut" style={{ marginTop: 4 }}>
        Only full-stack listings with a verifiable posting date inside the selected window are imported. Search includes public APIs and feeds for Adzuna, Jooble, Remotive, RemoteOK, Arbeitnow, Himalayas, and We Work Remotely RSS. Location is sent to supported providers and matched against returned job locations; work-arrangement filters include only listings explicitly labeled remote, hybrid, or on-site. Company board slugs can be added in backend/config/job_boards.json. For one-off ATS coverage, enter public board URLs for Greenhouse, Lever, Workable, Recruitee, Ashby, SmartRecruiters, Workday, Jobvite, or iCIMS. Requests use bounded retries and respect robots.txt where applicable.
      </div>

      <div className="card grid" style={{ padding: 16, marginBottom: 16, display: "flex", flexWrap: "wrap", alignItems: "center", gap: 16 }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <div className="mut">Jobs scraped today</div>
          <div style={{ fontSize: 32, fontWeight: 700, color: todayCount >= dailyTarget ? "var(--royal)" : "var(--danger)" }}>{todayCount}</div>
          <div className="mut" style={{ fontSize: 12 }}>{todayCount >= dailyTarget ? "Daily target met" : `${dailyTarget - todayCount} more to reach daily target (${dailyTarget})`}</div>
        </div>
        <div style={{ flex: 1, minWidth: 200, height: 8, background: "var(--navy)", borderRadius: 4, overflow: "hidden" }}>
          <div style={{ height: "100%", background: todayCount >= dailyTarget ? "var(--lime)" : "var(--royal)", width: `${Math.min(100, (todayCount / dailyTarget) * 100)}%` }} />
        </div>
        <label className="mut">Filter scraped jobs by date<input className="in" type="date" value={dateFilter} onChange={(e) => setDateFilter(e.target.value)} style={{ minHeight: 36, height: 36, width: 200 }} /></label>
      </div>
      <div className="card grid scrape-form" style={{ padding: 20, margin: "16px 0" }}>
        <div className="scrape-filter-grid">
          <label className="mut">Job title or keywords<input className="in" value={kw} onChange={(e) => setKw(e.target.value)} placeholder="full stack, software engineer" /></label>
          <label className="mut">Location<input className="in" value={location} onChange={(e) => setLocation(e.target.value)} placeholder="City, region, or country" /></label>
          <label className="mut">Work arrangement
            <select className="in" value={workplaceType} onChange={(e) => setWorkplaceType(e.target.value)}>
              <option value="any">Any arrangement</option>
              <option value="remote">Remote</option>
              <option value="hybrid">Hybrid</option>
              <option value="onsite">On-site / field</option>
            </select>
          </label>
          <label className="mut">Date posted
            <select className="in" value={postedWithinDays} onChange={(e) => setPostedWithinDays(e.target.value)}>
              <option value="1">Past 24 hours</option>
              <option value="7">Past 7 days</option>
              <option value="30">Past 30 days</option>
            </select>
          </label>
        </div>
        <div className="scrape-action-row">
          <label className="mut scrape-country-field">Adzuna country code (optional)
            <input className="in" value={countryCode} onChange={(e) => setCountryCode(e.target.value.replace(/[^a-z]/gi, "").slice(0, 2))} placeholder="e.g. ca, gb, au" aria-describedby="adzuna-country-help" />
            <span className="mut" id="adzuna-country-help" style={{ fontSize: 11 }}>Two-letter code; blank uses the backend default.</span>
          </label>
          <div className="scrape-buttons">
          <button className="btn dark" disabled={scraping} onClick={handleScrape}>
            {scraping ? "Scraping..." : "Run scrape"}
          </button>
          <button className="btn" onClick={setFullstackKeywords}>Fullstack roles</button>
          </div>
        </div>
        <label className="mut" style={{ gridColumn: "1 / -1" }}>
          Optional employer ATS board URLs (up to 20, one per line)
          <textarea
            className="in"
            style={{ minHeight: 88, padding: 10 }}
            value={boardUrlsText}
            onChange={(e) => setBoardUrlsText(e.target.value)}
            placeholder={"https://boards.greenhouse.io/company\nhttps://jobs.lever.co/company\nhttps://apply.workable.com/company\nhttps://company.recruitee.com\nhttps://company.wd5.myworkdayjobs.com/en-US/Careers\nhttps://jobs.ashbyhq.com/company\nhttps://jobs.smartrecruiters.com/company\nhttps://jobs.jobvite.com/company\nhttps://careers-company.icims.com/jobs/search"}
          />
        </label>
      </div>
      <div className="card">
        <div className="row hd" style={allocCols}>
          <input type="checkbox" aria-label="Select all jobs shown" title="Select all active jobs shown" checked={allFilteredJobsSelected} disabled={!allocatableJobs.length} onChange={toggleAllFilteredJobs} />
          <span>Job title and company</span><span>Salary</span><span>Source</span><span>Allocated to</span>
        </div>
        {filteredJobs.length === 0 && <div className="row mut">No jobs match the selected date filter.</div>}
        {filteredJobs.map((j) => (
          <div className="row" style={allocCols} key={j.id}>
            <input type="checkbox" aria-label={`Select ${j.title}`} checked={picked.includes(j.id)} disabled={j.listingStatus === "expired"} onChange={() => toggle(j.id)} />
            <div><strong>{j.title}</strong><div className="mut">{j.company} • {j.location || "Location not listed"}{j.remote ? " • Remote" : ""}{j.listingStatus === "expired" ? " • Expired" : ""}</div>{j.description && <div className="mut" style={{ fontSize: 12, marginTop: 3 }}>{j.description.slice(0, 180)}</div>}</div>
            <span>{j.salary}</span><span>{j.source}</span>
            <select className="in" aria-label="Allocate to" value={j.assignedTo ?? ""} disabled={j.listingStatus === "expired"} onChange={(e) => allocate([j.id], e.target.value || null)}>
              <option value="">Unassigned</option>{bidders.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
            </select>
          </div>
        ))}
      </div>
      {bidders.length === 0
        ? <p className="mut">No bidder accounts yet. <Link to="/admin/bidders">Add bidder accounts</Link> before allocating jobs.</p>
        : <div style={{ display: "flex", gap: 12, alignItems: "center", marginTop: 16 }}>
          <span className="mut">{picked.length} selected</span>
          <select className="in" style={{ width: 220 }} aria-label="Bidder" value={target} onChange={(e) => setTarget(e.target.value)}>{bidders.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select>
          <button className="btn dark" disabled={!picked.length || !target} onClick={async () => { await allocate(picked, target); setPicked([]); }}>Allocate selected jobs</button>
        </div>}
    </>
  );
}

export function ManualJobLinks() {
  const { addManualJobLinks } = useApp();
  const [linksText, setLinksText] = useState("");
  const [result, setResult] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const links = [...new Set(linksText.split(/\r?\n/).map((url) => url.trim()).filter(Boolean))];
  const tooManyLinks = links.length > 50;

  const handleImport = async () => {
    setSubmitting(true);
    setResult(null);
    try {
      const imported = await addManualJobLinks(links);
      if (imported) setResult(imported);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <>
      <h1>Add job links</h1>
      <p className="mut">
        Paste up to 50 public HTTPS job-page links, one per line. Pages must allow access in robots.txt
        and expose readable job details (JobPosting JSON-LD, SmartRecruiters metadata, or public Greenhouse job-board data).
        Links that cannot be read will be reported; a 403 or 429 skips later links on that host but does not stop unrelated links.
      </p>
      <div className="card grid" style={{ padding: 20, margin: "16px 0" }}>
        <label className="mut">
          Job links ({links.length}/50)
          <textarea
            className="in"
            style={{ minHeight: 220, padding: 10 }}
            value={linksText}
            onChange={(event) => setLinksText(event.target.value)}
            placeholder={"https://careers.example.com/jobs/123\nhttps://jobs.example.com/role/456"}
            aria-describedby="manual-job-link-help"
          />
        </label>
        <div className="mut" id="manual-job-link-help">
          Imported jobs appear in Scrape and allocate with source “Manual” and can be assigned like other jobs.
          Duplicate links already in the system are not added again.
        </div>
        {tooManyLinks && <div role="alert" className="b r">The limit is 50 links per import.</div>}
        <div>
          <button
            className="btn dark"
            disabled={!links.length || tooManyLinks || submitting}
            onClick={handleImport}
          >
            {submitting ? "Importing links..." : "Import job links"}
          </button>
        </div>
      </div>
      {result && (
        <section className="card" style={{ padding: 16 }} aria-live="polite">
          <h2>Import results</h2>
          <p className="mut">
            Added {result.added.length}; already in the job list {result.duplicates.length}; unable to import {result.failed.length}.
          </p>
          {result.stopped && <div role="alert" className="b r">{result.stopped}</div>}
          {result.added.length > 0 && (
            <ul>{result.added.map((job) => <li key={job.id}>{job.title} — {job.company}</li>)}</ul>
          )}
          {result.duplicates.length > 0 && (
            <details>
              <summary>View duplicate links</summary>
              <ul>{result.duplicates.map((job) => {
                const title = [job.title, job.company].filter(Boolean).join(" — ");
                return (
                  <li key={job.id}>
                    {title || (job.url
                      ? <a href={job.url} target="_blank" rel="noreferrer">{job.url}</a>
                      : "Existing job (details unavailable)")}
                  </li>
                );
              })}</ul>
            </details>
          )}
          {result.failed.length > 0 && (
            <details open>
              <summary>View links that were not imported</summary>
              <ul>
                {result.failed.map((failure, index) => (
                  <li key={`${failure.url}-${index}`}>
                    <span>{failure.url || "Invalid link"}</span>
                    {" — "}{failure.reason}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>
      )}
    </>
  );
}

export function Bidders() {
  const { bidders, saveBidder, createBidderInvitation, deleteBidder } = useApp();
  const [invitations, setInvitations] = useState([]);
  const [invitationLoadError, setInvitationLoadError] = useState("");
  const [sel, setSel] = useState("");
  const current = bidders.find((b) => b.id === sel);
  const [showAdd, setShowAdd] = useState(false);
  const [createdMsg, setCreatedMsg] = useState("");
  const [createdPassword, setCreatedPassword] = useState("");
  const [passwordCopyMsg, setPasswordCopyMsg] = useState("");
  const [copyMsg, setCopyMsg] = useState("");
  const [bidderLinkMsg, setBidderLinkMsg] = useState("");
  const [reissueFor, setReissueFor] = useState("");
  const [reissuePassword, setReissuePassword] = useState("");
  const [reissueError, setReissueError] = useState("");
  const [inviteFormError, setInviteFormError] = useState("");
  const [profileDraft, setProfileDraft] = useState(null);
  const [deletingBidder, setDeletingBidder] = useState(false);
  const [newBidder, setNewBidder] = useState({
    name: "",
    email: "",
    minSalary: 0,
    password: "",
    confirmPassword: "",
  });

  useEffect(() => {
    let active = true;
    api("/bidder-invitations")
      .then((items) => {
        if (active) setInvitations(items);
      })
      .catch((reason) => {
        if (active) setInvitationLoadError(reason instanceof Error ? reason.message : "Could not load bidder invitations.");
      });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (bidders.length && (!sel || !bidders.some((b) => b.id === sel))) {
      setSel(bidders[0].id);
    }
  }, [bidders, sel]);

  const pick = (b) => {
    setSel(b.id);
    setBidderLinkMsg("");
    setShowAdd(false);
  };

  const setNew = (k) => (e) => setNewBidder((value) => ({ ...value, [k]: e.target.value }));

  const beginProfileSetup = (e) => {
    e.preventDefault();
    setInviteFormError("");
    if (newBidder.password !== newBidder.confirmPassword) {
      setInviteFormError("Passwords do not match.");
      return;
    }
    setCreatedMsg("");
    const [firstName, ...lastName] = newBidder.name.trim().split(/\s+/);
    setProfileDraft({
      name: newBidder.name.trim(),
      email: newBidder.email.trim(),
      titles: "",
      minSalary: Number(newBidder.minSalary || 0),
      location: "",
      skills: "",
      profileData: {
        firstName,
        lastName: lastName.join(" "),
        email: newBidder.email.trim(),
        resumeHeadline: "",
        summary: "",
        skills: [],
        experience: [],
        education: [],
        expertise: [],
      },
    });
  };

  const finishProfileSetup = async (updatedBidder) => {
    const invitation = await createBidderInvitation({
      name: updatedBidder.name,
      email: updatedBidder.email,
      titles: updatedBidder.titles,
      minSalary: Number(newBidder.minSalary || 0),
      location: updatedBidder.location,
      skills: updatedBidder.skills,
      profileData: updatedBidder.profileData,
      password: newBidder.password,
    });
    if (invitation) {
      setInvitations((current) => [{
        id: invitation.id,
        name: updatedBidder.name,
        email: updatedBidder.email,
        expiresAt: invitation.expiresAt,
        expired: false,
        passwordProvided: true,
        token: invitation.token,
      }, ...current.filter((item) => item.email.toLowerCase() !== updatedBidder.email.toLowerCase())]);
      setCreatedPassword(newBidder.password);
      setPasswordCopyMsg("");
      setCopyMsg("");
      setNewBidder({ name: "", email: "", minSalary: 0, password: "", confirmPassword: "" });
      setProfileDraft(null);
      setShowAdd(false);
      setCreatedMsg(`Invitation created for ${updatedBidder.name} (${updatedBidder.email}). Share the link and give them the password separately.`);
    }
    return invitation;
  };

  const copyInvitation = async (token) => {
    setCopyMsg("");
    try {
      if (!navigator.clipboard) throw new Error("Clipboard access is unavailable in this browser.");
      const link = new URL("/accept-bidder-invitation", window.location.origin);
      link.searchParams.set("token", token);
      await navigator.clipboard.writeText(link.toString());
      setCopyMsg("Invitation link copied.");
    } catch (reason) {
      setCopyMsg(reason instanceof Error ? `Could not copy the link: ${reason.message}` : "Could not copy the link.");
    }
  };

  const copyCreatedPassword = async () => {
    setPasswordCopyMsg("");
    try {
      if (!navigator.clipboard) throw new Error("Clipboard access is unavailable in this browser.");
      await navigator.clipboard.writeText(createdPassword);
      setPasswordCopyMsg("Password copied. Share it separately from the invite link.");
    } catch (reason) {
      setPasswordCopyMsg(reason instanceof Error ? `Could not copy the password: ${reason.message}` : "Could not copy the password.");
    }
  };

  const copyBidderSignInLink = async () => {
    setBidderLinkMsg("");
    try {
      if (!navigator.clipboard) throw new Error("Clipboard access is unavailable in this browser.");
      await navigator.clipboard.writeText(new URL("/login", window.location.origin).toString());
      setBidderLinkMsg("Sign-in link copied. The bidder's existing password is unchanged.");
    } catch (reason) {
      setBidderLinkMsg(reason instanceof Error ? `Could not copy the sign-in link: ${reason.message}` : "Could not copy the sign-in link.");
    }
  };

  const reissueInvitation = async (invitation) => {
    setReissueError("");
    if (reissuePassword.length < 8) {
      setReissueError("Choose a password with at least 8 characters.");
      return;
    }
    try {
      const replacement = await api(`/bidder-invitations/${invitation.id}/reissue`, {
        method: "POST",
        body: JSON.stringify({ password: reissuePassword }),
      });
      setInvitations((current) => [{
        ...invitation,
        id: replacement.id,
        expiresAt: replacement.expiresAt,
        expired: false,
        passwordProvided: true,
        token: replacement.token,
      }, ...current.filter((item) => item.id !== invitation.id)]);
      setCreatedPassword(reissuePassword);
      setPasswordCopyMsg("");
      setCreatedMsg(`Invitation replaced for ${invitation.name}. Share the new link and give them the new password separately.`);
      setReissueFor("");
      setReissuePassword("");
    } catch (reason) {
      setReissueError(reason instanceof Error ? reason.message : "Could not replace the invitation.");
    }
  };

  const removeBidder = async () => {
    if (!current || !window.confirm(
      `Delete ${current.name}'s account? Assigned jobs will be unassigned, but their job records will be kept.`,
    )) return;
    setDeletingBidder(true);
    try {
      const deleted = await deleteBidder(current.id);
      if (deleted) {
        setInvitations((items) => items.filter((invitation) => invitation.email.toLowerCase() !== current.email.toLowerCase()));
        setSel("");
        setCreatedMsg(`${current.name}'s account was deleted.`);
      }
    } finally {
      setDeletingBidder(false);
    }
  };

  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
        <div>
          <h1>Bidders</h1>
          <div className="mut">Manage bidder profiles, view sign-in links, issue invitations, and set passwords.</div>
        </div>
        <button
          className={`btn ${showAdd ? "" : "dark"}`}
          type="button"
          onClick={() => {
            if (showAdd) {
              setShowAdd(false);
              setProfileDraft(null);
              setNewBidder({ name: "", email: "", minSalary: 0, password: "", confirmPassword: "" });
            } else {
              setShowAdd(true);
            }
            setCreatedMsg("");
            setInviteFormError("");
          }}
        >
          {showAdd ? "Close" : "+ Invite bidder"}
        </button>
      </div>

      {createdMsg && <div role="status" className="b g" style={{ marginBottom: 16 }}>{createdMsg}</div>}
      {createdPassword && (
        <div className="card grid bidder-invitation-card">
          <label className="mut">
            Admin-set bidder password (share separately from the invite link)
            <input className="in" type="text" readOnly value={createdPassword} onFocus={(event) => event.target.select()} />
          </label>
          <div className="bidder-invitation-actions">
            <button className="btn dark" type="button" onClick={copyCreatedPassword}>Copy password</button>
            <button className="btn" type="button" onClick={() => setCreatedPassword("")}>Hide password</button>
            {passwordCopyMsg && <span role={passwordCopyMsg.startsWith("Could not") ? "alert" : "status"} className="mut">{passwordCopyMsg}</span>}
          </div>
          <div className="mut">The app stores only a password hash. Share this password through a separate channel.</div>
        </div>
      )}
      {invitationLoadError && <div role="alert" className="login-alert login-alert-error">{invitationLoadError}</div>}
      <div className="card grid" style={{ padding: 20, marginTop: 16 }}>
        <h2 style={{ margin: 0 }}>Pending bidder invitations</h2>
        <div className="mut">Active links remain available here until used, revoked, or expired. Each link can be used once.</div>
        {invitations.length === 0 ? (
          <div className="mut">No pending invitations.</div>
        ) : invitations.map((invitation) => {
          const invitationLink = invitation.token
            ? new URL(`/accept-bidder-invitation?token=${encodeURIComponent(invitation.token)}`, window.location.origin).toString()
            : "";
          return (
            <div className="card grid" key={invitation.id} style={{ padding: 14, gap: 10 }}>
              <div>
                <strong>{invitation.name}</strong>
                <div className="mut">{invitation.email} · {invitation.expired ? "Expired" : `Expires ${new Date(invitation.expiresAt).toLocaleDateString()}`}</div>
              </div>
              {invitationLink ? (
                <label className="mut">
                  Invitation link
                  <input className="in" readOnly value={invitationLink} onFocus={(event) => event.target.select()} />
                </label>
              ) : (
                <div className="mut">This link needs to be replaced before it can be shared.</div>
              )}
              <div className="bidder-invitation-actions">
                {invitation.token && <button className="btn dark" type="button" onClick={() => copyInvitation(invitation.token)}>Copy invitation link</button>}
                <button
                  className="btn"
                  type="button"
                  onClick={() => {
                    setReissueFor(reissueFor === invitation.id ? "" : invitation.id);
                    setReissuePassword("");
                    setReissueError("");
                  }}
                >
                  {reissueFor === invitation.id ? "Cancel replacement" : "Replace link / set password"}
                </button>
                {copyMsg && <span role={copyMsg.startsWith("Could not") ? "alert" : "status"} className="mut">{copyMsg}</span>}
              </div>
              {reissueFor === invitation.id && (
                <div className="grid" style={{ gridTemplateColumns: "1fr auto", alignItems: "end", gap: 10 }}>
                  <label className="mut">
                    New password for bidder
                    <input className="in" type="password" minLength={8} maxLength={128} value={reissuePassword} onChange={(event) => setReissuePassword(event.target.value)} autoComplete="new-password" />
                  </label>
                  <button className="btn dark" type="button" onClick={() => reissueInvitation(invitation)}>Replace invitation</button>
                  {reissueError && <div role="alert" className="mut" style={{ gridColumn: "1 / -1" }}>{reissueError}</div>}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {showAdd ? (
        profileDraft ? (
          <div className="grid" style={{ gap: 12, marginTop: 16 }}>
            <div className="card" style={{ padding: 16 }}>
              <strong>Complete the bidder profile before creating the account</strong>
              <div className="mut" style={{ marginTop: 4 }}>
                The bidder will not be able to sign in until you save this profile. Use accurate experience and education details; those sections may be left blank when not applicable.
              </div>
            </div>
            <ProfileWizard
              key={profileDraft.email}
              bidder={profileDraft}
              onSave={finishProfileSetup}
              requireComplete
              saveLabel="Create bidder invitation"
              showPasswordField={false}
            />
            <button className="btn" type="button" onClick={() => setProfileDraft(null)}>Back to account details</button>
          </div>
        ) : (
          <form className="card grid" style={{ padding: 24, gap: 16, maxWidth: 640 }} onSubmit={beginProfileSetup}>
            <h2 style={{ margin: 0, fontSize: 20 }}>Invite a bidder</h2>
            <div className="mut">Set a password for the bidder, then complete their profile. The invite link activates the account; share the password separately.</div>
            <div className="grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
              <label className="mut">Full name *<input className="in" required value={newBidder.name} onChange={setNew("name")} placeholder="Jane Doe" /></label>
              <label className="mut">Email address *<input className="in" type="email" required value={newBidder.email} onChange={setNew("email")} placeholder="jane@example.com" /></label>
            </div>
            <label className="mut">Minimum salary (USD)<input className="in" type="number" min="0" value={newBidder.minSalary} onChange={setNew("minSalary")} /></label>
            <label className="mut">Password to give the bidder *<input className="in" type="password" required minLength={8} maxLength={128} value={newBidder.password} onChange={setNew("password")} autoComplete="new-password" /></label>
            <label className="mut">Confirm password *<input className="in" type="password" required minLength={8} maxLength={128} value={newBidder.confirmPassword} onChange={setNew("confirmPassword")} autoComplete="new-password" /></label>
            {inviteFormError && <div role="alert" className="login-alert login-alert-error">{inviteFormError}</div>}
            <div style={{ display: "flex", gap: 10, marginTop: 8 }}>
              <button className="btn dark" type="submit">Continue to profile</button>
              <button className="btn" type="button" onClick={() => {
                setShowAdd(false);
                setNewBidder({ name: "", email: "", minSalary: 0, password: "", confirmPassword: "" });
              }}>Cancel</button>
            </div>
          </form>
        )
      ) : bidders.length === 0 ? (
        <div className="card grid" style={{ padding: 24, marginTop: 16 }}>
          <p className="mut">No bidder accounts yet. Click <strong>"+ Add bidder"</strong> above to create one.</p>
        </div>
      ) : current ? (
        <div className="grid" style={{ gridTemplateColumns: "220px minmax(0,1fr)", alignItems: "start", marginTop: 16, gap: 16 }}>
          <div className="card grid" style={{ padding: 12, gap: 8 }}>
            <div className="mut" style={{ fontWeight: 600, padding: "4px 8px" }}>BIDDERS LIST</div>
            {bidders.map((b) => (
              <button
                key={b.id}
                className="btn"
                aria-pressed={b.id === sel}
                style={b.id === sel ? { background: "var(--royal-soft)", borderColor: "var(--royal)", fontWeight: 600 } : null}
                onClick={() => pick(b)}
              >
                {b.name}
              </button>
            ))}
          </div>

          <div>
            <div className="card grid" style={{ padding: 16, gap: 8, marginBottom: 16 }}>
              <strong>Sign-in link for {current.name}</strong>
              <div className="mut">This opens the standard sign-in page. It does not change the bidder's existing password.</div>
              <input
                className="in"
                readOnly
                aria-label={`${current.name} sign-in link`}
                value={new URL("/login", window.location.origin).toString()}
                onFocus={(event) => event.target.select()}
              />
              <div className="bidder-invitation-actions">
                <button className="btn dark" type="button" onClick={copyBidderSignInLink}>Copy sign-in link</button>
                {bidderLinkMsg && <span role={bidderLinkMsg.startsWith("Could not") ? "alert" : "status"} className="mut">{bidderLinkMsg}</span>}
              </div>
            </div>
            <ProfileWizard key={current.id} bidder={current} onSave={saveBidder} readOnly={false} />
            <div className="card grid" style={{ padding: 16, gap: 8, marginTop: 16 }}>
              <strong>Delete bidder</strong>
              <div className="mut">This removes the bidder account and unassigns their jobs. Job records are preserved.</div>
              <button className="btn" type="button" disabled={deletingBidder} onClick={removeBidder}>
                {deletingBidder ? "Deleting..." : "Delete bidder"}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}

const proofCols = { gridTemplateColumns: "1.2fr 2fr 1.2fr 1.1fr 1.6fr" };

export function Proofs() {
  const { jobs, bidders, review, getProof, refreshJobs } = useApp();
  const [preview, setPreview] = useState(null);
  const [refreshing, setRefreshing] = useState(false);
  useEffect(() => () => {
    if (preview?.url) URL.revokeObjectURL(preview.url);
  }, [preview]);
  const openProof = async (id) => {
    const blob = await getProof(id);
    if (blob) setPreview({ id, url: URL.createObjectURL(blob) });
  };
  const refreshList = async () => {
    setRefreshing(true);
    try {
      await refreshJobs();
    } finally {
      setRefreshing(false);
    }
  };
  const withProof = jobs.filter((j) => j.proof);
  return (
    <>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
        <div>
          <h1 style={{ margin: "0 0 4px" }}>Proof review</h1>
          <div className="mut">Check each screenshot against the job before approving.</div>
        </div>
        <button className="btn" type="button" disabled={refreshing} onClick={refreshList}>
          {refreshing ? "Refreshing..." : "Refresh list"}
        </button>
      </div>
      <div className="card">
        <div className="row hd" style={proofCols}><span>Bidder</span><span>Job title and company</span><span>Proof</span><span>Resume download</span><span>Decision</span></div>
        {withProof.length === 0 && <div className="row mut">No proofs uploaded yet.</div>}
        {withProof.map((j) => (
          <div className="row" style={proofCols} key={j.id}>
            <strong>{bidders.find((b) => b.id === j.assignedTo)?.name}</strong>
            <div><strong>{j.title}</strong><div className="mut">{j.company}</div></div>
            <div>
              <span className="mut">{j.proof.name}</span>
              {j.proof.resumeDocumentId && <div className="mut">Resume document ID: {j.proof.resumeDocumentId}</div>}
              {j.proof.notes && <div className="mut">Notes: {j.proof.notes}</div>}
              <div><button className="btn" onClick={() => openProof(j.id)}>View proof</button></div>
            </div>
            <div>
              {j.resumeDownloadedAt ? (
                <>
                  <span className="b g">Downloaded</span>
                  <div className="mut">{new Date(j.resumeDownloadedAt).toLocaleString()}</div>
                </>
              ) : <span className="b r">Not downloaded</span>}
            </div>
            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              {j.proof.state === "pending" ? <><button className="btn dark" onClick={() => review(j.id, "approved")}>Approve</button><button className="btn" onClick={() => review(j.id, "rejected")}>Reject</button></>
                : <span className={`b ${j.proof.state === "approved" ? "g" : "r"}`}>{j.proof.state}</span>}
            </div>
          </div>
        ))}
      </div>
      {preview && <div role="dialog" aria-modal="true" aria-label="Proof image" className="card grid" style={{ marginTop: 16, padding: 16 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <strong>Proof image</strong>
          <button className="btn" onClick={() => setPreview(null)}>Close</button>
        </div>
        <img src={preview.url} alt="Uploaded application proof" style={{ maxWidth: "100%", maxHeight: "70vh", objectFit: "contain" }} />
      </div>}
    </>
  );
}

export function Reports() {
  const { jobs, bidders, getJobsPerDay } = useApp();
  const stats = [["Assigned", jobs.filter((j) => j.assignedTo).length], ["Applied", jobs.filter((j) => j.status === "applied").length], ["Proofs pending", jobs.filter((j) => j.proof?.state === "pending").length], ["Cannot apply", jobs.filter((j) => j.status === "cannot_apply").length]];
  const [jobsPerDay, setJobsPerDay] = useState([]);
  const [dailyTarget] = useState(90);
  useEffect(() => {
    let mounted = true;
    const load = async () => {
      try {
        const data = await getJobsPerDay();
        if (mounted && data) setJobsPerDay(data);
      } catch {
        // ignore
      }
    };
    load();
    return () => { mounted = false; };
  }, [getJobsPerDay]);
  const totalScraped = jobsPerDay.reduce((sum, d) => sum + d.count, 0);
  const today = new Date().toISOString().split("T")[0];
  const todayCount = jobsPerDay.find((d) => d.day === today)?.count ?? 0;
  return (
    <>
      <h1>Reports</h1>
      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(160px,1fr))", margin: "16px 0" }}>
        {stats.map(([l, n]) => <div className="card" style={{ padding: 20 }} key={l}><div className="mut">{l}</div><div style={{ fontSize: 28, fontWeight: 600 }}>{n}</div></div>)}
        <div className="card" style={{ padding: 20 }}>
          <div className="mut">Total scraped</div>
          <div style={{ fontSize: 28, fontWeight: 600 }}>{totalScraped}</div>
        </div>
        <div className="card" style={{ padding: 20 }}>
          <div className="mut">Scraped today</div>
          <div style={{ fontSize: 28, fontWeight: 600, color: todayCount >= dailyTarget ? "var(--royal)" : "var(--danger)" }}>{todayCount}</div>
          <div className="mut" style={{ fontSize: 12 }}>{todayCount >= dailyTarget ? "Daily target met" : `${dailyTarget - todayCount} more to reach target (${dailyTarget})`}</div>
        </div>
      </div>
      <div className="card" style={{ marginTop: 16 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
          <h2 style={{ margin: 0, fontSize: 18 }}>Jobs scraped per day</h2>
          <span className="mut">Last {Math.min(jobsPerDay.length, 14)} days</span>
        </div>
        {jobsPerDay.length === 0 ? (
          <div className="row mut">No scraping activity recorded yet.</div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {jobsPerDay.slice(0, 14).map((d) => {
              const pct = totalScraped > 0 ? (d.count / totalScraped) * 100 : 0;
              const isToday = d.day === today;
              return (
                <div key={d.day} style={{ display: "flex", alignItems: "center", gap: 12, padding: 8, borderBottom: "1px solid var(--line)" }}>
                  <span style={{ width: 100, fontSize: 13, color: isToday ? "var(--royal)" : "var(--mut)", fontWeight: isToday ? 600 : 400 }}>{d.day}{isToday ? " (today)" : ""}</span>
                  <div style={{ flex: 1, height: 8, background: "var(--line)", borderRadius: 4, overflow: "hidden" }}>
                    <div style={{ height: "100%", background: isToday ? "var(--royal)" : "var(--navy)", width: `${Math.min(100, pct * 5)}%` }} />
                  </div>
                  <span style={{ width: 40, textAlign: "right", fontSize: 13, fontWeight: 600 }}>{d.count}</span>
                </div>
              );
            })}
          </div>
        )}
      </div>
      <div className="card">
        <div className="row hd" style={{ gridTemplateColumns: "1.4fr 1fr 1fr 2fr" }}><span>Bidder</span><span>Assigned</span><span>Applied</span><span>Progress</span></div>
        {bidders.map((b) => {
          const mine = jobs.filter((j) => j.assignedTo === b.id);
          const done = mine.filter((j) => j.status === "applied").length;
          return (
            <div className="row" style={{ gridTemplateColumns: "1.4fr 1fr 1fr 2fr" }} key={b.id}>
              <strong>{b.name}</strong><span>{mine.length}</span><span>{done}</span>
              <div style={{ height: 10, borderRadius: 5, background: "var(--line)" }}><div style={{ height: 10, borderRadius: 5, background: "var(--royal)", width: `${mine.length ? (done / mine.length) * 100 : 0}%` }} /></div>
            </div>
          );
        })}
      </div>
    </>
  );
}
