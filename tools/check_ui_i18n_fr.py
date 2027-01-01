"""Check that every backend interface text with an English version also has a French one.

Run with the project's Python from the repository root:

    python tools/check_ui_i18n_fr.py

Exits with status 1 and lists the Chinese source texts that have English but no French, the
French entries whose placeholders differ from the English text, and the Chinese texts of
trainer modules, adapters, protocols and services that error dialogs cannot translate whole: exception messages,
dialog titles (user_title, title=) and the scope, file, message and impact of detail rows
(dict(scope=…)). A fixed text needs an exact entry in English and in French, a text built with
an f-string needs a template (its fields numbered {0}, {1}… in order of appearance).
"""
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import war3_ui_i18n as i18n  # noqa: E402

PLACEHOLDER = re.compile(r"\{[^{}]*\}|%[sdf]")
CJK = re.compile("[一-鿿]")


def _template_key(node: ast.JoinedStr) -> str:
    """The template key of an f-string: its fixed text with each field replaced by {0}, {1}…"""

    parts, field = [], 0
    for value in node.values:
        if isinstance(value, ast.Constant):
            parts.append(value.value)
        else:
            parts.append("{%d}" % field)
            field += 1
    return "".join(parts)


DETAIL_KEYS = {"scope", "file", "message", "impact"}


def _dialog_values(node: ast.AST) -> list[ast.AST]:
    """Expressions shown as an error dialog title or detail row, or none for another node."""

    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "dict":
        names = {keyword.arg for keyword in node.keywords}
        if "scope" in names and names & {"file", "message"}:
            return [keyword.value for keyword in node.keywords if keyword.arg in DETAIL_KEYS]
    if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Attribute) and target.attr == "user_title" for target in node.targets):
        return [node.value]
    if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "report_operation_problem":
        return [keyword.value for keyword in node.keywords if keyword.arg == "title"]
    return []


def _dialog_literals(node: ast.AST) -> list[ast.AST]:
    """The literal texts a dialog value can show: constants and f-strings, in both branches of a test."""

    if isinstance(node, (ast.Constant, ast.JoinedStr)):
        return [node]
    if isinstance(node, ast.IfExp):
        return _dialog_literals(node.body) + _dialog_literals(node.orelse)
    if isinstance(node, ast.BoolOp):
        return [literal for value in node.values for literal in _dialog_literals(value)]
    if isinstance(node, ast.BinOp):
        return _dialog_literals(node.left) + _dialog_literals(node.right)
    return []


def raised_messages() -> tuple[dict[str, str], dict[str, str]]:
    """Chinese literals of exception messages and error dialog texts: fixed texts and f-string
    templates, with a location."""

    fixed, templates = {}, {}

    def visit(node: ast.AST, where: str) -> None:
        if isinstance(node, ast.JoinedStr):
            key = _template_key(node)
            if CJK.search(key):
                templates.setdefault(key, f"{where}:{node.lineno}")
            return
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and CJK.search(node.value):
            fixed.setdefault(node.value, f"{where}:{node.lineno}")
        for child in ast.iter_child_nodes(node):
            visit(child, where)

    files = sorted(ROOT.glob("war3_*.py"))
    for package in ("war3_adapter", "war3_maps", "war3_protocols", "war3_services"):
        files.extend(sorted((ROOT / package).rglob("*.py")))
    for path in files:
        if path.name.startswith("war3_ui_i18n"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        where = path.relative_to(ROOT).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, ast.Raise) and node.exc is not None:
                visit(node.exc, where)
            for value in _dialog_values(node):
                for literal in _dialog_literals(value):
                    visit(literal, where)
    return fixed, templates


def main() -> int:
    english = i18n._EN_TRANSLATIONS
    french = i18n._FR_TRANSLATIONS
    missing = [key for key in english if key not in french]
    extra = [key for key in french if key not in english]
    mismatched = [
        key for key in english
        if key in french and sorted(PLACEHOLDER.findall(english[key])) != sorted(PLACEHOLDER.findall(french[key]))
    ]
    en_templates, fr_templates = i18n._EN_ERROR_TEMPLATES, i18n._FR_ERROR_TEMPLATES
    mismatched += [
        key for key in en_templates
        if key in fr_templates and not (
            sorted(PLACEHOLDER.findall(key)) == sorted(PLACEHOLDER.findall(en_templates[key]))
            == sorted(PLACEHOLDER.findall(fr_templates[key])))
    ]
    extra += [key for key in fr_templates if key not in en_templates]
    fixed, templates = raised_messages()
    raised = [(f"Message without English ({where})", text) for text, where in fixed.items()
              if text not in english]
    raised += [(f"Message without French ({where})", text) for text, where in fixed.items()
               if text not in french]
    raised += [(f"F-string without English template ({where})", key) for key, where in templates.items()
               if key not in en_templates]
    raised += [(f"F-string without French template ({where})", key) for key, where in templates.items()
               if key not in fr_templates]
    for title, keys in (("Missing French", missing), ("French without English", extra),
                        ("Placeholders differ", mismatched)):
        for key in keys:
            print(f"{title}: {key!r}")
    for title, key in raised:
        print(f"{title}: {key!r}")
    if missing or extra or mismatched or raised:
        return 1
    print(f"backend French ok ({len(french)} texts, {len(i18n._FR_BY_ENGLISH)} English-keyed texts, "
          f"{len(fixed)} error texts, {len(templates)} error templates)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
