"""Fase 13: los enlaces relativos y las imágenes de los .md del repo apuntan a archivos que existen.

Un README con enlaces rotos es lo primero que ve un reclutador. Los enlaces a internet no se
revisan aquí (necesitarían red); los relativos sí, contra el árbol del repo.
"""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
# [texto](destino) e ![alt](destino), y src="..." de <img>. El destino termina en espacio o ")".
MD_LINK = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
IMG_SRC = re.compile(r"<img[^>]+src=\"([^\"]+)\"", re.IGNORECASE)
CODE_BLOCK = re.compile(r"```.*?```", re.DOTALL)
INLINE_CODE = re.compile(r"`[^`\n]*`")
EXTERNAL = ("http://", "https://", "mailto:", "#")


def markdown_files() -> list[Path]:
    """Los .md que están en git (así no entran node_modules, .venv ni resultados locales)."""
    listed = subprocess.run(
        ["git", "ls-files", "*.md"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split()
    others = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard", "*.md"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    return sorted(ROOT / name for name in {*listed, *others} if (ROOT / name).exists())


def relative_targets(path: Path) -> list[str]:
    text = CODE_BLOCK.sub("", path.read_text(encoding="utf-8"))
    text = INLINE_CODE.sub("", text)
    targets = MD_LINK.findall(text) + IMG_SRC.findall(text)
    return [t for t in targets if not t.startswith(EXTERNAL)]


@pytest.mark.parametrize("path", markdown_files(), ids=lambda p: p.relative_to(ROOT).as_posix())
def test_relative_links_exist(path: Path):
    missing = []
    for target in relative_targets(path):
        clean = target.split("#", 1)[0].split("?", 1)[0]
        if not clean:
            continue
        base = ROOT if clean.startswith("/") else path.parent
        if not (base / clean.lstrip("/")).exists():
            missing.append(target)
    assert not missing, f"{path.relative_to(ROOT)}: enlaces rotos {missing}"
