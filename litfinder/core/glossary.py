"""Tiny built-in Chinese → English glossary for literature search.

This is deliberately NOT a translation service and never calls the network.
It only turns common physics / quantum / cold-atom keywords into English
search terms (the scholarly indexes are mostly English-language).

Mixed Chinese + English queries are supported: every recognised Chinese term
is replaced in-place, while English words are left untouched.  Examples::

    "冷原子 quantum computing" -> "cold atoms quantum computing"
    "光镊 DNA"                 -> "optical tweezers DNA"
    "laser cooling 量子纠错"   -> "laser cooling quantum error correction"

If a query contains Chinese:
  * recognised terms are replaced by their English equivalents;
  * unrecognised Chinese fragments are dropped if at least one term matched
    (a note is returned so the UI can tell the user);
  * if nothing matched, the original query is sent unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re

from .textutil import norm_ws

_CJK_RUN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")

# Longer phrases must win over shorter substrings ("原子钟" before "原子").
CN_TERMS: dict[str, str] = {
    # cold atoms / laser cooling / optical tweezers
    "冷原子物理": "cold atom physics",
    "冷原子干涉": "cold atom interferometry",
    "冷原子": "cold atoms",
    "超冷原子": "ultracold atoms",
    "原子阵列": "atom array",
    "超冷": "ultracold",
    "激光冷却": "laser cooling",
    "多普勒冷却": "Doppler cooling",
    "蒸发冷却": "evaporative cooling",
    "磁光阱": "magneto-optical trap",
    "光镊阵列": "optical tweezer array",
    "光镊": "optical tweezers",
    "光晶格": "optical lattice",
    "光偶极阱": "optical dipole trap",
    "光学偶极阱": "optical dipole trap",
    "玻色-爱因斯坦凝聚": "Bose-Einstein condensate",
    "玻色爱因斯坦凝聚": "Bose-Einstein condensate",
    "简并费米气体": "degenerate Fermi gas",
    "费米气体": "Fermi gas",
    "费米子": "fermions",
    "里德堡原子": "Rydberg atoms",
    "里德堡": "Rydberg",
    "原子干涉": "atom interferometry",
    "原子钟": "atomic clock",
    "光钟": "optical clock",
    "中性原子": "neutral atoms",
    "离子阱": "ion trap",
    "原子激光": "atom laser",
    "冷分子": "cold molecules",
    "光缔合": "photoassociation",
    "光抽运": "optical pumping",
    "电磁诱导透明": "electromagnetically induced transparency",
    "自旋压缩": "spin squeezing",
    "压缩态": "squeezed state",
    "压缩光": "squeezed light",
    "原子芯片": "atom chip",
    "原子重力仪": "atom gravimeter",
    "空间冷原子": "space cold atoms",
    "微重力": "microgravity",
    "超流性": "superfluidity",
    "超流体": "superfluid",
    "莫特绝缘体": "Mott insulator",
    "光缔合光谱": "photoassociation spectroscopy",
    # quantum information / computing
    "量子计算": "quantum computing",
    "量子计算机": "quantum computer",
    "量子处理器": "quantum processor",
    "量子芯片": "quantum chip",
    "量子模拟": "quantum simulation",
    "量子信息": "quantum information",
    "量子纠缠": "quantum entanglement",
    "量子退相干": "quantum decoherence",
    "量子比特": "qubit",
    "量子位": "qubit",
    "量子优势": "quantum advantage",
    "量子纠错": "quantum error correction",
    "量子门": "quantum gate",
    "量子算法": "quantum algorithm",
    "量子隐形传态": "quantum teleportation",
    "量子密钥分发": "quantum key distribution",
    "量子精密测量": "quantum metrology",
    "量子传感": "quantum sensing",
    "量子网络": "quantum network",
    "量子中继": "quantum repeater",
    "量子存储器": "quantum memory",
    "量子通信": "quantum communication",
    "量子成像": "quantum imaging",
    "量子雷达": "quantum radar",
    "超导量子比特": "superconducting qubit",
    "拓扑量子计算": "topological quantum computing",
    "量子电动力学": "quantum electrodynamics",
    "量子色动力学": "quantum chromodynamics",
    "量子引力": "quantum gravity",
    # quantum optics / AMO physics
    "量子光学": "quantum optics",
    "腔量子电动力学": "cavity QED",
    "腔QED": "cavity QED",
    "光学谐振腔": "optical cavity",
    "光学微腔": "optical microcavity",
    "微腔": "microcavity",
    "光力学": "optomechanics",
    "光机械": "optomechanics",
    "单光子": "single photon",
    "非线性光学": "nonlinear optics",
    "超快光学": "ultrafast optics",
    "光子学": "photonics",
    "量子等离激元": "quantum plasmonics",
    "量子点": "quantum dot",
    "偶极阻塞": "dipole blockade",
    "偶极相互作用": "dipole interaction",
    "退相干": "decoherence",
    "量子简并": "quantum degeneracy",
    "量子气体": "quantum gas",
    "量子涨落": "quantum fluctuations",
    "量子相变": "quantum phase transition",
    # broader physics
    "原子分子光物理": "atomic molecular optical physics",
    "原子分子物理": "atomic molecular physics",
    "凝聚态物理": "condensed matter physics",
    "统计物理": "statistical physics",
    "天体物理": "astrophysics",
    "粒子物理": "particle physics",
    "强场物理": "strong field physics",
    "阿秒物理": "attosecond physics",
    "精密测量": "precision measurement",
    "引力波": "gravitational waves",
    "中微子": "neutrino",
    "暗物质": "dark matter",
    "拓扑绝缘体": "topological insulator",
    "超导体": "superconductor",
    "重力仪": "gravimeter",
    # common single words / query glue
    "光谱学": "spectroscopy",
    "光谱": "spectroscopy",
    "原子": "atoms",
    "分子": "molecules",
    "量子": "quantum",
    "物理": "physics",
    "光学": "optics",
    "光子": "photon",
    "激光器": "laser",
    "激光": "laser",
    "冷却": "cooling",
    "捕获": "trapping",
    "囚禁": "trapping",
    "调控": "control",
    "探测": "detection",
    "测量": "measurement",
    "相互作用": "interaction",
    "综述": "review",
    "研究": "research",
    "实验": "experiment",
    "理论": "theory",
    "应用": "application",
    "进展": "progress",
    "前沿": "frontier",
    # word-level fallbacks so partly-translated compounds still work
    "计算": "computing",
    "模拟": "simulation",
    "信息": "information",
    "通信": "communication",
}


@dataclass
class QueryPrep:
    """Result of preparing a raw user query."""

    raw: str
    query: str
    translated: bool = False
    untranslated: bool = False
    note: str = ""
    untranslated_terms: list[str] = field(default_factory=list)
    # For auto-translation (v1.8): the translated query skeleton with every
    # unknown CJK run replaced by a numbered __LF_UNK_n__ placeholder.
    query_template: str = ""


_SORTED_TERMS = sorted(CN_TERMS.items(), key=lambda kv: len(kv[0]), reverse=True)

_UNKNOWN_SLOT = "__LF_UNK_{}__"


def _build_query_template(out: str) -> str:
    """Replace remaining CJK runs with indexed placeholders, preserving separators."""
    counter = 0

    def repl(_match):
        nonlocal counter
        token = _UNKNOWN_SLOT.format(counter)
        counter += 1
        return f" {token} "

    template = _CJK_RUN_RE.sub(repl, out)
    template = norm_ws(template)
    template = re.sub(r"\s*([,，、;；:：])\s*", r"\1 ", template)
    return norm_ws(template).strip(" ,;，；、:：·")


def fill_query_template(prepared: QueryPrep, translations: list[str]) -> str:
    """Fill a query template with English translations of the unknown CJK terms.

    ``translations[i]`` corresponds to ``prepared.untranslated_terms[i]`` (the
    order returned by translate_query / the template's __LF_UNK_i__ slots).
    """
    if not prepared.query_template:
        return prepared.query
    out = prepared.query_template
    for i, text in enumerate(translations):
        out = out.replace(_UNKNOWN_SLOT.format(i), norm_ws(str(text or "")))
    out = norm_ws(out)
    out = re.sub(r"\s*([,，、;；:：])\s*", r"\1 ", out)
    return norm_ws(out).strip(" ,;，；、:：·")


def translate_query(raw: str) -> QueryPrep:
    q = norm_ws(raw)
    if not q:
        return QueryPrep(raw=q, query=q)
    # Use actual Han characters, not CJK punctuation.  A pure-English query
    # that happens to use full-width commas/顿号 (e.g. a remembered query) is
    # not an untranslated Chinese query and must not get the "no Chinese
    # keywords recognised" warning.
    if not _CJK_RUN_RE.search(q):
        return QueryPrep(raw=q, query=q)

    # Preserve Chinese boolean operators before dropping leftover CJK characters.
    out = q
    for cn_op, en_op in (("或者", " OR "), ("或", " OR "), ("并且", " AND "), ("且", " AND ")):
        out = out.replace(cn_op, f" {en_op} ")
    used = 0
    for cn, en in _SORTED_TERMS:
        if cn in out:
            out = out.replace(cn, f" {en} ")
            used += 1
    out = norm_ws(out)
    leftover_terms = _CJK_RUN_RE.findall(out)
    query_template = _build_query_template(out) if leftover_terms else ""

    if used:
        # Drop only leftover Chinese characters; KEEP separators (，、； etc.)
        # and explicit operators (AND / OR) the user wrote between the terms.
        out = _CJK_RUN_RE.sub(" ", out)
        out = norm_ws(out)
        # Put a single space after separators but keep the original symbol.
        out = re.sub(r"\s*([,，、;；:：])\s*", r"\1 ", out)
        out = norm_ws(out).strip(" ,;，；、:：·")
        note = ""
        if leftover_terms:
            note = (
                "未识别的中文片段：" + "、".join(leftover_terms)
                + "（已从英文检索式中省略；可在检索前自行修改）"
            )
        if not out:
            return QueryPrep(
                raw=q, query=q, untranslated=True,
                note=note, untranslated_terms=leftover_terms,
                query_template=query_template,
            )
        return QueryPrep(
            raw=q,
            query=out,
            translated=True,
            untranslated=bool(leftover_terms),
            note=note,
            untranslated_terms=leftover_terms,
            query_template=query_template,
        )

    return QueryPrep(
        raw=q,
        query=q,
        untranslated=True,
        note="未识别到内置中文关键词，已按原词检索；建议改用英文关键词以获得更好的结果。",
        untranslated_terms=leftover_terms,
        query_template=query_template,
    )
