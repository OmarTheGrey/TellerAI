"""Teller's evaluation: cases, validator, metrics, runner, vault, judge (spec/01-contracts.md s10).

The validator modules (`schema`, `compile`, `validate`, `metrics`) import nothing from `teller`, so
they run in the case author's kit image, which holds the benchmark and these modules only.
"""
