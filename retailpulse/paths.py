"""Reject output paths that would overwrite another pipeline file."""

from itertools import combinations
from pathlib import Path


def require_distinct_paths(*paths: Path) -> None:
    # resolve handles relative paths and symlinks; samefile also catches hard links.
    for first, second in combinations(paths, 2):
        if first.resolve() == second.resolve():
            raise ValueError(f"Pipeline paths must be distinct: {first} and {second}")
        try:
            same_file = first.samefile(second)
        except FileNotFoundError:
            same_file = False
        if same_file:
            raise ValueError(f"Pipeline paths must be distinct: {first} and {second}")
