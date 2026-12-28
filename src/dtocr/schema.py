"""Public, JSON-safe output. Pixel coordinates refer to the rendered page."""

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory


def output_stem(source):
    stem = Path(source).stem
    return stem + ".output" if stem.casefold() == "manifest" else stem


@dataclass
class Block:
    id: int
    type: str
    label: str
    bbox: list[int]
    polygon_px: list[list[float]]
    reading_order: int | None
    content: str
    layout_score: float | None
    retries: list[str]


@dataclass
class Page:
    page_id: int
    width: int
    height: int
    markdown: str
    blocks: list[Block]


@dataclass
class Document:
    model: str
    source: str
    pages: list[Page]
    metadata: dict
    _overlays: list[bytes] = field(default_factory=list, repr=False)

    @property
    def markdown(self):
        return "\n\n".join(page.markdown for page in self.pages)

    @property
    def page_count(self):
        return len(self.pages)

    def to_dict(self):
        return dict(
            model=self.model,
            source=self.source,
            page_count=self.page_count,
            markdown=self.markdown,
            pages=[asdict(p) for p in self.pages],
            metadata=self.metadata,
        )

    def save(self, directory):
        """Write a complete document atomically to a new directory."""
        path = Path(directory)
        if path.exists():
            raise FileExistsError(f"Choose a new output directory: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent, prefix=".dtocr-") as tmp:
            folder = Path(tmp)
            (folder / "pages").mkdir()
            if self._overlays:
                (folder / "visualization").mkdir()
            for page in self.pages:
                name = f"page_{page.page_id:04d}"
                (folder / "pages" / f"{name}.md").write_text(page.markdown, encoding="utf-8")
                if self._overlays:
                    (folder / "visualization" / f"{name}.jpg").write_bytes(self._overlays[page.page_id - 1])
            stem = output_stem(self.source)
            (folder / f"{stem}.md").write_text(self.markdown, encoding="utf-8")
            (folder / f"{stem}.json").write_text(
                json.dumps(self.to_dict(), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
            )
            files = [p.relative_to(folder).as_posix() for p in sorted(folder.rglob("*")) if p.is_file()]
            (folder / "manifest.json").write_text(
                json.dumps({"key": self.metadata["key"], "files": files}, indent=2), encoding="utf-8"
            )
            folder.rename(path)
        return path
