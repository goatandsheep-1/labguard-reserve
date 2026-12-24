"""幂等填充 LabGuard Reserve 高校智能科学实验室演示种子数据。"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import select

from backend.app.core.audit import record_audit
from backend.app.core.database import Base, SessionLocal, engine
from backend.app.core.security import UserRole, hash_password, mask_phone
from backend.app.models.entities import (
    ApprovalLog,
    Instrument,
    InstrumentStatus,
    MaintenanceTicket,
    Reservation,
    ReservationStatus,
    RiskLevel,
    SafetyAttempt,
    SafetyQualification,
    SafetyQuestion,
    TicketSeverity,
    TicketStatus,
    User,
)


def seed_all() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.execute(select(User).limit(1)).scalar_one_or_none() is not None:
            print("种子数据已存在，跳过重复填充。")
            return

        now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)

        # 1. 创建 4 类核心角色演示账号 + 小组成员模拟账号
        # 演示口令仅供本地开发测试使用；生产部署前必须通过环境变量或管理后台重置
        demo_users = [
            ("20241105228", "student01", "苏宇扬", UserRole.STUDENT.value, "医学影像智能课题组", "13999001122", 95),
            ("20241105229", "lym", "梁一鸣", UserRole.STUDENT.value, "具身智能与机器人组", "13999003344", 100),
            ("20241105230", "hyj", "赫英钧", UserRole.STUDENT.value, "信息安全与系统组", "13999005566", 90),
            ("20241105231", "rlb", "荣令波", UserRole.STUDENT.value, "软件质量与运维组", "13999007788", 85),
            ("T20190042", "mentor01", "张明远（导师）", UserRole.MENTOR.value, "智能感知与控制团队", "13899001001", 100),
            ("A20200015", "admin01", "李建华（实验员）", UserRole.LAB_ADMIN.value, "实验教学与设备中心", "13899002002", 100),
            ("S20180001", "sysadmin", "王海峰（系统管理）", UserRole.SYS_ADMIN.value, "学院信息化办公室", "13899003003", 100),
        ]
        user_map: dict[str, User] = {}
        for no, uname, fname, role, grp, phone, credit in demo_users:
            u = User(
                student_or_staff_no=no,
                username=uname,
                full_name=fname,
                password_hash=hash_password("Lab@2026"),
                role=role,
                lab_group=grp,
                phone_masked=mask_phone(phone),
                credit_score=credit,
                is_active=True,
            )
            db.add(u)
            db.flush()
            user_map[uname] = u

        # 2. 创建 12 台高校智能科学实验室典型仪器（均匀覆盖 L1/L2/L3）
        instruments_spec = [
            ("INST-101", "Tektronix 高速数字示波器", "MSO54B", "智科楼 201", "电子测试", RiskLevel.L1_NORMAL.value, 1, 240, "4通道 2GHz 混合信号示波器，适用于嵌入式与传感信号调试。"),
            ("INST-102", "工业级高精度 3D 打印机", "Bambu X1E", "智科楼 203", "快速原型", RiskLevel.L1_NORMAL.value, 1, 360, "支持工程耗材封闭恒温打印，用于传感器支架与结构件加工。"),
            ("INST-103", "双目深度视觉开发套件", "ZED 2i", "智科楼 205", "机器视觉", RiskLevel.L1_NORMAL.value, 1, 240, "防水宽基线双目相机，配备 IMU 与深度感知 SDK。"),
            ("INST-104", "可编程直流稳压电源组", "Keysight E36313A", "智科楼 201", "电子测试", RiskLevel.L1_NORMAL.value, 1, 240, "三路低纹波输出电源，支持板卡功耗采集。"),
            ("INST-201", "NVIDIA A100 算力节点 #01", "DGX-Station-A100", "智科楼 308", "智能算力", RiskLevel.L2_VALUABLE.value, 2, 360, "4×A100 80GB 科研计算节点，用于大模型微调与三维影像重建。"),
            ("INST-202", "高光谱成像采集系统", "Specim FX17", "智科楼 310", "光学成像", RiskLevel.L2_VALUABLE.value, 2, 240, "900–1700nm 近红外高光谱相机，配备标准卤素光源与暗箱。"),
            ("INST-203", "64 导联科研脑电 EEG 系统", "Neuracle NeuSen W", "智科楼 312", "脑机接口", RiskLevel.L2_VALUABLE.value, 2, 180, "无线高采样率脑电信号采集仪，用于认知神经实验。"),
            ("INST-204", "固态激光雷达标定平台", "Livox Mid-360 Rig", "智科楼 305", "具身感知", RiskLevel.L2_VALUABLE.value, 2, 240, "含高精度旋转云台与多模态外参联合标定板。"),
            ("INST-301", "UR5e 六轴协作机械臂", "Universal Robots UR5e", "智科楼 402", "机器人控制", RiskLevel.L3_HAZARDOUS.value, 3, 180, "最大负载 5kg 工业协作机械臂，操作前必须佩戴防护目镜并测试急停。"),
            ("INST-302", "四类激光精密切割工作站", "LPKF ProtoLaser U4", "智科楼 405", "激光加工", RiskLevel.L3_HAZARDOUS.value, 3, 120, "高能紫外激光微加工设备，须在联锁防护门闭合且双人值守下运行。"),
            ("INST-303", "高压电池包热失控测试舱", "BT-Safe 800V", "智科楼 408", "能源安全", RiskLevel.L3_HAZARDOUS.value, 3, 120, "高电压与防爆环境试验舱，须导师与管理员双重审批后方可启用。"),
            ("INST-304", "移动双足机器人试验平台", "Unitree B2-Lab", "智科楼 402", "机器人控制", RiskLevel.L3_HAZARDOUS.value, 3, 180, "高扭矩四足/足式运动平台，需在围栏安全区内运行并绑定急停遥控。"),
        ]
        inst_map: dict[str, Instrument] = {}
        for code, name, model, room, cat, risk, req_lvl, max_dur, desc in instruments_spec:
            inst = Instrument(
                code=code,
                name=name,
                model=model,
                lab_room=room,
                category=cat,
                risk_level=risk,
                status=InstrumentStatus.AVAILABLE.value,
                required_safety_level=req_lvl,
                max_duration_minutes=max_dur,
                advance_days=14,
                description=desc,
            )
            db.add(inst)
            db.flush()
            inst_map[code] = inst

        # 3. 安全准入题库（L1/L2/L3 各 6 题，共 18 题）
        questions = [
            # L1 通用安全
            (1, "进入高校实验室前，以下哪项行为是正确的？", [("A", "穿拖鞋进入便于透气"), ("B", "先确认安全出口、灭火器位置与当班规范"), ("C", "携带饮料边实验边饮用"), ("D", "随意插拔他人正在运行的设备")], "B", "进入实验室前应熟悉应急通道与消防设施，严禁饮食或干扰运行中设备。"),
            (1, "使用示波器或直流电源发现电源线外皮破损时，应首先采取？", [("A", "用透明胶带缠好继续用"), ("B", "立即断电停用并提交故障报修单"), ("C", "戴棉手套继续通电"), ("D", "忽略并等待下次实验")], "B", "破损线缆存在触电和短路风险，须立即断电挂牌并报修。"),
            (1, "电气设备起火（带电状态）应优先选用哪种灭火器材？", [("A", "泡沫灭火器"), ("B", "用水直接泼灭"), ("C", "二氧化碳或干粉灭火器"), ("D", "湿毛巾直接盖住插座")], "C", "带电火灾严禁用水或泡沫，应切断电源并使用二氧化碳/干粉灭火器。"),
            (1, "实验结束离开工位前，关于仪器与电源操作正确的是？", [("A", "保持电源常开省去预热"), ("B", "保存数据、关闭设备电源并整理台面"), ("C", "只关闭显示器即可"), ("D", "让下位同学负责关闭")], "B", "规范关机断电并整理工位可有效降低夜间电气火灾风险。"),
            (1, "高精度 3D 打印机在高温喷头打印过程中，应避免？", [("A", "通过观察窗查看首层附着"), ("B", "手部伸入运行舱接触喷头或热床"), ("C", "记录耗材剩余量"), ("D", "在监控画面查看进度")], "B", "喷头温度常高于 220°C，运行期间伸手极易烫伤或机械夹伤。"),
            (1, "实验室日常预约设备应遵守的原则是？", [("A", "先占座后补约"), ("B", "使用本人账号实名预约并按时签到签退"), ("C", "借用他人账号预约高阶仪器"), ("D", "不用时无需取消预约")], "B", "实名预约与按时签到是保障机时公平和安全可追溯的前提。"),
            # L2 贵重设备与算力机房安全
            (2, "使用 A100 算力节点进行长时训练任务时，以下哪项符合规范？", [("A", "私自拆开风道面板加大通风"), ("B", "按预约时段挂载任务并监控显存与温度"), ("C", "将个人移动硬盘随意接入管理口"), ("D", "强行断电重启抢占他人容器")], "B", "贵重算力节点严禁物理拆机或违规抢占，需按配额规范作业。"),
            (2, "高光谱成像系统的标准卤素光源温度很高，关闭后正确的做法是？", [("A", "立刻装入密闭防潮箱"), ("B", "等待散热冷却后再加盖防尘罩"), ("C", "用酒精棉球立即擦拭灯珠"), ("D", "保持通电常亮")], "B", "高温卤素灯骤冷或密闭易引发爆裂或烤焦防护罩。"),
            (2, "64 导联 EEG 采集设备与导电膏使用完毕后，电极帽必须？", [("A", "直接揉成一团放入抽屉"), ("B", "按规程用温水轻柔冲洗并自然阴干"), ("C", "放入烘干机高温烘烤"), ("D", "使用强酸试剂浸泡")], "B", "不及时清洗导电膏会腐蚀电极镀层并影响信号阻抗。"),
            (2, "操作贵重仪器过程中出现软件报错或异常报警声，应？", [("A", "反复快速重启电源十次以上"), ("B", "停止操作、记录报警信息并通知实验员"), ("C", "自行卸载底层驱动"), ("D", "隐瞒问题直接签退离开")], "B", "记录完整现场报警并及时报修可避免二次损坏和连带责任。"),
            (2, "L2 级贵重仪器的预约审批流程是？", [("A", "免审批自动通过"), ("B", "经实验室管理员审批通过后方可使用"), ("C", "任意同学相互批准即可"), ("D", "口头告知即可上机")], "B", "根据平台分级管控策略，L2 贵重仪器须由管理员审批确认。"),
            (2, "在机房发现精密空调漏水或机柜温度骤升至 40°C 以上时，应？", [("A", "关闭告警蜂鸣器继续运行"), ("B", "立即上报管理员并按应急预案安全下电"), ("C", "搬来普通风扇吹向配电箱"), ("D", "等待下周例会再提")], "B", "高温与漏水属于严重设施风险，须立即上报并防止短路损毁。"),
            # L3 高危特种设备安全
            (3, "启动 UR5e 六轴协作机械臂执行运动轨迹前，必须先完成？", [("A", "关闭力矩碰撞检测以提升速度"), ("B", "清空工作半径内杂物并确认急停按钮触手可及"), ("C", "让旁观者站在臂展范围内拍照"), ("D", "直接跳过示教器低速验证")], "B", "机械臂启停前确认安全包络和急停可用是防人身伤害底线。"),
            (3, "四类激光精密切割工作站运行期间，最重要的安全要求是？", [("A", "打开防护门便于近距离观察火花"), ("B", "保持联锁防护门闭合、佩戴对应波长护目镜并严禁直视光束"), ("C", "佩戴普通太阳镜即可替代护目镜"), ("D", "单人操作且离开现场半小时")], "B", "四类高能激光可在毫秒级造成不可逆视网膜灼伤和火灾。"),
            (3, "开展高压电池包测试时，以下哪项防护措施是必需的？", [("A", "佩戴金属手链和手表便于操作"), ("B", "使用绝缘工具、确认接地与防爆舱锁闭并双人在岗"), ("C", "将灭火器放在走廊尽头"), ("D", "在电池附近堆放纸箱")], "B", "高压防爆实验严禁佩戴金属饰品，必须执行双人监护与绝缘防护。"),
            (3, "本平台中 L3 级高危仪器的审批机制与信用门禁规则是？", [("A", "系统自动通过且无信用限制"), ("B", "需导师→管理员两级串联审批，且信用分不低于 60"), ("C", "仅需学生自审"), ("D", "信用分低于 60 可加倍预约时长")], "B", "依据 CR-01/CR-02 规则，L3 高危仪器须两级审批并满足信用分门槛。"),
            (3, "高危设备一旦发生人员触电、机械夹伤或热失控冒烟，首要动作是？", [("A", "先拍视频发朋友圈"), ("B", "在确保自身安全前提下立即拍下急停/切断总闸并启动报警"), ("C", "继续完成剩余 5 分钟实验"), ("D", "自行拆解设备查找原因")], "B", "第一时间切断能量源与报警呼救是降低伤害扩大的关键。"),
            (3, "关于安全准入电子证书的有效期与复审规定，正确的是？", [("A", "一次考核终身有效且可转让"), ("B", "有效期 180 天，过期后系统在预约与签到双节点自动拦截"), ("C", "仅在预约时检查一次，过期仍可签到上机"), ("D", "只要截图保存就永久有效")], "B", "平台在预约与签到双节点实时校验未过期资质，杜绝失效上机。"),
        ]
        for lvl, qtext, opts, corr, exp in questions:
            db.add(
                SafetyQuestion(
                    safety_level=lvl,
                    question_text=qtext,
                    options_json=json.dumps([{"key": k, "text": t} for k, t in opts], ensure_ascii=False),
                    correct_option=corr,
                    explanation=exp,
                )
            )

        # 4. 预置安全准入资质与考试记录
        qual_specs = [
            ("student01", 3, 100, "LG-L3-20261201-SYY001"),
            ("lym", 2, 100, "LG-L2-20261202-LYM001"),
            ("hyj", 3, 83, "LG-L3-20261203-HYJ001"),
            ("rlb", 2, 100, "LG-L2-20261204-RLB001"),
            ("mentor01", 3, 100, "LG-L3-20261201-MNT001"),
            ("admin01", 3, 100, "LG-L3-20261201-ADM001"),
        ]
        for uname, lvl, score, cno in qual_specs:
            u = user_map[uname]
            db.add(SafetyAttempt(user_id=u.id, target_level=lvl, score=score, correct_count=round(score * 6 / 100), total_count=6, passed=True))
            db.add(
                SafetyQualification(
                    user_id=u.id,
                    safety_level=lvl,
                    cert_no=cno,
                    issued_at=now - timedelta(days=20),
                    expires_at=now + timedelta(days=160),
                    is_revoked=False,
                )
            )
        # 补充一次未通过记录使统计更真实
        db.add(SafetyAttempt(user_id=user_map["rlb"].id, target_level=3, score=67, correct_count=4, total_count=6, passed=False))

        # 5. 预置历史与近期多状态预约记录
        r1 = Reservation(
            user_id=user_map["student01"].id,
            instrument_id=inst_map["INST-101"].id,
            start_time=now + timedelta(hours=2),
            end_time=now + timedelta(hours=4),
            purpose="传感器时序波形采样与滤波算法验证",
            status=ReservationStatus.APPROVED.value,
        )
        r2 = Reservation(
            user_id=user_map["lym"].id,
            instrument_id=inst_map["INST-201"].id,
            start_time=now + timedelta(days=1, hours=1),
            end_time=now + timedelta(days=1, hours=4),
            purpose="多模态视觉模型微调与推理基准测试",
            status=ReservationStatus.PENDING_ADMIN.value,
        )
        r3 = Reservation(
            user_id=user_map["student01"].id,
            instrument_id=inst_map["INST-301"].id,
            start_time=now + timedelta(days=1, hours=5),
            end_time=now + timedelta(days=1, hours=7),
            purpose="六轴协作臂抓取路径规划与急停联锁验证",
            status=ReservationStatus.PENDING_MENTOR.value,
        )
        r4 = Reservation(
            user_id=user_map["hyj"].id,
            instrument_id=inst_map["INST-204"].id,
            start_time=now - timedelta(days=1, hours=2),
            end_time=now - timedelta(days=1),
            purpose="激光雷达与相机联合外参标定",
            status=ReservationStatus.COMPLETED.value,
            checkin_at=now - timedelta(days=1, hours=2),
            checkout_at=now - timedelta(days=1),
        )
        r5 = Reservation(
            user_id=user_map["rlb"].id,
            instrument_id=inst_map["INST-102"].id,
            start_time=now + timedelta(days=2, hours=2),
            end_time=now + timedelta(days=2, hours=5),
            purpose="雷达标定支架结构件封闭打印",
            status=ReservationStatus.APPROVED.value,
        )
        r6 = Reservation(
            user_id=user_map["hyj"].id,
            instrument_id=inst_map["INST-302"].id,
            start_time=now + timedelta(days=3, hours=1),
            end_time=now + timedelta(days=3, hours=3),
            purpose="微波耦合器掩模版激光微加工",
            status=ReservationStatus.PENDING_ADMIN.value,
        )
        db.add_all([r1, r2, r3, r4, r5, r6])
        db.flush()

        db.add_all([
            ApprovalLog(reservation_id=r1.id, approver_id=None, stage="AUTO", decision="APPROVED", comment="L1 自动审批通过"),
            ApprovalLog(reservation_id=r4.id, approver_id=user_map["admin01"].id, stage="ADMIN", decision="APPROVED", comment="实验方案合理，同意使用"),
            ApprovalLog(reservation_id=r6.id, approver_id=user_map["mentor01"].id, stage="MENTOR", decision="APPROVED", comment="已核实防护方案，同意提交管理员终审"),
        ])

        # 6. 预置 2 条故障报修工单（演示 CR-03 维护窗与受影响预警）
        inst_map["INST-202"].status = InstrumentStatus.MAINTENANCE.value
        t1 = MaintenanceTicket(
            instrument_id=inst_map["INST-202"].id,
            reporter_id=user_map["admin01"].id,
            assignee_id=user_map["admin01"].id,
            title="近红外光源风扇异响与光强校准",
            description="日常点检发现散热风扇出现间歇共振，计划停机更换轴承并重新标定白板反射率。",
            severity=TicketSeverity.MEDIUM.value,
            status=TicketStatus.IN_PROGRESS.value,
            window_start=now + timedelta(hours=6),
            window_end=now + timedelta(days=1, hours=6),
            affected_reservation_count=0,
        )
        t2 = MaintenanceTicket(
            instrument_id=inst_map["INST-101"].id,
            reporter_id=user_map["student01"].id,
            assignee_id=user_map["admin01"].id,
            title="CH3 探头 BNC 接口接触偶发抖动",
            description="更换备用无源探头后已恢复正常，记录备查。",
            severity=TicketSeverity.LOW.value,
            status=TicketStatus.RESOLVED.value,
            resolution_note="已更换全新 500MHz 探头并通过自检。",
            resolved_at=now - timedelta(days=2),
        )
        db.add_all([t1, t2])
        db.flush()

        # 7. 初始化防篡改审计哈希链记录
        record_audit(
            db,
            actor_id=user_map["sysadmin"].id,
            actor_name=user_map["sysadmin"].full_name,
            action="SYSTEM_INITIALIZED",
            target_type="system",
            target_id="labguard-v1",
            after_summary="instruments=12,users=7,questions=18",
        )
        record_audit(
            db,
            actor_id=user_map["admin01"].id,
            actor_name=user_map["admin01"].full_name,
            action="TICKET_CREATED",
            target_type="maintenance_ticket",
            target_id=t1.id,
            before_summary="inst=INST-202",
            after_summary="severity=MEDIUM,window=24h",
        )
        record_audit(
            db,
            actor_id=user_map["mentor01"].id,
            actor_name=user_map["mentor01"].full_name,
            action="RESERVATION_MENTOR_APPROVE",
            target_type="reservation",
            target_id=r6.id,
            before_summary="status=PENDING_MENTOR",
            after_summary="status=PENDING_ADMIN",
        )

        db.commit()
        print("种子数据填充完成：7 名用户，12 台仪器，18 道安全题库，6 条预约，2 条工单，3 条哈希链审计日志。")
    finally:
        db.close()


if __name__ == "__main__":
    seed_all()
