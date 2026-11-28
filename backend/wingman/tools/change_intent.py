"""What does a change request ask for? Deterministic intent detection, file lookup and small edits (no AI).

The Change Studio and the chat both send free text. Before any agent runs, this module decides which workflow fits:

    requirement  new or changed behaviour (Analyst -> Architect -> code diff)
    design       structure: classes, components, layers, persistence (Architect -> code diff)
    edit         a direct, local source edit: a comment, a label, a message text, a rename in one file
    bug          something goes wrong (tests reproduce it, the Tester diagnoses it)
    tests        the test suite itself should get better (gap analysis, new tests)
    code         reconcile hand edits with the design

Text the developer wants *written* (quoted text, or what follows "saying", "that states", "containing", ...) is
separated from the instruction first, so "add a comment saying this is a test" is an edit, not a test request.

The guess comes with a confidence. A low-confidence guess is shown to the developer as a suggestion to confirm; it
is never acted on silently. Nothing here calls a model.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath

KINDS = ("requirement", "design", "edit", "bug", "tests", "code")

_EXT = r"py|html?|css|js|mjs|ts|tsx|jsx|md|txt|json|toml|ya?ml|cfg|ini|j2|jinja2?|sql|sh|xml|svg"
FILE_RE = re.compile(rf"(?<![\w/\\.-])((?:[\w-]+[/\\])*[\w-]+(?:\.[\w-]+)*\.(?:{_EXT}))(?![\w])", re.I)

# Text the developer wants written into a file: quoted, or introduced by a verb of saying.
QUOTED_RE = re.compile(r"\"([^\"]+)\"|“([^”]+)”|„([^“”]+)[“”]|‘([^’]+)’|(?<![\w])'([^']+)'(?![\w])")
PAYLOAD_RE = re.compile(
    r"\b(?:that|which)\s+(?:says|states|reads|explains)\b(?:\s+that)?|\bsaying\b(?:\s+that)?|\bstating\b(?:\s+that)?"
    r"|\bcontaining\b(?:\s+the\s+(?:text|words?))?|\bwith\s+the\s+(?:text|words?|message)\b|\bto\s+read\b"
    r"|\breading\b|\bto\s+say\b|\bthat\s+(?:it|this)\s+is\b",
    re.I)

EDIT_RE = re.compile(
    r"\b(comments?|docstrings?|typos?|spelling|rename|wording|reword|rephrase|label|caption|placeholder|tooltip"
    r"|heading|title text|button text|error message|message text|indent(?:ation)?|whitespace|line\s+\d+"
    r"|(?:first|second|third|fourth|fifth|last|top|bottom)\s+line|imports?)\b", re.I)
RECONCILE_RE = re.compile(r"\b(hand[- ]?edit(?:ed|s)?|edited (?:the )?code|my (?:code )?edits|reconcile|drift|out of sync"
                          r"|code and (?:the )?design differ)\b", re.I)
TESTS_RE = re.compile(
    r"\b(?:add|write|more|missing|improve|increase|extend|strengthen|generate|create)\b[\w\s,-]{0,40}\b(?:unit |integration |api )?tests?\b"
    r"|\btest(?:s|ing)? (?:coverage|gaps?|suite|quality)\b|\buntested\b|\bmutation\b|\bverification gaps?\b|\bcoverage\b"
    r"|\btests? (?:for|covering|that cover)\b", re.I)
BUG_RE = re.compile(
    r"\b(bug|crash(?:es|ed)?|exception|traceback|fails?|failing|broken|wrong|incorrect|doesn'?t work|does not work"
    r"|not working|regression|500 error|error when|throws)\b"
    r"|\bis (?:accepted|allowed|possible),? (?:although|but|even)\b|\b(?:must|should) (?:be rejected|not be (?:accepted|allowed|possible))\b",
    re.I)
# A rule the system must enforce: modal verbs, accept/reject, limits with numbers and units. When the request states
# such a rule, an "error message" in it is part of the behaviour ("reject ... with a clear error message"), not a text
# edit (observed: CH-2 of the Sports Booking Manager was suggested as an edit because of "error message").
BEHAVIOUR_RE = re.compile(
    r"\b(?:must(?:n'?t| not)?|should(?:n'?t| not)?|cannot|can ?not|can'?t|(?:not|no longer) be able to|be able to"
    r"|only (?:if|when|be|allow\w*)|reject(?:s|ed|ing)?|prevent(?:s|ed|ing)?|disallow\w*|forbid\w*|refuse[sd]?"
    r"|(?:is|are|be) (?:allowed|permitted|blocked)|(?:less|more|fewer|greater) than|at (?:least|most)|no (?:more|later|earlier) than"
    r"|within \d+|\d+\s*(?:minutes?|hours?|days?|weeks?|months?|years?|%|percent)|maximum|minimum|limit(?:s|ed)? (?:to|of)"
    r"|cut-?off|deadline|business rule|validat(?:e|es|ion) (?:that|whether|if))\b", re.I)
# Text operations that stay text operations whatever the surrounding words (the rule is then in the payload).
PURE_TEXT_RE = re.compile(r"^(?:comments?|docstrings?|typos?|spelling|rename|indent(?:ation)?|whitespace)$", re.I)

CATEGORIES = {
    "edit": "text-only edit", "requirement": "feature / requirement change", "design": "architecture change",
    "bug": "bug fix", "tests": "test improvement", "code": "code/design reconciliation",
}
DOC_RE = re.compile(r"\b(docstrings?|readme|documentation|docs?)\b|\.md\b", re.I)
REFACTOR_RE = re.compile(r"\b(refactor\w*|restructur\w*|extract (?:a |the )?(?:method|class|function)|clean ?up|simplif\w*)\b", re.I)

DESIGN_RE = re.compile(
    r"\b(architecture|architect|class(?:es)?|interface|adapter|component|layer(?:s|ed)?|refactor|pattern|repository"
    r"|uml|design|sqlite|database|persistence|dependency injection|microservice|module structure)\b", re.I)

# Sentences that keep something as it is ("Keep the existing architecture", "Preserve existing gameplay") or describe
# Wingman's own process ("Analyze the impact on requirements, UML design, code, and tests", "ensure that requirements,
# UML, code and tests remain consistent") say nothing about WHAT changes. Their structure words must not turn a feature
# request into a design change (observed: the Tic-Tac-Toe move counter was classified as an architecture change
# because of "Keep the existing architecture", so no requirement and no test was written for it).
PRESERVE_RE = re.compile(
    r"\b(?:keep|preserve|maintain|retain|respect|follow)\s+(?:all\s+|the\s+)?(?:existing|current|original|same|other|rest)\b[^.;:!?\n]*"
    r"|\b(?:keep|leave)\b[^.;:!?\n]*\b(?:unchanged|intact|as (?:it|they) (?:is|are))\b[^.;:!?\n]*"
    r"|\b(?:do not|don'?t|never)\s+(?:change|touch|break|alter|modify)\b[^.;:!?\n]*"
    r"|\bwithout (?:changing|touching|breaking|altering|modifying)\b[^.;:!?\n]*", re.I)
PROCESS_RE = re.compile(
    r"\b(?:analy[sz]e|check|assess|review|evaluate|consider|determine|identify|update|ensure|make sure|verify|confirm)\b"
    r"[^.;:!?\n]*\b(?:impact|affected|artifacts?|artefacts?|consistent|consistency|in sync|traceab\w*|still works?)\b[^.;:!?\n]*",
    re.I)
# A request that adds or changes something the user can do or see (a feature), as opposed to a structural change.
FEATURE_RE = re.compile(
    r"\b(?:add|adds|adding|introduce|display|displays|show|shows|showing|support|track|count|enable|allow|let (?:the )?users?"
    r"|users? (?:can|should be able to)|new (?:feature|field|option|button|page|screen|view))\b", re.I)


def subject_text(instruction: str) -> str:
    """The instruction without clauses that keep things unchanged or describe the workflow: what actually changes."""
    return re.sub(r"\s+", " ", PROCESS_RE.sub(" ", PRESERVE_RE.sub(" ", instruction))).strip()


@dataclass
class Intent:
    kind: str
    confidence: str                      # high | medium | low
    reason: str
    files: list[str] = field(default_factory=list)   # file names as the developer wrote them
    payload: str = ""                    # text the developer wants written, if any
    category: str = ""                   # finer label: text-only / documentation / refactor / bug fix / ...

    def as_dict(self) -> dict:
        return {"kind": self.kind, "confidence": self.confidence, "reason": self.reason, "files": self.files,
                "payload": self.payload, "category": self.category or CATEGORIES.get(self.kind, self.kind)}


def split_payload(text: str) -> tuple[str, str]:
    """(instruction, payload): quoted text and what follows a verb of saying are content, not instructions."""
    payload = ""
    quoted = QUOTED_RE.search(text)
    if quoted:
        payload = next(g for g in quoted.groups() if g)
    instruction = QUOTED_RE.sub(" ", text)
    marker = PAYLOAD_RE.search(instruction)
    if marker:
        tail = instruction[marker.end():].strip(" :,.")
        if not payload and tail:
            payload = tail
        instruction = instruction[:marker.start()]
    return re.sub(r"\s+", " ", instruction).strip(), payload.strip().rstrip(".")


def mentioned_files(text: str) -> list[str]:
    found = []
    for m in FILE_RE.finditer(text):
        name = m.group(1).replace("\\", "/")
        if name.lower() not in {f.lower() for f in found}:
            found.append(name)
    return found


def classify(text: str) -> Intent:
    """The most likely workflow for a request, with the words that led to it (and a finer category)."""
    intent = _classify(text)
    instruction, _ = split_payload(text)
    if intent.kind == "edit" and DOC_RE.search(instruction + " " + " ".join(intent.files)):
        intent.category = "documentation change"
    elif intent.kind == "design" and REFACTOR_RE.search(instruction):
        intent.category = "code refactor"
    else:
        intent.category = CATEGORIES.get(intent.kind, intent.kind)
    return intent


def _classify(text: str) -> Intent:
    instruction, payload = split_payload(text)
    files = mentioned_files(instruction) or mentioned_files(text)

    def because(kind: str, confidence: str, why: str, match: re.Match | None = None) -> Intent:
        quote = f" (“{match.group(0).strip()}”)" if match else ""
        return Intent(kind, confidence, why + quote, files, payload)

    if not instruction and not text.strip():
        return Intent("requirement", "low", "Describe the change; Wingman suggests the right workflow.")
    if m := RECONCILE_RE.search(instruction):
        return because("code", "high", "mentions hand edits or differences between code and design", m)
    edit = EDIT_RE.search(instruction)
    bug = BUG_RE.search(instruction)
    # "comment", "typo", "rename", "label", ... name a text edit even next to bug words ("fix the wrong error message");
    # a position alone ("line 42", "imports") only does when nothing goes wrong ("it crashes on line 42" is a bug).
    weak = bool(edit) and re.fullmatch(r"line\s+\d+|\w+\s+line|imports?", edit.group(0).lower()) is not None
    rule = BEHAVIOUR_RE.search(instruction)
    if edit and rule and not PURE_TEXT_RE.match(edit.group(0)) and not bug:
        # "reject such cancellations with a clear error message": the message belongs to a rule -> behaviour change
        return because("requirement", "high", "states a rule the system must enforce; the "
                       f"“{edit.group(0).strip()}” is part of that behaviour, not a text edit", rule)
    if edit and not (weak and bug):
        return because("edit", "high" if files or payload else "medium",
                       "is a local edit of source text, not a change of behaviour or structure", edit)
    if files and not bug and not rule:
        return because("edit", "medium", f"names a file ({files[0]}) to change directly")
    subject = subject_text(instruction)
    if m := TESTS_RE.search(subject):
        return because("tests", "high", "asks for better tests or coverage", m)
    if bug:
        return because("bug", "high" if not files else "medium", "describes something that goes wrong", bug)
    feature = FEATURE_RE.search(subject)
    if m := DESIGN_RE.search(subject):
        return because("design", "medium", "is about the structure of the software", m)
    if feature and DESIGN_RE.search(instruction):
        return because("requirement", "medium", "adds or changes behaviour the user can use or see; its structure words "
                       "only say what to keep or how to proceed", feature)
    return Intent("requirement", "low", "New or changed behaviour: the requirements change first, then design and code "
                  "follow. Pick another kind if this is not what you mean.", files, payload)


# ------------------------------------------------------------------ files

@dataclass
class FileMatch:
    resolved: list[str] = field(default_factory=list)        # project paths, one per mentioned name
    missing: list[str] = field(default_factory=list)         # names that match no file
    ambiguous: dict[str, list[str]] = field(default_factory=dict)  # name -> candidate paths
    similar: list[str] = field(default_factory=list)         # existing files that look like the missing ones


def resolve_files(names: list[str], files: list[str]) -> FileMatch:
    """Map the names the developer wrote to files of the generated application. Never invents a path."""
    result = FileMatch()
    lower = {f.lower(): f for f in files}
    for name in names:
        n = name.lower().lstrip("./")
        if n in lower:
            result.resolved.append(lower[n])
            continue
        by_suffix = [f for f in files if f.lower().endswith("/" + n)]
        if len(by_suffix) == 1:
            result.resolved.append(by_suffix[0])
            continue
        if len(by_suffix) > 1:
            result.ambiguous[name] = by_suffix
            continue
        result.missing.append(name)
        base = PurePosixPath(n).name
        stems = {PurePosixPath(f).name.lower(): f for f in files}
        close = difflib.get_close_matches(base, list(stems), n=5, cutoff=0.5)
        same_ext = [f for f in files if f.lower().endswith(PurePosixPath(base).suffix)] if PurePosixPath(base).suffix else []
        for f in [stems[c] for c in close] + same_ext:
            if f not in result.similar:
                result.similar.append(f)
    result.similar = result.similar[:8]
    return result


# ------------------------------------------------------------------ deterministic edits

_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
             "ninth": 9, "tenth": 10}


@dataclass
class Edit:
    content: str
    description: str


def _position(instruction: str) -> tuple[str, int]:
    """("top" | "bottom" | "line", n) from the instruction. Tolerates small typos in ordinals ("secind line")."""
    text = instruction.lower()
    if m := re.search(r"\bline\s+(\d+)\b", text):
        return "line", int(m.group(1))
    if m := re.search(r"\b(\w+)\s+line\b", text):
        word = m.group(1)
        if word == "last":
            return "bottom", 0
        if word in ("top", "first"):
            return "top", 1
        close = difflib.get_close_matches(word, list(_ORDINALS), n=1, cutoff=0.8)
        if close:
            n = _ORDINALS[close[0]]
            return ("top", 1) if n == 1 else ("line", n)
    if re.search(r"\b(bottom|end of (?:the )?file|at the end)\b", text):
        return "bottom", 0
    return "top", 1


def comment_line(path: str, content: str, text: str) -> str | None:
    """One comment in the syntax of the file type. Jinja templates get a template comment ({# #}): it is not sent to
    the browser and, unlike an HTML comment, may stand before {% extends %}."""
    ext = PurePosixPath(path).suffix.lower()
    text = text.replace("\n", " ").strip()
    if ext in (".py", ".sh", ".toml", ".yml", ".yaml", ".cfg", ".ini", ".txt"):
        return f"# {text}"
    if ext in (".html", ".htm", ".j2", ".jinja", ".jinja2"):
        if "{%" in content or "{{" in content or ext != ".html" and ext != ".htm":
            return "{# " + text.replace("#}", "# }") + " #}"
        return "<!-- " + text.replace("--", "- -") + " -->"
    if ext in (".md", ".xml", ".svg"):
        return "<!-- " + text.replace("--", "- -") + " -->"
    if ext == ".css":
        return "/* " + text.replace("*/", "* /") + " */"
    if ext in (".js", ".mjs", ".ts", ".tsx", ".jsx"):
        return f"// {text}"
    if ext == ".sql":
        return f"-- {text}"
    return None  # e.g. JSON has no comments


def deterministic_edit(request: str, path: str, content: str) -> Edit | None:
    """Small edits that need no model: adding a comment with given text at a stated position. None = not handled."""
    instruction, payload = split_payload(request)
    if not re.search(r"\b(add|insert|put|write|place)\b", instruction, re.I) or not re.search(r"\bcomments?\b", instruction, re.I):
        return None
    if not payload:
        return None
    line = comment_line(path, content, payload)
    if line is None:
        return None
    where, n = _position(instruction)
    lines = content.splitlines(keepends=True)
    newline = "\r\n" if "\r\n" in content else "\n"
    if where == "bottom":
        prefix = "" if not lines or lines[-1].endswith(("\n", "\r")) else newline
        return Edit(content + prefix + line + newline, f"Adds the comment {line!r} at the end of {path}.")
    index = 0 if where == "top" else min(max(n - 1, 0), len(lines))
    if where == "top" and lines and lines[0].startswith("#!") and path.endswith((".py", ".sh")):
        index = 1  # keep the shebang first
    indent = ""
    if index < len(lines) and path.endswith(".py"):
        indent = re.match(r"[ \t]*", lines[index]).group(0)
    lines.insert(index, indent + line + newline)
    spot = "at the top of" if index == 0 else f"as line {index + 1} of"
    return Edit("".join(lines), f"Adds the comment {line!r} {spot} {path}.")
