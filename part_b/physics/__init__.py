"""Rigid-body physics (PyBullet): settling, contacts, removal tests.

PyBullet has no Windows wheel on PyPI. On Windows use the conda-forge build, e.g.
``conda create -p <env> -c conda-forge python=3.13 pybullet numpy``.
Run that env ACTIVATED (``conda activate`` or ``conda run -p <env>``): without its
``Library/bin`` on PATH, NumPy's MKL BLAS fails to load (Windows error 0xc06d007f).
Rigid-body results are not finite-element results and do not establish real-world safety.
"""
