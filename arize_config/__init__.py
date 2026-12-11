"""Everything this project defines in Arize AX. Browse arize_config/README.md for the catalogue.

    datasets/      experiment datasets, one JSON file per Arize dataset
    evaluators/    LLM-as-judge templates, judge model, online eval tasks (column mappings)
    prompts/       supervisor prompt versions (Arize Prompt Hub)
    experiments/   experiment runners and the evaluators that score each run
    setup.py       pick what to create in your Arize space; runs the `ax` CLI

Nothing here talks to Arize at import time.
"""
