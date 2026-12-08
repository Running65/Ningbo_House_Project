# -*- coding: utf-8 -*-
# 成员C：六张核心图表构建模块
# 数据口径与 analysis/dashboard_stats.py 保持一致（单价去千位逗号、面积去「平米」、剔除 0/缺失）
# 单图预览：.venv/Scripts/python.exe visualization/charts.py  → visualization/output/*.html
# 大屏组装：.venv/Scripts/python.exe visualization/dashboard.py → visualization/ningbo_dashboard.html
import json
from pathlib import Path

import pandas as pd
from pyecharts import options as opts
from pyecharts.charts import Bar, Boxplot, HeatMap, Map, Pie, Scatter
from pyecharts.commons.utils import JsCode
from pyecharts.globals import CurrentConfig, ThemeType

BASE_DIR = Path(__file__).resolve().parent.parent
CSV_PATH = BASE_DIR / "data" / "raw" / "raw_data.csv"
GEOJSON_PATH = BASE_DIR / "docs" / "ningbo_geojson.json"
OUTPUT_DIR = Path(__file__).resolve().parent / "output"

# 深色商务风配色（docs/大屏布局草图_成员C.md）
BG_COLOR = "#0f1c3f"
GOLD = "#f6c344"
CYAN = "#37c6ff"
ORANGE = "#ff9c6e"
GREY = "#8ea0c4"


def load_data() -> pd.DataFrame:
    """读取图表数据，含「单价/面积值/总价」数值列。

    口径与 B 的 EDA 一致：优先读 data/processed/clean_data.csv（清洗后 1096 条）；
    该文件不存在时回退到 raw_data.csv 自行清洗（口径同 dashboard_stats.py）。
    """
    clean_path = BASE_DIR / "data" / "processed" / "clean_data.csv"
    if clean_path.exists():
        df = pd.read_csv(clean_path, encoding="utf-8-sig")
        df["单价"] = pd.to_numeric(df["单价(元/平)"], errors="coerce")
        df["面积值"] = pd.to_numeric(df["面积(平米)"], errors="coerce")
        df["总价"] = pd.to_numeric(df["总价(万)"], errors="coerce")
    else:
        print("警告：未找到 clean_data.csv，回退到原始数据（先运行 analysis/clean.py 可获得统一口径）")
        df = pd.read_csv(CSV_PATH, encoding="utf-8-sig")
        df["单价"] = pd.to_numeric(
            df["单价(元/平)"].astype(str).str.replace(",", ""), errors="coerce")
        df["面积值"] = pd.to_numeric(
            df["面积"].astype(str).str.replace("平米", ""), errors="coerce")
        df["总价"] = pd.to_numeric(df["总价(万)"], errors="coerce")
    df = df[(df["单价"] > 0) & (df["面积值"] > 0) & df["总价"].notna()]
    return df


def kpi_data(df: pd.DataFrame) -> dict:
    """顶部 KPI 指标卡数据。"""
    return {
        "total": int(len(df)),
        "avg": round(float(df["单价"].mean())),
        "median": round(float(df["单价"].median())),
        "districts": int(df["行政区"].nunique()),
    }


def _init(height: str = "420px") -> opts.InitOpts:
    # bg_color 透明：让 index/aurora.css?v=3 的流动极光背景透上来
    return opts.InitOpts(
        theme=ThemeType.DARK, bg_color="transparent", width="1100px", height=height)


def _js_dict(d: dict) -> str:
    """dict → 单引号键的 JS 对象字面量。

    不能用 json.dumps：其 \" 转义进入 JsCode 后是非法 JS 语法，
    会导致整个 <script> 报 SyntaxError、图表整块空白。
    """
    return "{%s}" % ", ".join("'%s': %s" % (k, v) for k, v in d.items())


def build_bar(df: pd.DataFrame) -> Bar:
    """图1：各行政区单价中位数柱状图（降序，Tooltip 附均价与样本量）。

    口径说明：单价分布右偏（高价长尾），中位数比均值更稳健，
    与 B 的 value_for_money「区域单价中位数」口径一致。
    """
    g = (df.groupby("行政区")["单价"].agg(["median", "mean", "count"])
         .sort_values("median", ascending=False))
    extra = _js_dict({k: [round(v), int(c)] for k, v, c in
                      zip(g.index, g["mean"], g["count"])})
    return (
        Bar(init_opts=_init())
        .add_xaxis(g.index.tolist())
        .add_yaxis("单价中位数(元/平)", [round(v) for v in g["median"]],
                   itemstyle_opts=opts.ItemStyleOpts(color=GOLD))
        .set_global_opts(
            title_opts=opts.TitleOpts(title="各行政区单价中位数",
                                      subtitle="中位数不受高价长尾影响，较均价更稳健"),
            xaxis_opts=opts.AxisOpts(axislabel_opts=opts.LabelOpts(rotate=30)),
            tooltip_opts=opts.TooltipOpts(
                formatter=JsCode(
                    "function(p){var e=%s[p.name]||[0,0];"
                    "return p.name+'<br/>中位数：'+p.value+' 元/平<br/>均价：'+e[0]+' 元/平<br/>在售：'+e[1]+' 套';}" % extra)),
            datazoom_opts=[opts.DataZoomOpts(type_="inside")],
        )
    )


def build_pie(df: pd.DataFrame) -> Pie:
    """图2：总价区间占比饼图（6 档左闭右开，与 B 的 analysis.py price_bins 口径一致）。"""
    bins = [(0, 50, "50万以下"), (50, 100, "50-100万"), (100, 150, "100-150万"),
            (150, 200, "150-200万"), (200, 300, "200-300万"), (300, 10**9, "300万以上")]
    data = [[n, int(((df["总价"] >= a) & (df["总价"] < b)).sum())]
            for a, b, n in bins]  # Pie.add 要 [名称, 数值] 对，传字典会渲染成占位符
    return (
        Pie(init_opts=_init())
        .add("房源数", data,
             center=["50%", "55%"],
             label_opts=opts.LabelOpts(formatter="{b}: {d}%"))
        .set_global_opts(
            title_opts=opts.TitleOpts(title="在售房源总价区间占比"),
            legend_opts=opts.LegendOpts(orient="vertical", pos_left="left", pos_top="middle"),
            tooltip_opts=opts.TooltipOpts(formatter="{b}：{c} 套（{d}%）"),
        )
        .set_series_opts(selected_mode="single")
    )


def build_scatter(df: pd.DataFrame) -> Scatter:
    """图3：面积-单价散点图，visualMap 按单价映射颜色。"""
    points = [[round(r["面积值"], 1), round(r["单价"])] for _, r in df.iterrows()]
    vmax = round(float(df["单价"].max()))
    return (
        Scatter(init_opts=_init())
        .add_xaxis([])  # pyecharts 内部要求先有 xaxis，再挂 [面积, 单价] 点对
        .add_yaxis("房源", points, symbol_size=6,
                   label_opts=opts.LabelOpts(is_show=False))
        .set_global_opts(
            title_opts=opts.TitleOpts(title="面积与单价关系"),
            xaxis_opts=opts.AxisOpts(name="面积(㎡)", type_="value", splitline_opts=opts.SplitLineOpts(is_show=True)),
            yaxis_opts=opts.AxisOpts(name="单价(元/平)", type_="value", splitline_opts=opts.SplitLineOpts(is_show=True)),
            tooltip_opts=opts.TooltipOpts(formatter=JsCode(
                "function(p){return '面积：'+p.value[0]+' ㎡<br/>单价：'+p.value[1]+' 元/平';}")),
            visualmap_opts=opts.VisualMapOpts(
                dimension=1, min_=3000, max_=vmax, is_piecewise=False,
                range_color=[CYAN, GOLD, ORANGE], range_text=["高", "低"],
                pos_right="5%", pos_top="middle"),
        )
    )


def build_box(df: pd.DataFrame) -> Boxplot:
    """图4：各行政区单价箱线图（样本量 ≥30 才纳入）。"""
    rows = df.groupby("行政区")["单价"].agg(["count", "mean"]).sort_values("mean", ascending=False)
    names, data = [], []
    for name, cnt in rows["count"].items():
        if cnt < 30:
            continue
        sub = df[df["行政区"] == name]["单价"]
        q1, med, q3 = sub.quantile(.25), sub.quantile(.5), sub.quantile(.75)
        iqr = q3 - q1
        lo = float(sub[sub >= q1 - 1.5 * iqr].min())
        hi = float(sub[sub <= q3 + 1.5 * iqr].max())
        names.append(f"{name} (n={int(cnt)})")
        data.append([round(lo), round(q1), round(med), round(q3), round(hi)])
    return (
        Boxplot(init_opts=_init())
        .add_xaxis(names)
        .add_yaxis("单价(元/平)", data,
                   itemstyle_opts=opts.ItemStyleOpts(color=CYAN, border_color=GOLD))
        .set_global_opts(
            title_opts=opts.TitleOpts(title="各行政区单价分布（箱线图）", subtitle="样本量 <30 的区县不纳入"),
            xaxis_opts=opts.AxisOpts(axislabel_opts=opts.LabelOpts(rotate=30)),
            yaxis_opts=opts.AxisOpts(name="单价(元/平)"),
            tooltip_opts=opts.TooltipOpts(trigger="item"),
        )
    )


def build_heatmap(df: pd.DataFrame) -> HeatMap:
    """图5：总价 × 单价 × 面积 Pearson 相关性热力图。"""
    labels = ["总价(万)", "单价(元/平)", "面积"]
    corr = df[["总价", "单价", "面积值"]].corr(method="pearson")
    data = [[i, j, round(float(corr.iloc[i, j]), 3)] for i in range(3) for j in range(3)]
    labels_js = "['%s']" % "', '".join(labels)  # 同 _js_dict：避免 \" 转义破坏 JsCode
    return (
        HeatMap(init_opts=_init(height="380px"))
        .add_xaxis(labels)
        .add_yaxis("相关系数", labels, data,
                   label_opts=opts.LabelOpts(is_show=True, position="inside"))
        .set_global_opts(
            title_opts=opts.TitleOpts(title="数值变量相关性热力图"),
            visualmap_opts=opts.VisualMapOpts(
                min_=-1, max_=1, is_piecewise=False, pos_right="2%",
                range_color=[CYAN, "#16264d", GOLD]),
            tooltip_opts=opts.TooltipOpts(formatter=JsCode(
                "function(p){var L=%s;var x=L[p.value[0]],y=L[p.value[1]];"
                "return x+' × '+y+'<br/>r = '+p.value[2];}" % labels_js)),
        )
    )


def build_map(df: pd.DataFrame) -> Map:
    """图6：宁波市行政区房价地图（geoJSON 内嵌，离线渲染）。

    口径说明：与图1一致采用单价中位数，Tooltip 附均价供对照。
    """
    g = df.groupby("行政区")["单价"].agg(["median", "mean"]).sort_values("median", ascending=False)
    m = Map(init_opts=_init(height="620px"))
    m.add("单价中位数(元/平)",
          [[k, round(v)] for k, v in g["median"].items()],
          maptype="ningbo",
          is_map_symbol_show=False,
          label_opts=opts.LabelOpts(is_show=True),
          tooltip_opts=opts.TooltipOpts(formatter=JsCode(
              "function(p){var e=%s;var a=e[p.name]||'-';"
              "return p.name+'<br/>中位数：'+(p.value||'-')+' 元/平<br/>均价：'+a+' 元/平';}" % _js_dict(
                  {k: round(v) for k, v in g["mean"].items()}))))
    m.set_global_opts(
        title_opts=opts.TitleOpts(title="宁波市各区县单价中位数地图", subtitle="颜色越深中位数越高（前湾新区为功能区，无官方边界不涂色）"),
        visualmap_opts=opts.VisualMapOpts(
            min_=int(g["median"].min()), max_=int(g["median"].max()), pos_left="2%", pos_bottom="5%",
            range_color=[CYAN, GOLD, ORANGE]),
    )
    # 内嵌 geoJSON：模板会以 echarts.registerMap('ningbo', {...}) 内联注册，离线可用
    with open(GEOJSON_PATH, encoding="utf-8") as f:
        geo = json.load(f)
    m._geo_json_name = "ningbo"
    m._geo_json = geo
    if "ningbo" in m.js_dependencies.items:
        m.js_dependencies.items.remove("ningbo")  # 数据已内嵌，避免渲染出多余的外链地图 js
    return m


def _inject_aurora(path: Path) -> None:
    """给单图预览页注入流动极光背景（与大屏保持同一视觉）。"""
    html = path.read_text(encoding="utf-8")
    if "bg-aurora" in html:
        return  # 已注入过，避免重复
    html = html.replace(
        "</head>", '<link rel="stylesheet" href="../aurora.css"></head>', 1)
    # pyecharts 模板的 body 标签形如 <body >，这里锚定首个图表容器 div 前插入
    html = html.replace(
        "<div id=",
        '<div class="bg-aurora"><i></i><i></i><i></i></div>'
        '<style>body{background:transparent;}</style><div id=', 1)
    path.write_text(html, encoding="utf-8")


if __name__ == "__main__":
    CurrentConfig.ONLINE_HOST = "../"  # output/ 的上级目录即 visualization/echarts.min.js
    OUTPUT_DIR.mkdir(exist_ok=True)
    data = load_data()
    for chart in (build_bar(data), build_pie(data), build_scatter(data),
                  build_box(data), build_heatmap(data), build_map(data)):
        path = OUTPUT_DIR / f"{chart.__class__.__name__.lower()}.html"
        chart.render(str(path))
        _inject_aurora(path)
        print(f"已生成 {path}")
