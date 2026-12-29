# -*- coding: utf-8 -*-
"""
阶段一 · Agent 对话（规则化，不依赖 LLM / 网络）
四个角色沿用系统立绘：快递商 courier、学生 student、学校后勤 logistics、AI 教练 coach
- 开场：教练讲规则
- 情报环节：看过关键卡后有人物出场表态
- 推演之后：快递商 / 学生 / 后勤 依次回应，教练给中性点评
- 谈判环节：学生主动发诉求，后勤 / 快递商按立场回复（LLM 优先，失败走规则兜底）
- 评分之后：教练复盘
"""

from .stage1_config import (
    CONTRACT_YEARS, EXCLUSIVE_DAILY_MIN, FEE_OPTIONS,
    POINT_GEO, COURIER_REVENUE,
)
import re

# ===== 开场 =====
COACH_INTRO = (
    "这一期不是让你运营，是让你判断这门生意一开始该不该做。四个点位摆在这儿，"
    "但只有在校人数是查得到的：人均件量、竞争分流这两个数没人直接告诉你，"
    "它们散在情报卡的各类说法里——问卷、走访、快递商的口头报价。6 张卡只有 5 次机会，"
    "里面还混着一张招商话术。先商量，再看，然后自己把数填上去。"
)

# ===== 情报卡翻看后的角色反应 =====
INTEL_REACTIONS = {
    "survey": ("student", "问卷里说得挺实在：我们远郊这边一趟取好几个件，等个十来分钟能忍；"
                          "市区同学是路过顺手，超过八分钟就不耐烦了。不过那问卷是在食堂门口发的，"
                          "天天点外卖的室友一次都没被问到。"),
    "logistics": ("logistics", "后勤这边给你透个底：北化三期还在扩建，两年后多两栋宿舍；"
                               "法大新宿舍楼明年启用。人是会变多的，但那是两三年后的事，"
                               "今年的账别拿它撑。"),
    "courier": ("courier", "派费 0.5 到 0.6 我都能谈，日均过 1,200 件才签独家。"
                           "南口那边就一个分拨点，北化的件量占了七成——这数是我口头说的，"
                           "你要真信，回头我让后台给你导一份。"),
    "compete": ("coach", "看清楚了：北大校内快递柜和代收点已经很密，分流七成半；"
                         "民大两家，法大校门口一家，北化全校就你一个。"
                         "但这几个百分比是走访目测的，没数格口、没算周转——竞争强度也是一条待验证的假设。"),
    "rent": ("logistics", "四个点位都是校内场地，按学校标准价走，4,000 到 7,000，"
                          "偏远略低、市区略高，基本不议价。别指望靠砍租金赚钱。"),
    "brochure": ("coach", "这张是招商手册——“月净利 3 万、6 个月回本”。"
                          "这类话术的共同点是只讲收益不讲分母，连是哪所学校的数据都没写。"
                          "你如果拿它反推，结论一定跑偏。"),
}

# ===== 推演后 =====
def courier_says(result: dict) -> str:
    fee = result["fee"]
    daily_q = result["daily_q"]
    exclusive_ok = result["exclusive_ok"]
    crit = round(COURIER_REVENUE - POINT_GEO[result["point_key"]]["courier_cost"], 2)
    if fee >= 0.60:
        base = "六毛我认，但我得提醒你：这个价你会转嫁给学生，他们对价格比你想的敏感。"
    elif fee >= 0.55:
        base = "五毛五，行，我按片区给你排班。"
    else:
        base = "五毛？我这头还有分拣和面单，压到这儿我没法给你独家，件量你自己想办法揽。"
    gap = round(crit - fee, 2)
    if gap <= 0.06:
        base += f"这片临界结算价约 {crit:.2f} 元，你这个价离上限只差 {gap:.2f}，再往上我单件亏钱。"
    if exclusive_ok:
        base += f"你现在日均 {daily_q:,.0f} 件，过了 1,200 件的线，独家可以谈。"
    else:
        base += f"你现在日均只有 {daily_q:,.0f} 件，离 1,200 件还差一截，独家签不了。"
    return base


def student_says(result: dict) -> str:
    if result["bottleneck"] == "人员" and result["capacity"] < result["potential"]:
        return "队排得有点长，午休这点时间真不够等，好几次我都想放学再来。"
    if result["safety_margin"] < 0.10:
        return "取件体验还行，但件量要是再波动一点，你们怕是撑不住，别到时候关门让我跑更远。"
    if result["fee"] >= 0.60:
        return "取件是方便，可你们收得比别人贵，我可能就攒几天一起取了。"
    return "驿站就在楼下，取件挺快的，没什么可挑的。"


def logistics_says(result: dict) -> str:
    if result["profit"] <= 0 or (result["payback_months"] is None):
        return "合同是 5 年、第 3 年考核，你这账在考核前回不了本的话，中途退租，装修和押金都拿不回来。"
    if result["payback_months"] > CONTRACT_YEARS * 12:
        return f"回收期 {result['payback_months']:.0f} 个月，超过 5 年合同了，我这边不好批。"
    return "场地按标准价、资质没问题，按合同走就行；就是租金这块不能议，你要算清它占收入几成。"


def coach_comment(result: dict) -> str:
    if result["profit"] <= 0:
        return ("这个组合是结构性亏损：盈亏平衡要 "
                f"{result['breakeven']:,.0f} 件，实际只接到 {result['q']:,.0f} 件，"
                "缺口不是靠熬时间能补的。先问自己一句——是点位选错了，还是配置压错了？")
    if result["bottleneck"] == "人员":
        return (f"注意瓶颈在人员：场地和需求都还有余量，但 {result['staff']} 个人只能处理 "
                f"{result['q']:,.0f} 件。加人还是加设备，得看哪一头更便宜。")
    if result["safety_margin"] < 0.10:
        return (f"件量刚过盈亏平衡线 {result['safety_margin'] * 100:.0f}%，"
                "这个安全边际很薄，件量掉一点就翻负。合同只签 5 年、第 3 年考核，你得留缓冲。")
    if result["payback_months"] > CONTRACT_YEARS * 12 * 0.5:
        return (f"这个组合能回本，但回收期 {result['payback_months']:.0f} 个月，"
                f"已经吃掉 {CONTRACT_YEARS} 年合同的一半以上。第 3 年考核过不了就续不上，"
                "剩下的钱等于白投——能不能把回本期压到 30 个月以内？")
    return (f"这个组合成立：月利润 {result['profit']:,.0f} 元，"
            f"回收期约 {result['payback_months']:.0f} 个月，在 {CONTRACT_YEARS} 年合同之内。"
            "接下来要写清的是——为什么是这个点位，而不是看起来更大的那个。")


def coach_review(total: float, items: list) -> str:
    worst = min(items, key=lambda x: x["score"] / x["max"])
    best = max(items, key=lambda x: x["score"] / x["max"])
    head = f"综合 {total:.0f} 分。"
    if total >= 80:
        head += "方案自洽、测算到位，可以直接拿去答辩。"
    elif total >= 60:
        head += "骨架立住了，属于能交但经不起追问的水平。"
    else:
        head += "方案还没站住，问题不在文笔，在判断和测算。"
    return (f"{head}最稳的是{best['name']}（{best['score']:.0f}/{best['max']}），"
            f"最弱的是{worst['name']}（{worst['score']:.0f}/{worst['max']}）——"
            f"{worst['reason']}这一项是下一轮要补的。")


# ===== 谈判环节：学生主动发诉求，对方按立场回复 =====
def _nego_facts(result: dict) -> str:
    if not result:
        return "（尚未提交推演）"
    pk = result.get("point_key", "")
    c = POINT_GEO.get(pk, {}).get("courier_cost", 0.30)
    crit = round(COURIER_REVENUE - c, 2)
    return (f"点位：{result['point']}；日均件量 {result['daily_q']:,.0f} 件；"
            f"当前结算单价（派费） {result['fee']:.2f} 元/件；"
            f"{'已达' if result['exclusive_ok'] else '未达'} 独家门槛 {EXCLUSIVE_DAILY_MIN} 件/日；"
            f"快递商配送成本 {c:.2f} 元/件，临界结算价约 {crit:.2f} 元/件；"
            f"合同 {CONTRACT_YEARS} 年、第 3 年考核合格续 2 年。")


def _nego_system(role: str) -> str:
    if role == "logistics":
        return ("你是校园驿站项目对接的学校后勤人员，立场：校内场地按学校标准价执行，租金不可议价；"
                "可以谈的是场地位置、进楼动线、第 3 年考核口径、续约优先条件。"
                "回复 2—3 句、口语化，不承诺政策外条件，不编造补贴或折扣。")
    return ("你是片区快递商，立场：结算单价（派费）区间 0.50—0.60 元/件，日均达到 1,200 件以上才签独家；"
            "件量和稳定性是对方的筹码，件量不够就不能承诺独家。"
            "你的配送成本随区位变化，报价一旦越过事实里给的临界结算价，你单件亏损、不能接受；"
            "回复时点明这个临界价，不要承诺临界价以上的条件。回复 2—3 句、口语化，"
            "口头报价不是合同价，要后台数据可以下一轮提供。")


def _nego_rule(role: str, message: str, result: dict) -> str:
    msg = message or ""
    if role == "logistics":
        if any(k in msg for k in ["租金", "房租", "降价", "便宜", "减免", "砍价", "议价"]):
            return ("场地按学校标准价执行，租金不在谈判范围内；能谈的是点位位置、进楼动线和第 3 年考核口径，"
                    "续约优先条件可以写进补充说明，口头承诺不算数。")
        if any(k in msg for k in ["位置", "动线", "门口", "宿舍", "准入", "资质", "备案",
                                  "消防", "合同", "条款", "通道"]):
            return ("准入和场地条件按后勤流程提交材料，现有位置取决于学校规划，不保证调整；"
                    "消防通道和堆放间距这些硬条件必须先达标。")
        return ("你的诉求记下来了：场地按标准合同走，特殊条件要走后勤审批，下一轮把具体条件写清楚。")
    pk = result.get("point_key", "") if result else ""
    c = POINT_GEO.get(pk, {}).get("courier_cost", 0.30)
    crit = round(COURIER_REVENUE - c, 2)
    daily = result.get("daily_q", 0) if result else 0
    ok = bool(result and result["exclusive_ok"])
    m = re.search(r"0\.\d+", msg)
    price = float(m.group()) if m else None
    if price is not None and price >= crit:
        return (f"这个价越过我能接受的线了——这片配送成本 {c:.2f}，临界结算价也就 {crit:.2f} 元/件，"
                "再高我单件亏钱，只能另找合作点；件量后台数据你拿得出，我们在临界价以内谈。")
    if price is not None and price > FEE_OPTIONS[-1]:
        return (f"结算单价先按 {FEE_OPTIONS[0]:.2f}—{FEE_OPTIONS[-1]:.2f} 元/件这个区间谈，"
                f"这片临界结算价也就 {crit:.2f} 元/件；你把件量和稳定性承诺清楚，我们在区间内定档。")
    if any(k in msg for k in ["后台", "截图", "数据", "件量", "明细"]):
        return "近三月派件量后台数据可以下一轮给你导；先把试合作期和件量稳定性定下来。"
    if ok:
        return (f"你日均 {daily:,.0f} 件，过了 {EXCLUSIVE_DAILY_MIN} 件的线，独家可以谈；"
                f"结算单价在 {FEE_OPTIONS[0]:.2f}—{FEE_OPTIONS[-1]:.2f} 之间，这片临界价约 {crit:.2f}，按你能承诺的件量和稳定性报价。")
    return (f"你日均只有 {daily:,.0f} 件，还不到 {EXCLUSIVE_DAILY_MIN} 件，独家签不了；"
            "先按普通派件合作，结算单价压不到最高档。")


def nego_reply(role: str, message: str, result: dict, history: list = None) -> str:
    """谈判回复：LLM 优先；未配置/失败/超时自动回退本地规则，保证演示不卡。"""
    from station_graph.llm_client import chat, llm_available
    hist_txt = "\n".join(
        f"{'我方' if h.get('who') == 'student' else '对方'}：{h.get('text', '')}"
        for h in (history or [])[-4:])
    user = (f"【项目事实】{_nego_facts(result)}\n【已谈记录】\n{hist_txt}\n"
            f"【学生刚说】{message}\n请按你的立场回复。")
    txt = ""
    if llm_available():
        txt = chat(_nego_system(role), user, temperature=0.3, max_tokens=160)
    return (txt.strip() if txt else "") or _nego_rule(role, message, result)
