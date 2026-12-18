# -*- coding: utf-8 -*-
"""竞彩期号日（销售日）的唯一推导来源。

为什么需要这个模块
------------------
2026-12-18 审计发现：`gua_pool.json` 的 date 字段存【开球日】，
`intel_log.json` 的 date 字段存【期号日/销售日】，同名不同义。
`pool.py fill()` 与 `intel.py log_fill()` 都按 date 精确匹配，
一旦有人传错口径就会静默漏填——这正是"哪天认错就坏了"的来源。

竞彩口径
--------
场次编号前缀（周一…周日）= 该场所属【期号/销售日】的星期。
凌晨开球的欧洲赛事归属前一天的期号：
    周四001  开球 12-18 04:00  -> 期号日 2026-12-17（周四）
    周五001  开球 12-18 16:40  -> 期号日 2026-12-18（周五）
    周五002  开球 12-19 01:00  -> 期号日 2026-12-18（周五）

推导规则
--------
期号日 = 开球所在 ISO 周（周一起）内、与编号前缀同星期的那一天；
若该日期晚于开球日，则往前推 7 天（处理跨周边界）。

实测：与 intel_items.json 里人工录入的 16 场期号日 100% 一致。
"""

import datetime

WK = {"周一": 0, "周二": 1, "周三": 2, "周四": 3,
      "周五": 4, "周六": 5, "周日": 6}


def issue_date(no, kickoff, year=2026):
    """由场次编号 + 开球时间推定期号日（销售日），返回 'YYYY-MM-DD'。

    no      : 场次编号，如 '周四001'
    kickoff : 开球时间，如 '12-18 04:00' 或 '2026-12-18 04:00'
    year    : kickoff 省略年份时使用的年份
    """
    if no[:2] not in WK:
        raise ValueError("无法识别场次编号的星期前缀: %r" % no)
    s = kickoff.strip()
    if len(s) <= 11:                      # '12-18 04:00'
        s = "%d-%s" % (year, s)
    ko = datetime.datetime.strptime(s[:16], "%Y-%m-%d %H:%M").date()
    mon = ko - datetime.timedelta(days=ko.weekday())
    d = mon + datetime.timedelta(days=WK[no[:2]])
    if d > ko:
        d -= datetime.timedelta(days=7)
    return d.isoformat()


def kickoff_date(kickoff, year=2026):
    """开球日，返回 'YYYY-MM-DD'。与 issue_date 严格区分，不可混用。"""
    s = kickoff.strip()
    if len(s) <= 11:
        s = "%d-%s" % (year, s)
    return datetime.datetime.strptime(s[:16], "%Y-%m-%d %H:%M").date().isoformat()
