"""Acoustic / seismic survivor-source localization (rigid-block prototype, physics-based).

Pipeline: validated waveform input -> band-pass -> event window -> GCC-PHAT pairwise TDOA with sub-sample refinement
-> grid TDOA localization at a DECLARED propagation speed -> residuals, uncertainty and decoy rules.

A candidate is a sound-producing source. It never confirms the presence of a person.
"""
