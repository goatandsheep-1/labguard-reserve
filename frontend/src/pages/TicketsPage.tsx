import React, { useEffect, useState } from "react";
import { Wrench, AlertCircle, CheckCircle2, PlusCircle } from "lucide-react";
import { apiRequest } from "../api";
import type { Instrument, Ticket, User } from "../types";
import { formatDateTime, TICKET_STATUS_META } from "../utils";

interface TicketsPageProps {
  user: User;
}

export default function TicketsPage({ user }: TicketsPageProps) {
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [instrumentId, setInstrumentId] = useState<number>(0);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [severity, setSeverity] = useState<"LOW" | "MEDIUM" | "HIGH" | "CRITICAL">("MEDIUM");
  const [wStart, setWStart] = useState("");
  const [wEnd, setWEnd] = useState("");
  const [notice, setNotice] = useState<string>("");

  const isAdmin = user.role === "lab_admin" || user.role === "sys_admin";

  async function loadAll() {
    const [ts, insts] = await Promise.all([
      apiRequest<Ticket[]>("/tickets"),
      apiRequest<Instrument[]>("/instruments"),
    ]);
    setTickets(ts);
    setInstruments(insts);
    if (insts.length > 0 && instrumentId === 0) {
      setInstrumentId(insts[0].id);
    }
  }

  useEffect(() => {
    loadAll();
  }, []);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setNotice("");
    const res = await apiRequest<Ticket>("/tickets", {
      method: "POST",
      body: JSON.stringify({
        instrument_id: instrumentId,
        title,
        description,
        severity,
        window_start: wStart ? new Date(wStart).toISOString() : null,
        window_end: wEnd ? new Date(wEnd).toISOString() : null,
      }),
    });
    setNotice(`故障工单 #${res.id} 已提交，自动识别受影响预约 ${res.affected_reservation_count} 条并同步锁定维护窗。`);
    setTitle("");
    setDescription("");
    setWStart("");
    setWEnd("");
    await loadAll();
  }

  async function updateStatus(id: number, status: string) {
    await apiRequest(`/tickets/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status, resolution_note: status === "RESOLVED" ? "设备已修复并完成点检" : "维修团队处理中" }),
    });
    await loadAll();
  }

  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
      <div className="xl:col-span-4 card-surface p-5 h-fit">
        <h3 className="font-bold text-slate-900 text-sm mb-3 flex items-center gap-1.5">
          <PlusCircle className="w-4 h-4 text-brand-600" />
          提交故障报修与维护窗口（CR-03）
        </h3>
        <form onSubmit={handleCreate} className="space-y-3">
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">故障仪器</label>
            <select
              value={instrumentId}
              onChange={(e) => setInstrumentId(Number(e.target.value))}
              className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg bg-white"
            >
              {instruments.map((inst) => (
                <option key={inst.id} value={inst.id}>
                  {inst.code} · {inst.name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">故障标题</label>
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              required
              minLength={3}
              placeholder="如：激光器光路漂移需停机校准"
              className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">严重程度</label>
            <select
              value={severity}
              onChange={(e) => setSeverity(e.target.value as typeof severity)}
              className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg bg-white"
            >
              <option value="LOW">LOW - 轻微异常</option>
              <option value="MEDIUM">MEDIUM - 一般故障</option>
              <option value="HIGH">HIGH - 严重故障（自动停约）</option>
              <option value="CRITICAL">CRITICAL - 紧急安全隐患</option>
            </select>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">维护开始（可选）</label>
              <input type="datetime-local" value={wStart} onChange={(e) => setWStart(e.target.value)} className="w-full px-2 py-1.5 text-[11px] border border-slate-200 rounded-lg" />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 mb-1">维护结束（可选）</label>
              <input type="datetime-local" value={wEnd} onChange={(e) => setWEnd(e.target.value)} className="w-full px-2 py-1.5 text-[11px] border border-slate-200 rounded-lg" />
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">详细描述</label>
            <textarea
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              rows={3}
              className="w-full px-3 py-2 text-xs border border-slate-200 rounded-lg"
              placeholder="描述故障现象、报错代码及安全处置情况"
            />
          </div>
          {notice && <div className="p-2.5 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-700">{notice}</div>}
          <button type="submit" className="w-full py-2.5 rounded-lg bg-brand-600 text-white text-xs font-medium hover:bg-brand-700">
            提交工单并联动预警
          </button>
        </form>
      </div>

      <div className="xl:col-span-8 space-y-3">
        <div className="card-surface p-4 flex items-center justify-between">
          <h3 className="font-bold text-slate-900 text-sm flex items-center gap-1.5">
            <Wrench className="w-4 h-4 text-amber-600" />
            故障报修与维护记录（共 {tickets.length} 条）
          </h3>
          <span className="text-xs text-slate-500">工单全部解决后仪器自动恢复可预约</span>
        </div>

        {tickets.map((t) => {
          const st = TICKET_STATUS_META[t.status] || TICKET_STATUS_META.OPEN;
          return (
            <div key={t.id} className="card-surface p-4 space-y-2">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2 mb-1">
                    <span className="text-xs font-mono text-slate-500">#{t.id}</span>
                    <span className="font-bold text-sm text-slate-900">{t.title}</span>
                    <span className={`px-2 py-0.5 text-[11px] rounded-full border ${st.color}`}>{st.label}</span>
                    <span className="px-2 py-0.5 text-[10px] rounded bg-slate-100 text-slate-700 font-mono">{t.severity}</span>
                  </div>
                  <div className="text-xs text-slate-600">
                    仪器：{t.instrument_code} {t.instrument_name} · 上报人：{t.reporter_name}
                  </div>
                </div>
                {isAdmin && t.status !== "RESOLVED" && t.status !== "CLOSED" && (
                  <div className="flex gap-2">
                    {t.status === "OPEN" && (
                      <button
                        onClick={() => updateStatus(t.id, "IN_PROGRESS")}
                        className="px-2.5 py-1 rounded bg-amber-500 text-white text-xs"
                      >
                        开始维修
                      </button>
                    )}
                    <button
                      onClick={() => updateStatus(t.id, "RESOLVED")}
                      className="px-2.5 py-1 rounded bg-emerald-600 text-white text-xs inline-flex items-center gap-1"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" /> 标记已修复
                    </button>
                  </div>
                )}
              </div>
              {t.description && <p className="text-xs text-slate-500">{t.description}</p>}
              <div className="flex flex-wrap items-center gap-4 text-[11px] text-slate-500 pt-2 border-t border-slate-100">
                {t.window_start && (
                  <span>维护窗：{formatDateTime(t.window_start)} ~ {formatDateTime(t.window_end)}</span>
                )}
                <span className="inline-flex items-center gap-1 text-amber-700">
                  <AlertCircle className="w-3.5 h-3.5" />
                  受影响预约：{t.affected_reservation_count} 条
                </span>
                {t.resolution_note && <span className="text-emerald-700">处置：{t.resolution_note}</span>}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
