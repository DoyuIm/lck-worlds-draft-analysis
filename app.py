"""앱 시작 파일: 메뉴를 만들고 고른 화면을 실행합니다.

실행:  streamlit run app.py
"""

import streamlit as st

st.navigation([
    st.Page("pages/0_소개.py", title="프로젝트 소개", default=True),
    st.Page("pages/2_LCK_vs_월즈_비교.py", title="LCK vs 월즈 비교"),
    st.Page("pages/3_피어리스_효과.py", title="피어리스 효과"),
    st.Page("pages/4_선수별_챔피언_풀.py", title="선수별 챔피언 풀"),
    st.Page("pages/1_경기_리뷰.py", title="경기 리뷰"),
]).run()
