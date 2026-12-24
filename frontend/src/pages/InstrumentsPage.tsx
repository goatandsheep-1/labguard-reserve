import React, { useEffect, useState } from "react";
import { Search, CalendarClock, ShieldAlert, CheckCircle2, Wrench, Clock, MapPin } from "lucide-react";
import { apiRequest } from "../api";
import type { Instrument, SlotItem, User } from "../types";
import { findConflictingSlot, formatDateTime, INST_STATUS_META, RISK_META } from "../utils";

interface InstrumentsPageProps {
  user: User;
  onGoSafety: () => void;
  onCreatedReservation: () => void;
}

function toLocalInputValue(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export default function InstrumentsPage({ user, onGoSafety, onCreatedReservation }: InstrumentsPageProps) {
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [keyword, setKeyword] = useState("");
  const [riskFilter, setRiskFilter] = useState("");
  const [selected, setSelected] = useState<Instrument | null>(null);
  const [slots, setSlots] = useState<SlotItem[]>([]);
  const [loading, setLoading] = useState(true);

  const defaultStart = new Date();
  defaultStart.setHours(defaultStart.getHours() + 3, 0, 0, 0);
  const defaultEnd = new Date(defaultStart.getTime() + 2 * 3600 * 1000);

  const [startVal, setStartVal] = useState(toLocalInputValue(defaultStart));
  const [endVal, setEndVal] = useState(toLocalInputValue(defaultEnd));
  const [purpose, setPurpose] = useState("算法性能测试与数据采集实验");
  const [feedback, setFeedback] = useState<{ type: "ok" | "err"; text: string; needSafety?: boolean } | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function loadInstruments() {
    setLoading(true);
    try {
      const qs = new URLSearchParams();
      if (keyword.trim()) qs.set("keyword", keyword.trim());
      if (riskFilter) qs.set("risk_level", riskFilter);
      const data = await apiRequest<Instrument[]>(`/instruments?${qs.toString()}`);
      setInstruments(data);
      if (data.length > 0 && !selected) {
        setSelected(data[0]);
      } else if (selected) {
        const refreshed = data.find((d) => d.id === selected.id);
        if (refreshed) setSelected(refreshed);
      }
    } finally {
      setLoading(false);
    }
  }

  async function loadSlots(instId: number) {
    const data = await apiRequest<SlotItem[]>(`/instruments/${instId}/slots?days=7`);
    setSlots(data);
  }

  useEffect(() => {
    loadInstruments();
  }, [riskFilter]);

  useEffect(() => {
    if (selected) {
      loadSlots(selected.id);
      setFeedback(null);
    }
  }, [selected?.id]);

  const conflict =
    selected && startVal && endVal
      ? findConflictingSlot(slots, new Date(startVal), new Date(endVal))
      : null;

  const qualShort =
    selected && user.role !== "sys_admin" && user.highest_safety_level < selected.required_safety_level;

  async function handleBook(e: React.FormEvent) {
    e.preventDefault();
    if (!selected) return;
    setFeedback(null);
    setSubmitting(true);
    try {
      const res = await apiRequest<{ id: number; status: string }>("/reservations", {
        method: "POST",
        body: JSON.stringify({
          instrument_id: selected.id,
          start_time: new Date(startVal).toISOString(),
          end_time: new Date(endVal).toISOString(),
          purpose,
        }),
      });
      setFeedback({
        type: "ok",
        text: `预约提交成功！单号 #${res.id}，当前状态：${res.status}。可前往“预约与审批”跟踪进度。`,
      });
      await loadSlots(selected.id);
      onCreatedReservation();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "提交失败";
      const needSafety = msg.includes("安全准入资质");
      setFeedback({ type: "err", text: msg, needSafety });
    } finally {
      setSubmitting(false);
    }
  }

  // 构建未来 7 天时间片可视化矩阵（8:00 - 20:00 每 2 小时一块）
  const days = Array.from({ length: 5 }, (_, i) => {
    const d = new Date();
    d.setHours(0, 0, 0, 0);
    d.setDate(d.getDate() + i);
    return d;
  });
  const hours = [8, 10, 12, 14, 16, 18, 20];

  return (
    <div className="space-y-5">
      <div className="card-surface p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3 flex-1">
          <div className="relative flex-1 min-w-[220px] max-w-md">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
            <input
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && loadInstruments()}
              placeholder="搜索仪器名称、编号、类别或房间号..."
              className="w-full pl-9 pr-3 py-2 text-sm border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-brand-500"
            />
          </div>
          <select
            value={riskFilter}
            onChange={(e) => setRiskFilter(e.target.value)}
            className="px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white"
          >
            <option value="">全部风险等级</option>
            <option value="L1_NORMAL">L1 普通设备（自动审批）</option>
            <option value="L2_VALUABLE">L2 贵重仪器（管理员审）</option>
            <option value="L3_HAZARDOUS">L3 高危特种（两级串联审）</option>
          </select>
          <button
            onClick={loadInstruments}
            className="px-4 py-2 text-sm font-medium rounded-lg bg-brand-600 text-white hover:bg-brand-700"
          >
            筛选
          </button>
        </div>
        <div className="text-xs text-slate-500">
          共 <span className="font-semibold text-slate-800">{instruments.length}</span> 台仪器 · 当前安全资质{" "}
          <span className="font-semibold text-brand-700">L{user.highest_safety_level}</span> · 信用分{" "}
          <span className="font-semibold text-emerald-700">{user.credit_score}</span>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
        <div className="xl:col-span-7 grid grid-cols-1 md:grid-cols-2 gap-3.5 content-start">
          {loading ? (
            <div className="col-span-2 card-surface p-8 text-center text-slate-500 text-sm">正在加载仪器目录...</div>
          ) : instruments.length === 0 ? (
            <div className="col-span-2 card-surface p-8 text-center text-slate-500 text-sm">未找到符合条件的仪器</div>
          ) : (
            instruments.map((inst) => {
              const risk = RISK_META[inst.risk_level] || RISK_META.L1_NORMAL;
              const st = INST_STATUS_META[inst.status] || INST_STATUS_META.AVAILABLE;
              const active = selected?.id === inst.id;
              return (
                <button
                  key={inst.id}
                  onClick={() => setSelected(inst)}
                  className={`text-left card-surface p-4 transition border-2 ${
                    active ? "border-brand-500 ring-2 ring-brand-100" : "border-transparent hover:border-slate-300"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2 mb-2">
                    <div>
                      <span className="text-[11px] font-mono text-slate-500">{inst.code}</span>
                      <h4 className="font-semibold text-slate-900 text-sm leading-snug">{inst.name}</h4>
                    </div>
                    <span className={`px-2 py-0.5 text-[11px] font-medium rounded-full border shrink-0 ${risk.color}`}>
                      {risk.short}
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 line-clamp-2 mb-3">{inst.description}</p>
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-600 pt-2 border-t border-slate-100">
                    <span className="inline-flex items-center gap-1">
                      <MapPin className="w-3.5 h-3.5 text-slate-400" />
                      {inst.lab_room}
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <Clock className="w-3.5 h-3.5 text-slate-400" />
                      ≤{inst.max_duration_minutes}min
                    </span>
                    <span className={`px-2 py-0.5 rounded-full border ${st.color}`}>{st.label}</span>
                  </div>
                </button>
              );
            })
          )}
        </div>

        <div className="xl:col-span-5 space-y-4">
          {selected && (
            <>
              <div className="card-surface p-5">
                <div className="flex items-start justify-between mb-3">
                  <div>
                    <div className="text-xs font-mono text-brand-600">{selected.code} · {selected.model}</div>
                    <h3 className="text-lg font-bold text-slate-900">{selected.name}</h3>
                    <div className="text-xs text-slate-500 mt-0.5">
                      {selected.lab_room} · 类别：{selected.category} · 乐观锁版本 v{selected.version}
                    </div>
                  </div>
                  <span className={`px-2.5 py-1 rounded-full text-xs font-medium border ${RISK_META[selected.risk_level]?.color}`}>
                    需 L{selected.required_safety_level} 资质
                  </span>
                </div>

                {qualShort && (
                  <div className="mb-3 p-3 rounded-lg bg-amber-50 border border-amber-200 flex items-start justify-between gap-2 text-xs text-amber-800">
                    <div className="flex items-start gap-2">
                      <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" />
                      <span>当前安全资质为 L{user.highest_safety_level}，预约此设备需先通过 L{selected.required_safety_level} 安全准入测评。</span>
                    </div>
                    <button onClick={onGoSafety} className="underline font-semibold shrink-0">去测评</button>
                  </div>
                )}

                <div className="mb-4">
                  <div className="text-xs font-semibold text-slate-700 mb-2 flex items-center justify-between">
                    <span className="inline-flex items-center gap-1.5">
                      <CalendarClock className="w-4 h-4 text-brand-600" />
                      未来 5 日时间片占用视图（2 小时/格）
                    </span>
                    <span className="flex items-center gap-2 font-normal text-[11px] text-slate-500">
                      <span className="inline-flex items-center gap-1"><i className="w-2.5 h-2.5 rounded-sm bg-emerald-100 border border-emerald-300" />空闲</span>
                      <span className="inline-flex items-center gap-1"><i className="w-2.5 h-2.5 rounded-sm bg-blue-500" />已约</span>
                      <span className="inline-flex items-center gap-1"><i className="w-2.5 h-2.5 rounded-sm bg-amber-500" />维护</span>
                    </span>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full text-[11px] border-separate border-spacing-1">
                      <thead>
                        <tr>
                          <th className="text-left text-slate-400 font-normal w-12">时段</th>
                          {days.map((d) => (
                            <th key={d.toISOString()} className="text-center font-medium text-slate-600">
                              {d.getMonth() + 1}/{d.getDate()}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {hours.map((h) => (
                          <tr key={h}>
                            <td className="text-slate-500 font-mono">{String(h).padStart(2, "0")}:00</td>
                            {days.map((d) => {
                              const s = new Date(d);
                              s.setHours(h, 0, 0, 0);
                              const e = new Date(s.getTime() + 2 * 3600 * 1000);
                              const hit = findConflictingSlot(slots, s, e);
                              const cls = !hit
                                ? "bg-emerald-50 hover:bg-emerald-100 border-emerald-200 text-emerald-700"
                                : hit.slot_type === "MAINTENANCE"
                                ? "bg-amber-400/90 border-amber-500 text-white"
                                : "bg-blue-500 border-blue-600 text-white";
                              return (
                                <td key={d.toISOString() + h}>
                                  <button
                                    type="button"
                                    title={hit ? hit.label : "点击填入此时间段"}
                                    onClick={() => {
                                      setStartVal(toLocalInputValue(s));
                                      setEndVal(toLocalInputValue(e));
                                    }}
                                    className={`w-full h-6 rounded border text-[10px] font-medium transition ${cls}`}
                                  >
                                    {!hit ? "可约" : hit.slot_type === "MAINTENANCE" ? "维护" : "已占"}
                                  </button>
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                <form onSubmit={handleBook} className="space-y-3 pt-3 border-t border-slate-100">
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-slate-600 mb-1">开始时间</label>
                      <input
                        type="datetime-local"
                        value={startVal}
                        onChange={(e) => setStartVal(e.target.value)}
                        required
                        className="w-full px-2.5 py-1.5 text-xs border border-slate-200 rounded-lg"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-600 mb-1">结束时间</label>
                      <input
                        type="datetime-local"
                        value={endVal}
                        onChange={(e) => setEndVal(e.target.value)}
                        required
                        className="w-full px-2.5 py-1.5 text-xs border border-slate-200 rounded-lg"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-600 mb-1">实验用途说明</label>
                    <input
                      value={purpose}
                      onChange={(e) => setPurpose(e.target.value)}
                      required
                      minLength={4}
                      className="w-full px-3 py-1.5 text-xs border border-slate-200 rounded-lg"
                      placeholder="请简述实验内容与安全准备"
                    />
                  </div>

                  {conflict && (
                    <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">
                      前端预检测：所选时段与「{conflict.label}」（{formatDateTime(conflict.start_time)}–{formatDateTime(conflict.end_time)}）存在重叠，提交将被后端 409 冲突拦截。
                    </div>
                  )}

                  {feedback && (
                    <div
                      className={`p-2.5 rounded-lg border text-xs flex items-start justify-between gap-2 ${
                        feedback.type === "ok"
                          ? "bg-emerald-50 border-emerald-200 text-emerald-700"
                          : "bg-rose-50 border-rose-200 text-rose-700"
                      }`}
                    >
                      <span className="inline-flex items-start gap-1.5">
                        {feedback.type === "ok" ? <CheckCircle2 className="w-4 h-4 shrink-0" /> : <ShieldAlert className="w-4 h-4 shrink-0" />}
                        {feedback.text}
                      </span>
                      {feedback.needSafety && (
                        <button type="button" onClick={onGoSafety} className="underline font-semibold shrink-0">前往测评</button>
                      )}
                    </div>
                  )}

                  <button
                    type="submit"
                    disabled={submitting || selected.status === "DISABLED"}
                    className="w-full py-2.5 rounded-lg bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-sm font-medium transition"
                  >
                    {submitting ? "正在加锁校验并提交..." : "提交预约申请（并发安全事务）"}
                  </button>
                </form>
              </div>

              <div className="card-surface p-4">
                <div className="text-xs font-semibold text-slate-700 mb-2">近期占用与维护明细（{slots.length} 条）</div>
                {slots.length === 0 ? (
                  <div className="text-xs text-slate-400">未来 7 日暂无占用记录，可自由预约。</div>
                ) : (
                  <div className="space-y-2 max-h-40 overflow-y-auto">
                    {slots.map((sl) => (
                      <div key={`${sl.slot_type}-${sl.ref_id}`} className="flex items-center justify-between text-xs p-2 rounded-lg bg-slate-50">
                        <span className="inline-flex items-center gap-1.5 text-slate-700">
                          {sl.slot_type === "MAINTENANCE" ? <Wrench className="w-3.5 h-3.5 text-amber-600" /> : <CalendarClock className="w-3.5 h-3.5 text-blue-600" />}
                          {sl.label}
                        </span>
                        <span className="font-mono text-[11px] text-slate-500">
                          {formatDateTime(sl.start_time)} ~ {formatDateTime(sl.end_time)}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
