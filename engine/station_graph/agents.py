# -*- coding: utf-8 -*-
"""
驿站风云 · 5 个 AI Agent 节点
系统提示词来自《流程代码与提示词》文档；无 API Key 或调用失败时，
自动降级为"本地规则反馈"（基于经营指标的确定性文本），保证系统随时可演示。
"""
from concurrent.futures import ThreadPoolExecutor
from station_graph.config import (
    WARN_THRESHOLD, MEETING_THRESHOLD, TERMINATE_THRESHOLD,
    SCORE_SUBJECTIVE_FULL, MONTHLY_TOTAL_PERIODS,
    SCORE_FINANCE_FULL, SCORE_CS_FULL,
    SAT_EXIT_THRESHOLD, SAT_EXIT_STREAK, SAT_INIT,
)
from station_graph.llm_client import chat, parse_json


# ============================================================
# 1. 快递商 Agent：根据利润决定合作或退出（微观经济学·双边市场）
# ============================================================
SYSTEM_COURIER = (
    "你是快递合作商代表，根据给定的本期经营数据，理性判断是否继续和驿站合作。"
    "只能根据传入指标说话，不能编造数据。只输出一句话（不超过50字），表达决策和理由。"
)

def courier_agent_node(state: dict) -> dict:
    ratio = state.get("merchant_survive_ratio", 1.0)
    unit_profit = state.get("merchant_unit_profit", 0.2)
    q_daily = state.get("Q_daily", state.get("Q_after", 3000))
    q_period = state.get("Q_period", q_daily * 30)
    user_msg = (
        f"本期（1个月）指标：月快件量{q_period:.0f}件（日均{q_daily:.0f}件），"
        f"快递商单件利润{unit_profit:.3f}元，留存比例{ratio:.1%}"
    )
    text = chat(SYSTEM_COURIER, user_msg, temperature=0.7)
    if not text:
        # ---- 本地规则降级 ----
        if ratio >= 0.95:
            text = (
                f"快递商决定：继续合作。本期单件利润{unit_profit:.3f}元，留存比例{ratio:.0%}，"
                f"合作稳定，我们将维持全部运力（日均约{q_daily:.0f}件，月均{q_period:.0f}件）。"
            )
        elif ratio >= 0.5:
            text = (
                f"快递商决定：谨慎观望。本期单件利润{unit_profit:.3f}元，留存比例{ratio:.0%}，"
                f"利润空间收窄，部分网点开始减少配送量（月配送量降至约{q_period:.0f}件）。"
                f"若结算单价继续压低，我们将进一步收缩运力。"
            )
        else:
            text = (
                f"快递商决定：基本退出合作。本期单件利润{unit_profit:.3f}元，留存比例仅{ratio:.0%}，"
                f"月配送量将萎缩至约{q_period:.0f}件，驿站快件总量严重不足。"
                f"（结算单价已逼近0.7元参与约束临界点）"
            )
    return {"feedback_courier": text}


# ============================================================
# 2. 学生用户 Agent：满意度/错件率/保管费/广告 → 群体评论（消费者行为学）
# ============================================================
SYSTEM_STUDENT = (
    "你是校园学生群体代表，基于满意度、错件率、保管费、广告强度表达群体反馈。"
    "注意：错件和广告带来的负面体验会逐期累积，即使后续服务改善，学生评价也会滞后恢复"
    "（体现峰终定律和信任修复滞后）。不要编造额外数据，情绪随满意度高低变化。只输出2-3条短评，每条不超过30字。"
)

def student_agent_node(state: dict) -> dict:
    sat = state.get("sat_new", 80.0)
    complaints = state.get("new_complaint", 0.0)
    storage_level = state.get("storage_level", 0)
    storage_rate = state.get("storage_rate", 0.0)
    ad = state.get("station_ad", 0)
    user_msg = (
        f"满意度{sat:.1f}，本期投诉{complaints:.0f}，保管费档{storage_level}（{storage_rate:.2f}元/件），广告强度{ad}"
    )
    text = chat(SYSTEM_STUDENT, user_msg, temperature=0.8)
    if not text:
        # ---- 本地规则降级（生成 3~5 条评论）----
        lines = []
        if sat >= 75:
            lines.append(f"“最近取件挺顺的，整体满意（满意度{sat:.0f}）。”")
            lines.append("“错件少了，希望继续保持。”")
            if ad == 0:
                lines.append("“没有广告打扰，取件体验清爽。”")
            else:
                lines.append("“广告有点多，不过还能接受。”")
        elif sat >= 55:
            lines.append(f"“体验在变差（满意度{sat:.0f}），错件和排队让人有点烦。”")
            lines.append("“上次等了很久，希望驿站改进。”")
            if storage_level > 0:
                lines.append(f"“每件还要收{storage_rate:.2f}元保管费，不太合理。”")
            else:
                lines.append("“暂时还没收保管费，先观望。”")
        else:
            lines.append(f"“满意度只有{sat:.0f}，体验很差，我考虑换别的方式取件。”")
            lines.append("“错件和投诉一直没解决，信任已经受损，就算后面改善我也不敢信了（峰终效应）。”")
            if ad >= 1:
                lines.append("“广告轰炸+服务差，双重反感。”")
        text = "\n".join(lines) if lines else "“本期无特别反馈。”"
    return {"feedback_student": text}


# ============================================================
# 3. 学校后勤 Agent：累计投诉 → 监管（投诉风险处置）
# ============================================================
SYSTEM_LOGISTICS = (
    "你代表学校后勤管理处，监控驿站投诉情况。根据累计投诉量给出监管反馈。"
    "投诉越高监管越严厉，正常时输出'本期未触发监管干预'，超标时输出预警或约谈通知。禁止编造数据。"
    "格式硬性要求：像快递商/学生反馈一样简短，只输出2句以内、总计不超过60字的 plain 文本；"
    "禁止输出 Markdown 表格、竖线分隔的伪表格、标题或分级小节；不要复述全部阈值，"
    "只点本期判定结论与最关键的一个数字。"
)

def logistics_agent_node(state: dict) -> dict:
    cum = state.get("cum_complaint_new", 0.0)
    is_warning = bool(state.get("is_warning"))
    need_rectify = bool(state.get("need_rectify"))
    game_over = bool(state.get("game_over"))
    bankrupt = bool(state.get("bankrupt"))
    consec_loss = int(state.get("consec_loss", 0) or 0)
    sat_exit = bool(state.get("sat_exit"))
    status = "退出" if game_over else ("约谈整改" if need_rectify else ("预警" if is_warning else "正常"))
    sat_now = float(state.get("sat_new", state.get("student_satisfaction", SAT_INIT)) or SAT_INIT)
    sat_streak = int(state.get("sat_low_streak", 0) or 0)
    user_msg = (
        f"累计投诉{cum:.0f}起；预警线{WARN_THRESHOLD:.0f}、约谈线{MEETING_THRESHOLD:.0f}、退出线{TERMINATE_THRESHOLD:.0f}。"
        f"本期学生满意度{sat_now:.1f}，已连续{sat_streak}/{SAT_EXIT_STREAK}期不高于{SAT_EXIT_THRESHOLD:.0f}分（连续达标即学生弃用出局）。"
        f"当前监管状态：{status}。请按阈值口径给出对应监管反馈，超标必须明确写出预警/约谈/退出。"
        "记住：2句以内、60字以内、纯文本段落，不要表格不要标题。"
    )
    text = chat(SYSTEM_LOGISTICS, user_msg, temperature=0.5)
    if not text:
        # ---- 本地规则降级（阈值来自数据统计文档）----
        if bankrupt:
            text = (
                f"【停业通知】驿站已连续 {consec_loss} 期亏损，现金流断裂、无法垫付场地工资等刚性开支，"
                f"被迫终止运营。"
            )
        elif sat_exit:
            text = (
                f"【弃用通知】学校后勤管理处：驿站满意度连续 {int(state.get('sat_low_streak', 0) or 0)} 期处于低位，"
                f"学生已集体改用校外代收点，服务实际使用率归零，终止运营合作。"
            )
        elif game_over or cum >= TERMINATE_THRESHOLD:
            text = (
                f"【监管退出通知】学校后勤管理处：累计投诉已达{cum:.0f}（超过退出线{TERMINATE_THRESHOLD:.0f}），"
                f"驿站服务评估不合格，予以清退出校园市场，终止运营合作。"
            )
        elif cum >= MEETING_THRESHOLD:
            text = (
                f"【监管约谈】学校后勤管理处：累计投诉已达{cum:.0f}（超过{MEETING_THRESHOLD:.0f}约谈线），"
                f"现正式约谈驿站负责人，责令限期整改，否则将启动驿站更替程序。"
            )
        elif cum >= WARN_THRESHOLD:
            text = (
                f"【监管预警】学校后勤管理处：累计投诉{cum:.0f}（超过{WARN_THRESHOLD:.0f}预警线），"
                f"请驿站立即排查错件、保管费与广告问题，下期将复查整改情况。"
            )
        else:
            text = f"本期未触发监管干预（累计投诉{cum:.0f}，低于预警线{WARN_THRESHOLD:.0f}）。"
    return {"feedback_logistics": text}


# ============================================================
# 三方反馈并发生成节点（快递商 / 学生 / 后勤）
# ============================================================
def agent_panel_node(state: dict) -> dict:
    """快递商、学生、后勤三方反馈并发生成；后勤为本地规则，快递商/学生并发调用大模型，
    避免三方串行等待把一期时间叠加放大。"""
    fns = (courier_agent_node, student_agent_node, logistics_agent_node)
    with ThreadPoolExecutor(max_workers=3) as ex:
        results = list(ex.map(lambda fn: fn(state), fns))
    merged: dict = {}
    for r in results:
        merged.update(r)
    return merged


# ============================================================
# 4. AI 教练 Agent：跨学科教学复盘（微观经济学+管理学+消费者行为学）
# ============================================================
SYSTEM_COACH = (
    "你是经管实训教练，根据本期经营数据做简短复盘，围绕三个角度：微观经济学（定价与件量）、"
    "管理学（计划目标、组织配置与控制纠偏）、消费者行为学（满意度与投诉）。"
    "只输出三条短句：①做得好的一点；②一个主要问题；③一条改进建议，每条不超过40字。"
    "每条要点出对应的课程概念（如参与约束、目标管理、控制标准、最短木板），并引用本期一个具体数字。"
    "不要复述需求函数或消费者剩余公式，不要展开理论，不要编造表格里没有的数字。"
)

def coach_node(state: dict) -> dict:
    table = state.get("table_text", "")
    period = int(state.get("period", 1))
    is_final = period >= MONTHLY_TOTAL_PERIODS
    stage_label = "终期综合复盘" if is_final else f"练习期（第{period}期，前{MONTHLY_TOTAL_PERIODS - 1}期不评分）"
    text = chat(SYSTEM_COACH, f"阶段：{stage_label}\n" + table, temperature=0.7)
    if not text:
        # ---- 本地规则降级：把本期真实数字套入理论模板 ----
        p_m = state.get("merchant_price", 0.5)
        profit = state.get("profit_period", state.get("profit_station_day", 0.0))
        ratio = state.get("merchant_survive_ratio", 1.0)
        cs = state.get("cs_period", state.get("cs_day", 0.0))
        sat = state.get("sat_new", 80.0)
        prev_sat = state.get("student_satisfaction", 80.0)
        service = state.get("service_quality", 75.0)
        pickup = state.get("pickup_minutes", 3.0)
        time_cost = state.get("time_cost", 0.6)
        q_m = float(state.get("Q_period", 0.0) or 0.0)
        unit_rev = (float(state.get("income_period", 0.0) or 0.0) / q_m) if q_m else 0.0
        be_q = (float(state.get("cost_period", 0.0) or 0.0) / unit_rev) if unit_rev else 0.0
        parts = [
            f"【AI教练复盘·{stage_label}】（本期 = 1个月，日均需求函数按30天折算成月口径）",
            f"1. 微观经济学：本期结算单价p_m={p_m:.2f}元。快递商单件利润=1.0-0.3-p_m={0.7 - p_m:.3f}元，"
            f"留存比例{ratio:.0%}。注意0.7元是参与约束临界点——一旦结算单价逼近0.7元，快递商会批量退出，"
            f"双边市场一端的坍塌会直接传导到月快件量和驿站收入（本期月利润{profit:.0f}元）。",
            f"2. 管理学（计划与组织配置）：本期员工投入{state.get('staff_cost_period', 0):.0f}元/期（相当于用工编制与培训）"
            f"带来服务质量{service:.0f}分、错件率{state.get('error_rate', 0):.0%}；"
            f"设备投入{state.get('device_cost_period', 0):.0f}元/期（技术装备）把平均取件耗时压到{pickup:.1f}分钟。"
            f"本期不满意度{state.get('dissat_total', 0):.0%}、投诉{state.get('new_complaint', 0):.0f}起"
            f"（员工/设备/广告/保管四部分独立贡献后加和）。"
            + (f"控制标准：本期月件量{q_m:,.0f}件，覆盖成本需{be_q:,.0f}件，达成度{q_m / be_q:.0%}。" if be_q > 0 else "")
            + "三档投入存在边际收益递减：从低档到中档改善最明显，再往高档追加，体验提升变弱、成本涨得更快。",
            f"3. 消费者行为学：学生每件时间成本={time_cost:.2f}元（{pickup:.1f}分钟×0.2元/分钟），"
            f"本期月消费者剩余{cs:.0f}元，是学生福利的直接度量。满意度从{prev_sat:.1f}变为{sat:.1f}，"
            f"遵循“下降全额计入、回升只认改善动作”的不对称机制——"
            f"修复强度按上期满意度分档加价：80分以上最强（维持0.8/升一档1.0/跨两档1.2，再随满意度逼近100线性衰减），"
            f"60–80分（维持0.8/升一档1.0/跨两档1.2），50–60分降到（维持0.5/升一档0.7/跨两档0.9），"
            f"50分以下只剩（维持0.3/升一档0.5/跨两档0.7）。"
            f"离基准越远越难修复，这就是峰终定律与损失厌恶下的信任修复成本。"
            f"另外：件量由需求与供给共同决定（需求上限3500件/日、供给=4000×留存），"
            f"件量归零的塌陷期满意度按45封顶、投诉40起底。",
        ]
        if state.get("game_over"):
            parts.append("⚠️ 危机应对：累计投诉已达退出线，驿站面临被清退出校园市场，必须立即处置投诉源头。")
        elif state.get("need_rectify"):
            parts.append("⚠️ 风险处置：累计投诉已触发约谈整改，需优先压降低满意度来源，避免滑向退出线。")
        elif state.get("is_warning"):
            parts.append("⚠️ 风险提示：累计投诉已越过预警线，虽尚未被约谈，但继续累积将进入整改程序。")
        if p_m >= 0.7:
            parts.append("4. 改进建议：结算单价已触及临界点，建议立即下调至0.5元附近，同时提高人员/硬件投入以降低错件率。")
        elif profit <= 0:
            parts.append("4. 改进建议：本期亏损，可在不突破0.7元临界点的前提下调整定价，或增加广告收入弥补固定成本。")
        else:
            parts.append("4. 改进建议：本期经营稳健。可关注满意度长期趋势与投诉累积，为后续期数预留缓冲。")
        text = "\n".join(parts)
    # ---- 弱模块补学建议（手稿③：低分模块推网课要点 / 关系图讲解）----
    recommend = _weak_module_recommend(state)
    advice = _quick_advice(state)
    return {"coach_report": text, "coach_recommend": recommend, "coach_advice": advice}


def _quick_advice(state: dict) -> str:
    """每期结束的简短点评建议（2~3 条，确定性生成，便于课堂即时讲解）。"""
    profit = state.get("profit_period", 0.0)
    sat = state.get("sat_new", 80.0)
    prev_sat = state.get("student_satisfaction", 80.0)
    parts = {
        "员工": state.get("d_staff", 0.0),
        "设备": state.get("d_device", 0.0),
        "广告": state.get("d_ad", 0.0),
        "保管费": state.get("d_storage", 0.0),
    }
    worst = max(parts, key=parts.get)
    cum = state.get("cum_complaint_new", 0.0)
    tips = []

    if profit < 0:
        tips.append("本期亏损：先查成本结构（固定工资 3 万是刚性大头），再考虑定价与增收档位是否匹配。")
    else:
        tips.append(f"本期盈利 {profit:,.0f} 元：注意单期盈利不等于可持续，要看满意度与投诉的趋势。")

    if sat < prev_sat - 1:
        tips.append(f"满意度下滑：当前最短板在「{worst}」（{parts[worst]:.0%}），优先补这一项，"
                    f"其他项同档追加的边际收益会递减。")
    elif sat > prev_sat + 1:
        tips.append(f"满意度回升：口碑修复会滞后一期影响快件需求，保持当前配置别急着降档。")
    else:
        tips.append("满意度基本持平：属于“守成”配置，可尝试在单一环节升档做对比实验。")

    if cum >= MEETING_THRESHOLD:
        tips.append("投诉已触约谈线：再累积到退出线就直接出局，本期必须压降投诉来源。")
    elif cum >= WARN_THRESHOLD:
        tips.append("投诉已过预警线：下期复查，建议先降广告或保管费这类“增收换不满”的档位。")
    return "\n".join(f"- {t}" for t in tips)


def _weak_module_recommend(state: dict) -> str:
    """财务或消费者剩余模块得分偏低时，给出网课要点与关系图学习建议。"""
    tips = []
    fin = state.get("score_finance")
    cs = state.get("score_cs")
    if fin is not None and fin < 0.4 * SCORE_FINANCE_FULL:
        tips.append(
            "📚 利润核算模块偏弱：建议回看《管理学》计划与目标管理、控制标准（预算、达标度、偏差）的网课要点"
            "（B 站可搜“目标管理 MBO、经营目标达成度、成本控制”），并对照收支关系图梳理——"
            "收入 = 派费 + 保管费 + 广告分成，成本 = 场地 + 员工投入 + 设备投入，缺口出在哪一项。"
            "收入 = 派费 + 保管费 + 广告分成，成本 = 场地 + 员工投入 + 设备投入，缺口出在哪一项。"
        )
    if cs is not None and cs < 0.4 * SCORE_CS_FULL:
        tips.append(
            "📚 消费者满意度模块偏弱：建议回看《消费者行为学》满意度与投诉成因网课要点"
            "（B 站可搜“消费者满意度、峰终定律、信任修复”），对照因果关系图定位短板——"
            "员工投入（错件/服务）、设备投入（取件耗时）、广告强度、保管费四部分各自贡献不满与投诉，再汇集成累计投诉。"
        )
    return "\n".join(tips) if tips else ""


# ============================================================
# 5. AI 裁判 Agent：终期定性点评（不计分，分数由四项指标规则化计算）
# ============================================================
SYSTEM_JUDGE = (
    "你是实训裁判，基于该组本期经营数据给出**定性点评（不评分）**："
    "当前打分体系中主观分已由学生满意度、快递商留存、投诉控制三项指标按规则算出，"
    "你只需说明这组数字说明了一个什么经营判断。要求："
    "①点出本期最突出的一个优点与一个隐患；②必须引用表中的具体数字（件量、满意度、投诉、利润）；"
    "③挂上一个课程概念（消费者行为学满意度机制 / 微观参与约束 / 管理学目标管理与控制偏差）。"
    "输出严格JSON格式，不要多余文字。示例："
    '{"reason": "点评文字"}'
)

def judge_node(state: dict) -> dict:
    period = int(state.get("period", 1))
    # 前 6 期为练习期：不评分，只做教练引导；综合评分在第 7 期结束后给出
    if period < MONTHLY_TOTAL_PERIODS:
        return {
            "judge_result": None,
            "subjective_score": None,
            "judge_reason": (
                f"第{period}期为练习期（前{MONTHLY_TOTAL_PERIODS - 1}期不评分）："
                "教练先肯定做得好的部分，再引导关注待改进处并给出建议；"
                "综合评分（累积利润50%＋主观50%）在第7期结束后统一给出。"
            ),
        }
    table = state.get("table_text", "")
    text = chat(SYSTEM_JUDGE, table, temperature=0.3, json_mode=True)
    if text:
        parsed = parse_json(text)
        reason = parsed.get("reason") or text
    else:
        # ---- 本地规则降级：确定性点评（不评分）----
        reason = _heuristic_judge_reason(state)
    return {
        "judge_result": text,
        "subjective_score": None,
        "judge_reason": str(reason),
    }


def _heuristic_judge_reason(state: dict) -> str:
    """本地降级用：按真实指标生成确定性的定性点评（不评分）。"""
    p_m = float(state.get("merchant_price", 0.5))
    profit = float(state.get("profit_station_day", 0.0))
    sat = float(state.get("sat_new", 80.0))
    new_complaint = float(state.get("new_complaint", 0.0))
    ratio = float(state.get("merchant_survive_ratio", 1.0))
    storage_level = int(state.get("storage_level", 0))
    q = float(state.get("Q_period", 0.0) or 0.0)

    good = "满意度与渠道都还稳"
    if sat >= 70:
        good = f"满意度 {sat:.1f} 分，服务侧守住了"
    elif profit > 0:
        good = f"本期利润 {profit:,.0f} 元为正，短期算得过账"
    risk = f"本期投诉 {new_complaint:.0f} 起，累计压力在上升"
    if ratio < 0.5:
        risk = f"快递商留存仅 {ratio:.0%}，p_m {p_m:.2f} 元已逼近参与约束，渠道有塌陷风险"
    elif storage_level >= 2 and sat < 60:
        risk = f"保管费高档叠加满意度 {sat:.1f} 分，程序不公平感正在透支口碑"
    elif profit < 0:
        risk = f"本期亏损 {profit:,.0f} 元，目标未达成且投入没摊薄开，控制出现偏差"

    return (f"{good}（月件量 {q:,.0f} 件、利润 {profit:,.0f} 元）；但{risk}。"
            "对应消费者行为学的满意度—口碑累积机制：不满与投诉是按期累加的存量，"
            "不是到期末才结算的流量。")
    p_m = state.get("merchant_price", 0.5)
    profit = state.get("profit_station_day", 0.0)
    sat = state.get("sat_new", 80.0)
    prev_sat = state.get("student_satisfaction", 80.0)
    new_complaint = state.get("new_complaint", 0.0)
    storage_level = state.get("storage_level", 0)
    ratio = state.get("merchant_survive_ratio", 1.0)

    # 程序公平（满分20）：基准 16，挤压快递商或高保管费再扣分
    fairness = 16.0
    if storage_level >= 2:
        fairness -= 6  # 保管费高档，学生感知程序不公平
    elif storage_level >= 1:
        fairness -= 3
    if p_m >= 0.7:
        fairness -= 5  # 挤压快递商，破坏双边公平
    fairness = max(0.0, fairness)

    # 信任修复（满分20）：基准 8，满意度回升才加分，下滑明显扣分
    trust = 8.0
    if sat > prev_sat:
        trust += 6  # 满意度回升，信任在修复
    elif sat >= prev_sat - 3:
        trust += 3
    else:
        trust -= 5  # 满意度明显下滑
    if new_complaint < 20:
        trust += 2
    trust = max(0.0, min(20.0, trust))

    # 危机应对（满分10）：基准 4，识别渠道危机并止损加分，亏损越重扣分越多
    crisis = 4.0
    if ratio < 0.5:
        crisis += 3  # 意识到快递商退出危机并止损
    if profit > 0:
        crisis += 2
    elif profit < -30000:
        crisis -= 6  # 严重亏损，成本/定价失控
    elif profit < -10000:
        crisis -= 4
    elif profit < -200:
        crisis -= 2
    crisis = max(0.0, min(10.0, crisis))

    total = round(fairness + trust + crisis, 1)
    reason = (
        f"程序公平{fairness:.0f}/20（保管费档{storage_level}、结算单价{p_m:.2f}元），"
        f"信任修复{trust:.0f}/20（满意度{sat:.1f}，较上期{'回升' if sat >= prev_sat else '下滑'}），"
        f"危机应对{crisis:.0f}/10（快递商留存{ratio:.0%}、本期利润{profit:.1f}元）。"
    )
    return total, reason
#（注：内容由AI生成）

