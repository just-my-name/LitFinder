"""A deliberately small, fast TeX-ish → HTML renderer for titles/abstracts.

NOT a TeX engine and not a math typesetter: it only turns the common inline
markup found in scholarly metadata (``$...$``, ``^{}``, ``_{}``, ``\\mathrm``,
Greek letters, simple symbols, ``\\frac``, ``\\sqrt`` and APS's
``\\ifmmode...\\else...\\fi``/``\\ensuremath`` wrappers) into safe Qt rich text.
No network, no third-party dependency, no MathJax/WebEngine.  Average abstracts
render in a fraction of a millisecond.

Everything is HTML-escaped.  Unknown commands are reduced to their arguments
(never emitted raw).
"""
from __future__ import annotations

import html
import re

_GREEK = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε",
    "varepsilon": "ε", "zeta": "ζ", "eta": "η", "theta": "θ", "vartheta": "ϑ",
    "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ",
    "omicron": "ο", "pi": "π", "varpi": "ϖ", "rho": "ρ", "varrho": "ϱ",
    "sigma": "σ", "varsigma": "ς", "tau": "τ", "upsilon": "υ", "phi": "φ",
    "varphi": "ϕ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ",
    "Pi": "Π", "Sigma": "Σ", "Upsilon": "Υ", "Phi": "Φ", "Psi": "Ψ",
    "Omega": "Ω",
}

_SYMBOLS = {
    "times": "×", "texttimes": "×", "cdot": "·", "textperiodcentered": "·",
    "pm": "±", "textpm": "±", "mp": "∓", "approx": "≈", "sim": "∼",
    "simeq": "≃", "cong": "≅", "equiv": "≡", "propto": "∝", "leq": "≤", "le": "≤", "geq": "≥",
    "ge": "≥", "neq": "≠", "ne": "≠", "gg": "≫", "ll": "≪", "to": "→",
    "rightarrow": "→", "leftarrow": "←", "leftrightarrow": "↔",
    "Rightarrow": "⇒", "Leftarrow": "⇐", "uparrow": "↑", "downarrow": "↓",
    "infty": "∞", "partial": "∂", "nabla": "∇", "hbar": "ℏ", "ell": "ℓ",
    "degree": "°", "circ": "∘", "oplus": "⊕", "otimes": "⊗", "otimes": "⊗",
    "ldots": "…", "cdots": "⋯", "dots": "…", "langle": "⟨", "rangle": "⟩",
    "vert": "|", "Vert": "‖", "mid": "|", "prime": "′", "angle": "∠",
    "sum": "∑", "prod": "∏", "int": "∫", "textdegree": "°",
    "textperthousand": "‰", "textendash": "–", "textemdash": "—",
    "quad": " ", "qquad": "  ", "enspace": " ", "thinspace": " ",
    "neg": "¬", "lnot": "¬", "land": "∧", "lor": "∨", "forall": "∀",
    "exists": "∃", "in": "∈", "notin": "∉", "subset": "⊂", "supset": "⊃",
}

_SPACE_COMMANDS = {",": " ", ";": " ", ":": " ", "!": "", " ": " "}
_DROP = {
    "left", "right", "displaystyle", "textstyle", "scriptstyle", "scriptscriptstyle",
    "limits", "nolimits", "nonumber", "notag", "relax",
}
_PLAIN_WRAPPERS = {
    "mathrm", "textrm", "text", "mbox", "operatorname", "mathsf", "mathtt",
    "textnormal", "ensuremath", "mathord", "mathbin", "mathrel", "mathop",
}
_BOLD_WRAPPERS = {"mathbf", "textbf", "boldsymbol", "bm", "bf"}
_ITALIC_WRAPPERS = {"mathit", "textit", "mathcal", "mathscr", "it", "emph"}
_SUPERSCRIPT_WRAPPERS = {"textsuperscript"}
_SUBSCRIPT_WRAPPERS = {"textsubscript"}
_SKIP_ONE_ARG = {
    "phantom", "hphantom", "vphantom", "hspace", "vspace", "kern", "label",
    "ref", "eqref", "cite", "citep", "citet", "nocite", "tag", "begin", "end",
}
_BLACKBOARD = {"C": "ℂ", "H": "ℍ", "N": "ℕ", "P": "ℙ", "Q": "ℚ", "R": "ℝ", "Z": "ℤ"}

_IFMMODE_RE = re.compile(r"\\ifmmode\s?(.*?)\\else\s?(.*?)\\fi(?:\{\})?", re.DOTALL)
_DOLLAR_BLOCK_RE = re.compile(r"\$\$(.+?)\$\$", re.DOTALL)
# A very cheap "is this likely TeX?" sniff: avoid building rich text for normal prose.
_TEX_HINT_RE = re.compile(r"[$\\]|(?:\^|_)\s?[\w{]")


def has_latex(text: str) -> bool:
    return bool(_TEX_HINT_RE.search(text or ""))


def _esc(text: str) -> str:
    return html.escape(text or "", quote=False)


def _read_group(s: str, i: int) -> tuple[str, int]:
    """Read a balanced {...} group starting at i; return (contents, next_i)."""
    if i >= len(s) or s[i] != "{":
        return "", i
    depth = 1
    j = i + 1
    start = j
    while j < len(s):
        c = s[j]
        if c == "\\":
            j += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return s[start:j], j + 1
        j += 1
    return s[start:], len(s)


def _read_arg(s: str, i: int) -> tuple[str, int]:
    while i < len(s) and s[i].isspace():
        i += 1
    if i >= len(s):
        return "", i
    if s[i] == "{":
        return _read_group(s, i)
    if s[i] == "\\":
        # a single command as argument: ^{\\circ}, x_\\mathrm{eff}, ...
        cmd, j = _read_command(s, i)
        if cmd in ("frac", "dfrac", "tfrac"):
            a, j = _read_arg(s, j)
            b, j = _read_arg(s, j)
            return "\\" + cmd + "{" + a + "}{" + b + "}", j
        k = j
        while k < len(s) and s[k].isspace():
            k += 1
        if k < len(s) and s[k] == "{":
            body, k2 = _read_group(s, k)
            return "\\" + cmd + "{" + body + "}", k2
        if k < len(s) and s[k] == "\\":
            sub, k2 = _read_arg(s, k)
            return "\\" + cmd + "{" + sub + "}", k2
        return "\\" + cmd, j
    return s[i], i + 1


def _read_command(s: str, i: int) -> tuple[str, int]:
    # s[i] == '\\'
    j = i + 1
    if j >= len(s):
        return "", j
    if s[j].isalpha():
        k = j
        while k < len(s) and s[k].isalpha():
            k += 1
        return s[j:k], k
    return s[j], j + 1


def _convert(s: str) -> str:
    # APS/Crossref sometimes emits whole ifmmode...else...fi alternations.
    s = _IFMMODE_RE.sub(lambda m: m.group(1), s)
    s = _DOLLAR_BLOCK_RE.sub(lambda m: "$" + m.group(1) + "$", s)
    out: list[str] = []
    i = 0
    n = len(s)
    while i < n:
        c = s[i]
        if c == "$":
            # find the next unescaped dollar; treat the inside as math
            j = i + 1
            while j < n:
                if s[j] == "$" and s[j - 1] != "\\":
                    break
                j += 1
            if j < n:
                out.append(_convert(s[i + 1:j]))
                i = j + 1
                continue
            out.append("$")
            i += 1
            continue
        if c == "\\":
            cmd, i = _read_command(s, i)
            if not cmd:
                continue
            if cmd in _SPACE_COMMANDS:
                out.append(_SPACE_COMMANDS[cmd])
                continue
            if cmd in ("\\", "newline", "cr"):
                out.append(" ")
                continue
            if cmd in _DROP:
                continue
            if cmd in _GREEK:
                out.append(_GREEK[cmd])
                continue
            if cmd in _SYMBOLS:
                out.append(_SYMBOLS[cmd])
                continue
            if cmd in ("frac", "dfrac", "tfrac"):
                a, i = _read_arg(s, i)
                b, i = _read_arg(s, i)
                out.append(_convert(a) + "/" + _convert(b))
                continue
            if cmd == "sqrt":
                opt = ""
                k = i
                while k < n and s[k].isspace():
                    k += 1
                if k < n and s[k] == "[":
                    end = s.find("]", k + 1)
                    if end != -1:
                        opt = s[k + 1:end]
                        i = end + 1
                a, i = _read_arg(s, i)
                prefix = "√[" + _convert(opt) + "]" if opt else "√"
                out.append(prefix + "(" + _convert(a) + ")")
                continue
            if cmd in _PLAIN_WRAPPERS:
                a, i = _read_arg(s, i)
                out.append(_convert(a))
                continue
            if cmd in _BOLD_WRAPPERS:
                a, i = _read_arg(s, i)
                out.append("<b>" + _convert(a) + "</b>")
                continue
            if cmd in _ITALIC_WRAPPERS:
                a, i = _read_arg(s, i)
                out.append("<i>" + _convert(a) + "</i>")
                continue
            if cmd == "mathbb":
                a, i = _read_arg(s, i)
                plain = a.strip()
                out.append(_BLACKBOARD.get(plain, _convert(a)))
                continue
            if cmd in _SUPERSCRIPT_WRAPPERS:
                a, i = _read_arg(s, i)
                out.append("<sup>" + _convert(a) + "</sup>")
                continue
            if cmd in _SUBSCRIPT_WRAPPERS:
                a, i = _read_arg(s, i)
                out.append("<sub>" + _convert(a) + "</sub>")
                continue
            if cmd in _SKIP_ONE_ARG:
                a, i = _read_arg(s, i)
                continue
            if cmd == "rule":
                _a, i = _read_arg(s, i)
                _b, i = _read_arg(s, i)
                continue
            if cmd in ("left", "right"):
                # Consume the delimiter token that follows; render it normally.
                while i < n and s[i].isspace():
                    i += 1
                if i < n:
                    if s[i] == ".":
                        i += 1
                    elif s[i] == "\\":
                        dcmd, j = _read_command(s, i)
                        if dcmd in _SYMBOLS:
                            out.append(_SYMBOLS[dcmd])
                        elif dcmd in ("{", "}", "|"):
                            out.append(dcmd)
                        elif len(dcmd) == 1:
                            out.append(_esc(dcmd))
                        i = j
                    else:
                        out.append(_esc(s[i]))
                        i += 1
                continue
            # Unknown command: drop the command name itself. Its arguments
            # will be handled by the normal loop (braces are unwrapped).
            continue
        if c in ("^", "_"):
            arg, i = _read_arg(s, i + 1)
            tag = "sup" if c == "^" else "sub"
            out.append(f"<{tag}>" + _convert(arg) + f"</{tag}>")
            continue
        if c == "{":
            arg, i = _read_group(s, i)
            out.append(_convert(arg))
            continue
        if c == "}":
            i += 1
            continue
        if c == "~":
            out.append(" ")
            i += 1
            continue
        out.append(_esc(c))
        i += 1
    return "".join(out)


def render_math_text(text: str) -> str:
    """Return safe rich-text HTML with common inline TeX rendered.

    The input is HTML-escaped.  Plain strings without TeX are returned nearly
    verbatim (only &, < and > are escaped).  Newlines become ``<br>`` so the
    result can go straight into a rich-text QLabel.
    """
    if not text:
        return ""
    # Plain prose fast path (most titles/abstracts have no TeX at all).
    if not has_latex(text):
        return _esc(text).replace("\n", "<br>")
    return _convert(text).replace("\n", "<br>")
