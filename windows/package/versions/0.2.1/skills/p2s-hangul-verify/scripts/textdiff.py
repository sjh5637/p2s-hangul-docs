"""두 HWPX 의 글(표 칸 포함)을 문단 단위로 비교한다(읽기만 한다).

usage: python -X utf8 textdiff.py <앞 판.hwpx> <뒤 판.hwpx>

쓰는 곳
- 사용자가 결과 파일을 직접 고쳐 저장했을 때(수정시각·SHA256 이 바뀜) 무엇을 고쳤는지 찾는다.
- 내가 고친 판에서 고치려던 곳 말고 바뀐 글이 없는지 확인한다.
표 칸 안 문단은 앞에 [칸] 을 붙인다. 글자 모양·칸 높이처럼 글이 아닌 변화는 잡지 않는다.
"""
import difflib
import re
import sys
import zipfile

from lxml import etree as E

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"


def lines(path):
    out = []
    with zipfile.ZipFile(path) as z:
        names = sorted((n for n in z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n)),
                       key=lambda n: int(re.search(r"\d+", n).group()))
        for name in names:
            sec = E.fromstring(z.read(name))
            for p in sec.iter(HP + "p"):
                s = "".join("".join(t.itertext()) for r in p.findall(HP + "run") for t in r.findall(HP + "t"))
                s = " ".join(s.split())
                if s:
                    inside = p.getparent().tag == HP + "subList"
                    out.append(("  [칸] " if inside else "") + s)
    return out


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    a, b = sys.argv[1], sys.argv[2]
    diff = list(difflib.unified_diff(lines(a), lines(b), fromfile=a, tofile=b, lineterm="", n=1))
    for line in diff:
        print(line)
    if not diff:
        print("글 차이 없음")
