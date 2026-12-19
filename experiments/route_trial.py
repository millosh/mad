import tempfile
from domain_trial import trial

if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('enable assertions')
    with tempfile.TemporaryDirectory() as directory:
        trial(directory,'',market=True)
