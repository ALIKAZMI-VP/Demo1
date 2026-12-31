import { Fragment, useEffect, useState } from "react";
import { api, logout, refresh, whenSignedOut } from "./api";
import { Appointments } from "./features/Appointments";
import { Branches } from "./features/Branches";
import { Customers } from "./features/Customers";
import { DashboardPage } from "./features/Dashboard";
import { AdminOverview, Enquiries } from "./features/AdminApp";
import { Landing } from "./features/Landing";
import { lastDoor, Login } from "./features/Login";
import { Messages } from "./features/Messages";
import { MyDay, MyLeavePage } from "./features/MyDay";
import { Plans } from "./features/Plans";
import { Platform } from "./features/Platform";
import { Products } from "./features/Products";
import { ProfilePage } from "./features/Profile";
import { Reports } from "./features/Reports";
import { Reviews } from "./features/Reviews";
import { Sales } from "./features/Sales";
import { Schedule } from "./features/Schedule";
import { Services } from "./features/Services";
import { MyPassword, Settings } from "./features/Settings";
import { StaffPage } from "./features/Staff";
import { Team } from "./features/Team";
import { APP } from "./brand";
import { Alerts, Branch, PlatformSummary, Session } from "./types";
import { can, errorText, Notice, useEvery, useLoad } from "./ui";

const PAGES: { key: string; label: string; needs: string; group?: string }[] = [
  { key: "dashboard", label: "Dashboard", needs: "workspace.read" },
  { key: "my", label: "My day", needs: "own.work" },
  { key: "appointments", label: "Appointments", needs: "appointments.manage" },
  { key: "messages", label: "Messages", needs: "appointments.manage" },
  { key: "sales", label: "Sales", needs: "billing.manage" },
  { key: "customers", label: "Customers", needs: "customers.manage" },
  { key: "reviews", label: "Reviews", needs: "customers.manage" },
  { key: "services", label: "Services", group: "Salon", needs: "workspace.read" },
  { key: "products", label: "Products", needs: "workspace.read" },
  { key: "plans", label: "Memberships", needs: "workspace.read" },
  { key: "staff", label: "Staff", needs: "workspace.read" },
  { key: "schedule", label: "Leave and attendance", needs: "appointments.manage" },
  { key: "branches", label: "Branches", needs: "workspace.read" },
  { key: "reports", label: "Reports", group: "Manage", needs: "reports.read" },
  { key: "profile", label: "Salon page", needs: "tenant.manage" },
  { key: "team", label: "Team logins", needs: "users.manage" },
  { key: "settings", label: "Settings", needs: "workspace.read" },
  { key: "platform", label: "All salons", needs: "platform.manage" },
];

/** A person who only does their own appointments. Made for a phone. */
const OWN_PAGES: typeof PAGES = [
  { key: "my", label: "My day", needs: "own.work" }, { key: "messages", label: "Messages", needs: "own.work" },
  { key: "leave", label: "Leave", needs: "own.work" }, { key: "password", label: "Password", needs: "own.work" },
];

/** The person who runs the whole system. */
const ADMIN_PAGES: typeof PAGES = [
  { key: "overview", label: "Overview", needs: "platform.manage" }, { key: "salons", label: "Salons", needs: "platform.manage" },
  { key: "enquiries", label: "Messages", needs: "platform.manage" }, { key: "password", label: "My password", needs: "platform.manage" },
];
const ADMIN_HOME = "system-admin"; // logins here belong to no salon

export default function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [starting, setStarting] = useState(true);
  const [problem, setProblem] = useState("");

  async function openSession() {
    setSession(await api<Session>("/session"));
    setProblem("");
  }

  useEffect(() => {
    whenSignedOut(() => { setSession(null); setProblem("Your session has ended. Please sign in again."); });
    refresh()
      .then((signedIn) => (signedIn ? openSession() : undefined))
      .catch((error) => setProblem(errorText(error)))
      .finally(() => setStarting(false));
  }, []);

  const front = window.location.pathname === "/";
  if (!session && front && (!starting || !lastDoor()) && !problem.startsWith("Your session")) return <Landing />;
  if (starting) return <main className="page"><p className="muted" role="status">Loading…</p></main>;
  if (!session) return <Login onSignedIn={openSession} problem={problem} />;
  const Screen = session.slug === ADMIN_HOME || (can(session, "platform.manage") && lastDoor() === "admin") ? AdminWork : can(session, "workspace.read") ? Workspace : OwnWork;
  return <Screen session={session} onChange={() => void openSession().catch(() => {})} onLogout={async () => {
    try { await logout(); window.history.replaceState(null, "", `/login/${lastDoor() || "manager"}`); setSession(null); setProblem(""); } catch (error) { setProblem(errorText(error)); }
  }} problem={problem} />;
}

type ScreenProps = { session: Session; onLogout: () => void; onChange: () => void; problem: string };

function usePage(pages: typeof PAGES) {
  const current = () => pages.find((page) => page.key === window.location.hash.slice(1).split("/")[0])?.key ?? pages[0]?.key;
  const [, setHash] = useState(window.location.hash);
  useEffect(() => {
    const change = () => setHash(window.location.hash);
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  return current();
}

function useAlerts() {
  const alerts = useLoad(() => api<Alerts>("/alerts"), []);
  useEvery(30, alerts.reload);
  const { unread = 0, leave_requests = 0 } = alerts.data ?? {};
  useEffect(() => { document.title = unread ? `(${unread}) ${APP}` : APP; }, [unread]);
  return { counts: { messages: unread, schedule: leave_requests } as Record<string, number>, reload: alerts.reload };
}

function Menu({ session, pages, page, counts, onLogout }: { session: Session; pages: typeof PAGES; page: string; counts: Record<string, number>; onLogout: () => void }) {
  return (
    <aside>
      <div className="brand">{APP}<span>{session.salon_name}</span></div>
      <nav aria-label="Main">
        {pages.map((item) => <Fragment key={item.key}>{item.group && <span className="group">{item.group}</span>}<a href={`#${item.key}`} aria-current={item.key === page ? "page" : undefined}>{item.label}{counts[item.key] > 0 && <b className="badge">{counts[item.key]}<span className="hidden"> waiting</span></b>}</a></Fragment>)}
      </nav>
      <div className="account">
        <strong>{session.user_name}</strong><span>{session.email}</span>
        <button className="secondary" onClick={onLogout}>Log out</button>
      </div>
    </aside>
  );
}

function AdminWork({ session, onLogout, problem }: ScreenProps) {
  const page = usePage(ADMIN_PAGES);
  const summary = useLoad(() => api<PlatformSummary>("/platform/summary"), []);
  useEvery(60, summary.reload);
  return (
    <div className="shell own">
      <Menu session={{ ...session, salon_name: "Super admin" }} pages={ADMIN_PAGES} page={page} counts={{ enquiries: summary.data?.new_enquiries ?? 0 }} onLogout={onLogout} />
      <main className="content"><Notice>{problem}</Notice>
        {page === "salons" ? <Platform /> : page === "enquiries" ? <Enquiries onChange={summary.reload} /> : page === "password" ? <MyPassword /> : <AdminOverview />}
      </main>
    </div>
  );
}

function OwnWork({ session, onLogout, problem }: ScreenProps) {
  const pages = OWN_PAGES.filter((item) => can(session, item.needs));
  const page = usePage(pages);
  const { counts, reload } = useAlerts();
  return (
    <div className="shell own">
      <Menu session={session} pages={pages} page={page} counts={counts} onLogout={onLogout} />
      <main className="content"><Notice>{problem}</Notice>
        {!pages.length ? <Notice tone="info">Your account has no access to this salon's workspace. Ask the salon owner.</Notice>
          : page === "messages" ? <Messages session={session} onRead={reload} /> : page === "leave" ? <MyLeavePage /> : page === "password" ? <MyPassword /> : <MyDay salon={session.salon_name} />}
      </main>
    </div>
  );
}

function Workspace({ session, onLogout, onChange, problem }: ScreenProps) {
  const pages = PAGES.filter((page) => session.permissions.includes(page.needs) && (page.key !== "my" || session.staff_id));
  const page = usePage(pages);
  const { counts, reload: reloadAlerts } = useAlerts();
  const [branchId, setBranchId] = useState("");
  const branches = useLoad(() => api<Branch[]>("/branches"), []);

  const active = (branches.data ?? []).filter((branch) => branch.active);
  const branch = active.find((item) => item.id === branchId) ?? active[0];
  const props = { session, branches: branches.data ?? [], reloadBranches: branches.reload };

  return (
    <div className="shell">
      <Menu session={session} pages={pages} page={page} counts={counts} onLogout={onLogout} />
      <main className="content">
        {active.length > 1 && ["dashboard", "appointments", "sales", "schedule"].includes(page) && (
          <label className="branch-picker">Branch
            <select value={branch?.id} onChange={(event) => setBranchId(event.target.value)}>
              {active.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>
        )}
        <Notice>{problem || branches.error}</Notice>
        {!branches.data ? !branches.error && <p className="muted" role="status">Loading…</p>
          : !pages.length ? <Notice tone="info">Your account has no access to this salon's workspace. Ask the salon owner.</Notice>
          : page === "customers" ? <Customers session={session} />
          : page === "services" ? <Services {...props} />
          : page === "products" ? <Products {...props} />
          : page === "plans" ? <Plans session={session} />
          : page === "reports" ? <Reports {...props} />
          : page === "reviews" ? <Reviews session={session} />
          : page === "profile" ? <ProfilePage session={session} />
          : page === "platform" ? <Platform />
          : page === "team" ? <Team session={session} />
          : page === "settings" ? <Settings session={session} onChange={onChange} />
          : page === "messages" ? <Messages session={session} onRead={reloadAlerts} />
          : page === "my" ? <MyDay salon={session.salon_name} />
          : page === "staff" ? <StaffPage {...props} />
          : page === "branches" ? <Branches {...props} />
          : !branch ? <Notice tone="info">There is no active branch. Open Branches to add or activate one.</Notice>
          : page === "appointments" ? <Appointments key={branch.id} session={session} branch={branch} />
          : page === "schedule" ? <Schedule key={branch.id} session={session} branch={branch} onDecided={reloadAlerts} />
          : page === "sales" ? <Sales key={branch.id} session={session} branch={branch} />
          : <DashboardPage key={branch.id} session={session} branch={branch} />}
      </main>
    </div>
  );
}
