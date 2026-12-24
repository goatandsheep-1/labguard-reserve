import { useEffect, useState } from "react";
import { ShieldCheck, BarChart3, AlertTriangle, Database, Users, CalendarCheck, Wrench } from "lucide-react";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, Cell } from "recharts";
import { apiRequest } from "../api";
import type { AuditLog, AuditVerifyResult, StatsOverview, User } from "../types";
import { canAccessAudit, formatDateTime, RES_STATUS_META } from "../utils";

interface DashboardAuditPageProps {
  user: User;
}

const CHART_COLORS = ["#2563eb", "#0ea5e9", "#6366f1", "#10b981", "#f59e0b", "#64748b"];

export default function DashboardAuditPage({ user }: DashboardAuditPageProps) {
  const [stats, setStats] = useState<StatsOverview | null>(null);
  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [verify, setVerify] = useState<AuditVerifyResult | null>(null);
  const [verifying, setVerifying] = useState(false);

  const allowAudit = canAccessAudit(user.role);

  useEffect(() => {
    apiRequest<StatsOverview>("/stats/overview").then(setStats);
    if (allowAudit) {
      apiRequest<AuditLog[]>("/audit/logs?limit=25").then(setLogs);
    }
  }, [allowAudit]);

  async function handleVerify() {
    setVerifying(true);
    try {
      const res = await apiRequest<AuditVerifyResult>("/audit/verify");
      setVerify(res);
    } finally {
      setVerifying(false);
    }
  }

  const statusChartData = (stats?.status_distribution || []).map((item) => ({
    name: RES_STATUS_META[item.status]?.label || item.status,
    count: item.count,
  }));

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="card-surface p-4 flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-brand-50 flex items-center justify-center text-brand-600">
            <Database className="w-5 h-5" />
          </div>
          <div>
            <div className="text-xs text-slate-500">纳管仪器总数</div>
            <div className="text-xl font-bold text-slate-900">{stats?.total_instruments ?? "-"}</div>
            <div className="text-[11px] text-emerald-600">可约 {stats?.available_instruments ?? 0} 台</div>
          </div>
        </div>
        <div className="card-surface p-4 flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-indigo-50 flex items-center justify-center text-indigo-600">
            <CalendarCheck className="w-5 h-5" />
          </div>
          <div>
            <div className="text-xs text-slate-500">累计预约单</div>
            <div className="text-xl font-bold text-slate-900">{stats?.total_reservations ?? "-"}</div>
            <div className="text-[11px] text-slate-500">平均信用分 {stats?.avg_credit_score ?? 100}</div>
          </div>
        </div>
        <div className="card-surface p-4 flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-emerald-50 flex items-center justify-center text-emerald-600">
            <Users className="w-5 h-5" />
          </div>
          <div>
            <div className="text-xs text-slate-500">安全准入通过率</div>
            <div className="text-xl font-bold text-slate-900">{stats?.safety_pass_rate ?? 0}%</div>
            <div className="text-[11px] text-slate-500">注册用户 {stats?.total_users ?? 0} 人</div>
          </div>
        </div>
        <div className="card-surface p-4 flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-amber-50 flex items-center justify-center text-amber-600">
            <Wrench className="w-5 h-5" />
          </div>
          <div>
            <div className="text-xs text-slate-500">未关闭故障工单</div>
            <div className="text-xl font-bold text-slate-900">{stats?.open_tickets ?? 0}</div>
            <div className="text-[11px] text-amber-700">维护中 {stats?.maintenance_instruments ?? 0} 台</div>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="card-surface p-5">
          <h4 className="font-semibold text-sm text-slate-900 mb-3 flex items-center gap-1.5">
            <BarChart3 className="w-4 h-4 text-brand-600" />
            预约状态分布
          </h4>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={statusChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="count" radius={[6, 6, 0, 0]}>
                  {statusChartData.map((_, idx) => (
                    <Cell key={idx} fill={CHART_COLORS[idx % CHART_COLORS.length]} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="card-surface p-5">
          <h4 className="font-semibold text-sm text-slate-900 mb-3 flex items-center gap-1.5">
            <BarChart3 className="w-4 h-4 text-indigo-600" />
            仪器热度排行（TOP 6）
          </h4>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={stats?.instrument_usage || []} layout="vertical" margin={{ left: 16 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11 }} />
                <YAxis type="category" dataKey="code" width={72} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="reservations" fill="#2563eb" radius={[0, 6, 6, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {allowAudit && (
        <div className="card-surface p-5">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
            <div>
              <h4 className="font-bold text-sm text-slate-900 flex items-center gap-1.5">
                <ShieldCheck className="w-4 h-4 text-emerald-600" />
                SHA-256 哈希链防篡改操作审计日志
              </h4>
              <p className="text-xs text-slate-500 mt-0.5">每条关键写操作均串联前驱记录摘要，任何篡改或删除均可立即检出</p>
            </div>
            <button
              onClick={handleVerify}
              disabled={verifying}
              className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-medium inline-flex items-center gap-1.5"
            >
              <ShieldCheck className="w-4 h-4" />
              {verifying ? "校验中..." : "一键校验哈希链完整性"}
            </button>
          </div>

          {verify && (
            <div
              className={`mb-4 p-3 rounded-lg border text-xs flex items-center gap-2 ${
                verify.valid
                  ? "bg-emerald-50 border-emerald-200 text-emerald-800"
                  : "bg-rose-50 border-rose-200 text-rose-800"
              }`}
            >
              {verify.valid ? <ShieldCheck className="w-4 h-4" /> : <AlertTriangle className="w-4 h-4" />}
              <span>
                {verify.reason}（已核验 {verify.verified_records}/{verify.total_records} 条记录）
                {verify.head_hash && <span className="font-mono ml-2">链头：{verify.head_hash.slice(0, 16)}…</span>}
              </span>
            </div>
          )}

          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="py-2 pr-3">ID</th>
                  <th className="py-2 pr-3">时间</th>
                  <th className="py-2 pr-3">操作人</th>
                  <th className="py-2 pr-3">动作</th>
                  <th className="py-2 pr-3">对象</th>
                  <th className="py-2 pr-3">变更摘要</th>
                  <th className="py-2">记录摘要 (SHA-256)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {logs.map((lg) => (
                  <tr key={lg.id} className="hover:bg-slate-50">
                    <td className="py-2 pr-3 font-mono text-slate-500">#{lg.id}</td>
                    <td className="py-2 pr-3 font-mono whitespace-nowrap">{formatDateTime(lg.created_at)}</td>
                    <td className="py-2 pr-3 font-medium text-slate-800">{lg.actor_name}</td>
                    <td className="py-2 pr-3">
                      <span className="px-2 py-0.5 rounded bg-brand-50 text-brand-700 font-mono text-[10px]">{lg.action}</span>
                    </td>
                    <td className="py-2 pr-3 font-mono text-slate-600">{lg.target_type}:{lg.target_id}</td>
                    <td className="py-2 pr-3 text-slate-600 max-w-xs truncate" title={lg.after_summary}>{lg.after_summary}</td>
                    <td className="py-2 font-mono text-[11px] text-slate-500">{lg.record_hash.slice(0, 14)}…</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
