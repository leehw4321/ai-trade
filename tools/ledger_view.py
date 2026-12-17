"""실거래 장부 보기 전용 공유 (2026-12-18 사용자 지시 "장부 올리기, 사무실에서도 같은 장부 볼 수 있게").

- 올리기(실행권 PC):  python tools/ledger_view.py --publish
  data/live/live.json·orders.jsonl을 ledger_relay와 같은 방식(등록된 모든 PC 인증서로 CMS 암호화)으로
  GitHub `ledger-view` 브랜치에 올린다. 실행권 이전용 `ledger-relay` 브랜치는 건드리지 않는다
  (그 브랜치의 체크섬은 실행권 기록과 짝이라 덮어쓰면 장부 이어받기가 어긋날 수 있다).
- 보기(다른 PC):  python tools/ledger_view.py
  받아서 복호화한 뒤 data/ledger_view/ 에만 저장하고 요약을 출력, ledger_view.html을 만든다.
  그 PC의 data/live/(실제 장부)는 읽지도 쓰지도 않는다. 주문·실행권·설정과 무관한 읽기 전용.
"""
import argparse
import datetime as dt
import hashlib
import html
import json
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[1]
APP = REPO.parent / '코인 트레이딩' / 'v5-app' / 'v5'
VIEW_REF = 'refs/heads/ledger-view'
OUT = APP / 'data' / 'ledger_view'


def px(v):
    return f'{v:,.0f}' if v >= 1000 else f'{v:.6g}'


def relay():
    sys.path.insert(0, str(APP))
    import ledger_relay
    from session_guard import GitStore
    return ledger_relay, ledger_relay.Relay(APP, GitStore(APP / 'data' / 'session_git'), workspace=APP.parents[1], repo=REPO)


def publish():
    lr, r = relay()
    # 수신 PC 목록은 실행권 이전용 브랜치에 등록된 인증서를 그대로 쓴다(읽기만).
    _, relay_files = r._remote_tree()
    recips = r._recipients(relay_files) or r.seed_recipients()
    if not recips:
        raise SystemExit('등록된 수신 PC 인증서 없음')
    live = APP / 'data' / 'live' / 'live.json'
    data = live.read_bytes()
    checkpoint = lr.canonical_hash(data.decode('utf-8'))   # 쓰는 중인 파일이면 JSON 오류로 멈춘다
    orders = APP / 'data' / 'live' / 'orders.jsonl'
    lr.REF = VIEW_REF                                       # 이 프로세스 안에서만 보기 전용 브랜치로
    r._recipients = lambda files: recips
    meta = r.publish(data, checkpoint, orders.read_bytes() if orders.exists() else b'')
    print(f"장부 올림(보기 전용 {VIEW_REF[11:]}): {meta['pc']} {meta['time']} · 체크섬 {checkpoint[:12]} · 수신 {', '.join(meta['recipients'])}")


def fetch():
    lr, r = relay()
    lr.REF = VIEW_REF
    _, files = r._remote_tree()
    if 'meta.json' not in files:
        raise SystemExit('올라온 장부 없음(실행권 PC에서 --publish 필요)')
    meta = json.loads(files['meta.json'])
    b = r.fetch(meta['checkpoint'])   # 복호화 + 체크섬 재확인
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'live.json').write_bytes(b['live_bytes'])
    (OUT / 'orders.jsonl').write_bytes(b['orders_bytes'])
    (OUT / 'meta.json').write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding='utf-8')
    return b


def summarize(b):
    d = json.loads(b['live_bytes'])
    lines = [l for l in b['orders_bytes'].decode('utf-8', errors='replace').splitlines() if l.strip()]
    fills = []
    for l in lines:
        try:
            x = json.loads(l)
        except ValueError:
            continue
        if x.get('side') in ('매수', '매도') and x.get('state') == 'done':
            fills.append(x)
    pos = [(m, p) for m, p in d.get('positions', {}).items() if p.get('qty')]
    out = [f"장부 기준: {b['pc']} {b['time']} 올림",
           f"실현 누적 {d.get('realized', 0):+,.0f}원 · 신규 매수 중단: {d.get('halted') or '없음'}",
           f"관리 종목 {len(pos)}개"]
    for m, p in pos:
        out.append(f"  {m[4:]:<8} 수량 {p['qty']:.8g} · 원가 {p.get('cost', 0):,.0f}원 · 평균 {px(p.get('cost', 0) / p['qty'])} · 손절선 {px(p.get('stop', 0))}")
    out.append('최근 체결 15건')
    for x in fills[-15:][::-1]:
        out.append(f"  {x['time'][5:16].replace('T', ' ')} {x['side']} {x['market'][4:]} {x.get('funds', 0):,.0f}원 · {x.get('reason', '')}")
    return out, pos, fills


def write_html(b, pos, fills):
    e = html.escape
    d = json.loads(b['live_bytes'])
    rows = ''.join(f"<tr><td>{e(m[4:])}</td><td class=n>{p['qty']:.8g}</td><td class=n>{p.get('cost', 0):,.0f}</td>"
                   f"<td class=n>{px(p.get('cost', 0) / p['qty'])}</td><td class=n>{px(p.get('stop', 0))}</td></tr>" for m, p in pos)
    fr = ''.join(f"<tr><td>{e(x['time'][5:16].replace('T', ' '))}</td><td>{e(x['side'])}</td><td>{e(x['market'][4:])}</td>"
                 f"<td class=n>{x.get('funds', 0):,.0f}</td><td>{e(str(x.get('reason', '')))}</td></tr>" for x in fills[-60:][::-1])
    page = f"""<!doctype html><meta charset=utf-8><title>실거래 장부 (보기 전용)</title>
<style>body{{font-family:'Malgun Gothic',sans-serif;margin:24px}}table{{border-collapse:collapse;margin:8px 0 20px}}td,th{{border:1px solid #ccc;padding:4px 10px}}.n{{text-align:right}}</style>
<h1>실거래 장부 (보기 전용)</h1><p>{e(str(b['pc']))} {e(str(b['time']))} 올림 · 실현 누적 {d.get('realized', 0):+,.0f}원 · 신규 매수 중단: {e(str(d.get('halted') or '없음'))}<br>
이 PC의 실제 장부(data/live)와는 별개 복사본입니다. 새로 받으려면 python tools/ledger_view.py</p>
<h2>관리 종목 {len(pos)}개</h2><table><tr><th>코인</th><th>수량</th><th>원가</th><th>평균 단가</th><th>손절선</th></tr>{rows}</table>
<h2>최근 체결 {min(len(fills), 60)}건</h2><table><tr><th>시각</th><th>구분</th><th>코인</th><th>금액</th><th>사유</th></tr>{fr}</table>"""
    f = OUT / 'ledger_view.html'
    f.write_text(page, encoding='utf-8')
    return f


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--publish', action='store_true', help='실행권 PC: 지금 장부를 보기 전용 브랜치에 암호화해 올림')
    a = ap.parse_args()
    if a.publish:
        return publish()
    b = fetch()
    out, pos, fills = summarize(b)
    print('\n'.join(out))
    print(f"화면: {write_html(b, pos, fills)}")


if __name__ == '__main__':
    main()
