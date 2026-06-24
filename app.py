import streamlit as st
from PIL import Image
from pathlib import Path
from datetime import datetime
import json
import pandas as pd

try:
    from model_infer import predict_apple_fuji
    HAS_MODEL = True
except Exception:
    HAS_MODEL = False

st.set_page_config(
    page_title="FreshRisk",
    layout="centered",
    initial_sidebar_state="collapsed",
)

HISTORY_PATH = Path("analysis_history.json")

PRODUCT_DATA = {
    "배추":   {"price":2300,"unit":"원/kg","change7":-12.5,"change3":-8.2, "risk_prob":78,"vol_change":"+18.3%","action":"3일 내 할인",  "points":[2640,2580,2560,2500,2450,2380,2300]},
    "토마토": {"price":3200,"unit":"원/kg","change7":-9.7, "change3":-5.8, "risk_prob":71,"vol_change":"+14.6%","action":"단계적 할인", "points":[3540,3490,3450,3400,3360,3310,3200]},
    "양파":   {"price":1100,"unit":"원/kg","change7":-6.2, "change3":-3.1, "risk_prob":55,"vol_change":"+8.1%", "action":"가격 모니터링","points":[1175,1160,1155,1145,1130,1115,1100]},
    "딸기":   {"price":8500,"unit":"원/kg","change7":-4.3, "change3":-2.1, "risk_prob":38,"vol_change":"+5.2%", "action":"가격 모니터링","points":[8870,8820,8780,8730,8690,8620,8500]},
    "사과":   {"price":4800,"unit":"원/kg","change7": 1.3, "change3": 0.8, "risk_prob":22,"vol_change":"-2.4%", "action":"판매 유지",   "points":[4740,4755,4760,4770,4780,4790,4800]},
    "감자":   {"price": 980,"unit":"원/kg","change7": 2.1, "change3": 1.2, "risk_prob":15,"vol_change":"-4.8%", "action":"판매 유지",   "points":[960, 962, 965, 968, 972, 975, 980]},
}

def load_history():
    if not HISTORY_PATH.exists(): return []
    try: return json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
    except: return []

def save_history(h):
    HISTORY_PATH.write_text(json.dumps(h, ensure_ascii=False, indent=2), encoding="utf-8")

def add_history(record):
    h = load_history()
    record["created_at"] = datetime.now().strftime("%m.%d %H:%M")
    h.insert(0, record); save_history(h)

def go(page):
    st.session_state["page"] = page; st.rerun()

def risk_level(prob):
    if prob >= 70: return "위험"
    if prob >= 30: return "주의"
    return "안정"

def quality_name(label):
    return {"L":"상위 등급","M":"중간 등급","S":"하위 등급"}.get(label, label)

def quality_level_fn(label):
    return {"L":"안정","M":"주의","S":"위험"}.get(label,"주의")

def fmt_loss(loss):
    if loss >= 10_000_000: return f"{loss/10_000_000:.1f}천만원"
    if loss >= 1_000_000:  return f"{loss/10_000:.0f}만원"
    if loss >= 10_000:     return f"{loss/10_000:.1f}만원"
    return f"{loss:,}원"

def analyze_price_risk(item, channel, today_price, avg3, avg7, inventory, base_risk):
    change3 = ((today_price-avg3)/avg3*100) if avg3 else 0
    change7 = ((today_price-avg7)/avg7*100) if avg7 else 0
    score = max(0,-change3)*2.1 + max(0,-change7)*1.4 + base_risk*35
    if channel == "소매": score += 4
    score = max(0, min(100, round(score,1)))
    level = risk_level(score)
    if score >= 70:
        actions = ["즉시 부분 할인 진행","출하 시점 앞당기기","재고량 보수적 운영"]
        dt,dd,dr = "즉시 할인 권장","급락 위험이 높습니다. 빠른 판매로 손실을 최소화하세요.","10~20% 할인 권장"
    elif score >= 30:
        actions = ["단계적 할인 검토","출하 일정 유연화","가격 추이 추가 관찰"]
        dt,dd,dr = "단계적 할인 검토","가격 하락 추이를 보며 할인율을 점진적으로 확대하세요.","5~10% 할인 검토"
    else:
        actions = ["정상 출하 진행","기존 판매 전략 유지","일별 모니터링 지속"]
        dt,dd,dr = "판매 가격 유지","가격 급락 위험이 낮습니다. 현재 가격을 유지하세요.","할인 불필요"
    predicted_price = round(today_price*(1 - score/100*0.25))
    expected_loss   = max(0, round((today_price-predicted_price)*inventory))
    ref_pts = PRODUCT_DATA.get(item,{}).get("points")
    if ref_pts and PRODUCT_DATA[item]["price"] > 0:
        ratio = today_price/PRODUCT_DATA[item]["price"]
        points = [round(p*ratio) for p in ref_pts]
    else:
        points = [round(avg7*r) for r in [1.06,1.03,1.05,1.00]] + [round(avg3*r) for r in [1.02,1.00]] + [today_price]
    return dict(item=item,channel=channel,today_price=today_price,avg3=avg3,avg7=avg7,
                score=score,level=level,actions=actions,change3=round(change3,1),change7=round(change7,1),
                points=points,inventory=inventory,predicted_price=predicted_price,
                expected_loss=expected_loss,dt=dt,dd=dd,dr=dr)

def integrated_recommendation(pr, qr):
    q = qr.get("pred_label",""); ps = float(pr.get("score",0))
    cs = round(ps*0.55 + {"L":15,"M":48,"S":82}.get(q,40)*0.45, 1)
    if q=="L" and ps<45:
        return dict(title="정상 출하 권장",combined_score=cs,primary="출하 진행",secondary="추가 검토",
                    reasons=["품질 상태가 우수합니다.","가격 급락 위험이 높지 않습니다.","현재 출하 시 손실 가능성이 낮습니다."])
    elif q=="S" or cs>=70:
        return dict(title="추가 검토 권장",combined_score=cs,primary="추가 검토",secondary="가공 전환",
                    reasons=["품질 또는 가격 측면의 리스크가 큽니다.","즉시 출하보다 재선별 또는 가공 전환 검토가 필요합니다.","추가 검수 후 출하 여부를 결정하는 것이 안전합니다."])
    else:
        return dict(title="조건부 출하 권장",combined_score=cs,primary="조건부 출하",secondary="추가 검토",
                    reasons=["즉시 출하는 가능하지만 주의가 필요합니다.","가격 변동성을 함께 모니터링해야 합니다.","부분 할인 또는 선별 후 출하가 적절합니다."])

def css():
    st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;600;700;800;900&display=swap');

*, html, body { box-sizing: border-box; -webkit-text-size-adjust:100%; }
html, body, [class*="css"] {
    font-family: 'Noto Sans KR', -apple-system, BlinkMacSystemFont, sans-serif;
    background: linear-gradient(180deg, #f0fdf4 0%, #dcfce7 100%);
}
.stApp { background: linear-gradient(180deg, #f0fdf4 0%, #dcfce7 100%); }

.block-container {
    max-width: 430px !important;
    padding: 0 1rem 7rem !important;
    margin: 0 auto;
    background: transparent;
}
#MainMenu, header, footer { visibility: hidden; }
div[data-testid="stSidebar"], [data-testid="stSidebarNav"] { display: none; }

.hero-wrap {
    background: linear-gradient(150deg, #052e16 0%, #14532d 40%, #16a34a 100%);
    border-radius: 0 0 40px 40px;
    padding: 40px 24px 30px;
    margin: -8px -8px 24px -8px;
    position: relative;
    overflow: hidden;
    box-shadow: 0 8px 32px rgba(20,83,45,.30);
}
.hero-wrap::before {
    content:''; position:absolute; top:-60px; right:-50px;
    width:220px; height:220px;
    background:rgba(134,239,172,.15); border-radius:50%;
}
.hero-wrap::after {
    content:''; position:absolute; bottom:-40px; left:20px;
    width:140px; height:140px;
    background:rgba(74,222,128,.10); border-radius:50%;
}
.hero-brand {
    font-size: 44px; font-weight: 900; color: #fff;
    letter-spacing: -.08em; line-height: 1;
    position: relative; z-index: 1;
    text-shadow: 0 2px 16px rgba(0,0,0,.20);
}
.hero-sub {
    font-size: 13px; color: rgba(255,255,255,.75);
    margin-top: 6px; font-weight: 500;
    position: relative; z-index: 1;
    letter-spacing: .01em;
}
.hero-chips {
    display: flex; gap: 8px; margin-top: 18px;
    position: relative; z-index: 1; flex-wrap: wrap;
}
.hchip {
    padding: 6px 15px; border-radius: 999px;
    font-size: 12px; font-weight: 800; letter-spacing: .03em;
}
.hchip-red    { background:rgba(254,226,226,.22); border:1.5px solid rgba(252,165,165,.45); color:#fecaca; }
.hchip-yellow { background:rgba(254,243,199,.22); border:1.5px solid rgba(253,224,71,.40);  color:#fef08a; }
.hchip-green  { background:rgba(220,252,231,.22); border:1.5px solid rgba(134,239,172,.45); color:#bbf7d0; }

.hero-center {
    background: linear-gradient(150deg, #052e16 0%, #14532d 40%, #16a34a 100%);
    border-radius: 0 0 36px 36px;
    padding: 28px 24px 24px;
    margin: -8px -8px 24px -8px;
    text-align: center;
    position: relative; overflow: hidden;
    box-shadow: 0 6px 24px rgba(20,83,45,.24);
}
.hero-center::before {
    content:''; position:absolute; top:-40px; right:-40px;
    width:160px; height:160px; background:rgba(134,239,172,.12); border-radius:50%;
}

.page-title {
    font-size: 24px; font-weight: 900; color: #14532d;
    letter-spacing: -.05em; line-height: 1.2; margin: 4px 0 6px;
}
.page-caption { color: #4b7a58; font-size: 13px; line-height: 1.5; margin-bottom: 16px; }
.section-label {
    font-size: 11px; font-weight: 800; color: #15803d;
    letter-spacing: .12em; text-transform: uppercase;
    margin: 20px 0 10px 2px;
    padding-left: 10px;
    border-left: 3px solid #4ade80;
}

.card {
    background: rgba(255, 255, 255, 0.92);
    border: 1.5px solid rgba(74, 222, 128, 0.45);
    border-radius: 24px; padding: 18px 20px;
    box-shadow: 0 4px 20px rgba(20,83,45,.10);
    margin-bottom: 12px;
    backdrop-filter: blur(10px);
}

.alert-card {
    background: linear-gradient(135deg,#fff1f2,#ffe4e6);
    border: 1.5px solid #fda4af; border-radius: 20px;
    padding: 14px 16px; margin-bottom: 10px;
}
.alert-badge { font-size:11px;font-weight:800;color:#be123c;letter-spacing:.08em;margin-bottom:5px;text-transform:uppercase; }
.alert-text  { font-size:13px;color:#1c0a0a;line-height:1.5;font-weight:500; }

.risk-summary { background:rgba(255,255,255,.92);border:1.5px solid rgba(74,222,128,.45);border-radius:26px;padding:20px;margin-bottom:16px;box-shadow:0 4px 20px rgba(20,83,45,.10);backdrop-filter:blur(10px); }
.risk-title   { font-size:16px;font-weight:800;color:#14532d;letter-spacing:-.02em;margin-bottom:14px; }
.rbox-red     { background:linear-gradient(135deg,#fff1f2,#ffe4e6);border:1.5px solid #fda4af;border-radius:18px;padding:15px 8px;text-align:center; }
.rbox-yellow  { background:linear-gradient(135deg,#fffbeb,#fef3c7);border:1.5px solid #fde68a;border-radius:18px;padding:15px 8px;text-align:center; }
.rbox-green   { background:linear-gradient(135deg,#f0fdf4,#dcfce7);border:1.5px solid #4ade80;border-radius:18px;padding:15px 8px;text-align:center; }
.rbox-label   { font-size:12px;color:#666;font-weight:700;margin-bottom:6px;letter-spacing:.02em; }
.rnum-red     { font-size:36px;font-weight:900;color:#e11d48;letter-spacing:-.04em; }
.rnum-yellow  { font-size:36px;font-weight:900;color:#d97706;letter-spacing:-.04em; }
.rnum-green   { font-size:36px;font-weight:900;color:#16a34a;letter-spacing:-.04em; }

.prod-row {
    background:#fff; border:1.5px solid #bbf7d0; border-radius:18px;
    padding:13px 16px; margin-bottom:9px;
    display:flex; align-items:center; justify-content:space-between;
    box-shadow:0 2px 10px rgba(20,83,45,.07);
    transition: box-shadow .15s;
}
.prod-row:hover { box-shadow:0 4px 16px rgba(20,83,45,.12); }
.prod-name  { font-size:15px;font-weight:800;color:#14532d;letter-spacing:-.02em; }
.prod-price { font-size:12px;color:#5a8a6a;margin-top:2px; }
.badge      { display:inline-block;padding:5px 13px;border-radius:999px;font-size:11px;font-weight:800;white-space:nowrap;letter-spacing:.02em; }
.b-danger   { background:#fff1f2;color:#e11d48;border:1.5px solid #fda4af; }
.b-warning  { background:#fffbeb;color:#b45309;border:1.5px solid #fde68a; }
.b-safe     { background:#f0fdf4;color:#16a34a;border:1.5px solid #4ade80; }

.fcard        { background:rgba(255,255,255,.92);border:1.5px solid rgba(74,222,128,.45);border-radius:26px;padding:22px 18px 18px;box-shadow:0 4px 20px rgba(20,83,45,.10);margin-bottom:12px;backdrop-filter:blur(10px);transition:all .2s; }
.fcard:hover  { transform:translateY(-5px);box-shadow:0 10px 28px rgba(20,83,45,.15); }
.fcard-red    { background:rgba(255,255,255,.92);border:1.5px solid rgba(252,165,165,.45);border-radius:26px;padding:22px 18px 18px;box-shadow:0 4px 20px rgba(190,18,60,.09);margin-bottom:12px;backdrop-filter:blur(10px);transition:all .2s; }
.fcard-red:hover { transform:translateY(-5px);box-shadow:0 10px 28px rgba(190,18,60,.14); }
.fcard-blue   { background:rgba(255,255,255,.92);border:1.5px solid rgba(147,197,253,.45);border-radius:26px;padding:22px 18px 18px;box-shadow:0 4px 20px rgba(37,99,235,.09);margin-bottom:12px;backdrop-filter:blur(10px);transition:all .2s; }
.fcard-blue:hover { transform:translateY(-5px);box-shadow:0 10px 28px rgba(37,99,235,.14); }
.fcard-amber  { background:rgba(255,255,255,.92);border:1.5px solid rgba(253,211,77,.45);border-radius:26px;padding:22px 18px 18px;box-shadow:0 4px 20px rgba(217,119,6,.09);margin-bottom:12px;backdrop-filter:blur(10px);transition:all .2s; }
.fcard-amber:hover { transform:translateY(-5px);box-shadow:0 10px 28px rgba(217,119,6,.14); }
.fcard-title  { font-size:20px;font-weight:900;color:#14532d;letter-spacing:-.05em;line-height:1.3;margin-bottom:8px; }
.fcard-title-red   { font-size:20px;font-weight:900;color:#9f1239;letter-spacing:-.05em;line-height:1.3;margin-bottom:8px; }
.fcard-title-blue  { font-size:20px;font-weight:900;color:#1d4ed8;letter-spacing:-.05em;line-height:1.3;margin-bottom:8px; }
.fcard-title-amber { font-size:20px;font-weight:900;color:#92400e;letter-spacing:-.05em;line-height:1.3;margin-bottom:8px; }
.fcard-desc   { color:#5a8a6a;font-size:13px;line-height:1.5;font-weight:500; }

.dash-card    { background:rgba(255,255,255,.92);border:1.5px solid rgba(74,222,128,.45);border-radius:24px;padding:18px 18px;margin-bottom:12px;box-shadow:0 4px 20px rgba(20,83,45,.10);backdrop-filter:blur(10px);transition:all .2s; }
.dash-card:hover { box-shadow:0 8px 24px rgba(20,83,45,.15); }
.dash-name    { font-size:19px;font-weight:900;color:#111;letter-spacing:-.04em; }
.dash-metrics { display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px;margin-top:12px; }
.dash-m       { background:linear-gradient(135deg,#f0fdf4,#dcfce7);border-radius:14px;padding:11px 8px;text-align:center;border:1px solid rgba(74,222,128,.35); }
.dash-ml      { font-size:11px;color:#5a8a6a;font-weight:700;margin-bottom:4px;letter-spacing:.02em;text-transform:uppercase; }
.dash-mv      { font-size:16px;font-weight:800;letter-spacing:-.02em; }

.input-card   { background:rgba(255,255,255,.92);border:1.5px solid rgba(74,222,128,.45);border-radius:28px;padding:22px 20px 18px;box-shadow:0 4px 20px rgba(20,83,45,.10);margin-bottom:16px;backdrop-filter:blur(10px); }
.ref-strip    { background:linear-gradient(135deg,#f0fdf4,#dcfce7);border:1.5px solid rgba(74,222,128,.45);border-radius:16px;padding:12px 14px;margin:8px 0 14px;display:flex;align-items:center;gap:12px;flex-wrap:wrap;backdrop-filter:blur(8px); }
.ref-label    { font-size:12px;font-weight:800;color:#16a34a;letter-spacing:.06em;text-transform:uppercase; }
.ref-price    { font-size:15px;font-weight:900;color:#14532d; }
.ref-change   { font-size:13px;font-weight:700; }

.result-card  { background:rgba(255,255,255,.92);border:1.5px solid rgba(74,222,128,.45);border-radius:32px;padding:28px 20px;text-align:center;box-shadow:0 8px 28px rgba(20,83,45,.14);margin-bottom:16px;backdrop-filter:blur(10px); }
.score-big    { font-size:64px;font-weight:900;letter-spacing:-.06em;line-height:1;margin:12px 0; }
.s-danger     { color:#e11d48; } .s-warning { color:#d97706; } .s-safe { color:#16a34a; }
.level-pill   { display:inline-block;padding:8px 20px;border-radius:999px;font-size:14px;font-weight:800;margin:10px 0 6px;box-shadow:0 2px 8px rgba(0,0,0,.08); }
.p-danger     { background:#fff1f2;color:#be123c; } .p-warning { background:#fffbeb;color:#92400e; } .p-safe { background:#f0fdf4;color:#15803d; }
.result-sub   { font-size:13px;color:#888;margin-top:4px;font-weight:500; }

.loss-card    { border-radius:24px;padding:18px 18px;margin-bottom:14px; }
.lc-danger    { background:linear-gradient(135deg,#fff1f2,#ffe4e6);border:1.5px solid #fda4af; }
.lc-warning   { background:linear-gradient(135deg,#fffbeb,#fef3c7);border:1.5px solid #fde68a; }
.lc-safe      { background:linear-gradient(135deg,#f0fdf4,#dcfce7);border:1.5px solid #4ade80; }
.loss-label   { font-size:12px;font-weight:700;color:#666;margin-bottom:4px;letter-spacing:.02em; }
.loss-amt-d   { font-size:32px;font-weight:900;color:#be123c;letter-spacing:-.05em; }
.loss-amt-w   { font-size:32px;font-weight:900;color:#92400e;letter-spacing:-.05em; }
.loss-amt-s   { font-size:32px;font-weight:900;color:#15803d;letter-spacing:-.05em; }

.action-card  { background:rgba(255,255,255,.92);border:1.5px solid rgba(74,222,128,.45);border-radius:24px;padding:18px 18px;box-shadow:0 4px 20px rgba(20,83,45,.10);margin-bottom:14px;backdrop-filter:blur(10px); }
.action-title { font-size:11px;font-weight:800;color:#15803d;letter-spacing:.10em;margin-bottom:10px;text-transform:uppercase; }
.tip-card     { background:linear-gradient(135deg,#f0fdf4,#dcfce7);border:1.5px solid rgba(74,222,128,.45);border-radius:16px;padding:13px 16px;margin-bottom:14px;backdrop-filter:blur(8px); }
.tip-lbl      { font-size:11px;font-weight:800;color:#16a34a;letter-spacing:.09em;text-transform:uppercase;margin-bottom:4px; }
.tip-txt      { font-size:13px;color:#166534;line-height:1.5;font-weight:500; }
.main-card    { background:rgba(255,255,255,.92);border:1.5px solid rgba(74,222,128,.45);border-radius:26px;padding:20px 18px;box-shadow:0 4px 20px rgba(20,83,45,.10);margin-bottom:16px;backdrop-filter:blur(10px); }

.grade-circle { width:104px;height:104px;border-radius:999px;border:5px solid #16a34a;display:flex;align-items:center;justify-content:center;margin:8px auto 12px;font-size:50px;font-weight:900; }
.grade-pill   { display:inline-block;padding:7px 20px;border-radius:999px;font-size:13px;font-weight:800;margin-bottom:10px;color:#fff; }
.confidence   { font-size:40px;font-weight:900;letter-spacing:-.06em;line-height:1; }

.rec-card     { background:#fff;border-radius:24px;border:1.5px solid #bbf7d0;padding:18px;box-shadow:0 4px 20px rgba(20,83,45,.10);text-align:center;margin-bottom:14px; }
.rec-title    { font-size:26px;color:#14532d;font-weight:900;letter-spacing:-.07em;line-height:1.18;margin:8px 0 12px; }
.two-grid     { display:grid;grid-template-columns:1fr 1fr;gap:9px;margin:10px 0; }
.chip-green   { background:#f0fdf4;border-radius:14px;border:1.5px solid #4ade80;padding:11px;text-align:left; }
.chip-yellow  { background:#fffbeb;border-radius:14px;border:1px solid #fde68a;padding:11px;text-align:left; }
.chip-lbl     { color:#666;font-size:11px;font-weight:600;margin-bottom:4px; }
.chip-val-g   { color:#15803d;font-size:20px;font-weight:900;letter-spacing:-.05em; }
.chip-val-y   { color:#b45309;font-size:20px;font-weight:900;letter-spacing:-.05em; }
.why-card     { background:#fff;border:1.5px solid #bbf7d0;border-radius:18px;padding:14px 16px;margin-bottom:12px; }
.why-title    { color:#14532d;font-size:14px;font-weight:800;margin-bottom:8px;letter-spacing:-.02em; }

.hist-item { background:#fff;border-radius:18px;border:1.5px solid #bbf7d0;padding:12px 14px;margin-bottom:8px;display:flex;align-items:center;gap:12px;box-shadow:0 2px 8px rgba(20,83,45,.06); }
.hist-dot  { width:9px;height:9px;border-radius:999px;flex-shrink:0;margin-top:2px; }
.hist-date { font-size:11px;color:#5a8a6a;font-weight:600;margin-bottom:2px; }
.hist-text { font-size:13px;color:#1a2f1e;font-weight:700;line-height:1.3; }

.info-card  { background:#fff;border:1.5px solid #bbf7d0;border-radius:20px;padding:15px 16px;margin-bottom:10px; }
.info-title { font-size:14px;font-weight:800;color:#14532d;margin-bottom:10px;letter-spacing:-.02em; }
.info-row   { display:flex;justify-content:space-between;padding:7px 0;border-bottom:1px solid #f0fdf4;font-size:13px; }
.info-row:last-child { border-bottom:none; }
.info-lbl   { color:#5a8a6a; } .info-val { font-weight:700;color:#14532d; }

.bottom-nav {
    position:fixed; left:50%; transform:translateX(-50%); bottom:14px;
    width:min(390px, calc(100vw - 28px));
    background:rgba(255,255,255,.97);
    border:1.5px solid #bbf7d0;
    box-shadow:0 6px 28px rgba(20,83,45,.15);
    border-radius:24px; padding:7px 8px; z-index:999;
    display:grid; grid-template-columns:repeat(4,1fr); gap:5px;
    backdrop-filter:blur(20px);
}
.bottom-nav button {
    border:none; background:transparent; color:#5a8a6a;
    font-weight:700; font-size:12px; padding:10px 4px 8px;
    border-radius:14px; cursor:pointer; width:100%;
    -webkit-tap-highlight-color:transparent;
    letter-spacing:.01em;
}
.bottom-nav .active { color:#15803d; background:linear-gradient(135deg,#f0fdf4,#dcfce7); font-weight:800; }

.stButton>button {
    border-radius:16px !important; min-height:48px;
    font-weight:800 !important; font-size:14px !important;
    border:1.5px solid #bbf7d0 !important; letter-spacing:-.02em;
    background:#fff !important; color:#15803d !important;
    transition:all .15s;
}
.stButton>button:hover { background:#f0fdf4 !important; border-color:#4ade80 !important; }
.stButton>button[kind="primary"] {
    background:linear-gradient(135deg,#22c55e,#16a34a) !important;
    border:none !important; color:#fff !important;
    box-shadow:0 6px 18px rgba(22,163,74,.30);
}
.stButton>button[kind="primary"]:hover { box-shadow:0 9px 24px rgba(22,163,74,.40) !important; transform:translateY(-1px); }

div[data-baseweb="radio"]>div { gap:7px; }
div[data-baseweb="radio"] label {
    background:#fff; border:1.5px solid #bbf7d0;
    border-radius:14px; padding:7px 11px; font-size:13px; color:#166534;
}
div[data-baseweb="radio"] label[data-checked="true"] { background:#f0fdf4; border-color:#4ade80; }

.stTextInput input, .stNumberInput input { border-radius:12px !important; border-color:#bbf7d0 !important; }
.stSelectbox>div>div { border-radius:12px !important; border-color:#bbf7d0 !important; }
.stSlider { padding:0 2px; }
div[data-baseweb="slider"]>div>div>div { background:#22c55e !important; }

[data-testid="metric-container"] > div:first-child { font-size:11px !important; color:#5a8a6a; }
[data-testid="metric-container"] [data-testid="stMetricValue"] { font-size:18px !important; font-weight:800 !important; color:#14532d; }
</style>
""", unsafe_allow_html=True)


def hero(center=False):
    high_n = sum(1 for v in PRODUCT_DATA.values() if v["risk_prob"] >= 70)
    warn_n = sum(1 for v in PRODUCT_DATA.values() if 30 <= v["risk_prob"] < 70)
    safe_n = sum(1 for v in PRODUCT_DATA.values() if v["risk_prob"] < 30)

    if center:
        st.markdown(f"""
<div class="hero-center">
  <div style="font-size:28px;font-weight:900;color:#fff;letter-spacing:-.06em;position:relative;z-index:1;">FreshRisk</div>
  <div style="font-size:12px;color:rgba(255,255,255,.75);margin-top:4px;position:relative;z-index:1;">농식품 출하 의사결정 플랫폼</div>
</div>""", unsafe_allow_html=True)
    else:
        st.markdown(f"""
<div class="hero-wrap">
  <div class="hero-brand">FreshRisk</div>
  <div class="hero-sub">농식품 출하 의사결정 플랫폼</div>
  <div class="hero-chips">
    <span class="hchip hchip-red">위험 {high_n}개</span>
    <span class="hchip hchip-yellow">주의 {warn_n}개</span>
    <span class="hchip hchip-green">안정 {safe_n}개</span>
  </div>
</div>""", unsafe_allow_html=True)


def bottom_nav(active):
    tabs = [("home","홈"),("dashboard","대시보드"),("analysis","분석"),("history","기록")]
    html = '<div class="bottom-nav">'
    for key, label in tabs:
        cls = "active" if key == active else ""
        html += f'<form action="" method="get"><button class="{cls}" name="nav" value="{key}">{label}</button></form>'
    html += '</div>'
    st.markdown(html, unsafe_allow_html=True)
    nav = st.query_params.get("nav")
    if nav:
        m = {"home":"home","dashboard":"dashboard","analysis":"price_input","history":"history"}
        if nav in m: st.session_state["page"] = m[nav]
        st.query_params.clear(); st.rerun()


def home():
    hero()

    danger_items = [(k,v) for k,v in PRODUCT_DATA.items() if v["risk_prob"] >= 70]
    if danger_items:
        st.markdown('<div class="section-label">조기경보</div>', unsafe_allow_html=True)
        for name, d in danger_items[:2]:
            st.markdown(f"""
<div class="alert-card">
  <div class="alert-badge">위험 경보</div>
  <div class="alert-text"><b>{name}</b> 가격 급락 가능성 <b>{d['risk_prob']}%</b> 감지 · 7일 변동 {d['change7']}% · 즉시 대응이 필요합니다.</div>
</div>""", unsafe_allow_html=True)

    st.markdown('<div class="section-label">주요 품목 현황</div>', unsafe_allow_html=True)
    sorted_products = sorted(PRODUCT_DATA.items(), key=lambda x: -x[1]["risk_prob"])
    for name, d in sorted_products[:4]:
        level = risk_level(d["risk_prob"])
        bc  = {"위험":"b-danger","주의":"b-warning","안정":"b-safe"}[level]
        cc  = "#e11d48" if d["change7"]<0 else "#16a34a"
        arr = "▼" if d["change7"]<0 else "▲"
        st.markdown(f"""
<div class="prod-row">
  <div>
    <div class="prod-name">{name}</div>
    <div class="prod-price">{d['price']:,}{d['unit']} &nbsp;<span style="color:{cc};font-weight:700;">{arr}{abs(d['change7'])}%</span></div>
  </div>
  <span class="badge {bc}">{level}</span>
</div>""", unsafe_allow_html=True)

    st.markdown('<div class="section-label">기능</div>', unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    with c1:
        st.markdown('<div class="fcard"><div class="fcard-title">가격 급락<br>위험 예측</div><div class="fcard-desc">시장 데이터 기반으로 가격 급락 위험을 예측합니다.</div></div>', unsafe_allow_html=True)
        if st.button("열기", key="gp", use_container_width=True): go("price_input")
    with c2:
        st.markdown('<div class="fcard-red"><div class="fcard-title-red">사과 품질<br>등급 분석</div><div class="fcard-desc">사진 한 장으로 사과의 품질 등급을 AI로 분석합니다.</div></div>', unsafe_allow_html=True)
        if st.button("열기", key="gq", use_container_width=True): go("quality_input")

    c3, c4 = st.columns(2)
    with c3:
        st.markdown('<div class="fcard-blue"><div class="fcard-title-blue">통합<br>출하 추천</div><div class="fcard-desc">가격 전망과 품질을 종합해 출하 시점을 추천합니다.</div></div>', unsafe_allow_html=True)
        if st.button("열기", key="gi", use_container_width=True): go("integrated")
    with c4:
        st.markdown('<div class="fcard-amber"><div class="fcard-title-amber">품목<br>대시보드</div><div class="fcard-desc">전체 품목 위험도와 가격 동향을 한눈에 봅니다.</div></div>', unsafe_allow_html=True)
        if st.button("열기", key="gd", use_container_width=True): go("dashboard")

    bottom_nav("home")


def dashboard():
    hero(center=True)
    st.markdown('<div class="page-title">위험도 대시보드</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-caption">품목별 가격 위험도·변동률·거래량을 한눈에 확인합니다.</div>', unsafe_allow_html=True)

    high_n = sum(1 for v in PRODUCT_DATA.values() if v["risk_prob"]>=70)
    warn_n = sum(1 for v in PRODUCT_DATA.values() if 30<=v["risk_prob"]<70)
    safe_n = sum(1 for v in PRODUCT_DATA.values() if v["risk_prob"]<30)

    st.markdown('<div class="risk-summary"><div class="risk-title">실시간 위험 현황</div>', unsafe_allow_html=True)
    c1,c2,c3 = st.columns(3)
    with c1: st.markdown(f'<div class="rbox-red"><div class="rbox-label">위험</div><div class="rnum-red">{high_n}</div></div>', unsafe_allow_html=True)
    with c2: st.markdown(f'<div class="rbox-yellow"><div class="rbox-label">주의</div><div class="rnum-yellow">{warn_n}</div></div>', unsafe_allow_html=True)
    with c3: st.markdown(f'<div class="rbox-green"><div class="rbox-label">안정</div><div class="rnum-green">{safe_n}</div></div>', unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)

    st.markdown('<div class="section-label">품목별 상세 현황</div>', unsafe_allow_html=True)
    for name, d in sorted(PRODUCT_DATA.items(), key=lambda x:-x[1]["risk_prob"]):
        level = risk_level(d["risk_prob"])
        bc   = {"위험":"b-danger","주의":"b-warning","안정":"b-safe"}[level]
        pc   = {"위험":"#e11d48","주의":"#d97706","안정":"#16a34a"}[level]
        cc   = "#e11d48" if d["change7"]<0 else "#16a34a"
        arr  = "▼" if d["change7"]<0 else "▲"
        vc   = "#e11d48" if "+" in d["vol_change"] else "#16a34a"
        st.markdown(f"""
<div class="dash-card">
  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
    <div class="dash-name">{name}</div>
    <span class="badge {bc}">{level}</span>
  </div>
  <div style="display:flex;justify-content:space-between;align-items:baseline;">
    <div style="font-size:18px;font-weight:900;letter-spacing:-.04em;color:{pc};">{d['price']:,}{d['unit']}</div>
    <div style="font-size:13px;font-weight:700;color:{cc};">{arr} {abs(d['change7'])}%</div>
  </div>
  <div class="dash-metrics">
    <div class="dash-m"><div class="dash-ml">급락확률</div><div class="dash-mv" style="color:{pc};">{d['risk_prob']}%</div></div>
    <div class="dash-m"><div class="dash-ml">거래량변화</div><div class="dash-mv" style="color:{vc};">{d['vol_change']}</div></div>
    <div class="dash-m"><div class="dash-ml">추천행동</div><div class="dash-mv" style="font-size:10px;color:{pc};">{d['action']}</div></div>
  </div>
</div>""", unsafe_allow_html=True)

    st.markdown('<div style="height:6px;"></div>', unsafe_allow_html=True)
    if st.button("위험 품목 직접 분석하기", use_container_width=True, type="primary"): go("price_input")
    bottom_nav("dashboard")


def price_input():
    hero()
    st.markdown('<div class="page-title">가격 급락 위험 예측</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-caption">품목·재고량·최근 가격을 입력하면 급락 위험도와 예상 손실액을 예측합니다.</div>', unsafe_allow_html=True)

    st.markdown('<div class="input-card">', unsafe_allow_html=True)
    item    = st.selectbox("품목 선택", list(PRODUCT_DATA.keys()))
    channel = st.radio("판매 채널", ["도매","소매"], horizontal=True)

    ref = PRODUCT_DATA[item]
    cc  = "#e11d48" if ref["change7"]<0 else "#16a34a"
    arr = "▼" if ref["change7"]<0 else "▲"
    st.markdown(f"""
<div class="ref-strip">
  <span class="ref-label">참고 시세</span>
  <span class="ref-price">{ref['price']:,}{ref['unit']}</span>
  <span class="ref-change" style="color:{cc};">7일 {arr}{abs(ref['change7'])}%</span>
</div>""", unsafe_allow_html=True)

    today_price = st.number_input("오늘 가격 (원/kg)", min_value=0, value=ref["price"], step=100)
    avg3        = st.number_input("3일 평균 가격 (원/kg)", min_value=0, value=round(ref["price"]*1.03), step=100)
    avg7        = st.number_input("7일 평균 가격 (원/kg)", min_value=0, value=round(ref["price"]*1.06), step=100)
    inventory   = st.number_input("현재 재고량 (kg)", min_value=0, value=5000, step=100)
    base_risk   = st.slider("시장 위험 감각", 0.0, 1.0, round(ref["risk_prob"]/100,2), 0.05,
                             help="현재 시장 상황에 대한 주관적 판단을 0~1 사이로 입력하세요.")
    st.markdown('</div>', unsafe_allow_html=True)

    if st.button("위험도 분석하기", use_container_width=True, type="primary"):
        result = analyze_price_risk(item, channel, today_price, avg3, avg7, inventory, base_risk)
        st.session_state["price_result"] = result
        add_history({"type":"가격 위험","item":item,
                     "summary":f"{item} / {result['level']} ({result['score']}%) / 예상손실 {fmt_loss(result['expected_loss'])}",
                     "level":result["level"]})
        go("price_result")

    st.markdown('<div class="tip-card"><div class="tip-lbl">TIP</div><div class="tip-txt">최근 가격이 3~7일 평균 대비 하락했고 거래량이 늘었다면 급락 위험이 높습니다.</div></div>', unsafe_allow_html=True)
    bottom_nav("analysis")


def price_result():
    hero()
    result = st.session_state.get("price_result")
    if not result:
        st.info("먼저 가격 위험 분석을 진행해주세요.")
        if st.button("가격 분석하러 가기", use_container_width=True, type="primary"): go("price_input")
        bottom_nav("analysis"); return

    st.markdown('<div class="page-title">가격 급락 위험 결과</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-caption">입력한 데이터를 바탕으로 분석한 결과입니다.</div>', unsafe_allow_html=True)

    level = result["level"]; score = result["score"]
    sc  = {"위험":"s-danger","주의":"s-warning","안정":"s-safe"}[level]
    pc  = {"위험":"p-danger","주의":"p-warning","안정":"p-safe"}[level]

    st.markdown(f"""
<div class="result-card">
  <div style="font-size:11px;font-weight:600;color:#5a8a6a;margin-bottom:3px;">{result['item']} · {result['channel']}</div>
  <div class="score-big {sc}">{score}%</div>
  <div><span class="level-pill {pc}">{level}</span></div>
  <div class="result-sub">향후 7일 내 가격 급락 위험도</div>
</div>""", unsafe_allow_html=True)

    c1,c2,c3 = st.columns(3)
    with c1: st.metric("오늘 가격", f'{result["today_price"]:,}원')
    with c2: st.metric("7일 대비", f'{result["change7"]:+.1f}%')
    with c3: st.metric("예측 가격", f'{result["predicted_price"]:,}원')

    lc  = {"위험":"lc-danger","주의":"lc-warning","안정":"lc-safe"}[level]
    la  = {"위험":"loss-amt-d","주의":"loss-amt-w","안정":"loss-amt-s"}[level]
    st.markdown(f"""
<div class="loss-card {lc}">
  <div class="loss-label">재고 {result['inventory']:,}kg 기준 예상 손실액</div>
  <div class="{la}">{fmt_loss(result['expected_loss'])}</div>
  <div style="font-size:11px;color:#888;margin-top:4px;">{result['today_price']:,}원 → {result['predicted_price']:,}원 (7일 후 예측)</div>
</div>""", unsafe_allow_html=True)

    st.markdown(f"""
<div class="action-card">
  <div class="action-title">할인 전략 추천</div>
  <div style="font-size:16px;font-weight:900;color:#14532d;letter-spacing:-.03em;">{result['dt']}</div>
  <div style="margin-top:6px;font-size:12px;color:#5a8a6a;">{result['dd']}</div>
  <div style="margin-top:10px;background:#f0fdf4;border-radius:10px;padding:6px 12px;display:inline-block;font-size:12px;font-weight:800;color:#15803d;border:1px solid #4ade80;">{result['dr']}</div>
</div>""", unsafe_allow_html=True)

    st.markdown('<div class="action-card"><div class="action-title">세부 대응 방안</div>', unsafe_allow_html=True)
    for a in result["actions"]:
        st.markdown(f"<div style='padding:5px 0;font-size:13px;color:#1a2f1e;border-bottom:1px solid #f0fdf4;'>• {a}</div>", unsafe_allow_html=True)
    st.markdown('</div>', unsafe_allow_html=True)

    chart_df = pd.DataFrame({"날짜":["D-6","D-5","D-4","D-3","D-2","D-1","오늘"],"가격(원)":result["points"]})
    st.markdown('<div class="main-card"><div class="action-title">최근 가격 추이</div>', unsafe_allow_html=True)
    st.line_chart(chart_df.set_index("날짜"), use_container_width=True, color="#16a34a")
    st.markdown('</div>', unsafe_allow_html=True)

    c1,c2 = st.columns(2)
    with c1:
        if st.button("다시 분석", use_container_width=True): go("price_input")
    with c2:
        if st.button("통합 추천 보기", use_container_width=True, type="primary"): go("integrated")
    bottom_nav("analysis")


def quality_input():
    hero()
    st.markdown('<div class="page-title">사과 품질 등급 분석</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-caption">사과 이미지를 업로드하면 AI가 품질 등급을 판정합니다.</div>', unsafe_allow_html=True)

    st.markdown('<div class="input-card">', unsafe_allow_html=True)
    st.markdown('<div style="font-size:13px;font-weight:700;color:#14532d;margin-bottom:6px;">사과 이미지 업로드</div>', unsafe_allow_html=True)
    st.markdown('<div style="font-size:12px;color:#5a8a6a;margin-bottom:10px;">PNG · JPG · JPEG 지원 | 정면 선명한 이미지 권장</div>', unsafe_allow_html=True)
    uploaded_file = st.file_uploader("이미지 선택", type=["png","jpg","jpeg"], label_visibility="collapsed")
    if uploaded_file is None:
        st.markdown("""
<div style="background:linear-gradient(135deg,#f0fdf4,#dcfce7);border:2px dashed #4ade80;border-radius:18px;padding:32px 16px;text-align:center;margin:4px 0 6px;">
  <div style="font-size:14px;font-weight:800;color:#15803d;letter-spacing:-.02em;">이미지를 선택해 주세요</div>
  <div style="font-size:12px;margin-top:6px;color:#4ade80;font-weight:500;">위 버튼을 눌러 파일을 업로드하세요</div>
</div>""", unsafe_allow_html=True)
    st.markdown('</div>', unsafe_allow_html=True)

    if uploaded_file is not None:
        image = Image.open(uploaded_file).convert("RGB")
        st.markdown('<div class="main-card">', unsafe_allow_html=True)
        st.image(image, use_container_width=True)
        st.markdown('</div>', unsafe_allow_html=True)
        c1,c2 = st.columns(2)
        with c1:
            if st.button("다시 선택", use_container_width=True): st.rerun()
        with c2:
            if st.button("AI 분석하기", use_container_width=True, type="primary"):
                if not HAS_MODEL:
                    st.error("모델을 불러올 수 없습니다.")
                else:
                    try:
                        result = predict_apple_fuji(image)
                        st.session_state["quality_result"] = result
                        st.session_state["quality_image_bytes"] = uploaded_file.getvalue()
                        add_history({"type":"품질 분석","item":"사과",
                                     "summary":f"사과 / 품질 {result['pred_label']} ({result['confidence']*100:.1f}%)",
                                     "level":quality_level_fn(result["pred_label"])})
                        go("quality_result")
                    except Exception as e:
                        st.error(f"이미지 분석 중 오류가 발생했습니다: {e}")

    st.markdown('<div class="tip-card"><div class="tip-lbl">TIP</div><div class="tip-txt">정면에서 촬영한 선명한 이미지일수록 분석 정확도가 높습니다.</div></div>', unsafe_allow_html=True)
    bottom_nav("analysis")


def quality_result():
    hero(center=True)
    result = st.session_state.get("quality_result")
    if not result:
        st.info("먼저 사과 품질 분석을 진행해주세요.")
        if st.button("품질 분석하러 가기", use_container_width=True, type="primary"): go("quality_input")
        bottom_nav("analysis"); return

    pred = result["pred_label"]; confidence = result["confidence"]; probs = result["probabilities"]
    st.markdown('<div class="page-title">사과 품질 분석 결과</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-caption">업로드한 이미지를 기반으로 AI가 품질 등급을 예측했습니다.</div>', unsafe_allow_html=True)

    circle_color = {"L":"#16a34a","M":"#d97706","S":"#e11d48"}.get(pred,"#16a34a")
    st.markdown(f"""
<div class="result-card">
  <div class="grade-circle" style="border-color:{circle_color};color:{circle_color};">{pred}</div>
  <div><span class="grade-pill" style="background:linear-gradient(135deg,{circle_color},{circle_color}cc);">{quality_name(pred)}</span></div>
  <div class="confidence" style="color:{circle_color};">{confidence*100:.1f}%</div>
  <div class="result-sub">AI 판정 신뢰도</div>
</div>""", unsafe_allow_html=True)

    st.markdown('<div class="main-card"><div class="action-title">등급별 확률</div>', unsafe_allow_html=True)
    for k in ["L","M","S"]:
        if k in probs:
            st.progress(float(probs[k]), text=f"{k} — {quality_name(k)}: {probs[k]*100:.1f}%")
    st.markdown('</div>', unsafe_allow_html=True)

    am = {"L":("정상 납품 권장","프리미엄 채널 또는 정상 납품을 진행하세요.","p-safe"),
          "M":("추가 검수 후 납품","검수 후 납품 여부를 최종 판단하세요.","p-warning"),
          "S":("할인 또는 가공 전환 검토","선별 제외, 할인 판매, 가공용 전환을 고려하세요.","p-danger")}
    at,ad,ap = am.get(pred,("추가 확인 필요","","p-warning"))
    st.markdown(f"""
<div class="action-card">
  <div class="action-title">추천 액션</div>
  <div><span class="level-pill {ap}">{at}</span></div>
  <div style="margin-top:9px;font-size:12px;color:#5a8a6a;">{ad}</div>
</div>""", unsafe_allow_html=True)

    c1,c2 = st.columns(2)
    with c1:
        if st.button("다시 분석", use_container_width=True): go("quality_input")
    with c2:
        if st.button("통합 추천 보기", use_container_width=True, type="primary"): go("integrated")
    bottom_nav("analysis")


def integrated():
    hero()
    st.markdown('<div class="page-title">통합 출하 추천</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-caption">가격 리스크와 품질 분석을 종합한 최종 출하 의사결정입니다.</div>', unsafe_allow_html=True)

    pr = st.session_state.get("price_result")
    qr = st.session_state.get("quality_result")

    if not pr or not qr:
        st.markdown("""
<div class="rec-card">
  <div class="rec-title">분석이<br>필요합니다</div>
  <div style="font-size:13px;color:#5a8a6a;">통합 추천을 보려면 가격 분석과 품질 분석을 모두 수행해야 합니다.</div>
</div>""", unsafe_allow_html=True)
        if not pr:
            if st.button("가격 분석하기", use_container_width=True, type="primary"): go("price_input")
        if not qr:
            if st.button("품질 분석하기", use_container_width=True, type="primary"): go("quality_input")
        bottom_nav("analysis"); return

    rec = integrated_recommendation(pr, qr)
    st.markdown(f"""
<div class="rec-card">
  <div class="two-grid">
    <div class="chip-green">
      <div class="chip-lbl">품질 등급</div>
      <div class="chip-val-g">{qr["pred_label"]}</div>
      <div style="font-size:11px;color:#16a34a;margin-top:2px;">{quality_name(qr["pred_label"])}</div>
    </div>
    <div class="chip-yellow">
      <div class="chip-lbl">가격 리스크</div>
      <div class="chip-val-y">{pr["score"]}%</div>
      <div style="font-size:11px;color:#b45309;margin-top:2px;">{pr["level"]}</div>
    </div>
  </div>
  <div class="rec-title">{rec["title"]}</div>
  <div style="font-size:12px;color:#5a8a6a;">종합 리스크 점수 {rec["combined_score"]}점</div>
</div>""", unsafe_allow_html=True)

    st.markdown('<div class="why-card"><div class="why-title">왜 이런 추천인가요?</div>', unsafe_allow_html=True)
    for r in rec["reasons"]:
        st.markdown(f"<div style='padding:5px 0;font-size:13px;color:#1a2f1e;border-bottom:1px solid #f0fdf4;'>• {r}</div>", unsafe_allow_html=True)
    st.markdown('</div>', unsafe_allow_html=True)

    c1,c2 = st.columns(2)
    with c1: st.button(rec["primary"], use_container_width=True, type="primary")
    with c2: st.button(rec["secondary"], use_container_width=True)

    sk = f'int_{pr["score"]}_{qr["pred_label"]}'
    if sk not in st.session_state:
        add_history({"type":"통합 추천","item":pr.get("item","사과"),
                     "summary":f"{pr.get('item','사과')} / {rec['title']}","level":pr["level"]})
        st.session_state[sk] = True
    bottom_nav("analysis")


def history_page():
    hero(center=True)
    st.markdown('<div class="page-title">분석 기록</div>', unsafe_allow_html=True)
    st.markdown('<div class="page-caption">이전 분석 결과와 추천 내용을 확인합니다.</div>', unsafe_allow_html=True)

    filter_type = st.radio("필터", ["전체","가격 위험","품질 분석","통합 추천"], horizontal=True)
    history_data = load_history()

    if not history_data:
        st.markdown("""
<div style="text-align:center;padding:44px 0;">
  <div style="font-size:14px;font-weight:800;color:#5a8a6a;">저장된 기록이 없습니다</div>
  <div style="font-size:12px;margin-top:6px;color:#4ade80;font-weight:500;">분석을 완료하면 여기에 기록됩니다.</div>
</div>""", unsafe_allow_html=True)
    else:
        visible = 0
        for row in history_data:
            if filter_type != "전체" and row.get("type") != filter_type: continue
            visible += 1
            level = row.get("level","안정")
            dc = {"위험":"#e11d48","주의":"#d97706","안정":"#16a34a"}.get(level,"#16a34a")
            type_label = row.get("type","")
            st.markdown(f"""
<div class="hist-item">
  <div class="hist-dot" style="background:{dc};"></div>
  <div style="flex:1;min-width:0;">
    <div class="hist-date">{row.get('created_at','-')} · {type_label}</div>
    <div class="hist-text">{row.get('summary','')}</div>
  </div>
</div>""", unsafe_allow_html=True)
        if visible == 0:
            st.markdown('<div style="text-align:center;padding:28px 0;font-size:13px;color:#4ade80;font-weight:500;">선택한 조건의 기록이 없습니다.</div>', unsafe_allow_html=True)

    st.markdown('<div style="height:8px;"></div>', unsafe_allow_html=True)

    st.markdown("""
<div class="info-card">
  <div class="info-title">앱 정보</div>
  <div class="info-row"><span class="info-lbl">서비스명</span><span class="info-val">FreshRisk MVP</span></div>
  <div class="info-row"><span class="info-lbl">지원 품목</span><span class="info-val">6개</span></div>
  <div class="info-row"><span class="info-lbl">핵심 기능</span><span class="info-val">가격예측·품질분석·통합추천</span></div>
</div>""", unsafe_allow_html=True)

    if st.button("히스토리 전체 삭제", use_container_width=True):
        if HISTORY_PATH.exists(): HISTORY_PATH.unlink()
        st.success("히스토리를 삭제했습니다."); st.rerun()

    bottom_nav("history")


css()
if "page" not in st.session_state:
    st.session_state["page"] = "home"

{
    "home":          home,
    "dashboard":     dashboard,
    "price_input":   price_input,
    "price_result":  price_result,
    "quality_input": quality_input,
    "quality_result":quality_result,
    "integrated":    integrated,
    "history":       history_page,
}.get(st.session_state["page"], home)()
