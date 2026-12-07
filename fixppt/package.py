"""Read slide order and related parts from the OPC package, and write edited parts."""
from copy import copy
from dataclasses import dataclass
import os
from pathlib import Path
import posixpath
import shutil
from tempfile import NamedTemporaryFile
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

from lxml import etree

from .xmlutil import NS, parse_xml, q


CONTENT_TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
PPTX_MAIN = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
PACKAGE_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFICE_RELS = NS["r"]
MAX_XML = 64 * 1024**2
MAX_EXPANDED = 512 * 1024**2


@dataclass(frozen=True)
class Relationship:
    kind: str
    target: str


class PresentationPackage:
    def __init__(self, archive: ZipFile):
        self.archive = archive
        entries = archive.infolist()
        self.names = set(archive.namelist())
        if len(entries) > 10000 or sum(i.file_size for i in entries) > MAX_EXPANDED:
            raise ValueError("PPTX 압축 해제 크기 또는 파트 수가 허용 범위를 넘습니다.")
        if len(entries) != len(self.names) or any(i.flag_bits & 1 for i in entries):
            raise ValueError("중복 또는 암호화된 ZIP 항목이 있습니다.")
        self.changes: dict[str, bytes] = {}

    def xml(self, part):
        if part not in self.names or self.archive.getinfo(part).is_dir():
            raise ValueError(f"PPTX에서 XML 파트를 찾을 수 없습니다: {part}")
        if self.archive.getinfo(part).file_size > MAX_XML:
            raise ValueError(f"XML 파트가 64 MiB를 초과합니다: {part}")
        return parse_xml(self.changes.get(part) or self.archive.read(part), part)

    def update(self, part, root):
        self.changes[part] = etree.tostring(root.getroottree(), xml_declaration=True,
                                             encoding="UTF-8", standalone=True)

    def relationships(self, part):
        directory, name = posixpath.split(part)
        path = posixpath.join(directory, "_rels", name + ".rels")
        if path not in self.names:
            return {}
        root = self.xml(path)
        if root.tag != f"{{{PACKAGE_RELS}}}Relationships":
            raise ValueError(f"관계 파트 형식이 올바르지 않습니다: {path}")
        result = {}
        for rel in root.iterchildren(f"{{{PACKAGE_RELS}}}Relationship"):
            if rel.get("TargetMode") == "External":
                continue
            target = rel.get("Target", "")
            uri = urlsplit(target)
            if not target or uri.scheme or uri.netloc:
                continue
            resolved = posixpath.normpath(posixpath.join("/", directory, uri.path)).lstrip("/")
            if resolved not in self.names:
                resolved = unquote(resolved)
            ident = rel.get("Id")
            if ident in result:
                raise ValueError(f"관계 ID가 중복됩니다: {path} {ident}")
            result[ident] = Relationship(rel.get("Type", ""), resolved)
        return result

    def slide_paths(self):
        # Use the order on the slide sorter, independent of slide file numbering.
        main = [rel.target for rel in self.relationships("").values()
                if rel.kind == OFFICE_RELS + "/officeDocument"]
        if len(main) != 1 or "[Content_Types].xml" not in self.names:
            raise ValueError("표준 PowerPoint PPTX 프레젠테이션 패키지가 필요합니다.")
        types = self.xml("[Content_Types].xml")
        content_type = next((entry.get("ContentType") for entry in types.iterchildren(f"{{{CONTENT_TYPES}}}Override")
                             if unquote(entry.get("PartName", "")).lstrip("/") == unquote(main[0])), None)
        if content_type != PPTX_MAIN:
            raise ValueError("일반 PowerPoint 프레젠테이션(.pptx) 형식이 필요합니다.")
        presentation = self.xml(main[0])
        if presentation.tag != q("p:presentation"):
            raise ValueError("지원되는 PresentationML 프레젠테이션이 아닙니다.")
        rels = self.relationships(main[0])
        for slide in presentation.findall("p:sldIdLst/p:sldId", NS):
            rel = rels.get(slide.get(q("r:id")))
            if rel is None or rel.kind != OFFICE_RELS + "/slide":
                raise ValueError("프레젠테이션에 잘못된 슬라이드 관계가 있습니다.")
            yield rel.target

    def save(self, target: Path):
        target.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=target.parent, prefix=".fixppt-", delete=False) as temp:
            path = Path(temp.name)
        try:
            if self.changes:
                with ZipFile(path, "w") as out:
                    out.comment = self.archive.comment
                    for item in self.archive.infolist():
                        with out.open(copy(item), "w") as destination:
                            if item.filename in self.changes:
                                destination.write(self.changes[item.filename])
                            else:
                                with self.archive.open(item) as source:
                                    shutil.copyfileobj(source, destination)
            else:
                # Byte-identical result when every selected rule is already satisfied.
                with path.open("wb") as dest:
                    self.archive.fp.seek(0)
                    shutil.copyfileobj(self.archive.fp, dest)
            os.replace(path, target)
        finally:
            path.unlink(missing_ok=True)
