"""hwpx_objkit 최소 예: 기준 문서 첫 구역 맨 끝에 [둥근 바탕 그림 + 글상자 2개]를 한 그룹(글자처럼 취급)으로 넣는다.

usage: python -X utf8 example_demo.py <기준.hwpx> <출력.hwpx>

- 바탕 그림은 Pillow 로 그린 투명 PNG(둥근 상자). 글은 그림에 굽지 않고 글상자로 올려 한글에서 바로 고칠 수 있게 한다.
- 기준 파일은 읽기만 한다. 출력은 새 파일이다.
- 만든 뒤에는 p2s-hangul-verify 순서(hwpx_doctor → hwp.py verify → render)로 확인한다.
"""
import io
import sys
import zipfile
from pathlib import Path

from lxml import etree as E
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hwpx_objkit import ObjKit, XMLHEAD  # noqa: E402

base, out = Path(sys.argv[1]), Path(sys.argv[2])
if base.resolve() == out.resolve():
    raise SystemExit("출력 파일은 기준 파일과 달라야 한다")


def rounded_box_png(w_px, h_px, fill=(223, 235, 242, 255), radius=40):
    """2배 크기로 그린 뒤 줄여 가장자리를 매끄럽게 한다."""
    big = Image.new("RGBA", (w_px * 2, h_px * 2), (0, 0, 0, 0))
    ImageDraw.Draw(big).rounded_rectangle([0, 0, w_px * 2 - 1, h_px * 2 - 1], radius * 2, fill=fill)
    buf = io.BytesIO()
    big.resize((w_px, h_px), Image.LANCZOS).save(buf, "PNG")
    return buf.getvalue()


kit = ObjKit(start_id=2090300000)
with zipfile.ZipFile(base) as z:
    section = E.fromstring(z.read("Contents/section0.xml"))
    header = E.fromstring(z.read("Contents/header.xml"))

cp_title = kit.clone_char(header, 0, height=1100)   # 11pt
cp_body = kit.clone_char(header, 0, height=900)     # 9pt (그림·표 안 글자는 8pt 이상)
pp_left = kit.clone_para(header, 0, align="LEFT")   # 좁은 칸은 왼쪽 맞춤(양쪽 맞춤은 글자가 벌어진다)

bg = kit.add_image(rounded_box_png(1700, 300), "PNG")   # 1700px = 170mm
objs = [
    kit.pic(bg, 170, 30, 0, 0, wrap="BEHIND_TEXT", name="바탕"),
    kit.textbox(6, 3, 158, 8, [kit.para(pp_left, [(cp_title, "예시 제목")])], name="제목"),
    kit.textbox(6, 12, 158, 15, [kit.para(pp_left, [(cp_body, "글상자 안의 글은 한글에서 바로 고칠 수 있다.")]),
                                 kit.para(pp_left, [(cp_body, "글상자 높이는 고정이니 줄 수에 한 줄 여유를 둔다.")])],
                name="본문"),
]
group = kit.group(objs, 170, 30, inline=True, name="예시 그룹")
section.append(kit.anchor_paragraph(group, para_pr=pp_left, char_pr=0))

mapping = kit.save(base, out, {"Contents/section0.xml": XMLHEAD + E.tostring(section, encoding="utf-8")},
                   header=header)
print("saved", out, mapping)
