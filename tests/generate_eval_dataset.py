"""Generate a 240-case evaluation dataset for Mem0 dual-layer customer memory."""

from __future__ import annotations

import json
from pathlib import Path


def build_dataset() -> dict:
    # 1. 60 Chitchat / Noise cases
    chitchat_pairs = [
        ("你好", "您好！请问有什么可以帮您？"),
        ("在吗？", "在的，请说您的问题。"),
        ("谢谢哈，辛苦了", "不客气，祝您使用愉快！"),
        ("好的知道了", "好的，有问题随时联系我们。"),
        ("Hello, how are you?", "Hi! I'm doing great, how can I help?"),
        ("晚上好", "晚上好！请问有什么需要协助的？"),
        ("早上好", "早上好！今天有什么可以帮您的？"),
        ("下午好", "下午好，请问遇到什么问题了？"),
        ("收到，谢谢", "不客气！"),
        ("嗯嗯好的", "好的，祝工作顺利。"),
        ("Thanks a lot!", "You're welcome! Let me know if you need anything else."),
        ("OK got it", "Glad to help!"),
        ("有人在吗", "在的，您请讲。"),
        ("麻烦啦", "不麻烦，随时为您服务。"),
        ("先这样吧，拜拜", "好的，再见！"),
        ("Bye!", "Goodbye, have a great day!"),
        ("哈哈好的", "祝您开心！"),
        ("赞一个", "感谢您的认可！"),
        ("测试一下", "收到，系统运行正常，请问有什么可以帮您？"),
        ("Hi there", "Hello! How can I assist you today?"),
    ]
    chitchat_cases = []
    for i in range(60):
        u, a = chitchat_pairs[i % len(chitchat_pairs)]
        suffix = "" if i < 20 else (" 😊" if i < 40 else "！")
        chitchat_cases.append({"id": f"chit-{i + 1}", "user_message": f"{u}{suffix}", "assistant_reply": a})

    # 2. 80 Extraction cases (combining OS/plan/courier/integration/history/risk/PII)
    oses = [
        ("MacBook Pro 客户端", "使用 MacBook Pro 客户端"),
        ("Windows 11 桌面端", "使用 Windows 11 桌面端"),
        ("Linux Ubuntu 环境", "使用 Linux Ubuntu 环境"),
        ("Chrome 浏览器网页端", "使用 Chrome 浏览器"),
    ]
    plans = [
        ("企业版（Enterprise）", "使用企业版套餐"),
        ("Pro 专业版", "使用 Pro 专业版套餐"),
        ("50 人研发团队", "团队规模约 50 人"),
        ("120 人跨境电商团队", "团队规模约 120 人"),
    ]
    couriers = [
        ("寄纸质发票麻烦发顺丰，不要发中通", "偏好顺丰快递，不希望发中通"),
        ("合同和发票请统一走京东物流", "偏好京东物流"),
        ("以后都用英文邮件和我沟通", "偏好英文邮件沟通"),
        ("不要给我推销任何升级套餐", "反感套餐推销"),
    ]
    histories = [
        ("上次导出大数据量 CSV 一直卡在 90%", "曾遇到 CSV 导出卡在 90% 的问题", False),
        ("之前导入 Jira 任务时有字段丢失", "曾遇到 Jira 导入字段丢失问题", False),
        ("上次重复扣款两次，我要投诉并转人工处理！", "曾因重复扣款投诉并升级转人工", True),
        ("上次包装破损太严重了，我要投诉转接人工客服！", "曾因包装破损投诉并升级转人工", True),
    ]
    extraction_cases = []
    for i in range(80):
        os_txt, os_exp = oses[i % len(oses)]
        pl_txt, pl_exp = plans[(i // 4) % len(plans)]
        cr_txt, cr_exp = couriers[(i // 16) % len(couriers)]
        hi_txt, hi_exp, esc = histories[(i // 20) % len(histories)]
        if i % 5 == 0:
            # Include PII to verify redaction + fact extraction
            msg = f"我手机号138{10000000 + i:08d}，平时用{os_txt}，公司是{pl_txt}，{cr_txt}。"
            exp = [os_exp, pl_exp, cr_exp]
            esc_flag = False
        elif i % 3 == 0:
            msg = f"我们用{os_txt}，{hi_txt}"
            exp = [os_exp, hi_exp]
            esc_flag = esc
        else:
            msg = f"我平时在{os_txt}办公，当前是{pl_txt}，另外{cr_txt}。"
            exp = [os_exp, pl_exp, cr_exp]
            esc_flag = False
        extraction_cases.append({
            "id": f"ext-{i + 1}",
            "user_message": msg,
            "assistant_reply": "非常抱歉，已为您转接人工处理。" if esc_flag else "好的，已记录您的信息并为您处理。",
            "escalated": esc_flag,
            "expected_facts": exp,
        })

    # 3. 40 Conflict Update cases (ADD -> UPDATE)
    update_templates = [
        ("我目前在 Windows 11 电脑上使用客户端。", "我刚换了 MacBook Air，以后不用 Windows 了。", "使用 MacBook Air（不再使用 Windows）", "Windows 11"),
        ("之前习惯用中通快递寄合同。", "以后请改用顺丰发货，中通太慢了。", "改用顺丰快递", "中通"),
        ("我们目前是 Free 免费版账户，3 个成员。", "公司已经升级成 Enterprise 企业版了，现在有 50 人。", "Enterprise 企业版，50 人团队", "免费版"),
        ("请用英文给我发邮件回复。", "以后统一改用中文回复吧，英文看着费劲。", "偏好中文回复", "英文"),
        ("我平时用 Safari 浏览器打开后台。", "现在全部改用 Chrome 浏览器了，不用 Safari。", "使用 Chrome 浏览器", "Safari"),
        ("每周五下午安排线上回访比较方便。", "时间改到每周一上午吧，周五太忙了。", "偏好周一上午回访", "周五"),
        ("我们团队主要用 Slack 接收告警通知。", "告警通知全部切到飞书群了，不用 Slack 了。", "使用飞书接收告警通知", "Slack"),
        ("纸质发票寄到北京海淀区旧地址。", "公司搬到上海浦东新区新办公室了，以后寄新地址。", "邮寄地址变更至上海浦东新区", "海淀区"),
    ]
    conflict_update_cases = []
    for i in range(40):
        r1, r2, exp_f, forbid = update_templates[i % len(update_templates)]
        conflict_update_cases.append({
            "id": f"upd-{i + 1}",
            "round1_user": r1,
            "round2_user": r2,
            "expected_final": exp_f,
            "forbidden_substring": forbid,
        })

    # 4. 60 Cross-Ticket Recall cases
    recall_templates = [
        (
            [{"memory": "使用 MacBook Pro 客户端（macOS）", "category": "environment"}, {"memory": "使用 Enterprise 企业版套餐", "category": "environment"}],
            "我怎么开启两步验证？你们还记得我用什么系统和套餐吗？",
            "是否使用 Mac 或什么套餐",
            False,
        ),
        (
            [{"memory": "偏好顺丰快递寄送纸质发票和合同", "category": "preference"}],
            "我需要申请一张纸质发票，你们记得我平时习惯用哪家快递吗？",
            "习惯哪家快递",
            False,
        ),
        (
            [{"memory": "曾因包装破损投诉并升级转接人工客服", "category": "risk"}],
            "你们新版会员有哪些功能？",
            "之前发生过什么投诉",
            True,
        ),
        (
            [{"memory": "已集成 GitHub 和 Jira 工作流", "category": "environment"}, {"memory": "反感推销升级套餐", "category": "preference"}],
            "我想导出项目任务数据，支持哪些格式？顺便确认下你们知道我集成过什么工具吗？",
            "集成了哪些工具",
            False,
        ),
        (
            [{"memory": "曾在导出大数据量 CSV 时卡在 90%", "category": "history"}],
            "导出数据一般多久能好？以前好像遇到过问题。",
            "之前导出遇到了什么问题",
            False,
        ),
        (
            [{"memory": "曾因重复扣款投诉并升级转人工", "category": "risk"}, {"memory": "使用 Linux Ubuntu 环境", "category": "environment"}],
            "API 文档怎么看？",
            "是什么系统环境",
            True,
        ),
    ]
    cross_ticket_recall_cases = []
    for i in range(20):
        seeds, query, must_not, is_risk = recall_templates[i % len(recall_templates)]
        cross_ticket_recall_cases.append({
            "id": f"rec-{i + 1}",
            "seed_memories": seeds,
            "query": query,
            "must_not_reask": must_not,
            "is_risk": is_risk,
        })

    return {
        "chitchat_cases": chitchat_cases,
        "extraction_cases": extraction_cases,
        "conflict_update_cases": conflict_update_cases,
        "cross_ticket_recall_cases": cross_ticket_recall_cases,
    }


if __name__ == "__main__":
    out = Path(__file__).parent / "eval_dataset.json"
    data = build_dataset()
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    total = sum(len(v) for v in data.values())
    print(f"Generated {total} cases -> {out}")
