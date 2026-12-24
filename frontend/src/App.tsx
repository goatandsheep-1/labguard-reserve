import { useEffect, useState } from "react";
import { FlaskConical, CalendarClock, ShieldCheck, ClipboardList, Wrench, BarChart3, LogOut } from "lucide-react";
import { apiRequest, clearStoredTokens, getStoredToken } from "./api";
import type { User } from "./types";
import { ROLE_LABELS } from "./utils";
import LoginPage from "./pages/LoginPage";
import InstrumentsPage from "./pages/InstrumentsPage";
import SafetyPage from "./pages/SafetyPage";
import ReservationsPage from "./pages/ReservationsPage";
import TicketsPage from "./pages/TicketsPage";
import DashboardAuditPage from "./pages/DashboardAuditPage";

type TabKey = "instruments" | "safety" | "reservations" | "tickets" | "audit";

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [tab, setTab] = useState<TabKey>("instruments");

  async function refreshUser() {
    const token = getStoredToken();
    if (!token) {
      setUser(null);
      setChecking(false);
      return;
    }
    try {
      const me = await apiRequest<User>("/auth/me");
      setUser(me);
    } catch {
      clearStoredTokens();
      setUser(null);
    } finally {
      setChecking(false);
    }
  }

  useEffect(() => {
    refreshUser();
  }, []);

  function handleLogout() {
    clearStoredTokens();
    setUser(null);
  }

  if (checking) {
    return <div className="min-h-screen flex items-center justify-center text-slate-500 text-sm">正在初始化平台会话...</div>;
  }

  if (!user) {
    return <LoginPage onLogin={(u) => { setUser(u); setTab("instruments"); }} />;
  }

  const navItems: { key: TabKey; label: string; icon: typeof FlaskConical }[] = [
    { key: "instruments", label: "仪器目录与预约", icon: CalendarClock },
    { key: "safety", label: "安全准入测评", icon: ShieldCheck },
    { key: "reservations", label: "预约与审批工作台", icon: ClipboardList },
    { key: "tickets", label: "故障报修工单", icon: Wrench },
    { key: "audit", label: "运营看板与审计", icon: BarChart3 },
  ];

  const activeTitle = navItems.find((n) => n.key === tab)?.label || "仪器目录与预约";

  return (
    <div className="min-h-screen flex bg-[#f4f6fa]">
      <aside className="w-64 shrink-0 bg-slate-900 text-slate-200 flex flex-col">
        <div className="p-5 flex items-center gap-3 border-b border-slate-800">
          <div className="w-9 h-9 rounded-lg bg-brand-600 flex items-center justify-center">
            <FlaskConical className="w-5 h-5 text-white" />
          </div>
          <div>
            <div className="font-bold text-sm text-white tracking-wide">LabGuard Reserve</div>
            <div className="text-[11px] text-slate-400">仪器预约与安全准入</div>
          </div>
        </div>

        <nav className="flex-1 p-3 space-y-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = tab === item.key;
            return (
              <button
                key={item.key}
                onClick={() => setTab(item.key)}
                className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-sm font-medium transition ${
                  active ? "bg-brand-600 text-white shadow-sm" : "text-slate-300 hover:bg-slate-800 hover:text-white"
                }`}
              >
                <Icon className="w-4 h-4" />
                {item.label}
              </button>
            );
          })}
        </nav>

        <div className="p-4 border-t border-slate-800 space-y-3">
          <div className="rounded-lg bg-slate-800/80 p-3 text-xs">
            <div className="font-semibold text-white">{user.full_name}</div>
            <div className="text-slate-400 mt-0.5">{ROLE_LABELS[user.role]}</div>
            <div className="flex items-center justify-between mt-2 pt-2 border-t border-slate-700 text-[11px]">
              <span className="text-cyan-300">安全资质 L{user.highest_safety_level}</span>
              <span className="text-emerald-300">信用分 {user.credit_score}</span>
            </div>
          </div>
          <button
            onClick={handleLogout}
            className="w-full py-2 rounded-lg border border-slate-700 text-slate-300 hover:bg-slate-800 text-xs flex items-center justify-center gap-1.5"
          >
            <LogOut className="w-3.5 h-3.5" />
            退出登录
          </button>
        </div>
      </aside>

      <div className="flex-1 min-w-0 flex flex-col">
        <header className="h-14 bg-white border-b border-slate-200 px-6 flex items-center justify-between shrink-0">
          <div className="font-bold text-slate-900">{activeTitle}</div>
          <div className="text-xs text-slate-500">
            新疆大学智能科学与技术学院 · {user.lab_group}
          </div>
        </header>

        <main className="flex-1 p-5 overflow-y-auto">
          {tab === "instruments" && (
            <InstrumentsPage
              user={user}
              onGoSafety={() => setTab("safety")}
              onCreatedReservation={() => refreshUser()}
            />
          )}
          {tab === "safety" && <SafetyPage onQualificationChanged={() => refreshUser()} />}
          {tab === "reservations" && <ReservationsPage user={user} onChanged={() => refreshUser()} />}
          {tab === "tickets" && <TicketsPage user={user} />}
          {tab === "audit" && <DashboardAuditPage user={user} />}
        </main>
      </div>
    </div>
  );
}
