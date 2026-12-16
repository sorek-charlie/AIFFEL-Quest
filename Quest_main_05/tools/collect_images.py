"""이미지 DB 수집기 — Openverse(크리에이티브 커먼즈 검색)에서 상업 이용 가능한 이미지만 모아 주제별 폴더로 저장한다.

라이선스: CC0, Public Domain Mark, CC BY 만 수집 (CC BY 는 출처 표기 필요 → index.json / CREDITS.md 에 기록).
실행:  python tools/collect_images.py            (기본 25폴더 × 40장 = 1000장)
       python tools/collect_images.py --per 20   (폴더당 장수 변경)
이미 받은 이미지는 건너뛰므로 여러 번 실행해도 된다.
"""
import argparse, io, json, os, sys, time, hashlib, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(ROOT, 'imagedb')
INDEX = os.path.join(DB, 'index.json')
UA = 'RainStudioLocal/1.0 (personal local image index)'
API = 'https://api.openverse.org/v1/images/'
LICENSES = 'cc0,pdm,by'

# 폴더(한글) : (영문 검색어들, 태그)
CATEGORIES = [
    ('서버·데이터센터', ['server rack', 'data center'], ['서버', '데이터센터', 'mcp', '클라우드', '인프라']),
    ('컴퓨터·노트북', ['laptop computer', 'desktop computer'], ['컴퓨터', '노트북', '맥북', 'pc', '화면']),
    ('코드·프로그래밍', ['programming code screen', 'source code'], ['코드', '프로그래밍', '개발', '터미널', '스크립트']),
    ('로봇·AI', ['robot', 'artificial intelligence'], ['ai', '에이전트', '로봇', '자동화', '인공지능', '클로드']),
    ('회의·팀워크', ['business meeting', 'teamwork office'], ['회의', '팀', '협업', '회의록', '직원']),
    ('사무실·책상', ['office desk', 'workspace'], ['사무실', '책상', '업무', '출근', '작업']),
    ('문서·서류', ['documents paper', 'paperwork'], ['문서', '서류', '보고서', '원고', '기획서']),
    ('메일·편지', ['envelope mail', 'letters post'], ['메일', '이메일', '편지', '받은편지함']),
    ('일정·캘린더', ['calendar', 'planner notebook'], ['일정', '캘린더', '예약', '스케줄', '매일']),
    ('시계·시간', ['clock', 'hourglass'], ['시간', '시계', '아침', '마감', '속도']),
    ('차트·데이터', ['chart graph', 'statistics data'], ['차트', '데이터', '매출', '통계', '숫자', '분석']),
    ('돈·비용', ['coins money', 'banknotes'], ['돈', '비용', '요금', '가격', '마진', '토큰']),
    ('쇼핑·상품', ['retail store shelves', 'shopping products'], ['쇼핑', '상품', '소싱', '쿠팡', '마트', '판매']),
    ('창고·물류', ['warehouse', 'logistics boxes'], ['창고', '물류', '배송', '재고', '박스']),
    ('공장·제조', ['factory', 'manufacturing machine'], ['공장', '제조', '생산', '장비', '양산']),
    ('반도체·칩', ['semiconductor wafer', 'microchip circuit board'], ['반도체', '칩', '웨이퍼', 'hbm', '회로']),
    ('네트워크·케이블', ['network cables', 'fiber optic'], ['네트워크', '연결', '케이블', '인터넷', 'api']),
    ('스마트폰·앱', ['smartphone', 'mobile app phone'], ['스마트폰', '앱', '모바일', '알림', '쇼츠']),
    ('카메라·영상', ['video camera', 'film production'], ['영상', '카메라', '촬영', '유튜브', '모션', '편집']),
    ('책·학습', ['books library', 'study notebook'], ['책', '학습', '강의', '교재', '공부', '매뉴얼']),
    ('아이디어·전구', ['light bulb', 'idea lightbulb'], ['아이디어', '기획', '전구', '영감', '의도']),
    ('도구·공구', ['tools workshop', 'toolbox'], ['도구', '공구', '스킬', '설정', '세팅']),
    ('보안·자물쇠', ['padlock', 'security lock'], ['보안', '자물쇠', '권한', '검증', '안전']),
    ('검색·돋보기', ['magnifying glass', 'binoculars'], ['검색', '찾기', '리서치', '조사', '돋보기']),
    ('퍼즐·연결', ['puzzle pieces', 'chain links'], ['퍼즐', '구조', '연결', '조합', '부품']),
    ('비·비오는날', ['rain drops', 'rainy day'], ['비', '빗방울', '비오는', '내리는', '흐린', '회색', '구름']),
    ('햇살·구름', ['sunbeams through clouds', 'sun rays clouds'], ['햇살', '햇빛', '갈라지', '하늘', '구름', '빛']),
    ('풀잎·이슬', ['dew drops grass', 'water droplets leaf'], ['이슬', '풀잎', '물방울', '반짝', '보석', '맺히']),
    ('들판·풀밭', ['green meadow', 'grass field sunlight'], ['풀밭', '들판', '초원', '바람', '따스한', '번지']),
]


def get_json(url, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode('utf-8'))
        except Exception as e:  # noqa
            if i == tries - 1:
                print('  API 실패:', e)
                return None
            time.sleep(3 * (i + 1))


def fetch_image(item, dest):
    """원본을 받아 최대 1280px JPEG 로 줄여 저장. 성공하면 (w,h) 반환."""
    url = item['url']
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                data = r.read(25_000_000)
            im = Image.open(io.BytesIO(data))
            im = im.convert('RGB')
            if min(im.size) < 240:
                return None
            im.thumbnail((1280, 1280))
            im.save(dest, 'JPEG', quality=84, optimize=True)
            return im.size
        except Exception:
            time.sleep(2 * (i + 1))
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--per', type=int, default=40)
    args = ap.parse_args()
    os.makedirs(DB, exist_ok=True)
    index = json.load(open(INDEX, encoding='utf-8')) if os.path.exists(INDEX) else []
    have_ids = {x.get('sourceId') for x in index}
    total_new = 0

    for folder, queries, tags in CATEGORIES:
        fdir = os.path.join(DB, folder)
        os.makedirs(fdir, exist_ok=True)
        existing = [x for x in index if x['folder'] == folder and x.get('kind') == 'web']
        need = args.per - len(existing)
        if need <= 0:
            print(f'[{folder}] 이미 {len(existing)}장 — 건너뜀')
            continue
        cands = []
        for q in queries:
            for page in range(1, 5):
                qs = urllib.parse.urlencode({'q': q, 'license': LICENSES, 'page_size': 20, 'page': page, 'mature': 'false', 'extension': 'jpg,png'})
                res = get_json(API + '?' + qs)
                time.sleep(0.8)
                if not res or not res.get('results'):
                    break
                for it in res['results']:
                    if it['id'] in have_ids or any(c['id'] == it['id'] for c in cands):
                        continue
                    cands.append(it)
                if len(cands) >= need * 2:
                    break
            if len(cands) >= need * 2:
                break
        print(f'[{folder}] 후보 {len(cands)}개 → {need}장 받기')

        got = []
        def work(it):
            name = hashlib.sha1(it['id'].encode()).hexdigest()[:12] + '.jpg'
            dest = os.path.join(fdir, name)
            size = fetch_image(it, dest)
            if not size:
                return None
            return {
                'id': 'web_' + name[:-4], 'kind': 'web', 'folder': folder, 'file': f'{folder}/{name}',
                'title': (it.get('title') or '').strip()[:120], 'tags': tags + [t['name'] for t in (it.get('tags') or [])[:8] if t.get('name')],
                'query': queries, 'width': size[0], 'height': size[1],
                'license': it['license'], 'licenseVersion': it.get('license_version'), 'licenseUrl': it.get('license_url'),
                'creator': it.get('creator') or '', 'creatorUrl': it.get('creator_url') or '', 'landingUrl': it.get('foreign_landing_url') or '',
                'provider': it.get('provider') or it.get('source'), 'sourceId': it['id'], 'attribution': it.get('attribution') or '',
                'addedAt': int(time.time() * 1000),
            }
        with ThreadPoolExecutor(8) as ex:
            for rec in ex.map(work, cands):
                if rec and len(got) < need:
                    got.append(rec)
                elif rec:  # 남는 것은 지운다
                    try: os.remove(os.path.join(DB, rec['file']))
                    except OSError: pass
        index.extend(got)
        have_ids.update(r['sourceId'] for r in got)
        total_new += len(got)
        save_index(index)
        print(f'[{folder}] +{len(got)}장 (누적 {len(index)})')

    write_credits(index)
    print(f'완료: 새로 {total_new}장, 전체 {len(index)}장')


def save_index(index):
    """웹 수집분만 이 스크립트가 관리한다. 앱이 그사이 추가한 Codex 생성 이미지 등은 디스크에서 다시 읽어 지킨다."""
    keep = []
    if os.path.exists(INDEX):
        try:
            keep = [r for r in json.load(open(INDEX, encoding='utf-8')) if r.get('kind') != 'web']
        except (OSError, ValueError):
            keep = []
    ids = {r['id'] for r in index}
    out = [r for r in index if r.get('kind') == 'web'] + [r for r in keep if r['id'] not in ids]
    tmp = INDEX + '.tmp'
    json.dump(out, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    os.replace(tmp, INDEX)


def write_credits(index):
    lines = ['# 이미지 DB 출처 · 라이선스', '', '출처: Openverse (openverse.org) 검색 결과 중 CC0 / Public Domain Mark / CC BY 만 수집.',
             'CC BY 이미지는 영상 설명란 등에 아래 표기를 함께 적어야 합니다. Codex 생성 이미지는 kind=codex 로 구분됩니다.', '']
    for x in index:
        if x.get('kind') != 'web':
            continue
        lines.append(f"- {x['file']} — \"{x['title']}\" by {x['creator'] or 'unknown'} ({x['provider']}), {x['license'].upper()} {x.get('licenseVersion') or ''} — {x['landingUrl']}")
    open(os.path.join(DB, 'CREDITS.md'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
