# -*- coding: utf-8 -*-
"""群规文档导入：txt / md / docx / pdf / 纯文本。"""

from __future__ import annotations

from pathlib import Path

from astrbot.api import logger

from .paths import group_rules_text_path, rules_dir

SUPPORTED_SUFFIXES = {".txt", ".md", ".markdown", ".docx", ".pdf"}


def _read_txt(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8", "utf-8-sig", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _read_docx(path: Path) -> str:
    from docx import Document  # type: ignore

    doc = Document(str(path))
    parts: list[str] = []
    for p in doc.paragraphs:
        t = (p.text or "").strip()
        if t:
            parts.append(t)
    return "\n".join(parts)


def _read_pdf(path: Path) -> str:
    from pypdf import PdfReader  # type: ignore

    reader = PdfReader(str(path))
    parts: list[str] = []
    for page in reader.pages:
        t = (page.extract_text() or "").strip()
        if t:
            parts.append(t)
    return "\n\n".join(parts)


def extract_text_from_file(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError(f"不支持的文件类型: {suffix}，仅支持 txt/md/docx/pdf")
    if suffix in {".txt", ".md", ".markdown"}:
        return _read_txt(path).strip()
    if suffix == ".docx":
        return _read_docx(path).strip()
    if suffix == ".pdf":
        return _read_pdf(path).strip()
    raise ValueError(f"不支持的文件类型: {suffix}")


def save_rules_text(group_id: str, text: str) -> Path:
    text = (text or "").strip()
    if not text:
        raise ValueError("群规文本为空")
    out = group_rules_text_path(group_id)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(text.encode("utf-8"))
    # 同步一份 original.txt 便于对照
    (rules_dir(group_id) / "original.txt").write_bytes(text.encode("utf-8"))
    logger.info(f"[群聊审核] 群 {group_id} 群规文本已保存 -> {out}")
    return out


def import_rules_file(group_id: str, src: Path) -> Path:
    """导入群规文件，保存原文并写出统一 rules.txt。"""
    text = extract_text_from_file(src)
    if not text:
        raise ValueError("解析结果为空，请检查文档内容")

    dest_dir = rules_dir(group_id)
    original = dest_dir / f"original{src.suffix.lower()}"
    original.write_bytes(src.read_bytes())

    out = group_rules_text_path(group_id)
    out.write_bytes(text.encode("utf-8"))
    logger.info(f"[群聊审核] 群 {group_id} 群规已导入 -> {out}")
    return out


def load_group_rules_text(group_id: str) -> str:
    path = group_rules_text_path(group_id)
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")
