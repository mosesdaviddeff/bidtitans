import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "./api.js";
import { useApp } from "./store.jsx";

const GOOGLE_CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID || "";

export function GoogleSignInButton() {
  const { googleLogin } = useApp();
  const nav = useNavigate();
  const [message, setMessage] = useState("");
  const googleLoginRef = useRef(googleLogin);
  googleLoginRef.current = googleLogin;

  useEffect(() => {
    if (!GOOGLE_CLIENT_ID) return undefined;
    let active = true;
    const renderGoogleButton = () => {
      if (!active) return;
      const google = window.google;
      const container = document.getElementById("google-signin-button");
      if (!google?.accounts?.id || !container) {
        setMessage("Google Sign-In could not be loaded. Please try again later.");
        return;
      }
      google.accounts.id.initialize({
        client_id: GOOGLE_CLIENT_ID,
        callback: async ({ credential }) => {
          if (!credential) {
            setMessage("Google did not provide a sign-in credential.");
            return;
          }
          const success = await googleLoginRef.current(credential);
          if (success) nav("/");
        },
      });
      google.accounts.id.renderButton(container, {
        theme: "outline",
        size: "large",
        text: "continue_with",
        shape: "rectangular",
        width: Math.min(container.clientWidth || 320, 400),
      });
    };

    let script = document.getElementById("google-identity-services");
    if (window.google?.accounts?.id) {
      renderGoogleButton();
    } else if (script) {
      script.addEventListener("load", renderGoogleButton, { once: true });
    } else {
      script = document.createElement("script");
      script.id = "google-identity-services";
      script.src = "https://accounts.google.com/gsi/client";
      script.async = true;
      script.defer = true;
      script.addEventListener("load", renderGoogleButton, { once: true });
      script.addEventListener("error", () => {
        if (active) setMessage("Google Sign-In could not be loaded. Please try again later.");
      }, { once: true });
      document.head.appendChild(script);
    }

    return () => {
      active = false;
    };
  }, [nav]);

  return (
    GOOGLE_CLIENT_ID && (
      <div className="google-signin">
        <div id="google-signin-button" />
        {message && <p className="login-setup-error" role="alert">{message}</p>}
      </div>
    )
  );
}

export function RequestAdminAccess() {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const submit = async (event) => {
    event.preventDefault();
    setMessage("");
    setError("");
    setLoading(true);
    try {
      const result = await api("/auth/admin-access-requests", {
        method: "POST",
        body: JSON.stringify({ name, email }),
      });
      setMessage(result.message);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not submit the request.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <>
      <div className="login-form-heading">
        <span className="login-form-kicker">ADMIN ACCESS</span>
        <h1>Request access</h1>
        <p>An existing administrator must approve your request before you can create an account.</p>
      </div>
      {message && <div role="status" className="login-alert login-alert-success">{message}</div>}
      {error && <div role="alert" className="login-alert login-alert-error">{error}</div>}
      {!message && (
        <form className="login-form" onSubmit={submit}>
          <label className="login-field">
            <span>Full name</span>
            <input className="in" required maxLength={120} value={name} onChange={(event) => setName(event.target.value)} autoComplete="name" />
          </label>
          <label className="login-field">
            <span>Email address</span>
            <input className="in" type="email" required value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="email" />
          </label>
          <button className="btn dark login-submit" type="submit" disabled={loading}>
            {loading ? "Submitting request..." : <>Request admin access <span aria-hidden="true">→</span></>}
          </button>
        </form>
      )}
      <Link className="login-setup-link" to="/login">Back to sign in</Link>
    </>
  );
}

export function AcceptAdminInvitation() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") || "";
  const { acceptAdminInvitation, error: authError, clearError } = useApp();
  const nav = useNavigate();
  const [invitation, setInvitation] = useState(null);
  const [error, setError] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let active = true;
    if (!token) {
      setError("This invitation link is missing its token. Ask the administrator for a new link.");
      return () => { active = false; };
    }
    api("/auth/admin-invitation", { params: { token } })
      .then((details) => {
        if (active) setInvitation(details);
      })
      .catch((reason) => {
        if (active) setError(reason instanceof Error ? reason.message : "Could not verify this invitation.");
      });
    return () => { active = false; };
  }, [token]);

  const submit = async (event) => {
    event.preventDefault();
    setError("");
    clearError();
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setLoading(true);
    try {
      if (await acceptAdminInvitation(token, password)) nav("/");
    } finally {
      setLoading(false);
    }
  };

  return (
    <>
      <div className="login-form-heading">
        <span className="login-form-kicker">BIDTITANS ADMIN INVITATION</span>
        <h1>Create admin account</h1>
        <p>Set a password to activate your administrator account. You can also use Google Sign-In afterward.</p>
      </div>
      {(error || authError) && <div role="alert" className="login-alert login-alert-error">{error || authError}</div>}
      {!invitation && !error && <p className="mut">Verifying invitation…</p>}
      {invitation && (
        <>
          <div className="login-invited-identity">
            <strong>{invitation.name}</strong>
            <span>{invitation.email}</span>
            <small>This single-use link expires {new Date(invitation.expiresAt).toLocaleDateString()}.</small>
          </div>
          <form className="login-form" style={{ marginTop: 16 }} onSubmit={submit}>
            <label className="login-field">
              <span>Create password</span>
              <input className="in" type="password" required minLength={8} maxLength={128} value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="new-password" />
            </label>
            <label className="login-field">
              <span>Confirm password</span>
              <input className="in" type="password" required minLength={8} maxLength={128} value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} autoComplete="new-password" />
            </label>
            <button className="btn dark login-submit" type="submit" disabled={loading}>
              {loading ? "Creating account..." : <>Create administrator account <span aria-hidden="true">→</span></>}
            </button>
          </form>
        </>
      )}
      <Link className="login-setup-link" to="/login">Back to sign in</Link>
    </>
  );
}

export function AdminAccess() {
  const [requests, setRequests] = useState([]);
  const [invitations, setInvitations] = useState([]);
  const [loadError, setLoadError] = useState("");
  const [actionError, setActionError] = useState("");
  const [message, setMessage] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [createdInvitation, setCreatedInvitation] = useState(null);
  const [loading, setLoading] = useState(false);
  const [actionId, setActionId] = useState("");
  const [copyMessage, setCopyMessage] = useState("");

  const load = useCallback(async () => {
    const [nextRequests, nextInvitations] = await Promise.all([
      api("/admin-access-requests"),
      api("/admin-invitations"),
    ]);
    setRequests(nextRequests);
    setInvitations(nextInvitations);
    setLoadError("");
  }, []);

  useEffect(() => {
    load().catch((reason) => {
      setLoadError(reason instanceof Error ? reason.message : "Could not load admin access requests.");
    });
  }, [load]);

  const createInvitation = async (event) => {
    event.preventDefault();
    setActionError("");
    setMessage("");
    setLoading(true);
    try {
      const result = await api("/admin-invitations", {
        method: "POST",
        body: JSON.stringify({ name, email }),
      });
      setCreatedInvitation(result);
      setName("");
      setEmail("");
      setMessage(result.emailSent
        ? `Invitation email sent to ${result.email}.`
        : "Invitation created, but email could not be sent. Copy and share the invitation link below.");
      await load();
    } catch (reason) {
      setActionError(reason instanceof Error ? reason.message : "Could not create the admin invitation.");
    } finally {
      setLoading(false);
    }
  };

  const reviewRequest = async (request, action) => {
    setActionError("");
    setMessage("");
    setActionId(request.id);
    try {
      if (action === "approve") {
        const result = await api(`/admin-access-requests/${request.id}/approve`, { method: "POST" });
        setCreatedInvitation(result);
        setMessage(result.emailSent
          ? `Request approved and invitation email sent to ${result.email}.`
          : "Request approved, but email could not be sent. Copy and share the invitation link below.");
      } else {
        await api(`/admin-access-requests/${request.id}/reject`, { method: "POST" });
        setMessage(`Access request from ${request.email} rejected.`);
      }
      await load();
    } catch (reason) {
      setActionError(reason instanceof Error ? reason.message : "Could not review the access request.");
    } finally {
      setActionId("");
    }
  };

  const copyLink = async (token) => {
    setCopyMessage("");
    try {
      if (!navigator.clipboard) throw new Error("Clipboard access is unavailable in this browser.");
      const link = new URL("/accept-admin-invitation", window.location.origin);
      link.searchParams.set("token", token);
      await navigator.clipboard.writeText(link.toString());
      setCopyMessage("Invitation link copied.");
    } catch (reason) {
      setCopyMessage(reason instanceof Error ? `Could not copy the link: ${reason.message}` : "Could not copy the link.");
    }
  };

  const renderInvitation = (invitation) => {
    const link = invitation.token
      ? new URL(`/accept-admin-invitation?token=${encodeURIComponent(invitation.token)}`, window.location.origin).toString()
      : "";
    return (
      <div key={invitation.id} className="card grid" style={{ padding: 14, gap: 10 }}>
        <div>
          <strong>{invitation.name}</strong>
          <div className="mut">{invitation.email} · {invitation.expired ? "Expired" : `Expires ${new Date(invitation.expiresAt).toLocaleDateString()}`}</div>
        </div>
        {link
          ? <label className="mut">Invitation link<input className="in" readOnly value={link} onFocus={(event) => event.target.select()} /></label>
          : <div className="mut">This invitation has expired. Create a new invitation to give them access.</div>}
        {invitation.token && <button className="btn dark" type="button" onClick={() => copyLink(invitation.token)}>Copy invitation link</button>}
      </div>
    );
  };

  return (
    <>
      <div style={{ marginBottom: 16 }}>
        <h1>Admin access</h1>
        <div className="mut">Review access requests and invite new administrators.</div>
      </div>
      {loadError && <div role="alert" className="login-alert login-alert-error">{loadError}</div>}
      {actionError && <div role="alert" className="login-alert login-alert-error">{actionError}</div>}
      {message && <div role="status" className="login-alert login-alert-success">{message}</div>}
      {createdInvitation && renderInvitation(createdInvitation)}
      {copyMessage && <p role={copyMessage.startsWith("Could not") ? "alert" : "status"} className="mut">{copyMessage}</p>}

      <form className="card grid" style={{ padding: 20, gap: 16, marginTop: 16 }} onSubmit={createInvitation}>
        <h2 style={{ margin: 0 }}>Invite an administrator</h2>
        <div className="mut">We’ll email a single-use account setup link. If email delivery is unavailable, you can copy the link to share it yourself.</div>
        <div className="grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
          <label className="mut">Full name<input className="in" required maxLength={120} value={name} onChange={(event) => setName(event.target.value)} /></label>
          <label className="mut">Email address<input className="in" type="email" required value={email} onChange={(event) => setEmail(event.target.value)} /></label>
        </div>
        <button className="btn dark" type="submit" disabled={loading}>{loading ? "Creating invitation..." : "Invite administrator"}</button>
      </form>

      <section className="card grid" style={{ padding: 20, gap: 12, marginTop: 16 }}>
        <h2 style={{ margin: 0 }}>Pending access requests</h2>
        {requests.length === 0
          ? <div className="mut">No pending requests.</div>
          : requests.map((request) => (
            <div key={request.id} className="card admin-access-request">
              <div><strong>{request.name}</strong><div className="mut">{request.email} · Requested {new Date(request.createdAt).toLocaleDateString()}</div></div>
              <div className="bidder-invitation-actions">
                <button className="btn dark" type="button" disabled={Boolean(actionId)} onClick={() => reviewRequest(request, "approve")}>{actionId === request.id ? "Processing..." : "Approve and invite"}</button>
                <button className="btn" type="button" disabled={Boolean(actionId)} onClick={() => reviewRequest(request, "reject")}>Reject</button>
              </div>
            </div>
          ))}
      </section>

      <section className="card grid" style={{ padding: 20, gap: 12, marginTop: 16 }}>
        <h2 style={{ margin: 0 }}>Outstanding admin invitations</h2>
        {invitations.length === 0
          ? <div className="mut">No outstanding admin invitations.</div>
          : invitations.map(renderInvitation)}
      </section>
    </>
  );
}
