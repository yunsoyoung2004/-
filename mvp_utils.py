from pathlib import Path
import json
from datetime import datetime
import pandas as pd
import streamlit as st

HISTORY_PATH = Path(__file__).resolve().parent / "analysis_history.json"


def inject_css():
    st.markdown("""
    <style>
    .block-container {
        max-width: 430px;
        padding-top: 1rem;
        padding-bottom: 6rem;
    }
    .hero {
        background: linear-gradient(180deg, #ffffff 0%, #f6fbf4 100%);
        border-radius: 24px;
        padding: 18px 18px 14px 18px;
        margin-bottom: 16px;
        border: 1px solid #e8efe7;
    }
    .brand {
        font-size: 28px;
        font-weight: 800;
        color: #0f7a33;
        margin-bottom: 2px;
    }
    .sub {
        color: #5c675d;
        font-size: 14px;
    }
    .card {
        background: #ffffff;
        border: 1px solid #ebefeb;
        border-radius: 22px;
        padding: 16px;
        box-shadow: 0 8px 24px rgba(15, 40, 20, 0.05);
        margin-bottom: 14px;
    }
    .soft-card {
        background: #f8fbf8;
        border: 1px solid #e5eee5;
        border-radius: 20px;
        padding: 14px;
        margin-bottom: 12px;
    }
    .title-lg {
        font-size: 18px;
        font-weight: 800;
        color: #173b1b;
        margin-bottom: 8px;
    }
    .big-number {
        font-size: 42px;
        font-weight: 900;
        color: #0f7a33;
        line-height: 1.0;
    }
    .danger { color: #d53a35; }
    .warn { color: #d89a00; }
    .safe { color: #12823e; }
    .small-text {
        color: #677267;
        font-size: 13px;
    }
    .section-title {
        font-size: 16px;
        font-weight: 800;
        margin-bottom: 8px;
        color: #173b1b;
    }
    .pill-green {
        display:inline-block;
        background:#1d8d3f;
        color:white;
        padding:6px 14px;
        border-radius:999px;
        font-weight:700;
        font-size:13px;
    }
    .pill-yellow {
        display:inline-block;
        background:#f5b300;
        color:white;
        padding:6px 14px;
        border-radius:999px;
        font-weight:700;
        font-size:13px;
    }
    .pill-red {
        display:inline-block;
        background:#d84843;
        color:white;
        padding:6px 14px;
        border-radius:999px;
        font-weight:700;
        font-size:13px;
    }
    .tip {
        background:#f3fbf3;
        border:1px solid #d7ead7;
        border-radius:18px;
        padding:12px 14px;
        color:#2c5a33;
        font-size:14px;
        margin-bottom:14px;
    }
    </style>
    """, unsafe_allow_html=True)


def render_header(title="FreshRisk", subtitle="농식품 출하 의사결정 MVP"):
    st.markdown(f"""
    <div class="hero">
        <div class="brand">{title}</div>
        <div class="sub">{subtitle}</div>
    </div>
    """, unsafe_allow_html=True)


def render_bottom_nav(active="home"):
    st.markdown("---")
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.page_link("app.py", label="홈", icon="🏠")
    with c2:
        st.page_link("pages/01_price_input.py", label="분석", icon="📊")
    with c3:
        st.page_link("pages/06_history.py", label="기록", icon="🧾")
    with c4:
        st.page_link("pages/07_settings.py", label="설정", icon="⚙️")


def load_history():
    if not HISTORY_PATH.exists():
        return []
    try:
        return json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []


def save_history(data):
    HISTORY_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def add_history(record):
    history = load_history()
    record["created_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    history.insert(0, record)
    save_history(history)


def get_dashboard_summary():
    history = load_history()
    if not history:
        return {"high": 3, "warn": 7, "safe": 12}

    high = 0
    warn = 0
    safe = 0

    for r in history:
        level = r.get("level", "")
        if level == "고위험":
            high += 1
        elif level == "주의":
            warn += 1
        elif level == "안정":
            safe += 1

    if high == 0 and warn == 0 and safe == 0:
        return {"high": 3, "warn": 7, "safe": 12}

    return {"high": high, "warn": warn, "safe": safe}


def analyze_price_risk(item, channel, today_price, avg3, avg7, base_risk):
    change3 = ((today_price - avg3) / avg3 * 100) if avg3 else 0
    change7 = ((today_price - avg7) / avg7 * 100) if avg7 else 0

    drop3 = max(0, -change3)
    drop7 = max(0, -change7)

    score = (drop3 * 2.1) + (drop7 * 1.4) + (base_risk * 35)

    if channel == "소매":
        score += 4

    score = max(0, min(100, round(score, 1)))

    if score >= 60:
        level = "고위험"
        headline = "가격 급락 위험이 높습니다."
        actions = ["부분 할인 진행", "출하 시점 재확인", "재고량 보수적 운영"]
    elif score >= 30:
        level = "주의"
        headline = "현재 급락 위험은 보통 수준입니다."
        actions = ["부분 할인 검토", "출하 일정 유연화", "가격 추이 추가 관찰"]
    else:
        level = "안정"
        headline = "현재 가격 흐름은 비교적 안정적입니다."
        actions = ["정상 출하 진행", "기존 판매 전략 유지", "일별 모니터링 지속"]

    points = [
        round(avg7 * 1.06, 0) if avg7 else today_price,
        round(avg7 * 1.03, 0) if avg7 else today_price,
        round(avg7 * 1.05, 0) if avg7 else today_price,
        round(avg7 * 1.00, 0) if avg7 else today_price,
        round(avg3 * 1.02, 0) if avg3 else today_price,
        round(avg3, 0) if avg3 else today_price,
        round(today_price, 0),
    ]

    result = {
        "item": item,
        "channel": channel,
        "today_price": today_price,
        "avg3": avg3,
        "avg7": avg7,
        "base_risk": base_risk,
        "score": score,
        "level": level,
        "headline": headline,
        "actions": actions,
        "change3": round(change3, 1),
        "change7": round(change7, 1),
        "points": points,
    }
    return result


def get_quality_korean(label):
    mapping = {
        "L": "상위 등급",
        "M": "중간 등급",
        "S": "하위 등급",
    }
    return mapping.get(label, label)


def build_integrated_recommendation(price_result, quality_result):
    q = quality_result.get("pred_label", "")
    price_score = float(price_result.get("score", 0))

    quality_penalty = {"L": 15, "M": 48, "S": 82}.get(q, 40)
    combined_score = round(price_score * 0.55 + quality_penalty * 0.45, 1)

    if q == "L" and price_score < 45:
        title = "정상 출하 권장"
        reasons = [
            "품질 상태가 우수합니다",
            "가격 급락 위험은 높지 않습니다",
            "현재 출하 시 손실 가능성이 낮습니다",
        ]
        primary = "출하 진행"
        secondary = "추가 검토"
    elif q == "S" or combined_score >= 70:
        title = "추가 검토 권장"
        reasons = [
            "품질 또는 가격 측면의 리스크가 큽니다",
            "즉시 출하보다 재선별/가공 전환 검토가 필요합니다",
            "추가 검수 후 출하 여부를 결정하는 것이 안전합니다",
        ]
        primary = "추가 검토"
        secondary = "가공/할인 전환"
    else:
        title = "조건부 출하 권장"
        reasons = [
            "즉시 출하는 가능하지만 주의가 필요합니다",
            "가격 변동성을 함께 모니터링해야 합니다",
            "부분 할인 또는 선별 후 출하가 적절합니다",
        ]
        primary = "조건부 출하"
        secondary = "추가 검토"

    return {
        "title": title,
        "reasons": reasons,
        "primary": primary,
        "secondary": secondary,
        "combined_score": combined_score,
    }


def history_dataframe():
    history = load_history()
    if not history:
        return pd.DataFrame(columns=["created_at", "type", "item", "summary", "level"])
    return pd.DataFrame(history)
