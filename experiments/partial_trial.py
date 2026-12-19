from domain_trial import trial
import tempfile

if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    for lost in ('B','D'):
        print('remove E and relay',lost,flush=True)
        with tempfile.TemporaryDirectory() as directory:
            trial(directory,'',dual=lost,partial=True)
