import { useEffect, useState } from "react";
import { Award, CheckCircle2, XCircle, ShieldCheck, BookOpen } from "lucide-react";
import { apiRequest } from "../api";
import type { SafetyAttempt, SafetyQualification, SafetyQuestion } from "../types";
import { formatDateTime } from "../utils";

interface SafetyPageProps {
  onQualificationChanged: () => void;
}

const LEVEL_INFO = [
  { level: 1, title: "L1 通用电气与日常安全", desc: "涵盖实验室准入常识、示波器/电源规范与消防基础，通过后可预约 L1 普通设备。" },
  { level: 2, title: "L2 贵重仪器与算力机房安全", desc: "涵盖 A100 节点、光学与脑电设备操作规范，通过后可预约 L1/L2 设备。" },
  { level: 3, title: "L3 高危特种设备安全", desc: "涵盖协作机械臂、四类激光与高压测试舱防护，通过后可申请全等级设备。" },
];

export default function SafetyPage({ onQualificationChanged }: SafetyPageProps) {
  const [highest, setHighest] = useState(0);
  const [quals, setQuals] = useState<SafetyQualification[]>([]);
  const [attempts, setAttempts] = useState<SafetyAttempt[]>([]);
  const [examLevel, setExamLevel] = useState<number>(1);
  const [questions, setQuestions] = useState<SafetyQuestion[]>([]);
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [result, setResult] = useState<{
    score: number;
    passed: boolean;
    correct_count: number;
    total_count: number;
    pass_threshold: number;
    qualification?: SafetyQualification | null;
    wrong_explanations: { question_id: number; correct_option: string; explanation: string }[];
  } | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function loadProfile() {
    const data = await apiRequest<{
      highest_valid_level: number;
      qualifications: SafetyQualification[];
      recent_attempts: SafetyAttempt[];
    }>("/safety/qualifications/me");
    setHighest(data.highest_valid_level);
    setQuals(data.qualifications);
    setAttempts(data.recent_attempts);
  }

  async function loadExam(level: number) {
    setExamLevel(level);
    setResult(null);
    setAnswers({});
    const qs = await apiRequest<SafetyQuestion[]>(`/safety/exam/${level}`);
    setQuestions(qs);
  }

  useEffect(() => {
    loadProfile();
    loadExam(1);
  }, []);

  async function handleSubmit() {
    setSubmitting(true);
    try {
      const payload = {
        target_level: examLevel,
        answers: questions.map((q) => ({
          question_id: q.id,
          selected_option: answers[q.id] || "",
        })),
      };
      const res = await apiRequest<typeof result>("/safety/submit", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setResult(res);
      await loadProfile();
      onQualificationChanged();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {LEVEL_INFO.map((item) => {
          const unlocked = highest >= item.level;
          const active = examLevel === item.level;
          return (
            <div
              key={item.level}
              className={`card-surface p-4 border-2 transition ${
                active ? "border-brand-500" : "border-transparent"
              }`}
            >
              <div className="flex items-center justify-between mb-2">
                <span className="inline-flex items-center gap-1.5 font-semibold text-sm text-slate-900">
                  <ShieldCheck className={`w-4 h-4 ${unlocked ? "text-emerald-600" : "text-slate-400"}`} />
                  {item.title}
                </span>
                <span
                  className={`px-2 py-0.5 rounded-full text-[11px] font-medium border ${
                    unlocked
                      ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                      : "bg-slate-100 text-slate-500 border-slate-200"
                  }`}
                >
                  {unlocked ? "已获资质" : "待考核"}
                </span>
              </div>
              <p className="text-xs text-slate-500 mb-3 leading-relaxed">{item.desc}</p>
              <button
                onClick={() => loadExam(item.level)}
                className="w-full py-1.5 rounded-lg text-xs font-medium bg-brand-50 text-brand-700 hover:bg-brand-100 transition"
              >
                {active ? "当前正在作答" : `开始 L${item.level} 在线考核`}
              </button>
            </div>
          );
        })}
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
        <div className="xl:col-span-8 card-surface p-5">
          <div className="flex items-center justify-between pb-3 mb-4 border-b border-slate-100">
            <div className="flex items-center gap-2">
              <BookOpen className="w-5 h-5 text-brand-600" />
              <h3 className="font-bold text-slate-900">L{examLevel} 安全准入在线考核（≥80 分自动签发证书）</h3>
            </div>
            <span className="text-xs text-slate-500">已答 {Object.keys(answers).length} / {questions.length} 题</span>
          </div>

          <div className="space-y-4">
            {questions.map((q, idx) => (
              <div key={q.id} className="p-4 rounded-xl bg-slate-50 border border-slate-200/70">
                <div className="text-sm font-medium text-slate-900 mb-2.5">
                  {idx + 1}. {q.question_text}
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {q.options.map((opt) => {
                    const checked = answers[q.id] === opt.key;
                    return (
                      <button
                        key={opt.key}
                        type="button"
                        onClick={() => setAnswers((prev) => ({ ...prev, [q.id]: opt.key }))}
                        className={`text-left px-3 py-2 rounded-lg text-xs border transition ${
                          checked
                            ? "border-brand-500 bg-brand-50 text-brand-800 font-medium"
                            : "border-slate-200 bg-white hover:border-slate-300 text-slate-700"
                        }`}
                      >
                        <span className="font-bold mr-1.5">{opt.key}.</span>
                        {opt.text}
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>

          {result && (
            <div
              className={`mt-5 p-4 rounded-xl border ${
                result.passed ? "bg-emerald-50 border-emerald-200 text-emerald-800" : "bg-rose-50 border-rose-200 text-rose-800"
              }`}
            >
              <div className="flex items-center gap-2 font-bold text-sm mb-1">
                {result.passed ? <CheckCircle2 className="w-5 h-5" /> : <XCircle className="w-5 h-5" />}
                本次得分：{result.score} 分（答对 {result.correct_count}/{result.total_count} 题）—{" "}
                {result.passed ? "考核通过，已签发电子安全准入证书！" : `未达及格线 ${result.pass_threshold} 分，请复习解析后重试。`}
              </div>
              {result.qualification && (
                <div className="text-xs font-mono mt-1">证书编号：{result.qualification.cert_no}</div>
              )}
              {result.wrong_explanations.length > 0 && (
                <div className="mt-2 space-y-1 text-xs">
                  {result.wrong_explanations.map((w) => (
                    <div key={w.question_id}>• 正确答案 {w.correct_option}：{w.explanation}</div>
                  ))}
                </div>
              )}
            </div>
          )}

          <button
            onClick={handleSubmit}
            disabled={submitting || Object.keys(answers).length < questions.length}
            className="mt-5 w-full py-2.5 rounded-lg bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-sm font-medium transition"
          >
            {submitting ? "正在阅卷..." : "提交答卷并自动核发资质"}
          </button>
        </div>

        <div className="xl:col-span-4 space-y-4">
          <div className="card-surface p-4">
            <h4 className="font-semibold text-sm text-slate-900 mb-3 flex items-center gap-1.5">
              <Award className="w-4 h-4 text-amber-500" />
              我的电子准入证书（有效期 180 天）
            </h4>
            {quals.length === 0 ? (
              <div className="text-xs text-slate-400">暂无证书，请先通过左侧在线测评。</div>
            ) : (
              <div className="space-y-2.5">
                {quals.map((q) => (
                  <div key={q.id} className="p-3 rounded-lg bg-gradient-to-r from-brand-50 to-indigo-50 border border-brand-200/60">
                    <div className="flex items-center justify-between mb-1">
                      <span className="text-xs font-bold text-brand-800">L{q.safety_level} 安全准入证</span>
                      <span className={`text-[10px] px-1.5 py-0.5 rounded ${q.is_valid ? "bg-emerald-600 text-white" : "bg-slate-400 text-white"}`}>
                        {q.is_valid ? "有效" : "失效"}
                      </span>
                    </div>
                    <div className="text-[11px] font-mono text-slate-700">{q.cert_no}</div>
                    <div className="text-[11px] text-slate-500 mt-1">到期：{formatDateTime(q.expires_at)}</div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="card-surface p-4">
            <h4 className="font-semibold text-sm text-slate-900 mb-3">近期测评记录</h4>
            {attempts.length === 0 ? (
              <div className="text-xs text-slate-400">暂无考试记录</div>
            ) : (
              <div className="space-y-2">
                {attempts.map((a) => (
                  <div key={a.id} className="flex items-center justify-between text-xs p-2 rounded-lg bg-slate-50">
                    <span>L{a.target_level} · {a.score}分</span>
                    <span className={a.passed ? "text-emerald-600 font-medium" : "text-rose-600 font-medium"}>
                      {a.passed ? "通过" : "未通过"}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
