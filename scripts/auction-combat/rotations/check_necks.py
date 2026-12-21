"""Cross-check all 750 actions, times, random streams and scores for the neck fixture."""
from pathlib import Path
import json
import os
import sys
import tempfile

from pair_control import prepare, forever_samples
from trace_check import trace,compare


def main():
    binary,requests,records=map(Path,sys.argv[1:])
    data=json.loads(records.read_text().splitlines()[1])
    work,keys=prepare(json.loads(requests.read_text()),data)
    groups={}
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'events'
        os.environ['GILDRA_ROTATION_TRACE']=str(path)
        for i,((_,_,body,tail),key) in enumerate(zip(work,keys,strict=True)):
            request=json.loads(body)
            request['simOptions'].update(iterations=750,randomSeed='3241701')
            raw=json.dumps(request).encode()+b'\n'
            path.unlink(missing_ok=True)
            _,(scores,)=forever_samples.measure(binary,[('warrior-fury',750,raw)])
            events=trace(path.read_text().splitlines(),750)
            if scores[100:]!=tail or [r[0] for r in events]!=list(range(3241701,3242451)):
                raise ValueError(f'Bad control at {i}')
            if key in groups:
                other,stream=groups[key]
                if scores!=other:
                    raise ValueError(f'Damage differs at {i}')
                compare(stream,events)
            else:
                groups[key]=scores,events
    if len(groups)!=4:
        raise ValueError("Unexpected group count")
    print("Matched four 750-iteration pairs")


if __name__=="__main__":
    main()
