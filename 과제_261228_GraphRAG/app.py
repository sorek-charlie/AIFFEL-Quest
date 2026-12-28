"""데모 화면: streamlit run app.py"""
import pandas as pd
import streamlit as st

from agent import MAX_TRIPLES, make_agent
from build_graph import build
from visualize import draw, triples_graph

st.set_page_config(page_title="감독·배우 콤비 탐색", layout="wide")


@st.cache_resource
def load():
    before, after, _ = build()
    return {"바꾼 뒤": (after, make_agent(after)), "바꾸기 전": (before, make_agent(before))}


EXAMPLES = ["송강호와 가장 많이 작업한 감독은?", "김지운 감독과 가장 많이 함께한 배우는?", "그래프 전체에서 가장 많이 함께한 콤비는?",
            "봉준호 감독과 송강호가 함께한 영화는?", "크리스토퍼 놀란 감독과 가장 많이 함께한 배우는?"]
st.title("감독·배우 콤비 탐색")
c1, c2 = st.columns([3, 1])
pick = c1.selectbox("예시 질문", EXAMPLES)
q = c1.text_input("질문", pick, key=f"q_{pick}")
which = c2.radio("그래프", ["바꾼 뒤", "바꾸기 전"], help="바꾼 뒤 그래프에는 계산한 WORKED_WITH 관계가 있습니다.")

if q.strip():
    g, agent = load()[which]
    r = agent.invoke({"question": q})
    (st.success if r["triples"] else st.warning)(r["answer"])
    st.caption(f"따라간 길: {r['path']} · 조회한 삼중항 {len(r['triples'])}개 (상한 {MAX_TRIPLES}개)")
    if r["triples"]:
        left, right = st.columns([2, 3])
        left.subheader("조회한 삼중항")
        left.dataframe(pd.DataFrame([(h, rel, t, str(p.get("count", "")) + "편" if rel == "WORKED_WITH" else "") for h, rel, t, p in r["triples"]],
                                    columns=["주어", "관계", "목적어", "횟수"]), hide_index=True, height=520)
        right.subheader("조회한 부분만 그린 그래프")
        with right:
            start = next((e for e in r["entities"] if any(e in (x[0], x[2]) for x in r["triples"])), r["triples"][0][0])
            st.iframe(draw(triples_graph(r["triples"], g), start, "500px").generate_html(), height=530)
