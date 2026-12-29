# -*- coding: utf-8 -*-
"""
阶段一 · 评分（八项 100 分）
- Python 计算四项（客观、可复核）：
    假设质量       20 —— 情报怎么判断、两个关键假设与真值差多少（原"信息使用"改造）
    决策组合自洽   15 —— 件量/设备/人员/派费是否配套
    测算合理性     10 —— 学生自填盈亏平衡与引擎真值比对
    融资方案       10 —— 缺口、股权或抽成、代价是否算清
- AI 教练打分四项（先看内容与逻辑，再看字数与框架）：
    商业画布       17 —— 内容 11 + 自洽 4 + 模块完整 2（缺模块只轻扣）
    计划书与表达   15 —— 内容与逻辑 9 + 结构 3 + 表达 3（缺章不降档）
    风险识别        8 —— 是否真实、是否点出最可能致命的一条、有没有触发条件与动作
    成长路径        5 —— 第二家店三选一的理由与复制条件
框架（十二章、九模块）与字数只作参考与提醒：缺章、缺模块、字数不足最多各让出几分，
不因此把整项压进低档，也不能因此阻止学生提交。
未接入大模型（或手动关闭）时，四项文字评分自动降级为本地规则，并在理由里注明。
"""
import json
import re

from .stage1_config import (
    PLAN_FRAMEWORK, PLAN_MIN_CHARS, CANVAS_HINTS, CANVAS_MIN_CHARS,
    POINTS, ASSUMPTION_TOL, GROWTH_MIN_CHARS, GROWTH_OPTIONS,
    KIND_ANSWER, SOURCE_QUALITY_PC, SOURCE_QUALITY_DV, ERROR_BANDS,
    NEGOTIATION_MAX_SCORE,
)

TRUE_CARD_KEYS = ["survey", "logistics", "courier", "compete", "rent"]
NOISE_KEY = "brochure"
JUDGE_LEVELS = ["可信", "存疑", "不可用"]
KIND_SHORT = {"一手数据（自己去问、去数、去看）": "一手",
              "二手数据（别人已整理发布的）": "二手",
              "渠道话术（有利益动机的一方自述）": "话术"}

SCHOOL_ALIAS = {
    "A": ["北京大学", "北大"],
    "B": ["中央民族大学", "民族大学", "民大"],
    "C": ["中国政法大学", "政法", "法大"],
    "D": ["北京化工大学", "化工", "北化"],
}
BUSINESS_WORDS = ["学生", "客户", "派费", "寄件", "租金", "人员", "设备",
                  "成本", "收入", "广告", "宣传", "校内", "驿站", "代收", "折旧", "人工"]


# ============================================================
# 一、Python 计算项
# ============================================================
def _score_assumption(result: dict, viewed: list, judge: dict) -> dict:
    """假设质量：情报判断 + 来源类型 + 两个关键假设准不准 + 有没有被话术带跑。

    20 分 = 覆盖 5（五张真卡判断了几张）+ 验证办法 4（每条给动作，最多两条）
           + 来源类型 3（一手/二手/话术标对几张）+ 假设准确 8（两个假设各 4）
    """
    judge = judge or {}
    judged_true = [k for k in viewed if k in TRUE_CARD_KEYS and (judge.get(k) or {}).get("level")]
    cover = 5.0 * len(judged_true) / len(TRUE_CARD_KEYS)

    ACTS = ("查", "要", "问", "数", "看", "测", "抽样", "对比", "找", "验证", "核", "蹲")
    checks = [k for k in viewed
              if len((judge.get(k) or {}).get("check", "").strip()) >= 6
              and any(a in (judge.get(k) or {}).get("check", "") for a in ACTS)]
    verify = min(4.0, 2.0 * len(checks))

    # 来源类型：一手 / 二手 / 渠道话术，标对才给分（市场调查与预测的第一道判断）
    labeled = [k for k in viewed if (judge.get(k) or {}).get("kind")]
    kind_hit = [k for k in labeled
                if (judge.get(k) or {}).get("kind") == KIND_ANSWER.get(k)]
    kind = 3.0 * len(kind_hit) / len(labeled) if labeled else 0.0

    misread = [k for k in viewed if k in TRUE_CARD_KEYS
               and (judge.get(k) or {}).get("level") == "不可用"]

    p = POINTS[result.get("point_key", "D")]
    acc, acc_notes = 0.0, []
    for label, got, true_v in (("人均件量", result["per_capita"], p["per_capita"]),
                               ("竞争分流", result["diversion"], p["diversion"])):
        err = abs(got - true_v) / true_v if true_v else 1.0
        if err <= ASSUMPTION_TOL:
            acc += 4.0
        elif err <= 0.30:
            acc += 2.0
            acc_notes.append(f"{label}偏差 {err * 100:.0f}%")
        else:
            acc_notes.append(f"{label}偏差 {err * 100:.0f}%，方向明显错了")

    penalty = 0.0
    b = judge.get(NOISE_KEY) or {}
    if NOISE_KEY in viewed and b.get("level") == "可信":
        penalty += 4.0
        acc_notes.append("把招商手册当可信情报用了")
    if misread:
        penalty += 1.5 * len(misread)
        acc_notes.append(f"把 {len(misread)} 张真情报判成“不可用”，判断过头了")

    score = max(0.0, min(20.0, cover + verify + kind + acc - penalty))
    parts = []
    if len(judged_true) < len(TRUE_CARD_KEYS):
        parts.append(f"真情报只判断了 {len(judged_true)}/5 张")
    if len(checks) < 3:
        parts.append(f"只给了 {len(checks)} 条验证办法，假设还是拍脑袋")
    if labeled and len(kind_hit) < len(labeled):
        wrong = [f"{k}（应标{KIND_SHORT.get(KIND_ANSWER.get(k), '')}）"
                 for k in labeled if k not in kind_hit][:3]
        parts.append(f"来源类型标对 {len(kind_hit)}/{len(labeled)} 张，标错的是"
                     + "、".join(wrong) + "；一手/二手/话术分不清，可信度就打不准")
    elif not labeled:
        parts.append("看完卡没标来源类型（一手/二手/话术），等于没做数据来源判断")
    parts += acc_notes
    reason = ("情报都做了来源类型与可信度判断、给了验证办法，两个关键假设也压在合理区间。" if not parts
              else "；".join(parts) + "。")
    if not viewed:
        reason = "一张情报都没看，两个关键假设没有依据，等于凭空填数。"
    return {"name": "假设质量与情报判断", "score": score, "max": 20,
            "reason": reason, "source": "Python"}


def _score_fit(result: dict, engaged: bool = True) -> dict:
    """组合自洽：件量、设备、人员、派费是否互相匹配。"""
    score = 15.0
    notes = []
    util = result["capacity"] / result["potential"] if result["potential"] else 0
    if util > 1.35:
        score -= 5
        notes.append(f"处理能力是需求的 {util * 100:.0f}%，设备和人员配得过头，投资回收被拖长")
    elif util < 0.6:
        score -= 5
        notes.append(f"处理能力只有需求的 {util * 100:.0f}%，人和设备都跟不上，件量被自己卡住")
    if result["bottleneck"] == "人员" and result["staff"] < 4:
        score -= 4
        notes.append(f"{result['staff']} 个人只能处理 {result['q']:,.0f} 件，需求接不满")
    if not result["exclusive_ok"]:
        score -= 3
        notes.append("日均不到 1,200 件，拿不到独家合作，派费谈判底气不足")
    if result["safety_margin"] < 0.05 and result["profit"] > 0:
        score -= 3
        notes.append("安全边际几乎为零，抗不住一点波动")
    score = max(0.0, score)
    reason = ("件量、设备、人员、派费互相匹配。" if not notes
              else "；".join(notes) + "。")
    if not engaged:
        score *= 0.3
        reason += "（没有翻情报、也没做任何判断和文字，配置分按 30% 计）"
    return {"name": "决策组合自洽", "score": score, "max": 15,
            "reason": reason, "source": "Python"}


def _score_math(result: dict, my_breakeven, probe: dict = None) -> dict:
    """测算：自己算的盈亏平衡 + 假设的依据来源 + 预测区间宽度。

    10 分 = 平衡点口径 6.5 + 依据来源 2 + 误差区间 1.5
    """
    probe = probe or {}
    if not my_breakeven or my_breakeven <= 0:
        return {"name": "测算合理性", "score": 0.0, "max": 10,
                "reason": "没有提交自己的盈亏平衡测算，这一项拿不到分。", "source": "Python"}
    err = abs(my_breakeven - result["breakeven"]) / result["breakeven"]
    notes = []
    if err <= 0.03:
        be, note = 6.5, "盈亏平衡算得准，口径正确。"
    elif err <= 0.10:
        be, note = 5.0, f"盈亏平衡差 {err * 100:.0f}%，口径大致对但有偏差。"
    elif err <= 0.20:
        be, note = 3.5, f"盈亏平衡差 {err * 100:.0f}%，大概率漏了某项固定成本。"
    else:
        be, note = 1.0, (f"盈亏平衡差 {err * 100:.0f}%，"
                         f"系统值 {result['breakeven']:,.0f} 件，你的测算口径要重学。")

    # 依据来源：同样是"人均 6 件"，查后台和凭感觉估，含金量不同
    src_pc, src_dv = probe.get("src_pc"), probe.get("src_dv")
    qs = [SOURCE_QUALITY_PC.get(src_pc), SOURCE_QUALITY_DV.get(src_dv)]
    qs = [q for q in qs if q is not None]
    src_score = 2.0 * (sum(qs) / len(qs)) if qs else 0.0
    if not qs:
        notes.append("两个假设都没写依据来源，等于没交代数是哪来的")
    elif min(qs) < 0.5:
        weak = []
        if (SOURCE_QUALITY_PC.get(src_pc) or 0) < 0.5:
            weak.append("人均件量的来源")
        if (SOURCE_QUALITY_DV.get(src_dv) or 0) < 0.5:
            weak.append("竞争分流的来源")
        notes.append("、".join(weak) + "撑不住这个数（问卷问不出分流、手册讲不了本校）")

    # 误差区间：真值落在你给的区间里才算会做预测
    p = POINTS[result.get("point_key", "D")]
    devs = [abs(result["per_capita"] - p["per_capita"]) / p["per_capita"] if p["per_capita"] else 1.0,
            abs(result["diversion"] - p["diversion"]) / p["diversion"] if p["diversion"] else 1.0]
    dev = max(devs)
    band = probe.get("band")
    band = (band or 0) / 100.0
    if band >= dev:
        band_score = 1.5
        notes.append(f"误差区间 ±{band * 100:.0f}% 把实际偏差（{dev * 100:.0f}%）装住了")
    elif band >= 0.6 * dev:
        band_score = 0.8
        notes.append(f"误差区间 ±{band * 100:.0f}% 略窄，实际偏了 {dev * 100:.0f}%")
    else:
        band_score = 0.2
        notes.append(f"误差区间只给 ±{band * 100:.0f}%，实际偏了 {dev * 100:.0f}%，"
                     "这是过度自信——区间估计不是走形式")

    score = min(10.0, be + src_score + band_score)
    reason = note + ("" if not notes else "；".join(notes) + "。")
    return {"name": "测算合理性", "score": score, "max": 10,
            "reason": reason, "source": "Python"}


def _score_finance(finance: dict, result: dict) -> dict:
    """融资方案：缺口算没算、代价写没写清、有没有过度稀释或视而不见。"""
    if not finance or not finance.get("mode"):
        return {"name": "融资方案", "score": 0.0, "max": 10,
                "reason": "没有选资金方案。自有 6 万撑不起这笔投资，缺口必须交代。",
                "source": "Python"}
    note = (finance.get("note_input") or "").strip()
    score = 3.0                                  # 选了方案
    gap = finance.get("gap", 0.0)
    if gap > 0 or finance.get("mode") == "trim":
        score += 3.0                             # 缺口被处理掉（降档消掉也算）
    text = note
    nums = any(ch.isdigit() for ch in text)
    if len(text) >= 60 and nums:
        score += 2.0
    elif len(text) >= 30:
        score += 1.0
    equity = finance.get("equity", 0.0) or 0.0
    if equity > 0.55:
        score = max(0.0, score - 2.0)

    # 创始团队内部分股：合计 100%、发起人占最多
    split = finance.get("team_split") or {}
    total = sum(int(v or 0) for v in split.values())
    lead = int(split.get("lead") or 0)
    split_ok = total == 100 and lead > max(int(split.get("ops") or 0),
                                           int(split.get("net") or 0))
    if total == 100:
        score += 2.0 if split_ok else 1.0
        split_note = (f"团队分股 {lead}/{split.get('ops', 0)}/{split.get('net', 0)}，发起人有拍板权。"
                      if split_ok else
                      f"团队分股 {lead}/{split.get('ops', 0)}/{split.get('net', 0)}，"
                      "合计对了，但发起人不是最大股东，谁拍板说不清。")
    elif total > 0:
        split_note = f"团队分股合计只有 {total}%，这笔账没算完。"
    else:
        split_note = "创始团队三个人的股份没分，只交代了对外的钱，没交代对内的权。"

    if equity > 0.55:
        reason = f"出让 {equity * 100:.0f}% 股权换 5 万左右，稀释过度，控制权已经旁落。" + split_note
    elif not text:
        reason = "选了资金方案，但没写自己付出的代价（股比、抽成、处理能力损失）。" + split_note
    elif not nums:
        reason = "写了理由但没落到数字，说不清这笔钱到底贵不贵。" + split_note
    else:
        reason = "缺口、代价与自己的净收益都对上了。" + split_note
    return {"name": "融资方案", "score": min(10.0, score), "max": 10,
            "reason": reason, "source": "Python"}


# ============================================================
# 二、AI 教练打分项（含本地规则兜底）
# ============================================================
def _score_negotiation(nego: dict, result: dict) -> dict:
    """谈判沟通（附加 5 分）：发起谈判 + 诉求具体 + 用对筹码 + 不硬谈不可议项。"""
    nego = nego or {}
    logs = nego.get("logistics") or []
    cours = nego.get("courier") or []
    stu = [h.get("text", "") for h in logs + cours
           if h.get("who") == "student" and (h.get("text") or "").strip()]
    if not stu:
        return {"name": "谈判沟通（附加）", "score": 0.0, "max": NEGOTIATION_MAX_SCORE,
                "reason": "没有与后勤、快递商谈过条件，谈判这一项拿不到分。", "source": "Python"}
    score = 1.5
    detail = []
    objects = ["派费", "结算单价", "租金", "独家", "位置", "考核", "进楼", "续约", "备案",
               "通道", "件量", "动线", "准入", "补贴"]
    concrete = [m for m in stu if any(c.isdigit() for c in m) and any(o in m for o in objects)]
    if concrete:
        score += 1.5
        detail.append("诉求落到了具体对象和数字")
    else:
        detail.append("诉求没落到具体对象或数字（派费几分、独家、位置、考核条款）")

    cou_txt = " ".join(h.get("text", "") for h in cours if h.get("who") == "student")
    log_txt = " ".join(h.get("text", "") for h in logs if h.get("who") == "student")
    if any(k in cou_txt for k in ["件量", "日均", "独家", "稳定", "后台"]):
        score += 1.0
        detail.append("快递商谈判用了件量/独家门槛这个筹码")
    else:
        detail.append("没把件量、独家门槛当成谈判筹码")
    if any(k in log_txt for k in ["位置", "考核", "续约", "准入", "备案", "动线"]):
        score += 0.5

    rent_push = [h for h in logs if h.get("who") == "student"
                 and any(k in h.get("text", "") for k in ["租金", "房租", "降价", "减免", "砍价", "便宜"])]
    if rent_push:
        score -= 0.5
        detail.append("在不可议价的租金上硬谈，没分清哪些条款能谈")

    score = max(0.0, min(NEGOTIATION_MAX_SCORE, score))
    reason = "；".join(detail) + "。"
    return {"name": "谈判沟通（附加）", "score": score, "max": NEGOTIATION_MAX_SCORE,
            "reason": reason, "source": "Python"}
def _numbers(text: str) -> list:
    out, buf = [], ""
    for ch in text:
        if ch.isdigit() or ch == ".":
            buf += ch
        else:
            if buf:
                try:
                    v = float(buf.rstrip("."))
                    out.append(v * 10000 if ch == "万" else v)
                except ValueError:
                    pass
                buf = ""
            elif ch == "万" and out:
                out[-1] *= 10000
    if buf:
        try:
            out.append(float(buf.rstrip(".")))
        except ValueError:
            pass
    return out


def _hit_number(text: str, target: float, tol: float) -> bool:
    if not target:
        return False
    return any(abs(v - target) / abs(target) <= tol for v in _numbers(text))


def _systems_prompt() -> str:
    return (
        "你是《驿站风云》阶段一「创业机会评价与商业计划」的评审教练，身份相当于校园实体项目的投资评审人，"
        "不是按模板打勾的检查员。你要判断的是：这份方案**能不能拿钱去干**，学生的判断力到哪一步。"
        "本次只评这一份一次性创业方案：机会判断、商业模式画布、计划书、风险与成长路径。"
        "阶段二是月度运营教练（7 期经营、满意度、投诉、保管费、广告分成），阶段三讲服务与竞争，"
        "阶段四讲长期战略——不要拿它们的口径扣分。"
        "只输出 JSON 对象，不要解释、不要 markdown、不要代码围栏。"
        "\n【评审顺序：先内容与逻辑，再结构与字数】"
        "① 先找论证链：假设从哪来（情报、访谈、抽样）→ 件量怎么推 → 成本怎么摊 → 利润与回收 → "
        "所以选这个点位、这套配置、这个派费。链子断在哪就在哪扣分，并指出断点。"
        "② 再看数字自洽：计划书里的件量、平衡点、利润、回收期要和系统推演对得上；"
        "对不上时先判断是不是口径差异（砍档、谈到更低派费、改了人员），有解释就不算错，"
        "没解释就是硬伤，直接点名是哪两个数打架。"
        "③ 然后看有没有反面思考：承认亏损、说不选某个点位、给出触发条件与退出动作，这些是加分项。"
        "④ 最后才看结构与表达：十二章框架、九模块只是写作参考，缺章缺模块只在理由里提醒一句，"
        "**绝不因为框架不全把分数压进低档**；文风朴素、没有小标题、章节顺序不同，都不扣分。"
        "\n【专业诊断：每个问题都要归到下面四类之一，并说清出现在哪一段】"
        "（a）假设无依据或与情报打架（学生自己看的卡上写了什么、他信了几分）；"
        "（b）单位经济性算错（漏固定成本、把装修折进月度成本、把潜在件量当成交付件量、"
        "把寄件毛利当净利、折旧口径错）；"
        "（c）风险与退出空转（只有名词，没有触发阈值和动作，比如“件量低于多少就减到几人”）；"
        "（d）对手方视角缺失（快递商凭什么给这个派费、学校凭什么续约、学生凭什么不用快递柜）。"
        "\n【这一期必看的三件事，至少评到两件】"
        "需求的来源与量级是否可以证伪；这套配置的单位经济性在件量下滑 20% 时还成不成立；"
        "缺口那 5 万用股权还是抽成补，代价差在哪。"
        "\n【硬性禁止】"
        "不因字数给分或扣分（300 字讲清逻辑可以高分，2,000 字空话必须低分）；"
        "不把「结构完整、面面俱到」当好方案；不复述学生原话当理由；不编造学生没写的内容；"
        "不把教师端真值写进理由或总评（只说偏乐观/偏保守与方向）；"
        "不使用“整体不错”“继续努力”“建议进一步完善”“逻辑清晰”这类空评语。"
        "\n【理由写法】每条 70 字以内，三段式：定位（可引学生原句片段，不超过 12 字）→ "
        "诊断（属于上面哪类问题，错在哪）→ 改法（可执行，带数字或对象）。"
        "例：“‘日均 1100 件’是按 1.6 万人算的，可你的分流填了 15%，两处口径打架；"
        "要么把分流改成 40%，要么把件量降到 700 再谈派费。”"
        "\n【总评】按评审会主席的口吻，80 字以内：一句最值得肯定的判断 + 一处最致命的漏洞 + 一个必须补的动作。"
    )


def _grade_user_prompt(result: dict, viewed: list, judge: dict, canvas: dict,
                       plan: str, risks: list, finance: dict, growth: dict,
                       probe: dict = None, review: dict = None) -> str:
    judge = judge or {}
    probe = probe or {}
    review = review or {}
    cards = []
    for k in viewed:
        j = judge.get(k) or {}
        cards.append(f"{k}（来源类型：{KIND_SHORT.get(j.get('kind'), '未标')}；"
                     f"判断：{j.get('level') or '未标'}；验证：{j.get('check') or '无'}）")
    canvas_txt = "\n".join(
        [f"- {m}（{len((v or '').strip())} 字）：{(v or '').strip() or '（空）'}"
         for m, v in canvas.items()])
    risk_txt = "\n".join([f"{i + 1}. {(r or '').strip() or '（空）'}"
                          for i, r in enumerate(risks)])
    payback = ("无法回收" if result["payback_months"] is None
               else f"{result['payback_months']:.0f} 个月")
    chapters = "、".join([f"{s['no']}{s['title']}" for s in PLAN_FRAMEWORK])
    p = POINTS[result.get("point_key", "D")]
    fin_txt = "（未选择资金方案）"
    if finance and finance.get("name"):
        fin_txt = (f"选了{finance['name']}：缺口 {finance.get('gap', 0):,.0f} 元，"
                   f"出让股权 {finance.get('equity', 0) * 100:.0f}%，"
                   f"每月被分走/抽走 {finance.get('monthly_cost', 0):,.0f} 元，"
                   f"自己留 {finance.get('take_home', 0):,.0f} 元/月。"
                   f"学生写的理由：{(finance.get('note_input') or '（空）').strip()}")
    grow_txt = "（未选择成长路径）"
    if growth and growth.get("mode"):
        grow_txt = f"选了「{growth['mode']}」，理由：{(growth.get('reason') or '（空）').strip()}"
    src_pc = probe.get("src_pc") or "未填"
    src_dv = probe.get("src_dv") or "未填"
    band = probe.get("band")
    band_txt = f"±{band}%" if band else "未给"
    rv_txt = "（未做事前自评）"
    if review.get("direction"):
        rv_txt = (f"自评方向：{review['direction']}；认为偏差主要来自："
                  f"{review.get('cause') or '未填'}；自己的话：{(review.get('note') or '（空）').strip()[:120]}")
    return f"""
【情境】四所高校同期招校园驿站运营方，合同期 5 年（第 3 年考核，合格续 2 年），小组只能选一个点位。
这是一个**校园快递驿站**项目：收入来自派费（快递商按件结算）、寄件转化毛利、店内广告招商；
成本来自场地租金、人员工资、设备折旧（总价÷120）、单件操作成本（0.15 元/件）、宣传投入。
关键变量**不是系统白给的**：人均月件量、竞争分流由学生自己判断（情报里的说法带样本偏差与动机）。
【小组的推演结果（按学生所填假设算出，视为客观事实）】
点位：{result['point']}（在校 {result['students']:,} 人）
学生假设：人均 {result['per_capita']:.2f} 件/人·月，竞争分流 {result['diversion'] * 100:.0f}%
教师端真值：人均 {p['per_capita']} 件、分流 {p['diversion'] * 100:.0f}%
设备：{result['device_tier']}档　人员：{result['staff']} 人　派费：{result['fee']} 元/件
实际件量：{result['q']:,.0f} 件/月（日均 {result['daily_q']:,.0f} 件，独家门槛 1,200 件/日）
盈亏平衡件量：{result['breakeven']:,.0f} 件/月　月利润：{result['profit']:,.0f} 元
初始投资：{result['investment'] / 10000:.1f} 万元　回收期：{payback}
当前瓶颈：{result['bottleneck']}　安全边际：{result['safety_margin'] * 100:.0f}%
【小组查看过的情报卡及判断】{"；".join(cards) if cards else '（一张都没看）'}
【假设的依据来源与预测区间】人均件量来源：{src_pc}　竞争分流来源：{src_dv}　声明的误差区间：{band_txt}
【事前自评（提交前写的，用来对照结果）】{rv_txt}
【资金方案】{fin_txt}
【第二家店的选择】{grow_txt}

【商业画布九模块（学生填写，每模块要求不少于 80 字）】
{canvas_txt}
每模块该写的内容：
{chr(10).join([f"- {m}：{CANVAS_HINTS[m]}" for m in canvas.keys()])}

【商业计划书（学生填写，课程要求不少于 3,000 字，框架十二章）】
{(plan or '（空）').strip()}
框架十二章：{chapters}

【三条风险（学生填写，第一条应为最可能让项目失败的）】
{risk_txt}

【评分标准（分数必须靠校园驿站这个项目本身，不要用泛泛的创业套话给分）】
1) canvas（满分 17）= 内容 11 + 自洽 4 + 模块完整 2。
   内容 11 分：九模块是否落到具体对象、数字和动作（客户是谁、件量多少、派费几毛、成本怎么摊、
   谁来做、渠道怎么铺）。"服务好、客户至上、打造一流驿站"这类空话一律不得分。
   自洽 4 分：收入、成本、渠道、人员设备要和所选点位与假设对得上。
   模块完整 2 分：只按缺几个模块轻扣（缺 1 个约 0.3，最多扣 2），
   **单模块字数不足 80 只在理由里提醒，不额外扣分**；九模块全空才给 0 分。
2) plan（满分 15）= 内容与逻辑 9 + 结构 3 + 表达 3。
   内容与逻辑 9 分：论证链走得通（假设依据 → 件量 → 成本 → 利润 → 回收 → 所以选这套点位与配置），
   关键数字与推演一致（盈亏平衡 {result['breakeven']:,.0f} 件、月利润 {result['profit']:,.0f} 元、
   回收期 {payback}、初始投资 {result['investment'] / 10000:.1f} 万元，允许四舍五入），
   差异有解释；亏损时敢承认并说清为什么还值得试。编造数字或与自己推演矛盾且无解释，本项不超过 6 分。
   **其中 2 分专看第二章「调查与预测」的证据链**：有没有写清调查设计（用了哪几种来源、
   样本多大、怎么分层）、不同来源的数据差异、从数据到取用值的预测过程、以及误差区间；
   只写"经过调查""据问卷显示"而不给来源、样本与推断过程，这 2 分不给。
   结构 3 分：按十二章覆盖轻扣（缺 1 章约 0.25，最多扣 3）。**框架只是参考，
   缺章不得把本项压到 9 分以下，章节顺序不同、没有小标题都不扣分。**
   表达 3 分：用派费/单件贡献/折旧/回收期这类业务语言，没有大话空话。
   字数只是门槛：短而清楚可以拿满分，长而空必须低分，你按内容给分即可，不要因为写得长就加分。
3) risk（满分 8）：三条都是校园驿站真风险 3 分（合格例子：开学季后件量回落、
   快递商把派费压到 0.50、学校上调租金或收回场地、学生投诉与丢件赔偿、隔壁新开代收点分流）；
   点出最可能致命那一条并说明理由 3 分（通常是件量/需求不及预期，或假设本身偏乐观）；
   每条给出触发条件 + 动作 2 分（"某月件量低于 X 就减到 3 人"这类可执行的写满，
   只写"加强管理""密切关注"不得分）。
4) growth（满分 5，成长路径 + 误差复盘）：
   选了三选一且理由落到本项目 1.5 分（只说"要扩张"不得分）；
   给出复制的前提条件（月利润门槛、人能不能复制、流程能不能标准化）1.5 分；
   承认单点跑通与可复制的差别 0.5 分；
   **误差复盘 1.5 分**：事前自评的方向与真实偏差是否一致（说准了得满分、方向说反了这 1.5 分全失），
   归因是否指向真因（把方向错说成"外部变化"而不是样本/方法/判断，只给 0.5）。

【输出格式（严格按此 JSON，不要多字段）】
{{"canvas":{{"score":数字,"reason":"40字内"}},"plan":{{"score":数字,"reason":"40字内"}},"risk":{{"score":数字,"reason":"40字内"}},"growth":{{"score":数字,"reason":"40字内"}},"comment":"一句话总评，60字内"}}
"""


def _ai_grade(result: dict, viewed: list, judge: dict, canvas: dict, plan: str,
              risks: list, finance: dict, growth: dict,
              probe: dict = None, review: dict = None) -> dict:
    """一次调用让 AI 教练同时给四项文字评分；失败返回 {}。"""
    from station_graph.llm_client import chat, parse_json, llm_available
    if not llm_available():
        return {}
    txt = chat(_systems_prompt(),
               _grade_user_prompt(result, viewed, judge, canvas, plan, risks,
                                  finance, growth, probe, review),
               temperature=0.2, json_mode=True, max_tokens=1000, thinking="disabled")
    data = parse_json(txt)
    if not isinstance(data, dict) or not data:
        return {}
    return data


def _as_item(name: str, key: str, cap: float, data: dict, fallback: dict) -> dict:
    """把 AI 返回的一项转成评分项；缺字段或异常则用本地规则兜底。"""
    block = data.get(key) if isinstance(data, dict) else None
    if isinstance(block, dict) and block.get("score") is not None:
        try:
            sc = float(block["score"])
        except (TypeError, ValueError):
            sc = None
        if sc is not None:
            sc = max(0.0, min(cap, sc))
            reason = str(block.get("reason", "")).strip() or "AI 教练未给出理由。"
            return {"name": name, "score": sc, "max": cap,
                    "reason": reason, "source": "AI 教练"}
    fallback = dict(fallback)
    fallback["reason"] = fallback["reason"] + "（本地规则打分，未调用大模型）"
    return fallback


# ---- 本地兜底规则（与大模型同口径，仅用于无网络/关闭大模型时）----
def _local_canvas(canvas: dict) -> dict:
    def concrete(v: str) -> bool:
        """写到对象/数字/动作就算落地；20 字只是防"填了个词"，不是评分门槛。"""
        t = (v or "").strip()
        if len(t) < 20:
            return False
        return any(ch.isdigit() for ch in t) or len([w for w in BUSINESS_WORDS if w in t]) >= 2

    filled = [m for m, v in canvas.items() if (v or "").strip()]
    solid_n = [m for m, v in canvas.items() if concrete(v)]
    score = 15.0 * len(solid_n) / 9 + 2.0 * len(filled) / 9   # 内容 15 + 模块完整 2
    if len(filled) < 9:
        reason = (f"九模块填了 {len(filled)} 个、其中 {len(solid_n)} 个写到具体对象或数字；"
                  "空着的模块老板会追着问，但不影响提交。")
    elif len(solid_n) < 6:
        reason = (f"九个模块都有字，只有 {len(solid_n)} 个写到具体对象、数字或动作，"
                  "多数还停在名词层面。")
    else:
        reason = "九模块都落到具体对象与数字，画布能撑住方案。"
    return {"name": "商业画布完整与自洽", "score": score, "max": 17,
            "reason": reason, "source": "本地规则"}


def _local_plan(plan: str, result: dict) -> dict:
    text = (plan or "").strip()
    if not text:
        return {"name": "计划书与表达", "score": 0.0, "max": 15,
                "reason": "计划书还没写，内容分无从判断。", "source": "本地规则"}
    hit = [s["title"] for s in PLAN_FRAMEWORK
           if any(k in text for k in [s["title"], s["no"] + "、"])]
    complete = 3.0 * len(hit) / len(PLAN_FRAMEWORK)     # 框架只占 3 分，缺章不压档
    acc, notes = 0.0, []
    if _hit_number(text, result["breakeven"], 0.08):
        acc += 3.5
    else:
        notes.append("没有写对盈亏平衡件量")
    if result["profit"] > 0:
        if _hit_number(text, result["payback_months"] or 0, 0.3) or \
                _hit_number(text, result["profit"], 0.2):
            acc += 4.0
        else:
            notes.append("没有写对月利润或回收期")
    else:
        if "亏" in text or "无法回收" in text:
            acc += 4.0
        else:
            notes.append("推演已亏损，计划书却没承认")
    structured = (len([ln for ln in text.splitlines() if ln.strip()]) >= 3
                  or any(t in text for t in ["一、", "二、", "1.", "1、", "①", "（一）"]))
    dense = len([w for w in BUSINESS_WORDS if w in text]) >= 4
    expr = (2.0 if structured else 0.0) + (2.5 if dense else 0.0)
    score = min(15.0, complete + acc + expr)
    parts = [f"覆盖 {len(hit)}/{len(PLAN_FRAMEWORK)} 章（框架只作参考）"]
    if notes:
        parts.append("；".join(notes))
    reason = "；".join(parts) + "。"
    return {"name": "计划书与表达", "score": score, "max": 15,
            "reason": reason, "source": "本地规则"}


def _local_risk(risks: list) -> dict:
    valid = [r for r in risks if (r or "").strip()]
    score = min(8.0, len(valid) / 3 * 5.5)
    if any(("失败" in (r or "")) or ("致命" in (r or "")) or ("最可能" in (r or "")) for r in valid):
        score += 2.5
    score = min(8.0, score)
    if not valid:
        reason = "没有写风险，等于假设一切按计划走。"
    elif len(valid) < 3:
        reason = f"只写了 {len(valid)} 条风险，覆盖面不够。"
    else:
        reason = "风险条数够，且指出了可能致命的那一条。"
    return {"name": "风险识别与应对", "score": score, "max": 8,
            "reason": reason, "source": "本地规则"}


def _local_growth(growth: dict, review: dict = None, dir_hit=None) -> dict:
    """本地兜底：路径 1.5 + 复制前提 1.5 + 单点/复制差别 0.5 + 误差复盘 1.5。"""
    growth = growth or {}
    review = review or {}
    mode = growth.get("mode")
    reason_txt = (growth.get("reason") or "").strip()
    rv_pts, rv_note = 0.0, ""
    if review.get("direction") and review.get("cause"):
        if dir_hit is True:
            rv_pts, rv_note = 1.5, "事前自评说准了方向。"
        elif dir_hit is None:
            rv_pts, rv_note = 0.75, "有事前自评，方向还要看结果才能判。"
        else:
            rv_pts, rv_note = 0.5, "有事前自评，但方向说反了——预测不是事后解释。"
    else:
        rv_note = "没做事前自评（方向 + 归因），误差复盘这 1.5 分拿不到。"
    if not mode:
        return {"name": "成长与误差复盘", "score": rv_pts, "max": 5,
                "reason": "没有做第二家店的选择，等于只想着守住单店。" + rv_note,
                "source": "本地规则"}
    score = 1.5
    if len(reason_txt) >= GROWTH_MIN_CHARS:
        score += 1.5
    if any(ch.isdigit() for ch in reason_txt):
        score += 0.5
    score += rv_pts
    score = min(5.0, score)
    if mode == "被收购" and not ("倍" in reason_txt or "万" in reason_txt):
        score = max(0.0, score - 0.5)
        return {"name": "成长与误差复盘", "score": score, "max": 5,
                "reason": ("选了被收购，但没给这家店值多少钱。单店能卖多少要按"
                           "月利润的 12—24 倍算出来，否则“套现”只是句话。") + rv_note,
                "source": "本地规则"}
    return {"name": "成长与误差复盘", "score": score, "max": 5,
            "reason": ("选了" + mode + ("，理由写到了具体条件。" if score >= 4 else
                                        "，但没给出复制的门槛或前提。")) + rv_note,
            "source": "本地规则"}


def _apply_length_caps(canvas_item: dict, plan_item: dict, canvas: dict, plan: str) -> None:
    """字数只是参考：未达下限最多让出几分，绝不把整项压进低档。"""
    n_ok = len([1 for v in canvas.values() if len((v or "").strip()) >= CANVAS_MIN_CHARS])
    canvas_cap = 15.0 + 2.0 * n_ok / 9          # 九模块全达标才拿满 17，最多让出 2 分
    if canvas_item["score"] > canvas_cap:
        canvas_item["score"] = canvas_cap
        canvas_item["reason"] += (f"（{CANVAS_MIN_CHARS} 字参考线只有 {n_ok}/9 个模块达到，"
                                  f"本项上限按 {canvas_cap:.1f} 分计；字数只作参考，内容够实照样高分）")

    n_plan = len(re.sub(r"\s+", "", plan or ""))  # 与 Word 附件抽取口径一致：不计空白与换行
    if n_plan >= PLAN_MIN_CHARS:
        plan_cap = 15.0
    elif n_plan >= 2000:
        plan_cap = 13.5
    elif n_plan >= 1200:
        plan_cap = 12.0
    elif n_plan > 0:
        plan_cap = 10.0
    else:
        plan_cap = 0.0
    if plan_item["score"] > plan_cap:
        plan_item["score"] = plan_cap
        plan_item["reason"] += (f"（{n_plan} 字，低于课程 {PLAN_MIN_CHARS} 字参考线，"
                                f"本项上限按 {plan_cap:.1f} 分计；字数不是主判据，写得短而清楚也可以拿高分）")


def _advice(result: dict, viewed: list, judge: dict, canvas: dict, plan: str,
            risks: list, my_breakeven, finance: dict, growth: dict,
            probe: dict = None, review: dict = None, nego: dict = None) -> list:
    """提交后的提醒清单：缺什么提一句，供学生自己补，不影响能否提交、不影响分数档位。"""
    judge = judge or {}
    probe = probe or {}
    review = review or {}
    out = []
    text = plan or ""
    n_plan = len(re.sub(r"\s+", "", text))
    if not n_plan:
        out.append("计划书正文是空的，这一项只能记 0 分。")
    else:
        if n_plan < PLAN_MIN_CHARS:
            out.append(f"计划书 {n_plan} 字，课程参考线 {PLAN_MIN_CHARS} 字，"
                       f"还有 {PLAN_MIN_CHARS - n_plan} 字没展开；字数只作参考，不影响能否提交。")
        hit = [s["title"] for s in PLAN_FRAMEWORK
               if any(k in text for k in [s["title"], s["no"] + "、"])]
        miss = [s["title"] for s in PLAN_FRAMEWORK if s["title"] not in hit]
        if miss:
            out.append("计划书没写到：" + "、".join(miss) + "（框架只是参考，但答辩容易被问）。")
    empty = [m for m, v in canvas.items() if not (v or "").strip()]
    if empty:
        out.append("画布还空着：" + "、".join(empty) + "。")
    thin = [m for m, v in canvas.items()
            if (v or "").strip() and len(v.strip()) < CANVAS_MIN_CHARS]
    if thin:
        out.append(f"画布这几个模块不到 {CANVAS_MIN_CHARS} 字：{'、'.join(thin)}；"
                   "对象、数字、动作至少要占两样。")
    blank_judge = [k for k in viewed if not (judge.get(k) or {}).get("level")]
    if blank_judge:
        out.append(f"{len(blank_judge)} 张看过的情报卡没标可信度，假设等于没有依据。")
    no_check = [k for k in viewed
                if (judge.get(k) or {}).get("level")
                and len(((judge.get(k) or {}).get("check") or "").strip()) < 6]
    if no_check:
        out.append(f"{len(no_check)} 张卡标了可信度但没写怎么验证，一句话就够"
                   "（例如“找快递商要后台件量截图”）。")
    if not my_breakeven or my_breakeven <= 0:
        out.append("没有提交自己算的盈亏平衡件量，测算这一项拿不到分。")
    blank_kind = [k for k in viewed if not (judge.get(k) or {}).get("kind")]
    if blank_kind:
        out.append(f"{len(blank_kind)} 张看过的卡没标来源类型（一手/二手/话术）。"
                   "同一句话，来源类型决定你信几分——这是市场调查与预测的第一道判断。")
    if not probe.get("src_pc") or not probe.get("src_dv"):
        out.append("两个假设没写依据来源。写清“这个数是查来的还是估的”，否则测算这一项只有算术分。")
    if not probe.get("band"):
        out.append("没给误差区间。有点估计就必须有区间，哪怕只写 ±15%。")
    if not (review.get("direction") and review.get("cause")):
        out.append("没做事前自评（偏乐观/基本准确/偏保守 + 归因），"
                   "第 6 步的误差复盘就只能事后解释，成长项要少拿 1.5 分。")
    low = [w for w in ("样本", "抽样", "问卷", "来源", "区间", "误差", "分层") if w in text]
    if n_plan and len(low) < 3:
        out.append("计划书第二章缺调查与预测的证据链：来源、样本、推断过程、误差区间至少要写到三样，"
                   "否则那一块 2 分不给。")
    valid_risks = [x for x in (risks or []) if (x or "").strip()]
    if len(valid_risks) < 3:
        out.append(f"风险只写了 {len(valid_risks)} 条，三条起，第一条要是最可能致命的那条。")
    if not (finance or {}).get("mode"):
        out.append("没选资金方案，计划书第九章（资金与股权）会缺一块。")
    else:
        split = (finance or {}).get("team_split") or {}
        if sum(int(v or 0) for v in split.values()) != 100:
            out.append("创始团队三人的股份没凑到 100%，第九章说不清谁拍板。")
        if len(((finance or {}).get("note_input") or "").strip()) < 60:
            out.append("资金方案的理由不足 60 字，没写清这笔钱的代价贵在哪。")
    if not (growth or {}).get("mode"):
        out.append("没做第二家店的选择（复制、加盟或被收购），成长路径这一项拿不到分。")
    if result["profit"] <= 0:
        out.append("按你填的假设，这套组合是亏的——计划书要正面写这一点，"
                   "说明为什么还值得试，或者换成哪套配置。")
    neg = nego or {}
    stu_msgs = [h.get("text", "") for h in (neg.get("logistics") or []) + (neg.get("courier") or [])
                if h.get("who") == "student" and (h.get("text") or "").strip()]
    if not stu_msgs:
        out.append("没和后勤、快递商谈过条件，谈判沟通这 5 分附加项拿不到。")
    return out


# ============================================================
# 三、汇总
# ============================================================
def _self_direction(result: dict) -> str:
    """按"件量结论"相对真值的方向，判断学生这次属于偏乐观 / 基本准确 / 偏保守。

    两个假设的偏差率不能简单平均（人数不同、敏感性不同），所以用它们共同决定的
    潜在件量与真值比——这才是学生最终拿去做决策的那个数。
    """
    p = POINTS[result.get("point_key", "D")]
    truth_pot = p["students"] * p["per_capita"] * (1 - p["diversion"])
    pot = result.get("potential")
    if not pot or not truth_pot:
        return "基本准确"
    dev = (pot - truth_pot) / truth_pot
    if abs(dev) <= ASSUMPTION_TOL:
        return "基本准确"
    return "偏乐观" if dev > 0 else "偏保守"


def score_stage1(result: dict, viewed: list, judge: dict, canvas: dict,
                 plan: str, my_breakeven, risks: list,
                 finance: dict = None, growth: dict = None,
                 probe: dict = None, review: dict = None,
                 nego: dict = None) -> dict:
    """返回 {"items": [...], "total": float, "ai_text": bool, "comment": str}。"""
    judge = judge or {}
    probe = probe or {}
    review = review or {}
    actual = _self_direction(result)
    said = (review.get("direction") or "")
    dir_hit = None if not said else (said[:3] in actual or said[:4] in actual)
    txt_empty = (not (plan or "").strip()
                 and not any((v or "").strip() for v in canvas.values())
                 and not any((r or "").strip() for r in risks))
    data = {} if txt_empty else _ai_grade(result, viewed, judge, canvas, plan,
                                          risks, finance, growth, probe, review)

    canvas_item = _as_item("商业画布完整与自洽", "canvas", 17, data, _local_canvas(canvas))
    plan_item = _as_item("计划书与表达", "plan", 15, data, _local_plan(plan, result))
    risk_item = _as_item("风险识别与应对", "risk", 8, data, _local_risk(risks))
    growth_item = _as_item("成长与误差复盘", "growth", 5, data,
                           _local_growth(growth, review, dir_hit))
    _apply_length_caps(canvas_item, plan_item, canvas, plan)

    judged_any = any((judge.get(k) or {}).get("level") for k in viewed)
    engaged = bool(judged_any or not txt_empty or (finance or {}).get("mode"))
    items = [
        _score_assumption(result, viewed, judge),
        _score_fit(result, engaged),
        _score_math(result, my_breakeven, probe),
        _score_finance(finance, result),
        canvas_item,
        plan_item,
        risk_item,
        growth_item,
        _score_negotiation(nego, result),
    ]
    total = sum(i["score"] for i in items)
    ai_text = any(i.get("source") == "AI 教练" for i in items)
    return {"items": items, "total": total, "ai_text": ai_text,
            "advice": _advice(result, viewed, judge, canvas, plan, risks,
                              my_breakeven, finance, growth, probe, review, nego),
            "self_check": {"actual": actual, "said": said, "hit": dir_hit},
            "comment": str(data.get("comment", "")).strip() if isinstance(data, dict) else ""}
# ============================================================
# 四、教练完整复盘（评分后必做：全过程 + 计划书逐块 + 画布逐模块）
#    LLM 优先；未接入/失败时用本地规则拼出同结构复盘，保证一定有。
# ============================================================
DEBRIEF_PROCESS_KEYS = [("intel", "情报判断"), ("sim", "推演与组合"),
                        ("nego", "谈判缔约"), ("finance", "融资与股权"),
                        ("growth", "成长与误差")]


def _debrief_system() -> str:
    return (
        "你是《驿站风云》阶段一的评审教练，评分已完成，现在必须给学生做一次完整复盘，"
        "覆盖三块：①全过程（情报判断→推演组合→谈判缔约→融资股权→成长与误差，五段各一句）；"
        "②商业计划书逐块点评（挑 4—6 个块，指明哪一章、好在哪/断在哪）；"
        "③商业画布逐模块点评（挑最多 6 个模块，空模块、停在名词层面的模块要点名，"
        "落到对象与数字的模块要肯定一句）。"
        "只输出 JSON 对象，不要解释、不要 markdown、不要代码围栏。"
        "\n【硬性要求】"
        "每条点评都要落到具体对象、数字或学生原句片段（不超过 12 字），"
        "禁止“整体不错”“继续完善”“逻辑清晰”这类空评语；"
        "不编造学生没写的内容；不把教师端真值写出来（只说偏乐观/偏保守与方向）；"
        "每条点评 60 字以内；五段过程每段 80 字以内，格式为「一句判断 + 一个改法」。"
        "\n【输出格式（严格按此 JSON）】"
        '{"process":{"intel":"…","sim":"…","nego":"…","finance":"…","growth":"…"},'
        '"plan":[{"chapter":"章名","comment":"…"}],'
        '"canvas":[{"module":"模块名","comment":"…"}],'
        '"overall":"80字内总复盘：最值得肯定的一步 + 最该重来的一步 + 一个具体动作"}'
    )


def _debrief_user_prompt(result, viewed, judge, canvas, plan, risks,
                         finance, growth, probe, review, nego, items) -> str:
    judge = judge or {}
    probe = probe or {}
    review = review or {}
    nego = nego or {}
    p = POINTS[result.get("point_key", "D")]
    cards = [f"{k}（{(judge.get(k) or {}).get('level') or '未标'}）" for k in viewed] or ["（一张都没看）"]
    items_txt = "；".join(f"{i['name']} {i['score']:.0f}/{i['max']}（{i['reason'][:60]}）"
                          for i in items)
    nego_txt = ""
    for role, label in (("logistics", "后勤"), ("courier", "快递商")):
        msgs = [h.get("text", "") for h in (nego.get(role) or [])
                if h.get("who") == "student" and (h.get("text") or "").strip()]
        nego_txt += f"{label}线：学生发了 {len(msgs)} 条诉求；" + ("；".join(msgs[:3]) or "（未发起）") + "\n"
    canvas_txt = "\n".join(f"- {m}（{len((v or '').strip())} 字）：{(v or '').strip()[:60] or '（空）'}"
                           for m, v in canvas.items())
    fin_txt = "（未选资金方案）"
    if finance and finance.get("name"):
        fin_txt = (f"{finance['name']}，出让股权 {finance.get('equity', 0) * 100:.0f}%，"
                   f"每月被分走 {finance.get('monthly_cost', 0):,.0f} 元，"
                   f"理由：{(finance.get('note_input') or '（空）').strip()[:80]}")
    grow_txt = "（未选成长路径）"
    if growth and growth.get("mode"):
        grow_txt = f"{growth['mode']}，理由：{(growth.get('reason') or '（空）').strip()[:80]}"
    rv_txt = (f"事前自评 {review.get('direction') or '未填'}、归因 {review.get('cause') or '未填'}"
              if review else "（未做事前自评）")
    payback = ("无法回收" if result["payback_months"] is None
               else f"{result['payback_months']:.0f} 个月")
    return f"""
【复盘材料】
点位：{result['point']}；学生假设：人均 {result['per_capita']:.2f} 件、分流 {result['diversion'] * 100:.0f}%
（真值方向：{'偏乐观' if result['per_capita'] > p['per_capita'] or result['diversion'] < p['diversion'] else '偏保守'}）
设备 {result['device_tier']}、人员 {result['staff']} 人、派费 {result['fee']} 元；
件量 {result['q']:,.0f} 件/月、月利润 {result['profit']:,.0f} 元、回收 {payback}、瓶颈 {result['bottleneck']}
看过并判断的情报卡：{"；".join(cards)}
假设来源：人均 {probe.get('src_pc') or '未填'}、分流 {probe.get('src_dv') or '未填'}、误差带 ±{probe.get('band') or '未给'}%
{rv_txt}
资金方案：{fin_txt}
成长路径：{grow_txt}
【谈判记录】
{nego_txt}【评分结果（已定，复盘要与分数一致）】
{items_txt}
【商业画布】
{canvas_txt}
【商业计划书全文（逐块点评以此为准）】
{(plan or '（空）').strip()[:6000]}
"""


def _debrief_ai(result, viewed, judge, canvas, plan, risks,
                finance, growth, probe, review, nego, items) -> dict:
    from station_graph.llm_client import chat, parse_json, llm_available
    if not llm_available():
        return {}
    txt = chat(_debrief_system(),
               _debrief_user_prompt(result, viewed, judge, canvas, plan, risks,
                                     finance, growth, probe, review, nego, items),
               temperature=0.3, json_mode=True, max_tokens=1400, thinking="disabled")
    data = parse_json(txt)
    return data if isinstance(data, dict) and data else {}


def _norm_blocks(raw, key_name, key_comment, limit):
    out = []
    for b in (raw or [])[:limit]:
        if isinstance(b, dict) and b.get(key_name) and b.get(key_comment):
            out.append((str(b[key_name])[:12], str(b[key_comment])[:90]))
    return out


def _debrief_local(result, viewed, judge, canvas, plan, risks,
                   finance, growth, probe, review, nego, items) -> dict:
    """本地规则复盘：复用评分理由与过程数据，拼出同结构结果。"""
    judge = judge or {}
    p = POINTS[result.get("point_key", "D")]
    by_name = {i["name"]: i for i in items}
    text = plan or ""

    def _reason(name: str) -> str:
        """取评分理由，去掉本地兜底尾注，避免复盘文案里出现打分来源说明。"""
        return (by_name.get(name, {}).get("reason") or "").split("（本地规则打分")[0]

    # --- 过程五段 ---
    judged = [k for k in viewed if (judge.get(k) or {}).get("level")]
    labeled = [k for k in viewed if (judge.get(k) or {}).get("kind")]
    dev_pc = (result["per_capita"] - p["per_capita"]) / p["per_capita"]
    dev_dv = (result["diversion"] - p["diversion"]) / p["diversion"]
    intel = (f"看了 {len(viewed)}/6 张卡、判断了 {len(judged)} 张、标来源 {len(labeled)} 张；"
             f"人均偏差 {dev_pc * 100:+.0f}%、分流偏差 {dev_dv * 100:+.0f}%。"
             + ("假设方向整体可用了。" if abs(dev_pc) <= 0.15 and abs(dev_dv) <= 0.15 else
                "下一轮先把两个假设的来源换成后台数据或分层抽样。"))
    sim = (f"件量 {result['q']:,.0f} 件、月利润 {result['profit']:,.0f} 元、瓶颈在{result['bottleneck']}；"
           + _reason("决策组合自洽"))
    neg = nego or {}
    n_log = len([h for h in (neg.get("logistics") or []) if h.get("who") == "student" and h.get("text")])
    n_cou = len([h for h in (neg.get("courier") or []) if h.get("who") == "student" and h.get("text")])
    nego_txt = (f"后勤线发 {n_log} 条、快递商线发 {n_cou} 条；"
                + _reason("谈判沟通（附加）"))
    fin = finance or {}
    fin_txt = ((f"{fin.get('name', '')}，让出 {fin.get('equity', 0) * 100:.0f}%、"
                f"每月被分走 {fin.get('monthly_cost', 0):,.0f} 元；"
                + _reason("融资方案")) if fin.get("mode")
               else "没选资金方案——缺口那 5 万怎么补，方案里是空的。")
    grow = growth or {}
    grow_txt = (f"选了{grow.get('mode', '')}；" + _reason("成长与误差复盘")
                if grow.get("mode")
                else "没做第二家店的选择；" + _reason("成长与误差复盘"))

    # --- 计划书逐块 ---
    plan_blocks = []
    hit_titles = [s["title"] for s in PLAN_FRAMEWORK
                  if any(k in text for k in [s["title"], s["no"] + "、"])]
    miss = [s["title"] for s in PLAN_FRAMEWORK if s["title"] not in hit_titles]
    if not text.strip():
        plan_blocks.append(("计划书整体", "正文是空的——这一项 0 分，复盘无从谈起，先把论证链写出来。"))
    else:
        if miss:
            plan_blocks.append(("章节覆盖", f"没认出：{'、'.join(miss[:4])}"
                             + ("等" if len(miss) > 4 else "")
                             + "；框架只是参考，但答辩一定会被问，先补最致命的两章。"))
        if _hit_number(text, result["breakeven"], 0.08):
            plan_blocks.append(("盈亏平衡", f"写对了平衡点 {result['breakeven']:,.0f} 件，口径与推演对得上。"))
        else:
            plan_blocks.append(("盈亏平衡", f"正文没找到与推演一致的平衡件量（{result['breakeven']:,.0f} 件），"
                                        "数字要么补上、要么解释砍档/改配置的差异。"))
        if result["profit"] > 0:
            if _hit_number(text, result["payback_months"] or 0, 0.3) or _hit_number(text, result["profit"], 0.2):
                plan_blocks.append(("利润与回收", f"月利润 {result['profit']:,.0f} 元、回收期与推演能对上，这段立住了。"))
            else:
                plan_blocks.append(("利润与回收", f"正文没写对月利润（{result['profit']:,.0f} 元）或回收期，"
                                              "评委第一个要核的就是这两个数。"))
        else:
            plan_blocks.append(("亏损交代", "推演已是亏损，计划书要正面写：差在哪、为什么还值得试、触发什么条件就退。"))
        low = [w for w in ("样本", "抽样", "问卷", "来源", "区间", "误差", "分层") if w in text]
        if len(low) < 3:
            plan_blocks.append(("调查与预测", "证据链太薄：来源、样本、推断过程、误差区间至少写到三样，"
                                        "“据问卷显示”这种一句话不算调查。"))
        else:
            plan_blocks.append(("调查与预测", f"写到了 {'、'.join(low[:4])}，证据链比多数组完整，继续保持这个写法。"))
    plan_blocks = plan_blocks[:6]

    # --- 画布逐模块 ---
    canvas_blocks = []
    for m, v in canvas.items():
        t = (v or "").strip()
        if not t:
            canvas_blocks.append((m, "空模块——评委扫一眼就知道这块没想清楚，先补对象和数字。"))
        elif len(t) < 20:
            canvas_blocks.append((m, f"只有 {len(t)} 个字，停在名词层面；谁、多少、怎么干，至少写两样。"))
    solid = [m for m, v in canvas.items()
             if len((v or '').strip()) >= 20
             and (any(ch.isdigit() for ch in v) or len([w for w in BUSINESS_WORDS if w in v]) >= 2)]
    if solid:
        canvas_blocks.append(("亮点模块", f"{'、'.join(solid[:3])} 落到了对象或数字，"
                                    "答辩时优先讲这几个模块。"))
    canvas_blocks = canvas_blocks[:6]

    # --- 总评 ---
    best = max(items, key=lambda x: x["score"] / x["max"])
    worst = min(items, key=lambda x: x["score"] / x["max"])
    worst_reason = (worst["reason"] or "").split("（本地规则打分")[0]
    overall = (f"最稳的一步是{best['name']}，最该重来的是{worst['name']}——{worst_reason[:50]}"
               "下一版方案先把这一项补上，别的都是细枝末节。")

    return {"process": [("情报判断", intel), ("推演与组合", sim), ("谈判缔约", nego_txt),
                        ("融资与股权", fin_txt), ("成长与误差", grow_txt)],
            "plan": plan_blocks, "canvas": canvas_blocks, "overall": overall}


def coach_debrief(result: dict, viewed: list, judge: dict, canvas: dict, plan: str,
                  risks: list, finance: dict = None, growth: dict = None,
                  probe: dict = None, review: dict = None, nego: dict = None,
                  items: list = None) -> dict:
    """评分后必出的教练完整复盘，返回
    {"process": [(段名, 文本)×5], "plan": [(块, 点评)…], "canvas": [(模块, 点评)…], "overall": str}"""
    items = items or []
    data = _debrief_ai(result, viewed, judge, canvas, plan, risks,
                       finance, growth, probe, review, nego, items)
    if data:
        proc = [(label, str((data.get("process") or {}).get(k, "")).strip()[:120])
                for k, label in DEBRIEF_PROCESS_KEYS
                if str((data.get("process") or {}).get(k, "")).strip()]
        plan_blocks = _norm_blocks(data.get("plan"), "chapter", "comment", 6)
        canvas_blocks = _norm_blocks(data.get("canvas"), "module", "comment", 6)
        overall = str(data.get("overall", "")).strip()[:120]
        if proc and overall:
            return {"process": proc, "plan": plan_blocks, "canvas": canvas_blocks,
                    "overall": overall}
    return _debrief_local(result, viewed, judge, canvas, plan, risks,
                          finance, growth, probe, review, nego, items)

#（注：内容由AI生成）

