# -*- coding: utf-8 -*-
"""
购房推荐引擎（成员 B · 第5周新增功能）

功能：
    用户输入预算、期望行政区、楼层、户型、面积等条件，
    基于 data/processed/clean_data.csv 给出：
      1) 推荐房源列表 + 每条推荐理由
      2) 市场时机建议（冷/正常/热，是否建议现在买）
      3) 被排除的房源（超预算）；长期未售不硬排除，仅软性降分

用法：
    python analysis/recommend.py                          # 用默认示例参数运行
    # 或在代码中调用：
    #   result = recommend(budget=100, district='鄞州区', floor='中楼层')

说明：
    - 这是「框架版」，核心逻辑已实现，打分权重等参数可后续微调
    - 数据源：data/processed/clean_data.csv（清洗后 1096 条）
"""
import csv
import json
import os
import re

# ==================== 配置区 ====================
CLEAN_DATA_PATH = "data/processed/clean_data.csv"

LONG_LIST_DAYS = 180          # 长期未售阈值（天），用于市场冷热统计与软性降分
# 提示：当前数据里约 97% 房源挂牌超 180 天（大多为链家「1年前」统称），
# 若硬排除会导致推荐列表几乎为空，故「长期未售」只做软性降分（见 score_house），不硬排除。
BUDGET_TOLERANCE = 1.2        # 预算容忍系数：总价 > 预算×1.2 视为「远超负担」排除
TOP_N = 5                     # 默认输出前 N 条推荐

# 市场冷热阈值
COLD_RATE = 0.30              # 长期未售率 > 30% 判定为「偏冷」
HOT_RATE = 0.10               # 长期未售率 < 10% 判定为「偏热」


# ==================== 数据加载与预处理 ====================
def parse_days(text):
    """把「8天前发布 / 2月前发布 / 1年前发布」解析成挂牌天数（int）。

    返回 -1 表示无法解析。
    注意：实际数据格式是「X天前 / X月前 / X年前」（无「个」字），
    且链家的「1年前」是「满一年及以上」的统称，解析出的天数是最小值。
    """
    if not text:
        return -1
    # 「个?月」同时兼容「2月前」和「2个月前」两种写法
    m = re.search(r'(\d+)\s*(天|周|个?月|年)前', text)
    if not m:
        return -1
    num = int(m.group(1))
    unit = m.group(2)
    if unit == '天':
        return num
    elif unit == '周':
        return num * 7
    elif unit in ('月', '个月'):
        return num * 30
    elif unit == '年':
        return num * 365
    return -1


def load_data():
    """读取清洗后数据，补充「挂牌天数」等推荐所需字段。"""
    # 定位项目根目录（recommend.py 在 analysis/ 下）
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(project_root, CLEAN_DATA_PATH)

    rows = []
    with open(path, encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            r['挂牌天数'] = parse_days(r.get('发布时间', ''))
            # 关注数已由 clean.py 处理成「关注数(人)」，兜底转数值
            try:
                r['关注数数值'] = int(r.get('关注数(人)', 0))
            except (ValueError, TypeError):
                r['关注数数值'] = 0
            try:
                r['面积数值'] = float(r.get('面积(平米)', 0))
            except (ValueError, TypeError):
                r['面积数值'] = 0.0
            rows.append(r)
    return rows


# ==================== 市场时机判断 ====================
def market_heat(rows):
    """市场冷热分析：返回 (长期未售率, 平均关注度, 各指标字典)。"""
    total = len(rows)
    long_count = sum(1 for r in rows if r['挂牌天数'] > LONG_LIST_DAYS)
    long_rate = long_count / total if total else 0
    avg_follow = (sum(r['关注数数值'] for r in rows) / total) if total else 0
    return {
        'total': total,
        'long_list_count': long_count,
        'long_list_rate': round(long_rate, 3),
        'avg_follow': round(avg_follow, 1),
    }


def timing_advice(heat):
    """根据长期未售率给出时机建议文案。"""
    rate = heat['long_list_rate']
    if rate > COLD_RATE:
        verdict = '偏冷（买方市场）'
        advice = '市场偏冷，房子整体难卖，建议大胆砍价、慢慢挑选，不必着急入手。'
    elif rate < HOT_RATE:
        verdict = '偏热（卖方市场）'
        advice = '市场偏热，好房源抢手，看中合适的建议尽快下手。'
    else:
        verdict = '正常'
        advice = '市场平稳，按自身需求正常选择即可。'
    return {
        'verdict': verdict,
        'advice': advice,
        'long_list_rate': rate,
    }


# ==================== 匹配与排除 ====================
def is_over_budget(r, budget):
    """是否远超预算（总价 > 预算 × 容忍系数）。"""
    try:
        total_price = float(r['总价(万)'])
    except (ValueError, TypeError):
        return True
    return total_price > budget * BUDGET_TOLERANCE


def match_floor(r, floor):
    """楼层匹配：低/中/高/不限。"""
    if floor in (None, '', '不限'):
        return True
    return floor in (r.get('楼层') or '')


def match_layout(r, layout):
    """户型匹配：如「2室」匹配所有 2 室户型；「不限」跳过。"""
    if layout in (None, '', '不限'):
        return True
    return (r.get('户型') or '').startswith(layout)


def match_area(r, area_min, area_max):
    """面积匹配：在 [area_min, area_max] 范围内。"""
    if area_min is None and area_max is None:
        return True
    a = r['面积数值']
    if area_min is not None and a < area_min:
        return False
    if area_max is not None and a > area_max:
        return False
    return True


def score_house(r, district_avg_price):
    """性价比打分（权重可微调）。

    长期未售不硬排除，改为软性降分：挂牌越久分越低，但不会因此被排除。
    """
    score = 0.0
    try:
        unit_price = float(r['单价(元/平)'])
        # 1) 单价优势：低于区域均价加分（最高 50 分）
        if district_avg_price and unit_price < district_avg_price:
            score += min(50, (district_avg_price - unit_price) / district_avg_price * 100)
        # 2) 挂牌新鲜度：0~90 天加分（最高 30 分），90 天后温和降分（最多 -15 分）
        days = r['挂牌天数']
        if 0 <= days <= 90:
            score += 30 - days / 3            # 0天 30分 → 90天 0分
        elif days > 90:
            score -= min(15, (days - 90) / 30)  # 90天后开始温和降分，540天封顶 -15 分
        # 3) 关注度：越高加分（最高 20 分）
        follow = r['关注数数值']
        score += min(20, follow)
    except (ValueError, TypeError):
        pass
    return round(score, 1)


# ==================== 主函数 ====================
def recommend(budget, district='不限', floor='不限', layout='不限',
              area_min=None, area_max=None, top_n=TOP_N, save_json=True):
    """主入口：返回推荐结果 + 市场建议 + 排除项，并可导出 recommend_result.json。

    参数：
        budget   int/float  预算（万元），必填
        district str        期望行政区（如「鄞州区」），默认不限
        floor    str        楼层偏好（低/中/高楼层），默认不限
        layout   str        户型（如「2室」），默认不限
        area_min/area_max   面积范围（㎡）
        save_json bool      是否导出 data/processed/recommend_result.json，默认 True
    返回：
        dict {
            'market': 市场时机建议,
            'heat': 市场冷热指标,
            'recommendations': [{房源信息, 理由列表, 得分}, ...],
            'excluded': [{房源信息, 排除原因}, ...],   # 完整排除项
            'excluded_count': 排除项总数,
        }
    """
    rows = load_data()

    # 1. 市场时机
    heat = market_heat(rows)
    market = timing_advice(heat)

    # 2. 计算各区均价（用于性价比打分）
    from collections import defaultdict
    d = defaultdict(list)
    for r in rows:
        try:
            d[r['行政区']].append(float(r['单价(元/平)']))
        except (ValueError, TypeError):
            pass
    district_avg = {k: sum(v) / len(v) for k, v in d.items()}

    # 3. 匹配 + 排除 + 打分
    recommendations = []
    excluded = []
    for r in rows:
        # 硬排除仅保留「远超预算」；「长期未售」改为软性降分（见 score_house）
        if is_over_budget(r, budget):
            excluded.append({'房源': f"{r['小区名']} {r['户型']}", '原因': f"超预算（总价 {r['总价(万)']} 万 > 预算 {budget} 万 × 1.2）"})
            continue
        # 匹配：行政区
        if district != '不限' and r['行政区'] != district:
            continue
        # 匹配：楼层
        if not match_floor(r, floor):
            continue
        # 匹配：户型
        if not match_layout(r, layout):
            continue
        # 匹配：面积
        if not match_area(r, area_min, area_max):
            continue

        sc = score_house(r, district_avg.get(r['行政区']))
        # 生成推荐理由
        reasons = []
        reasons.append(f"总价 {r['总价(万)']} 万，在预算内")
        reasons.append(f"位于 {r['行政区']}")
        try:
            up = float(r['单价(元/平)'])
            avg = district_avg.get(r['行政区'])
            if avg and up < avg:
                reasons.append(f"单价 {up:,.0f} 低于 {r['行政区']} 均价 {avg:,.0f}，性价比高")
        except (ValueError, TypeError):
            pass
        days = r['挂牌天数']
        if 0 <= days <= 30:
            reasons.append(f"挂牌 {days} 天，房源新鲜")

        recommendations.append({
            '小区': r['小区名'],
            '户型': r['户型'],
            '面积': r['面积(平米)'],
            '总价(万)': r['总价(万)'],
            '单价': r['单价(元/平)'],
            '行政区': r['行政区'],
            '楼层': r['楼层'],
            '得分': sc,
            '理由': reasons,
        })

    # 4. 按得分降序，取前 N
    recommendations.sort(key=lambda x: -x['得分'])
    recommendations = recommendations[:top_n]

    result = {
        'market': market,
        'heat': heat,
        'recommendations': recommendations,
        'excluded': excluded,             # 完整排除项，供前端/JSON 使用
        'excluded_count': len(excluded),
    }
    if save_json:
        save_result_json(result)
    return result


def save_result_json(result, path=None):
    """把推荐结果导出为 JSON 文件，供前端（成员 C）对接。

    JSON 顶层结构稳定：market / heat / recommendations / excluded / excluded_count。
    """
    if path is None:
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(project_root, 'data', 'processed', 'recommend_result.json')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    return path


def print_result(result):
    """格式化打印推荐结果（演示用）。"""
    m = result['market']
    h = result['heat']
    print('=' * 60)
    print('[市场时机判断]')
    print(f"  市场状态：{m['verdict']}")
    print(f"  长期未售率：{m['long_list_rate']*100:.1f}%（共 {h['long_list_count']} 套挂牌超半年）")
    print(f"  建议：{m['advice']}")
    print()
    print('[推荐房源]：')
    for i, rec in enumerate(result['recommendations'], 1):
        print(f"  {i}. {rec['小区']} · {rec['户型']} · {rec['面积']} · 总价 {rec['总价(万)']} 万（得分 {rec['得分']}）")
        for reason in rec['理由']:
            print(f"     - {reason}")
    print()
    if result['excluded']:
        total = result.get('excluded_count', len(result['excluded']))
        print(f"[已排除] 共 {total} 套（示例前几条）：")
        for ex in result['excluded'][:5]:
            print(f"     - {ex['房源']}：{ex['原因']}")
    print('=' * 60)


if __name__ == '__main__':
    # 示例：预算 100 万，象山县（当前仅象山/宁海两县有半年内新挂牌房源）
    result = recommend(budget=100, district='象山县')
    print_result(result)
    print("\n[已导出] data/processed/recommend_result.json")
