"""Arize experiments: run the full planner over an Arize dataset and score every run.

    prompt_versions.py   compare supervisor prompt versions   python -m arize_config.experiments.prompt_versions
    models.py            compare models (prompt fixed)         python -m arize_config.experiments.models
    evaluators.py        the five scores attached to every run (2 LLM judges, 3 code checks)

Experiments are created in Arize when you run them, not by setup. They need the datasets
(and, to compare in the UI, nothing else) to exist in the space first.
"""
