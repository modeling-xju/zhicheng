"""旧版 Word（.doc / Word 97-2003 二进制）纯标准库文本提取。

不依赖 Word / LibreOffice / 第三方包：读取 OLE 复合文档（CFB）→
``WordDocument`` 流 → FIB → 表流（``0Table``/``1Table``）中的 Piece Table
（CLX/Pcdt）→ 拼接 UTF-16LE / 压缩 CP1252 片段 → 清理控制符并还原表格行。

对外只暴露 :func:`is_ole`、:func:`extract_doc_text` 与 :class:`LegacyDocError`；
``app/intake.py`` 据此识别“扩展名为 .docx、实际内容为 .doc”的文件。
"""

from __future__ import annotations

import re
import struct

OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

_FREESECT = 0xFFFFFFFF
_ENDOFCHAIN = 0xFFFFFFFE
_FATSECT = 0xFFFFFFFD
_DIFSECT = 0xFFFFFFFC

# FIB 常量（MS-DOC）
_WIDENT = 0xA5EC
_NFIB_WORD97 = 0x00C1
_FC_CLX_INDEX = 33  # FibRgFcLcb97 中 fcClx 的序号


class LegacyDocError(Exception):
    """旧版 .doc 解析失败；``code`` 对齐 ``errors.ApiError`` 错误码。"""

    def __init__(self, message: str, *, code: str = "INTAKE_FAILED"):
        super().__init__(message)
        self.message = message
        self.code = code


def is_ole(raw: bytes | bytearray | memoryview) -> bool:
    """是否 OLE 复合文档（旧版 .doc/.xls/.ppt 共用此容器）。"""
    return bytes(raw[:8]) == OLE_MAGIC


def is_zip(raw: bytes | bytearray | memoryview) -> bool:
    """是否 ZIP（.docx 等 OOXML 容器）。"""
    return bytes(raw[:4]) in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")


def _u16(data: bytes, offset: int) -> int:
    if offset < 0 or offset + 2 > len(data):
        raise LegacyDocError("旧版 Word 文档结构不完整（越界读取）")
    return struct.unpack_from("<H", data, offset)[0]


def _u32(data: bytes, offset: int) -> int:
    if offset < 0 or offset + 4 > len(data):
        raise LegacyDocError("旧版 Word 文档结构不完整（越界读取）")
    return struct.unpack_from("<I", data, offset)[0]


class _Cfb:
    """最小 OLE 复合文档读取器：只读目录、FAT/miniFAT 与流内容。"""

    def __init__(self, raw: bytes):
        if not is_ole(raw):
            raise LegacyDocError("不是 OLE 复合文档")
        if len(raw) < 512:
            raise LegacyDocError("旧版 Word 文档结构不完整（文件头过短）")
        self.raw = raw
        self.sector_size = 1 << _u16(raw, 30)
        self.mini_sector_size = 1 << _u16(raw, 32)
        if not (64 <= self.sector_size <= 65536) or not (16 <= self.mini_sector_size <= 4096):
            raise LegacyDocError("旧版 Word 文档的扇区参数异常")
        self.cutoff = _u32(raw, 56)
        self.first_dir = _u32(raw, 48)
        self.first_minifat = _u32(raw, 60)
        self.num_minifat = _u32(raw, 64)
        self.first_difat = _u32(raw, 68)
        self.num_difat = _u32(raw, 72)
        self._fat: list[int] | None = None
        self._minifat: list[int] | None = None
        self._dir: list[dict] | None = None
        self._mini_stream: bytes | None = None

    def _sector(self, index: int) -> bytes:
        start = (index + 1) * self.sector_size
        end = start + self.sector_size
        if index < 0 or start >= len(self.raw):
            raise LegacyDocError("旧版 Word 文档结构不完整（扇区越界）")
        return self.raw[start:end].ljust(self.sector_size, b"\x00")

    def _chain(self, start: int, fat: list[int]) -> list[int]:
        chain: list[int] = []
        seen: set[int] = set()
        cur = start
        while cur not in (_ENDOFCHAIN, _FREESECT) and cur < len(fat):
            if cur in seen or cur >= 0xFFFFFFF0 or len(chain) > 200_000:
                break
            seen.add(cur)
            chain.append(cur)
            cur = fat[cur]
        return chain

    @property
    def fat(self) -> list[int]:
        if self._fat is None:
            difat = [_u32(self.raw, 76 + 4 * i) for i in range(109)]
            sec = self.first_difat
            for _ in range(min(self.num_difat, 1_000)):
                if sec >= 0xFFFFFFF0:
                    break
                data = self._sector(sec)
                count = self.sector_size // 4
                difat.extend(_u32(data, 4 * i) for i in range(count - 1))
                sec = _u32(data, 4 * (count - 1))
            fat_secs = [
                x for x in difat
                if x < 0xFFFFFFF0 and x not in (_FREESECT, _ENDOFCHAIN, _FATSECT, _DIFSECT)
            ]
            out: list[int] = []
            for index in fat_secs:
                data = self._sector(index)
                out.extend(_u32(data, 4 * i) for i in range(self.sector_size // 4))
            self._fat = out
        return self._fat

    @property
    def dir_entries(self) -> list[dict]:
        if self._dir is None:
            data = b"".join(self._sector(n) for n in self._chain(self.first_dir, self.fat))
            entries: list[dict] = []
            for offset in range(0, len(data) - 127, 128):
                entry = data[offset:offset + 128]
                name_len = _u16(entry, 64)
                if 2 <= name_len <= 64:
                    name = entry[:name_len - 2].decode("utf-16le", "replace")
                else:
                    name = ""
                entries.append(
                    {
                        "name": name,
                        "type": entry[66],
                        "start": _u32(entry, 116),
                        "size": struct.unpack_from("<Q", entry, 120)[0],
                    }
                )
            if not entries or entries[0]["type"] != 5:
                raise LegacyDocError("旧版 Word 文档目录异常（缺少根目录项）")
            self._dir = entries
        return self._dir

    @property
    def minifat(self) -> list[int]:
        if self._minifat is None:
            data = b"".join(self._sector(n) for n in self._chain(self.first_minifat, self.fat))
            self._minifat = [_u32(data, 4 * i) for i in range(len(data) // 4)]
        return self._minifat

    @property
    def mini_stream(self) -> bytes:
        if self._mini_stream is None:
            root = self.dir_entries[0]
            data = b"".join(self._sector(n) for n in self._chain(root["start"], self.fat))
            self._mini_stream = data[: root["size"]]
        return self._mini_stream

    def names(self) -> list[str]:
        return [e["name"] for e in self.dir_entries if e["type"] == 2]

    def stream(self, name: str) -> bytes:
        target = name.lower()
        for entry in self.dir_entries:
            if entry["type"] != 2 or entry["name"].lower() != target:
                continue
            size = entry["size"]
            if size == 0:
                return b""
            if size < self.cutoff:
                chain = self._chain(entry["start"], self.minifat)
                ms = self.mini_stream
                data = b"".join(
                    ms[n * self.mini_sector_size:(n + 1) * self.mini_sector_size] for n in chain
                )
            else:
                data = b"".join(self._sector(n) for n in self._chain(entry["start"], self.fat))
            return data[:size]
        raise KeyError(name)


def _linebreak(raw: str) -> str:
    return raw


def _table_rows(raw: str) -> list[str]:
    """把 Word 正文控制符还原成行文本；表格单元格以 `` | `` 连接。"""
    rows: list[str] = []
    cells: list[str] = []
    cur: list[str] = []

    def flush_cell() -> None:
        cells.append("".join(cur))
        cur.clear()

    def flush_row() -> None:
        if cur:
            flush_cell()
        if cells:
            rows.append(" | ".join(cells))
            cells.clear()

    field_stack: list[str] = []
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        code = ord(ch)
        # 域（HYPERLINK / REF / PAGE 等）：丢弃指令，仅保留显示结果
        if code == 0x13:
            field_stack.append("instr")
            i += 1
            continue
        if code == 0x14:
            if field_stack:
                field_stack[-1] = "result"
            i += 1
            continue
        if code == 0x15:
            if field_stack:
                field_stack.pop()
            i += 1
            continue
        if field_stack and field_stack[-1] == "instr":
            i += 1
            continue

        if code == 0x07:  # 单元格结束；连续两个 0x07 = 行结束
            flush_cell()
            if i + 1 < n and ord(raw[i + 1]) == 0x07:
                if cells:
                    rows.append(" | ".join(cells))
                    cells.clear()
                i += 2
            else:
                i += 1
            continue
        if code in (0x0A, 0x0D):  # 段落结束
            flush_row()
            i += 1
            continue
        if code == 0x0B:  # 手动换行
            cur.append(" ")
            i += 1
            continue
        if code == 0x0C:  # 分页/分节
            flush_row()
            i += 1
            continue
        if code == 0x09:  # 制表符
            cur.append(" ")
            i += 1
            continue
        if code in (0x1E,):  # 不间断连字符
            cur.append("-")
            i += 1
            continue
        if code in (0x1F, 0x08, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x0E, 0x00):
            i += 1
            continue
        if code < 0x20 and code != 0x0A:
            i += 1
            continue
        cur.append(ch)
        i += 1
    flush_row()
    return rows


def _clean_cell(text: str) -> str:
    return re.sub(r"[ \t\u00a0]+", " ", text).strip()


def _tidy_text(rows: list[str]) -> str:
    lines: list[str] = []
    for row in rows:
        if " | " in row:
            cells = [_clean_cell(c) for c in row.split(" | ")]
            cells = [c for c in cells if c]
            if not cells:
                continue
            line = " | ".join(cells)
        else:
            line = _clean_cell(row)
        if line:
            lines.append(line)
    # 合并连续空行 & 控制字符兜底
    text = "\n".join(lines)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip("\n")


def _read_piece_table(word_doc: bytes, table: bytes) -> str:
    flags = _u16(word_doc, 0x0A)
    if flags & 0x0100:
        raise LegacyDocError("旧版 Word 文档已加密，无法提取文本；请去除密码保护或另存为 .docx 后重试")
    # 通过 FIB 动态定位 fcClx（FibRgFcLcb97 第 33 对），避免硬编码版本差异
    pos = 0x20
    csw = _u16(word_doc, pos)
    pos += 2 + 2 * csw
    cslw = _u16(word_doc, pos)
    pos += 2 + 4 * cslw
    pos += 2  # cbRgFcLcb
    fc_clx_off = pos + _FC_CLX_INDEX * 8
    if fc_clx_off + 8 > len(word_doc):
        raise LegacyDocError("旧版 Word 文档结构异常（缺少片段表指针）")
    fc_clx = _u32(word_doc, fc_clx_off)
    lcb_clx = _u32(word_doc, fc_clx_off + 4)
    if lcb_clx <= 0 or fc_clx + lcb_clx > len(table):
        raise LegacyDocError("旧版 Word 文档结构异常（片段表不在表流范围内）")
    clx = table[fc_clx:fc_clx + lcb_clx]
    index = 0
    while index < len(clx) and clx[index] == 0x01:  # Prc（格式属性）跳过
        cb = _u16(clx, index + 1)
        index += 3 + cb
    if index + 5 > len(clx) or clx[index] != 0x02:
        raise LegacyDocError("旧版 Word 文档结构异常（缺少 Piece Table）")
    lcb = _u32(clx, index + 1)
    plc = clx[index + 5:index + 5 + lcb]
    if lcb < 16 or (lcb - 4) % 12 != 0:
        raise LegacyDocError("旧版 Word 文档结构异常（Piece Table 长度非法）")
    count = (lcb - 4) // 12
    cps = [_u32(plc, 4 * k) for k in range(count + 1)]
    pcd_off = 4 * (count + 1)
    pieces: list[str] = []
    for k in range(count):
        pcd = plc[pcd_off + 8 * k:pcd_off + 8 * k + 8]
        if len(pcd) < 8:
            raise LegacyDocError("旧版 Word 文档结构异常（片段描述不完整）")
        fc_raw = _u32(pcd, 2)
        compressed = bool(fc_raw & 0x40000000)
        fc = fc_raw & 0x3FFFFFFF
        chars = cps[k + 1] - cps[k]
        if chars < 0:
            raise LegacyDocError("旧版 Word 文档结构异常（字符位置倒序）")
        if compressed:
            fc //= 2
            chunk = word_doc[fc:fc + chars]
            pieces.append(chunk.decode("cp1252", "replace"))
        else:
            chunk = word_doc[fc:fc + chars * 2]
            if len(chunk) < chars * 2:
                raise LegacyDocError("旧版 Word 文档正文不完整（片段越界）")
            pieces.append(chunk.decode("utf-16le", "replace"))
    if not pieces:
        return ""
    return "".join(pieces)


def extract_doc_text(raw: bytes) -> tuple[str, list[str]]:
    """解析旧版 Word（.doc）字节，返回 ``(text, warnings)``；失败抛 :class:`LegacyDocError`。"""
    try:
        cfb = _Cfb(bytes(raw))
        streams = {name.lower(): name for name in cfb.names()}
        if "worddocument" not in streams:
            if "workbook" in streams or "book" in streams:
                raise LegacyDocError(
                    "文件是 OLE 复合文档，但内容为 Excel 工作簿而非 Word 文档；请另存为 .docx 或 .txt",
                    code="UNSUPPORTED_FORMAT",
                )
            if "powerpoint document" in streams:
                raise LegacyDocError(
                    "文件是 OLE 复合文档，但内容为 PowerPoint 演示文稿而非 Word 文档；请另存为 .docx 或 .txt",
                    code="UNSUPPORTED_FORMAT",
                )
            raise LegacyDocError(
                "文件是 OLE 复合文档，但不是 Word 97-2003 文档（缺少 WordDocument 流）；请另存为 .docx 或 .txt",
                code="UNSUPPORTED_FORMAT",
            )
        word_doc = cfb.stream(streams["worddocument"])
        if len(word_doc) < 0x200:
            raise LegacyDocError("旧版 Word 文档结构不完整（WordDocument 流过短）")
        ident = _u16(word_doc, 0)
        if ident != _WIDENT:
            raise LegacyDocError("不是有效的 Word 97-2003 文档（FIB 标识不匹配）")
        nfib = _u16(word_doc, 2)
        if nfib < _NFIB_WORD97:
            raise LegacyDocError(
                "暂不支持 Word 6.0/95 等过旧格式；请用 Word 另存为 .docx 或 .txt 后重试",
                code="UNSUPPORTED_FORMAT",
            )
        flags = _u16(word_doc, 0x0A)
        table_name = "1table" if (flags >> 9) & 1 else "0table"
        if table_name not in streams:
            alt = "0table" if table_name == "1table" else "1table"
            if alt in streams:
                table_name = alt
            else:
                raise LegacyDocError("旧版 Word 文档结构异常（缺少 0Table/1Table 表流）")
        table = cfb.stream(streams[table_name])
        raw_text = _read_piece_table(word_doc, table)
    except LegacyDocError:
        raise
    except Exception as exc:  # 结构性损坏兜底：不暴露底层异常细节
        raise LegacyDocError(f"无法解析旧版 Word 文档（{type(exc).__name__}）")

    warnings: list[str] = []
    rows = _table_rows(raw_text)
    text = _tidy_text(rows)
    if not text:
        warnings.append("文档未包含可提取的文本（可能为空文档或仅含图片）")
    return text, warnings


def extract(raw: bytes) -> tuple[str, list[str]]:
    """``extract_doc_text`` 的兼容别名。"""
    return extract_doc_text(raw)


__all__ = [
    "OLE_MAGIC",
    "LegacyDocError",
    "is_ole",
    "is_zip",
    "extract_doc_text",
    "extract",
]
