import { useEffect, useState } from "react";
import { CheckCircle, XCircle, LogIn, LogOut, Ban, AlertTriangle, RefreshCw } from "lucide-react";
import { apiRequest } from "../api";
import type { Reservation, User } from "../types";
import { formatDateTime, RES_STATUS_META, RISK_META } from "../utils";

interface ReservationsPageProps {
  user: User;
  onChanged: () => void;
}

export default function ReservationsPage({ user, onChanged }: ReservationsPageProps) {
  const isApprover = user.role !== "student";
  const [scope, setScope] = useState<"mine" | "pending" | "all">(isApprover ? "pending" : "mine");
  const [rows, setRows] = useState<Reservation[]>([]);
  const [commentMap, setCommentMap] = useState<Record<number, string>>({});
  const [notice, setNotice] = useState<{ type: "ok" | "err"; text: string } | null>(null);
  const [loading, setLoading] = useState(true);

  async function loadData(targetScope = scope) {
    setLoading(true);
    try {
      const data = await apiRequest<Reservation[]>(`/reservations?scope=${targetScope}`);
      setRows(data);
    } catch (err) {
      setNotice({ type: "err", text: err instanceof Error ? err.message : "加载失败" });
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadData(scope);
  }, [scope]);

  async function doAction(resId: number, action: string) {
    setNotice(null);
    try {
      await apiRequest(`/reservations/${resId}/action`, {
        method: "POST",
        body: JSON.stringify({ action, comment: commentMap[resId] || "" }),
      });
      setNotice({ type: "ok", text: `预约 #${resId} 已执行操作：${action}` });
      await loadData(scope);
      onChanged();
    } catch (err) {
      setNotice({ type: "err", text: err instanceof Error ? err.message : "操作失败" });
    }
  }

  async function handleSweepNoShow() {
    setNotice(null);
    try {
      const res = await apiRequest<{ released_count: number; grace_minutes: number }>("/reservations/sweep-no-show", {
        method: "POST",
      });
      setNotice({
        type: "ok",
        text: `爽约巡检完成（宽限 ${res.grace_minutes} 分钟）：自动释放 ${res.released_count} 条逾期预约并扣减对应信用分。`,
      });
      await loadData(scope);
      onChanged();
    } catch (err) {
      setNotice({ type: "err", text: err instanceof Error ? err.message : "巡检失败" });
    }
  }

  return (
    <div className="space-y-4">
      <div className="card-surface p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <button
            onClick={() => setScope("mine")}
            className={`px-3.5 py-1.5 rounded-lg text-xs font-medium ${
              scope === "mine" ? "bg-brand-600 text-white" : "bg-slate-100 text-slate-700"
            }`}
          >
            我的预约
          </button>
          {isApprover && (
            <>
              <button
                onClick={() => setScope("pending")}
                className={`px-3.5 py-1.5 rounded-lg text-xs font-medium ${
                  scope === "pending" ? "bg-brand-600 text-white" : "bg-slate-100 text-slate-700"
                }`}
              >
                待我审批队列
              </button>
              <button
                onClick={() => setScope("all")}
                className={`px-3.5 py-1.5 rounded-lg text-xs font-medium ${
                  scope === "all" ? "bg-brand-600 text-white" : "bg-slate-100 text-slate-700"
                }`}
              >
                全部预约记录
              </button>
            </>
          )}
        </div>
        <div className="flex items-center gap-2">
          {(user.role === "lab_admin" || user.role === "sys_admin") && (
            <button
              onClick={handleSweepNoShow}
              className="px-3 py-1.5 rounded-lg text-xs font-medium bg-amber-50 border border-amber-200 text-amber-800 hover:bg-amber-100 inline-flex items-center gap-1.5"
            >
              <AlertTriangle className="w-3.5 h-3.5" />
              执行爽约释放巡检
            </button>
          )}
          <button
            onClick={() => loadData(scope)}
            className="px-3 py-1.5 rounded-lg text-xs border border-slate-200 text-slate-600 hover:bg-slate-50 inline-flex items-center gap-1"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            刷新
          </button>
        </div>
      </div>

      {notice && (
        <div
          className={`p-3 rounded-lg border text-xs ${
            notice.type === "ok"
              ? "bg-emerald-50 border-emerald-200 text-emerald-700"
              : "bg-rose-50 border-rose-200 text-rose-700"
          }`}
        >
          {notice.text}
        </div>
      )}

      {loading ? (
        <div className="card-surface p-8 text-center text-sm text-slate-500">正在加载预约数据...</div>
      ) : rows.length === 0 ? (
        <div className="card-surface p-8 text-center text-sm text-slate-500">当前视图暂无预约记录</div>
      ) : (
        <div className="space-y-3">
          {rows.map((r) => {
            const st = RES_STATUS_META[r.status] || RES_STATUS_META.APPROVED;
            const risk = RISK_META[r.risk_level] || RISK_META.L1_NORMAL;
            const canMentorApprove = r.status === "PENDING_MENTOR" && (user.role === "mentor" || user.role === "sys_admin");
            const canAdminApprove = r.status === "PENDING_ADMIN" && (user.role === "lab_admin" || user.role === "sys_admin");
            const isOwnerOrAdmin = r.user_id === user.id || user.role === "lab_admin" || user.role === "sys_admin";

            return (
              <div key={r.id} className="card-surface p-4 space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2 mb-1">
                      <span className="font-mono text-xs text-slate-500">#{r.id}</span>
                      <span className="font-bold text-slate-900 text-sm">{r.instrument_name}</span>
                      <span className={`px-2 py-0.5 text-[11px] rounded-full border ${risk.color}`}>{risk.short}</span>
                      <span className={`px-2.5 py-0.5 text-[11px] font-medium rounded-full border ${st.color}`}>{st.label}</span>
                    </div>
                    <div className="text-xs text-slate-600">
                      申请人：<span className="font-medium">{r.user_name}</span> · 实验室：{r.lab_room} · 时段：
                      <span className="font-mono">{formatDateTime(r.start_time)} ~ {formatDateTime(r.end_time)}</span>
                    </div>
                    <div className="text-xs text-slate-500 mt-1">用途：{r.purpose}</div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {(canMentorApprove || canAdminApprove) && (
                      <input
                        placeholder="审批意见（可选）"
                        value={commentMap[r.id] || ""}
                        onChange={(e) => setCommentMap((prev) => ({ ...prev, [r.id]: e.target.value }))}
                        className="px-2.5 py-1.5 text-xs border border-slate-200 rounded-lg w-36"
                      />
                    )}
                    {canMentorApprove && (
                      <>
                        <button
                          onClick={() => doAction(r.id, "mentor_approve")}
                          className="px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs inline-flex items-center gap-1"
                        >
                          <CheckCircle className="w-3.5 h-3.5" /> 导师通过
                        </button>
                        <button
                          onClick={() => doAction(r.id, "mentor_reject")}
                          className="px-3 py-1.5 rounded-lg bg-rose-600 text-white text-xs inline-flex items-center gap-1"
                        >
                          <XCircle className="w-3.5 h-3.5" /> 驳回
                        </button>
                      </>
                    )}
                    {canAdminApprove && (
                      <>
                        <button
                          onClick={() => doAction(r.id, "admin_approve")}
                          className="px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs inline-flex items-center gap-1"
                        >
                          <CheckCircle className="w-3.5 h-3.5" /> 终审通过
                        </button>
                        <button
                          onClick={() => doAction(r.id, "admin_reject")}
                          className="px-3 py-1.5 rounded-lg bg-rose-600 text-white text-xs inline-flex items-center gap-1"
                        >
                          <XCircle className="w-3.5 h-3.5" /> 驳回
                        </button>
                      </>
                    )}
                    {r.status === "APPROVED" && isOwnerOrAdmin && (
                      <button
                        onClick={() => doAction(r.id, "checkin")}
                        className="px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs inline-flex items-center gap-1"
                      >
                        <LogIn className="w-3.5 h-3.5" /> 签到上机
                      </button>
                    )}
                    {r.status === "IN_USE" && isOwnerOrAdmin && (
                      <button
                        onClick={() => doAction(r.id, "checkout")}
                        className="px-3 py-1.5 rounded-lg bg-indigo-600 text-white text-xs inline-flex items-center gap-1"
                      >
                        <LogOut className="w-3.5 h-3.5" /> 签退归还
                      </button>
                    )}
                    {["PENDING_MENTOR", "PENDING_ADMIN", "APPROVED"].includes(r.status) && isOwnerOrAdmin && (
                      <button
                        onClick={() => doAction(r.id, "cancel")}
                        className="px-3 py-1.5 rounded-lg border border-slate-300 text-slate-600 text-xs inline-flex items-center gap-1"
                      >
                        <Ban className="w-3.5 h-3.5" /> 取消
                      </button>
                    )}
                  </div>
                </div>

                {r.affected_by_maintenance && (
                  <div className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-800 text-xs flex items-center gap-2">
                    <AlertTriangle className="w-4 h-4 shrink-0" />
                    <span>{r.maintenance_notice}</span>
                  </div>
                )}

                {r.approval_logs.length > 0 && (
                  <div className="flex flex-wrap gap-2 pt-2 border-t border-slate-100">
                    {r.approval_logs.map((lg) => (
                      <span
                        key={lg.id}
                        className="text-[11px] px-2.5 py-1 rounded-md bg-slate-50 border border-slate-200 text-slate-600"
                      >
                        [{lg.stage}] {lg.decision === "APPROVED" ? "通过" : "驳回"}：{lg.comment}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
