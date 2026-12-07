# -*- coding: utf-8 -*-
"""合并补采的「挂牌日期」到 raw_data.csv，并删除下架房源。

- 挂牌日期列放在「发布时间」之后（新增，保留原始「发布时间」）
- 有挂牌日期 → 填 'YYYY年MM月DD日'
- 下架（详情页未找到）→ 删除该行
- 未补采到 → 填 '待补'
执行前自动备份 raw_data.csv -> raw_data.csv.bak
"""
import csv
import os
import shutil

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(PROJECT, "data", "raw", "raw_data.csv")
RESULT = os.path.join(PROJECT, "data", "raw", "listing_time_result.csv")


def main():
    # 1. 读补采结果
    date_map = {}
    sold_links = set()
    with open(RESULT, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            link = r["房源链接"]
            if r["挂牌日期"]:
                date_map[link] = r["挂牌日期"]
            else:
                sold_links.add(link)

    # 2. 读 raw_data.csv
    with open(RAW, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames
        rows = list(reader)

    # 3. 删除下架 + 加挂牌日期列
    kept = []
    sold_deleted = 0
    for r in rows:
        if r["房源链接"] in sold_links:
            sold_deleted += 1
            continue
        r["挂牌日期"] = date_map.get(r["房源链接"], "待补")
        kept.append(r)

    # 新字段顺序：发布时间 之后插 挂牌日期
    if "挂牌日期" not in fields:
        idx = fields.index("发布时间")
        fields = fields[:idx + 1] + ["挂牌日期"] + fields[idx + 1:]

    # 4. 备份 + 写回
    bak = RAW + ".bak"
    shutil.copy(RAW, bak)
    with open(RAW, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(kept)

    dated = sum(1 for r in kept if r["挂牌日期"] != "待补")
    print(f"raw_data.csv 处理完成：")
    print(f"  原始 {len(rows)} 条 → 删除下架 {sold_deleted} 条 → 保留 {len(kept)} 条")
    print(f"  其中：有挂牌日期 {dated} 条，待补 {len(kept) - dated} 条")
    print(f"  备份在 {bak}")


if __name__ == "__main__":
    main()
