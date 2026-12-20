"""Curated evidence catalogue for the Moore Threads demo (grounded in frozen excerpts).

The LLM agents never invent quotes or numbers from thin air: the evidence step
selects catalogue entries, and the exact quote strings are resolved from the
frozen excerpt files at runtime.  Reported figures attached to catalogue entries
carry verified raw values from the official filings / reports.

``load_catalog(inputs)`` returns entries allowed for the run (initial sources for
an initiation run; initial + 2026Q3 update sources for a linked update run).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.core.inputs import SubjectInputs
from app.tools import evidence as evidence_tool


@dataclass(frozen=True)
class FigureSpec:
    figure_id: str
    metric: str
    raw_value: float
    unit: str
    period: str
    decimals: int = 2
    formula: str = ""


@dataclass(frozen=True)
class CatalogEntry:
    cid: str
    source_id: str
    quote_prefix: str
    locator: dict | str
    figures: tuple[FigureSpec, ...] = ()
    default: bool = True


def F(fid: str, metric: str, raw: float, unit: str, period: str, decimals: int = 2, formula: str = "") -> FigureSpec:
    return FigureSpec(fid, metric, raw, unit, period, decimals, formula)


# ---------------------------------------------------------------------------
# Initial-run catalogue (as_of = 2026-09-30)
# ---------------------------------------------------------------------------

INITIAL_CATALOG: tuple[CatalogEntry, ...] = (
    # --- FY2025 annual report (SRC-AR2025-01) ---
    CatalogEntry(
        "C-AR-REV", "SRC-AR2025-01",
        "报告期内，公司实现营业收入150,552.51万元，较上年同期增长243.37%。",
        {"section": "近三年主要会计数据和财务指标", "page": 13},
        (
            F("FIG-REV-FY2025", "revenue_fy2025", 1505.5251, "CNY_m", "FY2025", 2, "Reported FY2025 revenue (150,552.51万元)"),
            F("FIG-REV-GROWTH-FY2025", "revenue_yoy_fy2025", 243.37, "%", "FY2025", 2, "Reported FY2025 revenue YoY growth"),
        ),
    ),
    CatalogEntry(
        "C-AR-NETLOSS", "SRC-AR2025-01",
        "报告期内，公司归属于母公司股东的净利润、归属于母公司股东的扣除非经常性损益后的净利润分别为-100,078.65万元、-108,802.99万元，均为负值。",
        {"section": "重要提示", "page": 2},
        (
            F("FIG-NETLOSS-FY2025", "net_profit_attributable_fy2025", -1000.7865, "CNY_m", "FY2025", 2, "Reported FY2025 net profit attributable to shareholders (-100,078.65万元)"),
            F("FIG-NETLOSS-DEDUCT-FY2025", "net_profit_deducted_fy2025", -1088.0299, "CNY_m", "FY2025", 2, "Reported FY2025 net profit excluding non-recurring items"),
        ),
    ),
    CatalogEntry(
        "C-AR-RD-RATIO", "SRC-AR2025-01",
        "公司持续保持高强度的研发投入，研发投入占营业收入的比例为86.68%。",
        {"section": "重要提示", "page": 2},
        (F("FIG-RD-INTENSITY-FY2025", "rd_to_revenue_fy2025", 86.68, "%", "FY2025", 2, "Reported R&D investment as % of FY2025 revenue"),),
    ),
    CatalogEntry(
        "C-AR-RD-AMOUNT", "SRC-AR2025-01",
        "公司目前仍处于核心技术和高性能产品的攻坚期，2025年研发投入高达13.05亿元。",
        {"section": "经营情况讨论", "page": 4},
        (F("FIG-RD-EXPENSE-FY2025", "rd_expense_fy2025", 1305.03, "CNY_m", "FY2025", 2, "Reported FY2025 R&D investment (13.05亿元)"),),
        default=False,
    ),
    CatalogEntry(
        "C-AR-GM", "SRC-AR2025-01",
        "2025年，公司实现营业收入150,552.51万元，较上年同期增长243.37%。公司毛利总额达到98,718.61万元，较上年同期增长218.43%。整体毛利率水平达到65.57%。",
        {"section": "经营情况讨论", "page": 23},
        (
            F("FIG-GROSSPROFIT-FY2025", "gross_profit_fy2025", 987.1861, "CNY_m", "FY2025", 2, "Reported FY2025 gross profit (98,718.61万元)"),
            F("FIG-GM-FY2025", "gross_margin_fy2025", 65.57, "%", "FY2025", 2, "Reported FY2025 overall gross margin"),
        ),
    ),
    CatalogEntry(
        "C-AR-OCF", "SRC-AR2025-01",
        "经营活动产生的现金流量净额 -2,956,389,729.92 -1,954,508,849.62 不适用",
        {"section": "近三年主要会计数据", "page": 13},
        (F("FIG-OCF-FY2025", "operating_cash_flow_fy2025", -2956.38972992, "CNY_m", "FY2025", 2, "Reported FY2025 net cash flow from operating activities"),),
    ),
    CatalogEntry(
        "C-AR-ASSETS", "SRC-AR2025-01",
        "总资产 15,338,632,663.40 7,082,396,352.66 116.57",
        {"section": "近三年主要会计数据", "page": 13},
        (F("FIG-TOTALASSETS-FY2025", "total_assets_fy2025", 15338.6326634, "CNY_m", "FY2025", 2, "Reported total assets at end-FY2025"),),
        default=False,
    ),
    CatalogEntry(
        "C-AR-EQUITY", "SRC-AR2025-01",
        "归属于上市公司股东的净资产 11,459,014,260.38 4,489,976,325.04 155.21",
        {"section": "近三年主要会计数据", "page": 13},
        (F("FIG-EQUITY-FY2025", "equity_attributable_fy2025", 11459.01426038, "CNY_m", "FY2025", 2, "Reported equity attributable to shareholders at end-FY2025"),),
        default=False,
    ),
    CatalogEntry(
        "C-AR-INVENTORY", "SRC-AR2025-01",
        "报告期末，公司存货账面价值为133,206.85万元，占总资产的比重为8.68%。",
        {"section": "风险因素", "page": 34},
        (
            F("FIG-INVENTORY-FY2025", "inventory_fy2025", 1332.0685, "CNY_m", "FY2025", 2, "Reported inventory at end-FY2025"),
            F("FIG-INVENTORY-RATIO-FY2025", "inventory_to_assets_fy2025", 8.68, "%", "FY2025", 2, "Reported inventory as % of total assets at end-FY2025"),
        ),
    ),
    CatalogEntry(
        "C-AR-CUSTOMERS", "SRC-AR2025-01",
        "前五名客户销售额137,549.38万元，占年度销售总额91.36%；其中前五名客户销售额中关联方销售额0万元，占年度销售总额0%。",
        {"section": "主要销售客户情况", "page": 38},
        (F("FIG-TOP5-CUSTOMER-SHARE-FY2025", "top5_customer_share_fy2025", 91.36, "%", "FY2025", 2, "Reported top-5 customer share of annual sales"),),
    ),
    CatalogEntry(
        "C-AR-CLIENT-RISK", "SRC-AR2025-01",
        "近三年公司客户集中度处于较高水平。",
        {"section": "风险因素", "page": 34},
    ),
    CatalogEntry(
        "C-AR-SBC", "SRC-AR2025-01",
        "扣除股份支付影响因素后，公司2025年净利润为亏损64,810.98万元，较上年同期同口径净利润亏损收窄84,691.22万元，收窄比例达56.65%。",
        {"section": "重要提示", "page": 2},
        (F("FIG-ADJ-NETLOSS-FY2025", "net_loss_excluding_sbc_fy2025", -648.1098, "CNY_m", "FY2025", 2, "Reported FY2025 net loss excluding share-based payment effects"),),
        default=False,
    ),
    CatalogEntry(
        "C-AR-NODIV", "SRC-AR2025-01",
        "公司2025年度拟不进行利润分配（包括不派发现金红利，不送红股，不以资本公积金转增股本及其他形式的分配）。",
        {"section": "重要提示", "page": 2},
        default=False,
    ),
    CatalogEntry(
        "C-AR-PRODUCTS", "SRC-AR2025-01",
        "目前，公司的主要产品线包括云端产品线、边缘与终端产品线。",
        {"section": "业务与产品线", "page": 18},
    ),
    CatalogEntry(
        "C-AR-CLOUD", "SRC-AR2025-01",
        "云端产品线目前主要包括云端智算板卡、智算一体机以及智算集群。",
        {"section": "业务与产品线", "page": 18},
        default=False,
    ),
    CatalogEntry(
        "C-AR-MUSA", "SRC-AR2025-01",
        "摩尔线程在国内GPU领域处于领先地位，基于自主研发的MUSA架构，公司率先实现了单芯片架构同时支持AI计算加速、图形渲染、物理仿真和科学计算、超高清视频编解码的技术突破",
        {"section": "业务与产品线", "page": 18},
    ),
    CatalogEntry(
        "C-AR-S5000", "SRC-AR2025-01",
        "云端方面，公司旗舰级AI训推一体智算卡MTT S5000面向大模型训练、推理及高性能计算等场景设计，单卡稠密AI算力最高可达1,000 TFLOPS，具备全精度、全功能通用计算能力。",
        {"section": "经营情况讨论", "page": 4},
    ),
    CatalogEntry(
        "C-AR-KUAE", "SRC-AR2025-01",
        "基于MTT S5000搭建的夸娥万卡级集群已完成部署并实现上线服务，集群浮点运算能力达10 Exa-Flops。",
        {"section": "经营情况讨论", "page": 4},
        default=False,
    ),
    CatalogEntry(
        "C-AR-SHARES", "SRC-AR2025-01",
        "本次公开发行后的总股本为470,028,217股。",
        {"section": "股份变动", "page": 109},
        (F("FIG-SHARES-2025", "total_shares_after_ipo", 470028217.0, "shares", "2025-12-05", 0, "Total shares after IPO (470,028,217 shares)"),),
    ),
    CatalogEntry(
        "C-AR-IP", "SRC-AR2025-03",
        "截至2025年12月31日，摩尔线程累计已申请2014项知识产权，其中发明专利1743项，累计获得知识产权806项，发明专利590项。",
        {"section": "文章段落（知识产权）"},
        default=False,
    ),
    # --- 2026Q1 report ---
    CatalogEntry(
        "C-Q1-REV", "SRC-Q1-2026-01",
        "营业收入 737,595,528.38 288,858,580.67 155.35",
        {"section": "主要会计数据", "page": 1},
        (
            F("FIG-REV-Q1-2026", "revenue_q1_2026", 737.59552838, "CNY_m", "2026Q1", 2, "Reported 2026Q1 revenue"),
            F("FIG-REV-GROWTH-Q1-2026", "revenue_yoy_q1_2026", 155.35, "%", "2026Q1", 2, "Reported 2026Q1 revenue YoY growth"),
        ),
    ),
    CatalogEntry(
        "C-Q1-NET", "SRC-Q1-2026-01",
        "归属于上市公司股东的净利润 29,359,218.61 -112,487,912.42 不适用",
        {"section": "主要会计数据", "page": 1},
        (F("FIG-NETPROFIT-Q1-2026", "net_profit_q1_2026", 29.35921861, "CNY_m", "2026Q1", 2, "Reported 2026Q1 net profit attributable to shareholders"),),
    ),
    CatalogEntry(
        "C-Q1-DEDUCT", "SRC-Q1-2026-01",
        "归属于上市公司股东的扣除非经常性损益的净利润 -54,282,163.01 -136,051,621.86 不适用",
        {"section": "主要会计数据", "page": 1},
        (F("FIG-NETLOSS-DEDUCT-Q1-2026", "net_profit_deducted_q1_2026", -54.28216301, "CNY_m", "2026Q1", 2, "Reported 2026Q1 net profit excluding non-recurring items"),),
    ),
    CatalogEntry(
        "C-Q1-CF", "SRC-Q1-2026-01",
        "经营活动产生的现金流量净额 -1,486,677,155.05 -751,828,091.55 不适用",
        {"section": "主要会计数据", "page": 1},
        (F("FIG-OCF-Q1-2026", "operating_cash_flow_q1_2026", -1486.67715505, "CNY_m", "2026Q1", 2, "Reported 2026Q1 net cash flow from operating activities"),),
    ),
    CatalogEntry(
        "C-Q1-RD", "SRC-Q1-2026-01",
        "研发投入占营业收入的比例（%） 50.03 85.20 减少35.17个百分点",
        {"section": "主要会计数据", "page": 1},
        (F("FIG-RD-INTENSITY-Q1-2026", "rd_to_revenue_q1_2026", 50.03, "%", "2026Q1", 2, "Reported 2026Q1 R&D investment as % of revenue"),),
    ),
    # --- 2026H1 report ---
    CatalogEntry(
        "C-H1-REV", "SRC-H1-2026-01",
        "营业收入 1,736,309,066.25 701,761,937.72 147.42",
        {"section": "主要会计数据", "page": 10},
        (
            F("FIG-REV-H1-2026", "revenue_h1_2026", 1736.30906625, "CNY_m", "2026H1", 2, "Reported 2026H1 revenue"),
            F("FIG-REV-GROWTH-H1-2026", "revenue_yoy_h1_2026", 147.42, "%", "2026H1", 2, "Reported 2026H1 revenue YoY growth"),
        ),
    ),
    CatalogEntry(
        "C-H1-NET", "SRC-H1-2026-01",
        "归属于上市公司股东的净利润 -11,563,095.44 -270,942,340.80 不适用",
        {"section": "主要会计数据", "page": 10},
        (F("FIG-NETLOSS-H1-2026", "net_profit_attributable_h1_2026", -11.56309544, "CNY_m", "2026H1", 2, "Reported 2026H1 net profit attributable to shareholders"),),
    ),
    CatalogEntry(
        "C-H1-DEDUCT", "SRC-H1-2026-01",
        "归属于上市公司股东的扣除非经常性损益的净利润 -150,821,800.29 -316,684,573.85 不适用",
        {"section": "主要会计数据", "page": 10},
        (F("FIG-NETLOSS-DEDUCT-H1-2026", "net_profit_deducted_h1_2026", -150.82180029, "CNY_m", "2026H1", 2, "Reported 2026H1 net profit excluding non-recurring items"),),
    ),
    CatalogEntry(
        "C-H1-GM", "SRC-H1-2026-01",
        "整体毛利率水平达到56.95%。",
        {"section": "经营情况讨论", "page": 17},
        (F("FIG-GM-H1-2026", "gross_margin_h1_2026", 56.95, "%", "2026H1", 2, "Reported 2026H1 overall gross margin"),),
    ),
    CatalogEntry(
        "C-H1-OCF", "SRC-H1-2026-01",
        "经营活动产生的现金流量净额 -2,168,986,796.01 -1,164,254,274.78 不适用",
        {"section": "主要会计数据", "page": 10},
        (F("FIG-OCF-H1-2026", "operating_cash_flow_h1_2026", -2168.98679601, "CNY_m", "2026H1", 2, "Reported 2026H1 net cash flow from operating activities"),),
    ),
    CatalogEntry(
        "C-H1-INV", "SRC-H1-2026-01",
        "报告期末，公司存货账面价值为354,970.30万元，占总资产的比重为20.97%。",
        {"section": "风险因素", "page": 28},
        (
            F("FIG-INVENTORY-H1-2026", "inventory_h1_2026", 3549.703, "CNY_m", "2026H1", 2, "Reported inventory at end-2026H1"),
            F("FIG-INVENTORY-RATIO-H1-2026", "inventory_to_assets_h1_2026", 20.97, "%", "2026H1", 2, "Reported inventory as % of total assets at end-2026H1"),
        ),
    ),
    CatalogEntry(
        "C-H1-RD", "SRC-H1-2026-01",
        "研发投入占营业收入的比例（%） 44.30 79.33 减少35.03个百分点",
        {"section": "主要会计数据", "page": 10},
        (F("FIG-RD-INTENSITY-H1-2026", "rd_to_revenue_h1_2026", 44.30, "%", "2026H1", 2, "Reported 2026H1 R&D investment as % of revenue"),),
    ),
    CatalogEntry(
        "C-H1-ADJ", "SRC-H1-2026-01",
        "扣除股份支付影响后的净利润 83,531,641.86 -165,770,206.69",
        {"section": "股份支付影响", "page": 11},
        (F("FIG-ADJ-NETPROFIT-H1-2026", "net_profit_excluding_sbc_h1_2026", 83.53164186, "CNY_m", "2026H1", 2, "Company-disclosed 2026H1 net profit excluding share-based payment effects"),),
    ),
    CatalogEntry(
        "C-H1-SUBSIDY", "SRC-H1-2026-01",
        "计入当期损益的政府补助，但与公司正常经营业务密切相关、符合国家政策规定、按照确定的标准享有、对公司损益产生持续影响的政府补助除外 88,231,303.25",
        {"section": "非经常性损益", "page": 11},
        (F("FIG-GOVTSUBSIDY-H1-2026", "government_subsidy_h1_2026", 88.23130325, "CNY_m", "2026H1", 2, "Reported 2026H1 government grants included in profit or loss"),),
    ),
    CatalogEntry(
        "C-H1-BIZ", "SRC-H1-2026-01",
        "营业收入较上年同期大幅增长，主要系报告期内得益于人工智能产业的蓬勃发展及市场对全功能GPU的强劲需求，叠加公司夸娥智算集群商业化加速，产品性能获得客户高度认可，并实现稳定供货",
        {"section": "经营情况讨论", "page": 10},
    ),
    CatalogEntry(
        "C-H1-ARCH", "SRC-H1-2026-01",
        "自2020年成立以来，公司先后推出五代GPU芯片架构（苏堤、春晓、曲院、平湖、花港），构建起覆盖云端、边缘与终端的完整产品矩阵。",
        {"section": "产品与技术", "page": 13},
    ),
    CatalogEntry(
        "C-H1-CHIPS", "SRC-H1-2026-01",
        "公司成功实现五颗芯片量产，构建了自主研发的全功能GPU技术路线与完整的MUSA软件栈",
        {"section": "产品与技术", "page": 14},
        default=False,
    ),
    CatalogEntry(
        "C-H1-RD-FLOWER", "SRC-H1-2026-01",
        "公司在强化原有架构芯片相关研发工作的同时，重点研发投入新一代“花港”架构下的华山、庐山芯片及相关应用，使得本期研发费用金额相比于上年同期增加21,241.98万元，同比增长38.16%。",
        {"section": "研发投入", "page": 25},
        default=False,
    ),
    # --- IPO / product / prospectus / market context ---
    CatalogEntry(
        "C-IPO-LIST", "SRC-IPO-2025-01",
        "公司股票将于2025年12月5日在上海证券交易所科创板上市",
        {"section": "上市公告书", "paragraph": "上市日期"},
    ),
    CatalogEntry(
        "C-IPO-PRICE", "SRC-IPO-2025-02",
        "本次科创板上市，摩尔线程发行价114.28元/股，为A股近一年来上市新股最高价。本次公开发行7000万股新股，均为新股，无老股转让，发行后总股本为4.7亿股。",
        {"section": "文章段落（发行与股本）"},
        (F("FIG-IPO-PRICE", "ipo_issue_price", 114.28, "CNY_per_share", "2025-12-05", 2, "Reported IPO issue price"),),
        default=False,
    ),
    CatalogEntry(
        "C-HUAGANG", "SRC-PRODUCT-2025-01",
        "1、新架构“花港”亮相：全功能GPU架构“花港”，支持FP4到FP64的全精度计算，算力密度提升50%，效能提升10倍。",
        {"section": "文章段落（花港架构）"},
    ),
    CatalogEntry(
        "C-PROSPECTUS", "SRC-PROSPECTUS-2025-01",
        "近年来，摩尔线程把握市场发展机遇，专注于技术研发和产品创新，持续推出具有行业竞争力的全功能GPU产品。",
        {"section": "招股说明书段落"},
        default=False,
    ),
    CatalogEntry(
        "C-MKT-CAP", "SRC-MKT-2026-09-30-C",
        "总市值1851.63亿元",
        {"section": "文章段落（2026-09-30 收盘行情）"},
        (F("FIG-MARKETCAP-2026-09-30", "market_cap_2026_09_30", 185163.0, "CNY_m", "2026-09-30", 2, "Media-reported market capitalisation at 2026-09-30 close (1,851.63亿元)"),),
        default=False,
    ),
)

# ---------------------------------------------------------------------------
# 2026Q3 update-event catalogue (available_at 2026-10-28/29; update runs only)
# ---------------------------------------------------------------------------

UPDATE_CATALOG: tuple[CatalogEntry, ...] = (
    CatalogEntry(
        "C-Q3-REV", "SRC-Q3-2026-01",
        "营业收入 1,552,307,664.26 1,773.92 3,288,616,730.51 319.15",
        {"section": "主要会计数据（本报告期/年初至报告期末）", "page": 1},
        (
            F("FIG-REV-Q3-2026", "revenue_q3_2026", 1552.30766426, "CNY_m", "2026Q3", 2, "Reported 2026Q3 single-quarter revenue"),
            F("FIG-REV-GROWTH-Q3-2026", "revenue_yoy_q3_2026", 1773.92, "%", "2026Q3", 2, "Reported 2026Q3 single-quarter revenue YoY growth"),
            F("FIG-REV-9M-2026", "revenue_9m_2026", 3288.61673051, "CNY_m", "2026 1-9月", 2, "Reported 2026 1-9M revenue"),
            F("FIG-REV-GROWTH-9M-2026", "revenue_yoy_9m_2026", 319.15, "%", "2026 1-9月", 2, "Reported 2026 1-9M revenue YoY growth"),
        ),
    ),
    CatalogEntry(
        "C-Q3-NET", "SRC-Q3-2026-01",
        "归属于上市公司股东的净利润 49,260,412.76 不适用 37,697,317.32 不适用",
        {"section": "主要会计数据", "page": 1},
        (
            F("FIG-NETPROFIT-Q3-2026", "net_profit_q3_2026", 49.26041276, "CNY_m", "2026Q3", 2, "Reported 2026Q3 single-quarter net profit attributable to shareholders"),
            F("FIG-NETPROFIT-9M-2026", "net_profit_9m_2026", 37.69731732, "CNY_m", "2026 1-9月", 2, "Reported 2026 1-9M net profit attributable to shareholders"),
        ),
    ),
    CatalogEntry(
        "C-Q3-DEDUCT", "SRC-Q3-2026-01",
        "归属于上市公司股东的扣除非经常性损益的净利润 20,072,415.99 不适用 -130,749,384.30 不适用",
        {"section": "主要会计数据", "page": 1},
        (
            F("FIG-NETPROFIT-DEDUCT-Q3-2026", "net_profit_deducted_q3_2026", 20.07241599, "CNY_m", "2026Q3", 2, "Reported 2026Q3 single-quarter net profit excluding non-recurring items"),
            F("FIG-NETLOSS-DEDUCT-9M-2026", "net_profit_deducted_9m_2026", -130.74938430, "CNY_m", "2026 1-9月", 2, "Reported 2026 1-9M net profit excluding non-recurring items"),
        ),
    ),
    CatalogEntry(
        "C-Q3-OCF", "SRC-Q3-2026-01",
        "经营活动产生的现金流量净额 不适用 不适用 -3,309,197,894.09 不适用",
        {"section": "主要会计数据", "page": 1},
        (F("FIG-OCF-9M-2026", "operating_cash_flow_9m_2026", -3309.19789409, "CNY_m", "2026 1-9月", 2, "Reported 2026 1-9M net cash flow from operating activities"),),
    ),
    CatalogEntry(
        "C-Q3-EPS", "SRC-Q3-2026-01",
        "基本每股收益（元/股） 0.10 不适用 0.08 不适用",
        {"section": "主要会计数据", "page": 1},
        (
            F("FIG-EPS-Q3-2026", "basic_eps_q3_2026", 0.10, "CNY_per_share", "2026Q3", 2, "Reported 2026Q3 basic EPS"),
            F("FIG-EPS-9M-2026", "basic_eps_9m_2026", 0.08, "CNY_per_share", "2026 1-9月", 2, "Reported 2026 1-9M basic EPS"),
        ),
    ),
    CatalogEntry(
        "C-Q3-RD", "SRC-Q3-2026-01",
        "研发投入合计 571,110,565.82 87.89 1,340,258,673.60 55.72",
        {"section": "主要会计数据", "page": 2},
        (
            F("FIG-RD-EXPENSE-Q3-2026", "rd_expense_q3_2026", 571.11056582, "CNY_m", "2026Q3", 2, "Reported 2026Q3 R&D investment"),
            F("FIG-RD-EXPENSE-9M-2026", "rd_expense_9m_2026", 1340.2586736, "CNY_m", "2026 1-9月", 2, "Reported 2026 1-9M R&D investment"),
        ),
    ),
    CatalogEntry(
        "C-Q3-ASSETS", "SRC-Q3-2026-01",
        "总资产 17,743,486,683.92 15,338,632,663.40 15.68",
        {"section": "主要会计数据", "page": 2},
        (F("FIG-TOTALASSETS-9M-2026", "total_assets_9m_2026", 17743.48668392, "CNY_m", "2026-09-30", 2, "Reported total assets at 2026-09-30"),),
    ),
    CatalogEntry(
        "C-Q3-EQUITY", "SRC-Q3-2026-01",
        "归属于上市公司股东的所有者权益 11,986,216,854.20 11,459,014,260.38 4.60",
        {"section": "主要会计数据", "page": 2},
        (F("FIG-EQUITY-9M-2026", "equity_attributable_9m_2026", 11986.2168542, "CNY_m", "2026-09-30", 2, "Reported equity attributable to shareholders at 2026-09-30"),),
    ),
    CatalogEntry(
        "C-Q3-TURN", "SRC-Q3-2026-01",
        "主要系营业收入较上年同期大幅增长，利润总额、归属于上市公司股东的净利润扭亏为盈。本报告期内归属于上市公司股东的扣除非经常性损益的净利润扭亏为盈。",
        {"section": "变动原因", "page": 3},
    ),
    CatalogEntry(
        "C-Q3-CASH-REASON", "SRC-Q3-2026-01",
        "主要系为应对市场需求增长及保障供应链韧性，公司扩大生产规模，实施战略性备货，对应经营性采购支出增加所致。",
        {"section": "变动原因", "page": 3},
    ),
    CatalogEntry(
        "C-Q3-NEWS-SINGLE", "SRC-Q3-2026-02",
        "第三季度，公司实现营收15.5亿元，同比增长1773.9%，环比增长55.4%；实现归母净利润4926万元，扣非归母净利润2007.2万元，单季实现扣非盈利，较此前提出的2027年盈利目标提前。",
        {"section": "文章段落（Q3单季）"},
        default=False,
    ),
    CatalogEntry(
        "C-Q3-NEWS-9M", "SRC-Q3-2026-03",
        "公司前三季度营业收入为32.89亿元，同比增长319.15%；归母净利润为3769.73万元，同比增长105.21%；扣非归母净利润为-1.31亿元，同比增长83.37%；基本每股收益0.08元。",
        {"section": "文章段落（前三季度）"},
        default=False,
    ),
    CatalogEntry(
        "C-Q3-NEWS-CMT", "SRC-Q3-2026-04",
        "前三季度累计收入32.89亿元（+319.15%），归母净利润0.38亿元（同比扭亏），扣非归母-1.31亿元（亏损大幅收窄）。",
        {"section": "文章段落（三季报点评）"},
        default=False,
    ),
)

CATALOG: tuple[CatalogEntry, ...] = INITIAL_CATALOG + UPDATE_CATALOG

_QUOTE_CACHE: dict[tuple[str, str], list[str]] = {}


def _quote_lines(root: Path, src: dict) -> list[str]:
    key = (str(root), src["excerpt_file"])
    if key in _QUOTE_CACHE:
        return _QUOTE_CACHE[key]
    path = Path(root) / src["excerpt_file"]
    lines = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.startswith(">"):
            continue
        body = raw.lstrip(">").strip()
        if not body or body.startswith("说明："):
            continue
        lines.append(body)
    _QUOTE_CACHE[key] = lines
    return lines


def load_catalog(inputs: SubjectInputs) -> list[dict]:
    """Resolve catalogue entries against frozen excerpt files for these inputs."""

    root = Path(inputs.root)
    allowed_sources = inputs.sources_for(include_update=inputs.is_update_run)
    resolved: list[dict] = []
    for entry in CATALOG:
        src = allowed_sources.get(entry.source_id)
        if not src:
            continue
        lines = _quote_lines(root, src)
        match = next((ln for ln in lines if ln.startswith(entry.quote_prefix)), None)
        if match is None:
            match = next((ln for ln in lines if entry.quote_prefix in ln), None)
        if match is None:
            raise ValueError(f"catalog {entry.cid}: quote prefix not found in {entry.source_id} excerpt")
        figures = []
        for fig in entry.figures:
            figures.append(
                {
                    "figure_id": fig.figure_id,
                    "metric": fig.metric,
                    "raw_value": fig.raw_value,
                    "unit": fig.unit,
                    "period": fig.period,
                    "decimals": fig.decimals,
                    "formula": fig.formula or f"Reported figure from frozen evidence ({fig.metric})",
                    "assumption_ids": [],
                }
            )
        resolved.append(
            {
                "cid": entry.cid,
                "source_id": entry.source_id,
                "quote": match,
                "locator": entry.locator,
                "default": bool(entry.default),
                "doc_type": src["doc_type"],
                "fiscal_period": src["fiscal_period"],
                "source_url": src["source_url"],
                "published_at": src["published_at"],
                "available_at": src["available_at"],
                "source_sha256": src["sha256"],
                "figures": figures,
            }
        )
    return resolved


def default_selected_cids(catalog: list[dict]) -> list[str]:
    return [e["cid"] for e in catalog if e.get("default")]


def build_evidence_doc(catalog: list[dict], selected_cids: list[str], *, gaps: list | None = None) -> dict:
    """Deterministically build evidence.json items from selected catalogue ids."""

    chosen = set(selected_cids)
    items = []
    for e in catalog:
        if e["cid"] not in chosen:
            continue
        quote = e["quote"]
        items.append(
            {
                "evidence_id": f"EV-{len(items) + 1:06d}",
                "catalog_id": e["cid"],
                "source_id": e["source_id"],
                "doc_type": e["doc_type"],
                "fiscal_period": e["fiscal_period"],
                "origin": "public",
                "source_url": e["source_url"],
                "locator": e["locator"],
                "quote": quote,
                "quote_hash": evidence_tool.quote_hash(quote),
                "published_at": e["published_at"],
                "available_at": e["available_at"],
                "source_sha256": e["source_sha256"],
                "is_estimate": False,
                "derived_from": [],
            }
        )
    return {"substep": "evidence", "evidence_items": items, "gaps": list(gaps or [])}


def reported_figures_for(evidence_doc: dict, catalog: list[dict]) -> list[dict]:
    """Return reported-figure specs supported by the selected evidence items."""

    by_cid = {e["cid"]: e for e in catalog}
    seen: set[str] = set()
    out: list[dict] = []
    for item in evidence_doc.get("evidence_items", []):
        entry = by_cid.get(item.get("catalog_id"))
        if not entry:
            continue
        for fig in entry.get("figures", []):
            fid = fig["figure_id"]
            if fid in seen:
                continue
            seen.add(fid)
            spec = dict(fig)
            spec["evidence_id"] = item["evidence_id"]
            out.append(spec)
    return out
