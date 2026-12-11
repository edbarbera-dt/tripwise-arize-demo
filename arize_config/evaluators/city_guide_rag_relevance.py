"""City Guide RAG Relevance: did the city-guide search find something the advisor can use?

Arize: evaluator "City Guide RAG Relevance" + online eval task on RETRIEVER spans
(`city_guide_search`). Not used by experiments. Catches bad retrieval, including the
`bad_data` fault, which returns the worst-matching guide entries.
The span attributes it reads are set in `travel/tools.py` (`search_city`, `search_categories`)
and `travel/agents.py` (`traveller_message`).
"""

from arize_config.evaluators.base import OnlineEval, TemplateEvaluator

TEMPLATE = """You are evaluating the retrieval step of a travel-planning assistant. To build a trip plan, the assistant searches a curated city guide (things to do, grouped by interest category). Each search targets one part of the trip, described by its search query. Decide whether this search found something the assistant can actually use.

[Traveller request]: {user_request}
[City searched]: {city}
[Interest categories searched]: {categories}
[Search query written by the assistant]: {input}
[Retrieved guide entries]: {context}

A retrieved entry is a good match only if all of these are true:
  a. It is in the city the traveller asked for. Day trips listed in that city's guide count as being in the city.
  b. It delivers the specific thing the search query asks for, not just something in the same broad category. A query for vegan restaurants is not served by a general bistro; a query for surf lessons is not served by a coastal walk; a query for a luxury omakase counter is not served by a street-food market.
  c. It does not clash with constraints stated in the traveller request, such as budget, travelling with children, time of day, or needing indoor options. For (c) the entry only needs to avoid an obvious clash; it does not have to say it is "family-friendly", "budget" or similar. A conditional query (for example "parks if the weather is clear") is allowed to go against a general preference such as "mostly indoor".
Be strict about (b) only: the entry's own text must show that it offers the main thing searched for (when a query lists several things, matching any one of them is enough). An entry that only "could", "might" or "probably" offers it does not count, and neither does a general area or district unless its text describes the specific thing.
Use the traveller request only for the constraints in (c) and to understand the query. Do not penalise a search because its topic is something the traveller did not mention: planning meals, evenings or downtime for a trip is normal.
Judge only the entries shown. Do not use outside knowledge of other places in the city, and do not judge how good the places are.

Labels:
- relevant: at least one retrieved entry is a good match.
- irrelevant: no retrieved entry is a good match, or there are no entries.

Start your explanation with "Best match: <entry name>." or "Best match: none." and then, in one or two sentences, quote the words in that entry that show it meets (b), and confirm (a) and (c). If no entry qualifies, name the closest entry and say which condition it fails.

Respond with exactly one of these labels: relevant, irrelevant"""

EVALUATOR = TemplateEvaluator(
    source="arize_config/evaluators/city_guide_rag_relevance.py",
    name="City Guide RAG Relevance",
    eval_column="rag_relevance",
    description=(
        "Judges whether the city-guide entries retrieved by the travel advisor are relevant to the "
        "traveller's request and the search query. Runs on RETRIEVER spans."
    ),
    template=TEMPLATE,
    labels={"relevant": 1.0, "irrelevant": 0.0},
    use_function_calling=False,
    online=OnlineEval(
        task_name="City Guide RAG Relevance",
        query_filter="attributes.openinference.span.kind = 'RETRIEVER'",
        column_mappings={
            "user_request": "attributes.metadata.traveller_message",
            "city": "attributes.metadata.search_city",
            "categories": "attributes.metadata.search_categories",
            "input": "attributes.input.value",  # search query
            "context": "attributes.retrieval.documents.contents",
        },
    ),
    used_by=["online eval"],
)


if __name__ == "__main__":
    print(TEMPLATE)
