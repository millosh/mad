"""Lose two guests and a third guest's network path. Heal only the path."""
import tempfile
from domain_trial import trial

if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    for _ in range(2):
        with tempfile.TemporaryDirectory() as directory:
            trial(directory,'AD',split=True)
