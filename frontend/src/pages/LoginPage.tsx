import React, { useState } from "react";
import { ShieldCheck, Lock, UserCheck, ArrowRight, FlaskConical } from "lucide-react";
import { apiRequest, setStoredTokens } from "../api";
import type { User } from "../types";

interface LoginPageProps {
  onLogin: (user: User) => void;
}

const DEMO_ACCOUNTS = [
  { label: "学生（苏宇扬）", username: "student01", roleDesc: "L3资质 · 可预约与答题" },
  { label: "课题组导师", username: "mentor01", roleDesc: "一级审批 · 高危复核" },
  { label: "实验室管理员", username: "admin01", roleDesc: "终审 · 维护与审计" },
  { label: "系统管理员", username: "sysadmin", roleDesc: "全权限治理与核验" },
];

export default function LoginPage({ onLogin }: LoginPageProps) {
  const [username, setUsername] = useState("student01");
  const [password, setPassword] = useState("Lab@2026");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const resp = await apiRequest<{
        access_token: string;
        refresh_token: string;
        user: User;
      }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
      });
      setStoredTokens(resp.access_token, resp.refresh_token);
      onLogin(resp.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "登录失败，请检查账号和密码");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-900 via-brand-900 to-slate-800 flex items-center justify-center p-6">
      <div className="max-w-5xl w-full grid grid-cols-1 lg:grid-cols-12 rounded-2xl overflow-hidden shadow-2xl bg-white">
        <div className="lg:col-span-7 bg-gradient-to-br from-brand-900 via-brand-700 to-indigo-800 text-white p-10 flex flex-col justify-between">
          <div>
            <div className="flex items-center gap-3 mb-8">
              <div className="w-11 h-11 rounded-xl bg-white/15 backdrop-blur flex items-center justify-center border border-white/25">
                <FlaskConical className="w-6 h-6 text-white" />
              </div>
              <div>
                <h1 className="text-xl font-bold tracking-wide">LabGuard Reserve</h1>
                <p className="text-xs text-blue-100">高校实验室仪器预约与安全准入平台</p>
              </div>
            </div>
            <h2 className="text-3xl font-bold leading-snug mb-4">
              让每一台精密仪器的开放共享
              <br />
              <span className="text-cyan-300">并发零超订、准入可核验</span>
            </h2>
            <p className="text-blue-100/90 text-sm leading-relaxed mb-8">
              面向高校科研实验室的一体化管理平台，集成在线安全准入考核、排他事务与乐观锁防冲突预约、导师与管理员二级审批有限状态机、故障维护联动预警及 SHA-256 哈希链审计。
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div className="rounded-xl bg-white/10 p-4 border border-white/15">
                <ShieldCheck className="w-5 h-5 text-emerald-300 mb-2" />
                <div className="text-sm font-semibold">分级安全准入</div>
                <div className="text-xs text-blue-100/80 mt-1">预约与签到双节点核验 L1–L3 资质</div>
              </div>
              <div className="rounded-xl bg-white/10 p-4 border border-white/15">
                <Lock className="w-5 h-5 text-cyan-300 mb-2" />
                <div className="text-sm font-semibold">并发防超订引擎</div>
                <div className="text-xs text-blue-100/80 mt-1">事务锁 + 乐观锁 CAS 保障 0% 超订</div>
              </div>
              <div className="rounded-xl bg-white/10 p-4 border border-white/15">
                <UserCheck className="w-5 h-5 text-amber-300 mb-2" />
                <div className="text-sm font-semibold">两级审批 FSM</div>
                <div className="text-xs text-blue-100/80 mt-1">爽约自动释放与防篡改审计闭环</div>
              </div>
            </div>
          </div>
          <div className="pt-8 text-xs text-blue-200/80 border-t border-white/15 mt-8">
            新疆大学智能科学与技术学院 · 软件工程课程设计（智科 24-1 · 苏宇扬 / 梁一鸣 / 赫英钧 / 荣令波）
          </div>
        </div>

        <div className="lg:col-span-5 p-8 sm:p-10 flex flex-col justify-center">
          <h3 className="text-2xl font-bold text-slate-900 mb-1">账号登录</h3>
          <p className="text-sm text-slate-500 mb-6">请输入校内账号，或点击下方角色快速填入演示凭证</p>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1">用户名</label>
              <input
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                className="w-full px-3.5 py-2.5 rounded-lg border border-slate-300 focus:ring-2 focus:ring-brand-500 focus:border-brand-500 outline-none text-sm"
                placeholder="如 student01"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1">密码</label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                className="w-full px-3.5 py-2.5 rounded-lg border border-slate-300 focus:ring-2 focus:ring-brand-500 focus:border-brand-500 outline-none text-sm"
                placeholder="请输入密码"
              />
            </div>

            {error && (
              <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-700 text-xs">{error}</div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="w-full py-2.5 rounded-lg bg-brand-600 hover:bg-brand-700 disabled:opacity-60 text-white font-medium text-sm flex items-center justify-center gap-2 transition"
            >
              {loading ? "登录校验中..." : "进入平台"}
              <ArrowRight className="w-4 h-4" />
            </button>
          </form>

          <div className="mt-7 pt-5 border-t border-slate-200">
            <div className="text-xs font-medium text-slate-500 mb-3">快速切换演示角色（默认密码 Lab@2026）</div>
            <div className="grid grid-cols-2 gap-2">
              {DEMO_ACCOUNTS.map((acc) => (
                <button
                  key={acc.username}
                  type="button"
                  onClick={() => {
                    setUsername(acc.username);
                    setPassword("Lab@2026");
                    setError("");
                  }}
                  className={`text-left p-2.5 rounded-lg border text-xs transition ${
                    username === acc.username
                      ? "border-brand-500 bg-brand-50 text-brand-700"
                      : "border-slate-200 hover:border-slate-300 text-slate-700"
                  }`}
                >
                  <div className="font-semibold">{acc.label}</div>
                  <div className="text-[11px] text-slate-500 mt-0.5">{acc.roleDesc}</div>
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
