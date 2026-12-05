"""Streamlit chat UI for the travel planner.

  .venv/bin/streamlit run app.py
"""

import uuid

import streamlit as st

from travel.agents import build_planner, stream_plan
from travel.config import load_env
from travel.rag import CATEGORIES, DB_PATH, build_index, known_cities
from travel.tracing import setup_tracing

AGENT_LABELS = {
    "weather_agent": "Weather agent",
    "transport_agent": "Transport agent",
    "travel_advisor": "Travel advisor (city guide RAG)",
    "bookings_agent": "Flights & stay agent",
}


@st.cache_resource
def get_planner():
    load_env()
    if not DB_PATH.exists():
        build_index()
    setup_tracing()  # once per server process
    return build_planner()


st.set_page_config(page_title="Travel planner", page_icon=":earth_africa:")
st.title("Travel planner")

planner = get_planner()
if "thread_id" not in st.session_state:
    st.session_state.thread_id = str(uuid.uuid4())
    st.session_state.messages = []

with st.sidebar:
    st.subheader("City guide coverage")
    st.write(", ".join(known_cities()))
    st.caption("Interests: " + ", ".join(CATEGORIES))
    st.caption("Other cities fall back to web search (Tavily).")
    if st.button("New trip"):
        st.session_state.thread_id = str(uuid.uuid4())
        st.session_state.messages = []
        st.rerun()

for m in st.session_state.messages:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])

if prompt := st.chat_input("e.g. 4 days in Barcelona in May, love food and outdoors, mid budget"):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        answer = ""
        with st.status("Planning...", expanded=True) as status:
            for kind, value in stream_plan(planner, prompt, st.session_state.thread_id):
                label = AGENT_LABELS.get(value, value)
                if kind == "call":
                    st.write(f"Asking {label}...")
                elif kind == "done":
                    st.write(f"{label} replied")
                else:
                    answer = value
            status.update(label="Plan ready", state="complete", expanded=False)
        st.markdown(answer)
    st.session_state.messages.append({"role": "assistant", "content": answer})
