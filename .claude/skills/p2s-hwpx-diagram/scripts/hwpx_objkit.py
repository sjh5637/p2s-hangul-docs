"""한글(HWPX)에 '그림 + 글상자(떠 있는 개체) + 그룹' 도식을 넣는 도구 모음.
v115 이야기 길 지면에서 한글 열기·PDF·다시 열기·사용자 편집까지 통과한 방식만 담았다.
쓰는 법은 SKILL.md. 의존: lxml, Pillow(그림을 만들 때만). 단위: 길이는 mm 로 받고 내부에서 HWPUNIT(1mm=283.465)으로 바꾼다.

    kit = ObjKit(start_id=2090200000)
    iid = kit.add_image(png_bytes, 'PNG')                 # BinData 등록 예약(저장 때 함께 기록)
    objs = [kit.pic(iid, 170, 30, 0, 0, wrap='BEHIND_TEXT'),
            kit.textbox(5, 5, 60, 20, [kit.para(PR, [(CP, '글')])], name='설명')]
    grp = kit.group(objs, 170, 30, inline=True)           # 글자처럼 취급되는 그룹(자리 그림 불필요)
    p = kit.anchor_paragraph(grp, para_pr=60, char_pr=102)
    ...root.insert(pos, p)...
    kit.save(base_hwpx, out_hwpx, {'Contents/section5.xml': xml_bytes}, header=hdr_root)

    tbl = kit.make_table(문서의_틀_표, [8000, 20000], [['구분', '내용'], ['1', '글']])   # 틀 표 칸 모양 복제
    root.insert(pos, kit.anchor_paragraph(tbl, para_pr=틀_표_문단의_paraPrIDRef))
"""
import io, re, copy, zipfile, sys
from lxml import etree as E

HPNS = 'http://www.hancom.co.kr/hwpml/2011/paragraph'
HCNS = 'http://www.hancom.co.kr/hwpml/2011/core'
HHNS = 'http://www.hancom.co.kr/hwpml/2011/head'
HP, HC, HH = '{%s}' % HPNS, '{%s}' % HCNS, '{%s}' % HHNS
MM = 283.465
NSD = f'xmlns:hp="{HPNS}" xmlns:hc="{HCNS}"'
XMLHEAD = b'<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>'
T = lambda el: ''.join(el.itertext())


def mm(v):
    return int(round(v * MM))


_MATRIX = '<hp:renderingInfo><hc:transMatrix e1="1" e2="0" e3="{x}" e4="0" e5="1" e6="{y}"/><hc:scaMatrix e1="1" e2="0" e3="0" e4="0" e5="1" e6="0"/><hc:rotMatrix e1="1" e2="0" e3="0" e4="0" e5="1" e6="0"/></hp:renderingInfo>'


class ObjKit:
    def __init__(self, start_id=2090200000, first_image_no=None, manifest=None):
        self._uid = start_id; self._z = 0
        self.new_files = {}      # 'BinData/imageN.PNG' -> bytes
        self.manifest_add = []   # (id, href, media-type)
        self._img_no = first_image_no  # None 이면 save 때 content.hpf 에서 최대값+1부터 부여
        self._pending = []       # (placeholder id, key, bytes, ext)

    # ------------------------------------------------------------ 기본
    def nid(self):
        self._uid += 1; return str(self._uid)

    def z(self):
        self._z += 1; return str(self._z)

    def add_image(self, data, ext='PNG'):
        """그림 바이트를 예약하고 임시 id 를 돌려준다. save() 가 실제 imageN 번호로 바꾼다."""
        key = f'@IMG{len(self._pending)}@'
        self._pending.append((key, data, ext.upper())); return key

    # ------------------------------------------------------------ 개체
    def pic(self, iid, w_mm, h_mm, x_mm=0.0, y_mm=0.0, wrap='IN_FRONT_OF_TEXT', inline=False, name=''):
        """떠 있는(기본) 또는 글자처럼(inline=True) 놓는 그림. x,y 는 '문단 왼쪽 위' 기준 mm."""
        w, h = mm(w_mm), mm(h_mm)
        xml = (f'<hp:pic {NSD} id="{self.nid()}" zOrder="{self.z()}" numberingType="PICTURE" textWrap="{"TOP_AND_BOTTOM" if inline else wrap}" textFlow="BOTH_SIDES" lock="0" dropcapstyle="None" href="" groupLevel="0" instid="{self.nid()}" reverse="0">'
               f'<hp:offset x="0" y="0"/><hp:orgSz width="{w}" height="{h}"/><hp:curSz width="{w}" height="{h}"/><hp:flip horizontal="0" vertical="0"/>'
               f'<hp:rotationInfo angle="0" centerX="{w // 2}" centerY="{h // 2}" rotateimage="0"/>' + _MATRIX.format(x=0, y=0) +
               f'<hc:img binaryItemIDRef="{iid}" bright="0" contrast="0" effect="REAL_PIC" alpha="0"/>'
               f'<hp:imgRect><hc:pt0 x="0" y="0"/><hc:pt1 x="{w}" y="0"/><hc:pt2 x="{w}" y="{h}"/><hc:pt3 x="0" y="{h}"/></hp:imgRect>'
               f'<hp:imgClip left="0" right="{w}" top="0" bottom="{h}"/><hp:inMargin left="0" right="0" top="0" bottom="0"/><hp:imgDim dimwidth="{w}" dimheight="{h}"/><hp:effects/>'
               f'<hp:sz width="{w}" widthRelTo="ABSOLUTE" height="{h}" heightRelTo="ABSOLUTE" protect="0"/>' + self._pos(x_mm, y_mm, inline) +
               '<hp:outMargin left="0" right="0" top="0" bottom="0"/></hp:pic>')
        el = E.fromstring(xml)
        if name:
            sc = E.SubElement(el, HP + 'shapeComment'); sc.text = name
        return el

    def textbox(self, x_mm, y_mm, w_mm, h_mm, paras, name='', valign='TOP', margin_mm=0.6, inline=False):
        """글상자(테두리·채움 없음). 글이 칸보다 길어도 칸은 늘지 않으니 높이를 넉넉히."""
        w, h = mm(w_mm), mm(h_mm); mg = mm(margin_mm)
        xml = (f'<hp:rect {NSD} id="{self.nid()}" zOrder="{self.z()}" numberingType="NONE" textWrap="{"TOP_AND_BOTTOM" if inline else "IN_FRONT_OF_TEXT"}" textFlow="BOTH_SIDES" lock="0" dropcapstyle="None" href="" groupLevel="0" instid="{self.nid()}" ratio="0">'
               f'<hp:offset x="0" y="0"/><hp:orgSz width="{w}" height="{h}"/><hp:curSz width="{w}" height="{h}"/><hp:flip horizontal="0" vertical="0"/>'
               f'<hp:rotationInfo angle="0" centerX="{w // 2}" centerY="{h // 2}" rotateimage="1"/>' + _MATRIX.format(x=0, y=0) +
               '<hp:lineShape color="#000000" width="33" style="NONE" endCap="FLAT" headStyle="NORMAL" tailStyle="NORMAL" headfill="1" tailfill="1" headSz="MEDIUM_MEDIUM" tailSz="MEDIUM_MEDIUM" outlineStyle="NORMAL" alpha="0"/>'
               '<hp:shadow type="NONE" color="#B2B2B2" offsetX="0" offsetY="0" alpha="0"/>'
               f'<hp:drawText lastWidth="{w}" name="{name}" editable="0"><hp:subList id="" textDirection="HORIZONTAL" lineWrap="BREAK" vertAlign="{valign}" linkListIDRef="0" linkListNextIDRef="0" textWidth="0" textHeight="0" hasTextRef="0" hasNumRef="0"/>'
               f'<hp:textMargin left="{mg}" right="{mg}" top="{mg}" bottom="{mg}"/></hp:drawText>'
               f'<hc:pt0 x="0" y="0"/><hc:pt1 x="{w}" y="0"/><hc:pt2 x="{w}" y="{h}"/><hc:pt3 x="0" y="{h}"/>'
               f'<hp:sz width="{w}" widthRelTo="ABSOLUTE" height="{h}" heightRelTo="ABSOLUTE" protect="0"/>' + self._pos(x_mm, y_mm, inline) +
               '<hp:outMargin left="0" right="0" top="0" bottom="0"/></hp:rect>')
        rc = E.fromstring(xml)
        sl = rc.find(HP + 'drawText').find(HP + 'subList')
        for q in paras: sl.append(q)
        if not len(sl):  # 문단 없는 글상자는 한글이 열다 꺼진다(실사고). 빈 문단 하나를 둔다.
            sl.append(self.para(0, [(0, '')]))
        return rc

    def para(self, para_pr, runs):
        """문단. runs=[(charPrID, '글'), ...]. linesegarray 는 일부러 넣지 않는다(한글이 새로 계산)."""
        p = E.Element(HP + 'p', id='0', paraPrIDRef=str(para_pr), styleIDRef='0', pageBreak='0', columnBreak='0', merged='0')
        for cp, txt in runs:
            r = E.SubElement(p, HP + 'run'); r.set('charPrIDRef', str(cp)); t = E.SubElement(r, HP + 't'); t.text = txt
        return p

    def _pos(self, x_mm, y_mm, inline):
        return (f'<hp:pos treatAsChar="{1 if inline else 0}" affectLSpacing="0" flowWithText="{1 if inline else 0}" allowOverlap="{0 if inline else 1}" holdAnchorAndSO="0" '
                f'vertRelTo="PARA" horzRelTo="PARA" vertAlign="TOP" horzAlign="LEFT" vertOffset="{mm(y_mm)}" horzOffset="{mm(x_mm)}"/>')

    # ------------------------------------------------------------ 그룹
    @staticmethod
    def _to_child(el):
        pos = el.find(HP + 'pos'); x, y = int(pos.get('horzOffset')), int(pos.get('vertOffset'))
        for tag in ('sz', 'pos', 'outMargin', 'shapeComment'):
            for q in el.findall(HP + tag): el.remove(q)
        el.set('groupLevel', '1'); el.find(HP + 'offset').set('x', str(x)); el.find(HP + 'offset').set('y', str(y))
        tm = el.find(HP + 'renderingInfo').find(HC + 'transMatrix'); tm.set('e3', str(x)); tm.set('e6', str(y))
        cs = el.find(HP + 'curSz'); cs.set('width', '0'); cs.set('height', '0')
        return el

    def group(self, children, w_mm, h_mm, inline=True, x_mm=0.0, y_mm=0.0, name='그룹'):
        """개체 묶음. 자식은 앞에서부터 뒤→앞 쌓임 순서. 자식의 x,y(mm)는 그룹 왼쪽 위 기준이 된다.
        inline=True(권장): 글자처럼 취급 — 쪽 흐름·높이를 그룹이 스스로 차지해 '자리 그림'이 필요 없다(사용자가 손봐 안정 확인)."""
        gw, gh = mm(w_mm), mm(h_mm)
        g = E.fromstring(f'<hp:container {NSD} id="{self.nid()}" zOrder="{self.z()}" numberingType="PICTURE" textWrap="{"TOP_AND_BOTTOM" if inline else "IN_FRONT_OF_TEXT"}" textFlow="BOTH_SIDES" lock="0" dropcapstyle="None" href="" groupLevel="0" instid="{self.nid()}">'
                         f'<hp:offset x="0" y="0"/><hp:orgSz width="{gw}" height="{gh}"/><hp:curSz width="0" height="0"/><hp:flip horizontal="0" vertical="0"/>'
                         f'<hp:rotationInfo angle="0" centerX="{gw // 2}" centerY="{gh // 2}" rotateimage="0"/>' + _MATRIX.format(x=0, y=0) +
                         f'<hp:sz width="{gw}" widthRelTo="ABSOLUTE" height="{gh}" heightRelTo="ABSOLUTE" protect="0"/>' + self._pos(x_mm, y_mm, inline) +
                         f'<hp:outMargin left="0" right="0" top="0" bottom="0"/><hp:shapeComment>{name}</hp:shapeComment></hp:container>')
        mark = g.find(HP + 'sz')
        for c in children: mark.addprevious(self._to_child(c))
        return g

    @staticmethod
    def anchor_paragraph(obj, para_pr=60, char_pr=0):
        """개체(그룹 등)를 담는 문단. para_pr 은 문서에 있는 가운데 맞춤 문단모양(예: 60) 등."""
        p = E.Element(HP + 'p', id='0', paraPrIDRef=str(para_pr), styleIDRef='0', pageBreak='0', columnBreak='0', merged='0')
        r = E.SubElement(p, HP + 'run'); r.set('charPrIDRef', str(char_pr)); r.append(obj); E.SubElement(r, HP + 't')
        return p

    # ------------------------------------------------------------ 머리말(글자·문단 모양 복제)
    @staticmethod
    def clone_char(header_root, src_id, height=None, color=None):
        cps = header_root.find('.//' + HH + 'charProperties')
        new_id = str(max(int(c.get('id')) for c in cps) + 1)
        c = copy.deepcopy(next(c for c in cps if c.get('id') == str(src_id))); c.set('id', new_id)
        if height: c.set('height', str(height))
        if color: c.set('textColor', color)
        cps.append(c); cps.set('itemCnt', str(len(cps))); return new_id

    @staticmethod
    def clone_para(header_root, src_id, align=None):
        pps = header_root.find('.//' + HH + 'paraProperties')
        new_id = str(max(int(c.get('id')) for c in pps) + 1)
        p = copy.deepcopy(next(c for c in pps if c.get('id') == str(src_id))); p.set('id', new_id)
        if align: p.find(HH + 'align').set('horizontal', align)
        pps.append(p); pps.set('itemCnt', str(len(pps))); return new_id

    # ------------------------------------------------------------ 표(문서에 있는 표의 칸 모양을 복제해 새 표)
    @staticmethod
    def cell(tbl, r, c):
        """표에서 (줄, 열) 칸(hp:tc). 0부터 센다."""
        for tc in tbl.findall(HP + 'tr/' + HP + 'tc'):
            a = tc.find(HP + 'cellAddr')
            if a.get('rowAddr') == str(r) and a.get('colAddr') == str(c):
                return tc
        raise KeyError((r, c))

    def make_table(self, tmpl_tbl, widths, rows, spans=None, head_rows=1, left_cols=(),
                   head_cell=(0, 0), body_cell=(1, 1), head_char=None, body_char=None,
                   center_para=None, left_para=None, row_h=1500, split=False):
        """문서에 있는 표(tmpl_tbl)의 머리 칸·본문 칸을 복제해 새 표(hp:tbl)를 만든다.
        테두리·채움·칸 여백·글자 모양·문단 모양이 틀 칸과 같아져 문서 안 다른 표와 어울린다.
        2027 계획서에서 새 표 6개(실적·자원·차시·학년별 교육과정·윤리 등)를 만들고 한글 열기·사용자 편집까지 통과한 방식.

        widths  열 너비(HWPUNIT) 목록. 합이 표 너비가 된다(본문 폭을 넘지 않게).
        rows    줄마다 칸 글 목록. None 은 병합으로 가려진 자리. 글 안의 '\\n' 은 문단 나눔.
        spans   {(줄, 열): (rowSpan, colSpan)}
        head_rows  위에서 몇 줄을 머리줄로 할지(머리 칸 모양 + header 표시)
        left_cols  본문에서 왼쪽 맞춤할 열 번호(나머지는 가운데)
        head_char/body_char/center_para/left_para  글자·문단 모양 번호. 비우면 틀 칸 첫 문단에 실제로 쓰인 번호.
            한글이 저장할 때 모양 번호를 다시 매기므로 번호를 코드에 박지 말고, 크기·색을 바꿀 때는
            clone_char(header, 그 칸의 번호, height=…) 로 복제해 넘긴다.
            left_cols 를 쓰려면 clone_para(header, 가운데 맞춤 번호, align='LEFT') 로 만든 번호를 left_para 로 넘긴다(비우면 가운데 그대로).
        row_h   줄 높이(최솟값). 글이 길면 한글이 늘린다.
        split   False: 글자처럼 취급 + 나누지 않음(쪽 안에 들어가는 표).
                True:  쪽 경계에서 줄 단위로 나눔 + 머리줄 반복(쪽을 넘는 큰 표). 글자처럼 취급하면 나뉘지 않으므로 끈다.
        돌려준 표는 anchor_paragraph(표, para_pr=…) 로 문단에 담아 넣는다. 바뀐 문단의 linesegarray 는 넣지 않는다."""
        spans = spans or {}
        try:
            th = self.cell(tmpl_tbl, *head_cell)
            tb = self.cell(tmpl_tbl, *body_cell)
        except KeyError:
            th = self.cell(tmpl_tbl, *head_cell)
            tb = self.cell(tmpl_tbl, body_cell[0], 0)
        first_run = lambda tc: tc.find('.//' + HP + 'run')
        head_char = str(head_char or first_run(th).get('charPrIDRef'))
        body_char = str(body_char or first_run(tb).get('charPrIDRef'))
        center_para = str(center_para or th.find('.//' + HP + 'p').get('paraPrIDRef'))
        left_para = str(left_para or center_para)

        t = copy.deepcopy(tmpl_tbl)
        t.set('id', self.nid())
        for tr in t.findall(HP + 'tr'):
            t.remove(tr)
        for ri, row in enumerate(rows):
            if len(row) != len(widths):
                raise ValueError(f'{ri}번 줄 칸 수 {len(row)} ≠ 열 수 {len(widths)}')
            tr = E.SubElement(t, HP + 'tr')
            for ci, val in enumerate(row):
                if val is None:
                    continue
                is_head = ri < head_rows
                tc = copy.deepcopy(th if is_head else tb)
                rs, cs = spans.get((ri, ci), (1, 1))
                tc.find(HP + 'cellAddr').set('rowAddr', str(ri))
                tc.find(HP + 'cellAddr').set('colAddr', str(ci))
                tc.find(HP + 'cellSpan').set('rowSpan', str(rs))
                tc.find(HP + 'cellSpan').set('colSpan', str(cs))
                tc.find(HP + 'cellSz').set('width', str(sum(widths[ci:ci + cs])))
                tc.find(HP + 'cellSz').set('height', str(row_h * rs))
                tc.set('header', '1' if is_head else '0')
                sl = tc.find(HP + 'subList')
                sl.set('vertAlign', 'CENTER')
                tmpl_p = sl.findall(HP + 'p')[0]
                for q in sl.findall(HP + 'p'):
                    sl.remove(q)
                for line in str(val).split('\n'):
                    q = copy.deepcopy(tmpl_p)
                    for r in q.findall(HP + 'run')[1:]:
                        q.remove(r)
                    for l in q.findall(HP + 'linesegarray'):
                        q.remove(l)
                    r = q.find(HP + 'run')
                    for c in list(r):
                        r.remove(c)
                    E.SubElement(r, HP + 't').text = line
                    r.set('charPrIDRef', head_char if is_head else body_char)
                    q.set('paraPrIDRef', left_para if (ci in left_cols and not is_head) else center_para)
                    sl.append(q)
                tr.append(tc)
        t.set('rowCnt', str(len(rows)))
        t.set('colCnt', str(len(widths)))
        t.find(HP + 'sz').set('width', str(sum(widths)))
        t.find(HP + 'sz').set('height', str(row_h * len(rows)))
        if split:
            t.set('pageBreak', 'TABLE'); t.set('repeatHeader', '1')
            t.find(HP + 'pos').set('treatAsChar', '0')
        else:
            t.set('pageBreak', 'NONE')
            t.find(HP + 'pos').set('treatAsChar', '1')
        return t

    # ------------------------------------------------------------ 저장
    def save(self, base, out, replace, header=None, content_hpf_fix=True, write_raw=None):
        """base hwpx 를 복사해 out 으로 저장. replace={'Contents/sectionN.xml': bytes}. 새 그림은 BinData 에 추가하고 content.hpf 에 등록한다.
        그림 id 자리표시(@IMG0@ …)는 section 바이트 안에서 실제 imageN 으로 바꿔 준다.
        write_raw: 원본 zip 을 보존해 쓰는 함수 write_raw_preserving_zip(원본, 출력, {이름: 바이트}) (hwpx 스킬 scripts/edit_hwpx.py)."""
        with zipfile.ZipFile(base) as z:
            hpf = z.read('Contents/content.hpf').decode('utf-8')
        max_img = max((int(i) for i in re.findall(r'id="image(\d+)"', hpf)), default=0)
        mapping = {}
        for key, data, ext in self._pending:
            max_img += 1; iid = f'image{max_img}'; mapping[key] = iid
            href = f'BinData/{iid}.{ext}'; self.new_files[href] = data
            mt = 'image/png' if ext == 'PNG' else 'image/jpeg'
            hpf = hpf.replace('</opf:manifest>', f'<opf:item id="{iid}" href="{href}" media-type="{mt}" isEmbeded="1"/></opf:manifest>')
        reps = {}
        for name, b in replace.items():
            s = b.decode('utf-8')
            for k, v in mapping.items(): s = s.replace(f'binaryItemIDRef="{k}"', f'binaryItemIDRef="{v}"')
            reps[name] = s.encode('utf-8')
        reps['Contents/content.hpf'] = hpf.encode('utf-8')
        if header is not None: reps['Contents/header.xml'] = XMLHEAD + E.tostring(header, encoding='utf-8')
        (write_raw or write_preserving)(base, out, reps)
        with zipfile.ZipFile(out, 'a') as z:
            names = set(z.namelist())
            for n, b in self.new_files.items():
                if n in names:
                    raise ValueError(f'이미 있는 항목: {n}')
                zi = zipfile.ZipInfo(n, date_time=(2026, 1, 1, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_STORED
                zi.create_system = 11
                z.writestr(zi, b)
        return mapping


def write_preserving(base, out, reps):
    """원본 zip 의 항목 순서·압축 방식·항목 메타(create_system 등)를 그대로 두고 reps 의 항목만 바꿔 쓴다.
    reps 에만 있는 새 항목은 끝에 덧붙인다. mimetype 은 원본처럼 첫 항목·무압축으로 남는다."""
    with zipfile.ZipFile(base) as src, zipfile.ZipFile(out, 'w') as dst:
        done = set()
        for info in src.infolist():
            data = reps[info.filename] if info.filename in reps else src.read(info.filename)
            zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            zi.compress_type = info.compress_type
            zi.create_system = info.create_system
            zi.external_attr = info.external_attr
            dst.writestr(zi, data)
            done.add(info.filename)
        for name, data in reps.items():
            if name not in done:
                zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.create_system = 11
                dst.writestr(zi, data)
