import type { SlotItem, UserRole } from "./types";

export const ROLE_LABELS: Record<UserRole, string> = {
  student: "学生 / 科研人员",
  mentor: "课题组导师",
  lab_admin: "实验室管理员",
  sys_admin: "系统管理员",
};

export const RISK_META: Record<string, { label: string; color: string; short: string }> = {
  L1_NORMAL: { label: "L1 普通设备", color: "bg-emerald-50 text-emerald-700 border-emerald-200", short: "L1" },
  L2_VALUABLE: { label: "L2 贵重仪器", color: "bg-amber-50 text-amber-700 border-amber-200", short: "L2" },
  L3_HAZARDOUS: { label: "L3 高危特种", color: "bg-rose-50 text-rose-700 border-rose-200", short: "L3" },
};

export const INST_STATUS_META: Record<string, { label: string; color: string }> = {
  AVAILABLE: { label: "可预约", color: "bg-emerald-50 text-emerald-700 border-emerald-200" },
  MAINTENANCE: { label: "维护中", color: "bg-amber-50 text-amber-700 border-amber-200" },
  DISABLED: { label: "已停用", color: "bg-slate-100 text-slate-600 border-slate-200" },
};

export const RES_STATUS_META: Record<string, { label: string; color: string }> = {
  PENDING_MENTOR: { label: "待导师审批", color: "bg-indigo-50 text-indigo-700 border-indigo-200" },
  PENDING_ADMIN: { label: "待管理员终审", color: "bg-amber-50 text-amber-700 border-amber-200" },
  APPROVED: { label: "已批准待签到", color: "bg-emerald-50 text-emerald-700 border-emerald-200" },
  IN_USE: { label: "使用中", color: "bg-blue-50 text-blue-700 border-blue-200" },
  COMPLETED: { label: "已完成", color: "bg-slate-100 text-slate-700 border-slate-200" },
  REJECTED: { label: "已驳回", color: "bg-rose-50 text-rose-700 border-rose-200" },
  CANCELLED: { label: "已取消", color: "bg-slate-50 text-slate-500 border-slate-200" },
  NO_SHOW: { label: "爽约已释放", color: "bg-orange-50 text-orange-700 border-orange-200" },
};

export const TICKET_STATUS_META: Record<string, { label: string; color: string }> = {
  OPEN: { label: "待处理", color: "bg-rose-50 text-rose-700 border-rose-200" },
  IN_PROGRESS: { label: "维修中", color: "bg-amber-50 text-amber-700 border-amber-200" },
  RESOLVED: { label: "已修复", color: "bg-emerald-50 text-emerald-700 border-emerald-200" },
  CLOSED: { label: "已关闭", color: "bg-slate-100 text-slate-600 border-slate-200" },
};

export function hasTimeOverlap(
  aStart: string | Date,
  aEnd: string | Date,
  bStart: string | Date,
  bEnd: string | Date
): boolean {
  const s1 = new Date(aStart).getTime();
  const e1 = new Date(aEnd).getTime();
  const s2 = new Date(bStart).getTime();
  const e2 = new Date(bEnd).getTime();
  return s1 < e2 && e1 > s2;
}

export function findConflictingSlot(slots: SlotItem[], start: Date, end: Date): SlotItem | null {
  for (const slot of slots) {
    if (hasTimeOverlap(slot.start_time, slot.end_time, start, end)) {
      return slot;
    }
  }
  return null;
}

export function canAccessAudit(role: UserRole): boolean {
  return role === "mentor" || role === "lab_admin" || role === "sys_admin";
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "-";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getMonth() + 1}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
