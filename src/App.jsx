import { Routes, Route, Navigate, NavLink, Outlet, useNavigate } from "react-router-dom";
import { useApp } from "./store.jsx";
import { Login, LoginLayout, AdminSetup, AcceptBidderInvitation, ResetPassword, Jobs, Resume, Password, Allocate, ManualJobLinks, Bidders, Proofs, Reports } from "./pages.jsx";
import { AcceptAdminInvitation, AdminAccess, RequestAdminAccess } from "./adminAuth.jsx";

function Layout() {
  const { user, logout, ready, error, clearError } = useApp();
  const nav = useNavigate();
  if (!ready) return <div className="main mut">Restoring session…</div>;
  if (!user) return <Navigate to="/login" replace />;
  const links = user.role === "admin"
    ? [["/admin", "Scrape and allocate"], ["/admin/manual-jobs", "Add job links"], ["/admin/bidders", "Bidders"], ["/admin/access", "Admin access"], ["/admin/proofs", "Proof review"], ["/admin/reports", "Reports"]]
    : [["/jobs", "Todays jobs"]];
  return (
    <div className="shell">
      <aside className="side">
        <div className="brand">{user.role === "admin" ? "BIDTITANS ADMIN" : "JOB FILLER"}</div>
        <nav aria-label="Main">{links.map(([to, label]) => <NavLink key={to} to={to} end>{label}</NavLink>)}</nav>
      </aside>
      <div>
        <header className="top">
          <span className="mut">{user.name}</span>
          <button className="btn" onClick={() => nav("/password")}>Change password</button>
          <button className="btn" onClick={() => { logout(); nav("/login"); }}>Logout</button>
        </header>
        <main className="main">
          {error && <div role="alert" className="b r" style={{ marginBottom: 16 }}><span>{error}</span> <button className="btn" onClick={clearError}>Dismiss</button></div>}
          <Outlet />
        </main>
      </div>
    </div>
  );
}

function Home() {
  const { user } = useApp();
  return <Navigate to={user?.role === "admin" ? "/admin" : "/jobs"} replace />;
}

function AdminOnly({ children }) {
  const { user } = useApp();
  return user?.role === "admin" ? children : <Navigate to="/jobs" replace />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/setup-admin" element={<AdminSetup />} />
      <Route path="/request-admin-access" element={<LoginLayout><RequestAdminAccess /></LoginLayout>} />
      <Route path="/accept-admin-invitation" element={<LoginLayout><AcceptAdminInvitation /></LoginLayout>} />
      <Route path="/accept-bidder-invitation" element={<AcceptBidderInvitation />} />
      <Route path="/reset-password" element={<ResetPassword />} />
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="jobs" element={<Jobs />} />
        <Route path="resume/:id" element={<Resume />} />
        <Route path="password" element={<Password />} />
        <Route path="admin" element={<AdminOnly><Allocate /></AdminOnly>} />
        <Route path="admin/manual-jobs" element={<AdminOnly><ManualJobLinks /></AdminOnly>} />
        <Route path="admin/bidders" element={<AdminOnly><Bidders /></AdminOnly>} />
        <Route path="admin/access" element={<AdminOnly><AdminAccess /></AdminOnly>} />
        <Route path="admin/proofs" element={<AdminOnly><Proofs /></AdminOnly>} />
        <Route path="admin/reports" element={<AdminOnly><Reports /></AdminOnly>} />
      </Route>
    </Routes>
  );
}
