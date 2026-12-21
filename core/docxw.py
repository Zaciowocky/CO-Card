"""最小的 .docx 生成器（不依赖 python-docx）：标题、段落、等宽代码块、表格、列表。

    d = Doc(); d.h1("标题"); d.p("正文", ("加粗", "b"), ("code", "mono")); d.code("line1\\nline2"); d.table([[...], ...])
    data = d.save_bytes()
"""
import io
import zipfile
from xml.sax.saxutils import escape

FONT = '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="宋体" w:cs="Times New Roman"/>'
MONO = '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:eastAsia="宋体" w:cs="Consolas"/>'


def _run(text, style=""):
    props = [MONO if "mono" in style else FONT]
    if "b" in style.split():
        props.append("<w:b/>")
    if "i" in style.split():
        props.append("<w:i/>")
    if "gray" in style:
        props.append('<w:color w:val="666666"/>')
    if "small" in style:
        props.append('<w:sz w:val="19"/>')
    if "mono" in style:
        props.append('<w:sz w:val="19"/>')
    parts = []
    for i, line in enumerate(str(text).split("\n")):
        if i:
            parts.append("<w:br/>")
        parts.append(f'<w:t xml:space="preserve">{escape(line)}</w:t>')
    return f'<w:r><w:rPr>{"".join(props)}</w:rPr>{"".join(parts)}</w:r>'


class Doc:
    def __init__(self):
        self.body = []

    def _para(self, runs, style=None, spacing_after=120, keep=False, shade=None, indent=None):
        ppr = []
        if style:
            ppr.append(f'<w:pStyle w:val="{style}"/>')
        if keep:
            ppr.append("<w:keepNext/>")
        if shade:
            ppr.append(f'<w:shd w:val="clear" w:color="auto" w:fill="{shade}"/>')
        if indent:
            ppr.append(f'<w:ind w:left="{indent}"/>')
        ppr.append(f'<w:spacing w:after="{spacing_after}" w:line="300" w:lineRule="auto"/>')
        self.body.append(f'<w:p><w:pPr>{"".join(ppr)}</w:pPr>{"".join(runs)}</w:p>')

    def h1(self, text):
        self._para([_run(text, "b")], style="Heading1", keep=True)

    def h2(self, text):
        self._para([_run(text, "b")], style="Heading2", keep=True)

    def p(self, *parts, gray=False):
        runs = []
        for part in parts:
            if isinstance(part, tuple):
                runs.append(_run(part[0], part[1] + (" gray" if gray else "")))
            else:
                runs.append(_run(part, "gray" if gray else ""))
        self._para(runs)

    def bullet(self, *parts):
        runs = [_run("• ")]
        for part in parts:
            runs.append(_run(part[0], part[1]) if isinstance(part, tuple) else _run(part))
        self._para(runs, indent=360, spacing_after=60)

    def code(self, text):
        self._para([_run(text, "mono")], shade="F2F2F2", spacing_after=160)

    def table(self, rows, mono_cols=(), header=True):
        cells_xml = []
        for r, row in enumerate(rows):
            tcs = []
            for c, cell in enumerate(row):
                style = ("mono" if c in mono_cols or (header and r == 1 and mono_cols == "all") else "")
                if header and r == 0:
                    style += " gray small"
                shade = '<w:shd w:val="clear" w:color="auto" w:fill="F2F2F2"/>' if header and r == 0 else ""
                tcs.append(f'<w:tc><w:tcPr>{shade}<w:vAlign w:val="center"/></w:tcPr>'
                           f'<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:after="40"/></w:pPr>{_run(cell, style)}</w:p></w:tc>')
            cells_xml.append(f'<w:tr>{"".join(tcs)}</w:tr>')
        border = "".join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="999999"/>'
                         for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
        self.body.append(f'<w:tbl><w:tblPr><w:tblBorders>{border}</w:tblBorders><w:tblLayout w:type="autofit"/></w:tblPr>'
                         f'{"".join(cells_xml)}</w:tbl>')
        self._para([], spacing_after=60)

    def page_break(self):
        self.body.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')

    def save_bytes(self):
        doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
               'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
               f'<w:body>{"".join(self.body)}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
               '<w:pgMar w:top="1300" w:right="1200" w:bottom="1300" w:left="1200" w:header="851" w:footer="992" w:gutter="0"/>'
               '</w:sectPr></w:body></w:document>')
        styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                  '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                  f'<w:docDefaults><w:rPrDefault><w:rPr>{FONT}<w:sz w:val="21"/><w:szCs w:val="21"/><w:lang w:val="en-US" w:eastAsia="zh-CN"/></w:rPr></w:rPrDefault>'
                  '<w:pPrDefault><w:pPr><w:spacing w:after="120"/></w:pPr></w:pPrDefault></w:docDefaults>'
                  '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
                  '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/>'
                  '<w:pPr><w:keepNext/><w:spacing w:before="360" w:after="200"/><w:outlineLvl w:val="0"/></w:pPr>'
                  '<w:rPr><w:b/><w:sz w:val="32"/></w:rPr></w:style>'
                  '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/>'
                  '<w:pPr><w:keepNext/><w:spacing w:before="240" w:after="100"/><w:outlineLvl w:val="1"/></w:pPr>'
                  '<w:rPr><w:b/><w:sz w:val="24"/></w:rPr></w:style></w:styles>')
        ctypes = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                  '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                  '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                  '<Default Extension="xml" ContentType="application/xml"/>'
                  '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                  '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
                  '</Types>')
        rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                '</Relationships>')
        doc_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                    '</Relationships>')
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", ctypes)
            z.writestr("_rels/.rels", rels)
            z.writestr("word/document.xml", doc)
            z.writestr("word/styles.xml", styles)
            z.writestr("word/_rels/document.xml.rels", doc_rels)
        return buf.getvalue()
