# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Two audiences, both confirmed: everyday travellers planning a trip by chatting (weather, transport, ideas, flights and stays), and the owner and teammates who use it as a demo of multi-agent tracing in Arize AX (SWAT prep).

## Product Purpose
A travel-planning chat assistant. A supervisor agent (LangGraph) delegates to specialists: weather, transport, travel advisor (local city-guide RAG) and bookings (flights and hotels). It returns one plan per turn. It is traced end to end in Arize AX, with evals and experiments.

## Operating Context
Custom web UI (`server.py` serving `web/`) run locally; it replaced the Streamlit app in December 2026. Conversation memory is per thread. Live data comes from Open-Meteo, Tavily and SerpAPI. Cities outside the six guide cities fall back to web search.

## Capabilities and Constraints
- Custom web frontend (Starlette server, hand-built HTML/CSS/JS, no frontend build step); the user chose to leave Streamlit (confirmed).
- City guide covers London, Paris, Barcelona, Lisbon, Tokyo and New York across six interest categories.
- Live flight and hotel prices can fall back to web search when quota runs out, and the plan says so.

## Evidence on Hand
Real content is only the city guides in `travel/data/city_guides.json` and live tool results. There are no testimonials, customers, brand assets or pricing claims. Future work must not invent any.

## Product Principles
- Make visible which specialist agents ran for each plan (confirmed).
- Never invent content, data or proof; show real tool results or say data is missing (confirmed).
- Serve both the traveller and the demo audience without compromising either.
