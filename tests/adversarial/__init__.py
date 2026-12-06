"""Adversarial, specification-driven test suite for WetLang (Sections 1-7).

Provides four verification tiers without modifying the baseline test suite:
- Tier 1: 1-to-1 defect reproducers across S1-01..S7-30
- Tier 2: Boundary and negative compile-fail / runtime safety checks
- Tier 3: Property-based Hypothesis fuzzing across compiler, VM, DSP, and emitters
- Tier 4: Analytical biophysics ground-truth bounds and NWB 2.x schema inspection
"""
