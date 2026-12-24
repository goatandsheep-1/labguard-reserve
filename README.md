# LabGuard Reserve · 高校实验室仪器预约与安全准入平台

新疆大学智能科学与技术学院《软件工程》课程设计团队项目（2026–2027 学年第 1 学期，智科 24-1）。

- **小组成员（按实际贡献排序）**：苏宇扬（组长）→ 梁一鸣 → 赫英钧 → 荣令波
- **技术栈**：FastAPI + SQLAlchemy 2.0 + Alembic + SQLite WAL（兼容 PostgreSQL） / React 18 + TypeScript + Vite + Tailwind CSS + Recharts

## 核心特性

1. **分级安全准入测评（L1/L2/L3）**：在线答题自动阅卷，达标签发 180 天电子准入证书；预约创建与现场签到双节点动态核验资质。
2. **高并发防超订预约引擎**：排他写事务（SQLite `BEGIN IMMEDIATE` / PostgreSQL `FOR UPDATE`）+ 仪器乐观锁 `version` CAS + 半开区间重叠检测 `[start, end)`，保障高并发争抢 0% 超订率。
3. **声明式多级审批有限状态机（FSM，CR-01）**：L1 自动审批、L2 管理员终审、L3 高危设备导师→管理员两级串联审批，非法跃迁统一返回 `409 Conflict`。
4. **爽约自动释放与信用分门禁（CR-02）**：逾期 15 分钟未签到自动释放时段并扣除 10 信用分，信用分低于 60 分禁止预约高危设备。
5. **故障报修与维护窗口联动（CR-03）**：提交维护窗口后自动屏蔽新预约并预警受影响既有预约；工单全部修复后自动恢复仪器可预约。
6. **SHA-256 哈希链防篡改审计日志**：全链路关键写操作维护前驱哈希指针，后台支持一键完整性校验与篡改定位。

## 快速启动

### 后端服务
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe scripts\seed_demo_data.py
.\.venv\Scripts\uvicorn.exe backend.app.main:app --reload --port 8000
```

### 前端服务
```powershell
cd frontend
npm install
npm run dev
```

访问 http://localhost:5173 即可使用（演示账号：`student01` / `mentor01` / `admin01` / `sysadmin`，默认演示密码：`Lab@2026`）。

## 自动化测试与并发压测

```powershell
# 后端单元测试、集成测试与覆盖率
.\.venv\Scripts\pytest.exe backend\tests --cov=backend/app --cov-report=term-missing --cov-report=json:docs/test_coverage.json -v

# 高并发防超订对比与接口吞吐压测
.\.venv\Scripts\python.exe scripts\run_concurrency_bench.py

# 前端测试与构建
cd frontend
npm run test
npm run build
```

## 部署说明

生产环境建议配置环境变量 `LABGUARD_JWT_SECRET_KEY`（高熵随机字符串）与 `LABGUARD_DATABASE_URL`（如 PostgreSQL 连接串），通过 `alembic upgrade head` 执行数据库迁移后使用 `uvicorn` 多 worker 或反向代理 Nginx 托管前端构建产物 `frontend/dist`。
