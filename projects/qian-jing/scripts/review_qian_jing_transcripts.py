#!/usr/bin/env python3
"""按人工审核清单生成钱婧语料文本初校副本；不调用模型，不覆盖原始转写。"""

import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = Path(__file__).resolve().parents[1] / "corrections.json"
OUTPUT = ROOT / "transcripts/qian-jing/reviewed"


def apply_edits(text: str, edits: list[dict]) -> str:
    """所有命中都基于原文定位，拒绝次数变化和重叠，不做级联替换。"""
    spans = []
    for edit in edits:
        before, after, count = edit["before"], edit["after"], edit["count"]
        if not before or not isinstance(count, int) or count < 1:
            raise ValueError("修订项必须有非空原词和正整数次数")
        matches = list(re.finditer(re.escape(before), text))
        if len(matches) != count:
            raise ValueError(f"{before!r} 预期 {count} 次，实际 {len(matches)} 次")
        spans.extend((m.start(), m.end(), after) for m in matches)
    spans.sort()
    if any(left[1] > right[0] for left, right in zip(spans, spans[1:])):
        raise ValueError("修订范围重叠，请合并为一个明确修订")
    parts, cursor = [], 0
    for start, end, after in spans:
        parts.extend((text[cursor:start], after))
        cursor = end
    parts.append(text[cursor:])
    return "".join(parts)


def self_test() -> None:
    assert apply_edits("双飞与双飞", [{"before": "双飞", "after": "双非", "count": 2}]) == "双非与双非"
    assert apply_edits("AB", [
        {"before": "A", "after": "B", "count": 1},
        {"before": "B", "after": "C", "count": 1},
    ]) == "BC"  # 不级联变成 CC
    assert apply_edits("快乐的人没有不满意。", []) == "快乐的人没有不满意。"
    for text, edits in [
        ("甲", [{"before": "甲", "after": "乙", "count": 2}]),
        ("甲乙", [
            {"before": "甲乙", "after": "丙", "count": 1},
            {"before": "乙", "after": "丁", "count": 1},
        ]),
    ]:
        try:
            apply_edits(text, edits)
        except ValueError:
            pass
        else:
            raise AssertionError("应拒绝错配次数或重叠修订")
    print("PASS: 精确次数、不级联、不重叠、保留未审核原文")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只核验清单、原稿和已有初校副本，不写文件")
    parser.add_argument("--self-test", action="store_true", help="运行无网络的最小自检")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return

    videos = json.loads(MANIFEST.read_text(encoding="utf-8"))["videos"]
    planned, seen = [], set()
    # 先预检整批，避免某份原稿变化后仅生成了部分新副本。
    for video in videos:
        bvid = video["bvid"]
        if not re.fullmatch(r"BV[0-9A-Za-z]+", bvid) or bvid in seen:
            raise ValueError(f"无效或重复 BVID: {bvid}")
        seen.add(bvid)
        sources = sorted((ROOT / "transcripts").rglob(f"*{bvid}_extracted.txt"))
        if len(sources) != 1:
            raise ValueError(f"{bvid} 原始转写匹配数为 {len(sources)}，预期 1")
        raw = sources[0].read_bytes()
        if hashlib.sha256(raw).hexdigest() != video["raw_sha256"]:
            raise ValueError(f"{bvid} 原稿已变化，需要重新审核修订清单")
        reviewed = apply_edits(raw.decode("utf-8"), video["edits"])
        planned.append((video, OUTPUT / f"{bvid}_reviewed.txt", reviewed))

    if args.check:
        for video, target, reviewed in planned:
            if not target.is_file() or target.read_bytes() != reviewed.encode("utf-8"):
                raise ValueError(f"初校副本不存在或与清单不符: {target}")
    else:
        OUTPUT.mkdir(parents=True, exist_ok=True)
        for video, target, reviewed in planned:
            temporary = target.with_suffix(".txt.tmp")
            temporary.write_bytes(reviewed.encode("utf-8"))
            temporary.replace(target)
    edits = sum(sum(e["count"] for e in v["edits"]) for v in videos)
    print(f"PASS: {len(videos)} 份副本，{edits} 处文本初校；原稿哈希全部吻合")


if __name__ == "__main__":
    main()
