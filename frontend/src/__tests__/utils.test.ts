import { describe, it, expect } from "vitest";
import { hasTimeOverlap, findConflictingSlot, canAccessAudit, formatDateTime } from "../utils";
import type { SlotItem } from "../types";

describe("时间片半开区间重叠检测", () => {
  it("应准确识别部分重叠与包含关系", () => {
    expect(hasTimeOverlap("2026-12-25T10:00:00Z", "2026-12-25T12:00:00Z", "2026-12-25T11:00:00Z", "2026-12-25T13:00:00Z")).toBe(true);
    expect(hasTimeOverlap("2026-12-25T10:00:00Z", "2026-12-25T14:00:00Z", "2026-12-25T11:00:00Z", "2026-12-25T12:00:00Z")).toBe(true);
  });

  it("首尾相接的相邻时间片不应判定为冲突", () => {
    expect(hasTimeOverlap("2026-12-25T10:00:00Z", "2026-12-25T12:00:00Z", "2026-12-25T12:00:00Z", "2026-12-25T14:00:00Z")).toBe(false);
  });

  it("findConflictingSlot 返回首个命中的占用或维护槽位", () => {
    const slots: SlotItem[] = [
      {
        slot_type: "MAINTENANCE",
        ref_id: 7,
        start_time: "2026-12-25T14:00:00Z",
        end_time: "2026-12-25T16:00:00Z",
        status: "IN_PROGRESS",
        label: "维护：光源校准",
      },
    ];
    const hit = findConflictingSlot(slots, new Date("2026-12-25T15:00:00Z"), new Date("2026-12-25T17:00:00Z"));
    expect(hit?.ref_id).toBe(7);
    expect(hit?.slot_type).toBe("MAINTENANCE");
    const miss = findConflictingSlot(slots, new Date("2026-12-25T16:00:00Z"), new Date("2026-12-25T18:00:00Z"));
    expect(miss).toBeNull();
  });
});

describe("RBAC 权限守卫与格式化辅助函数", () => {
  it("仅导师和管理员角色可访问审计模块", () => {
    expect(canAccessAudit("student")).toBe(false);
    expect(canAccessAudit("mentor")).toBe(true);
    expect(canAccessAudit("lab_admin")).toBe(true);
    expect(canAccessAudit("sys_admin")).toBe(true);
  });

  it("formatDateTime 正确处理空值与合法 ISO 时间", () => {
    expect(formatDateTime(null)).toBe("-");
    expect(formatDateTime("2026-12-25T08:30:00Z")).toMatch(/12-25/);
  });
});
