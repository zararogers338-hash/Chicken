"""Repeatable pretty JSON with the kostya/benchmarks coordinate schema."""
import random, string, json, hashlib, sys
from pathlib import Path
def generate(path, n=524288):
    randomizer=random.Random(2913)
    ax=ay=az=0.
    digest=hashlib.sha256()
    with open(path,'wb') as out:
        def emit(text):
            b=text.encode()
            out.write(b);digest.update(b)
        emit('{\n  "coordinates": [\n')
        for i in range(n):
            x=randomizer.random()*-1e-29
            y=randomizer.random()*1e31
            z=randomizer.random()
            name=''.join(randomizer.sample(string.ascii_lowercase,6))+' '+str(randomizer.randrange(10000))
            # These strings contain only ASCII letters, a space, and decimal digits.
            emit(('' if i==0 else ',\n')+'    {\n      "x": '+repr(x)+',\n      "y": '+repr(y)+',\n      "z": '+repr(z)+',\n      "name": "'+name+'",\n      "opts": {\n        "1": [\n          1,\n          true\n        ]\n      }\n    }')
            ax+=x;ay+=y;az+=z
        emit('\n  ],\n  "info": "some info"\n}')
    return dict(n=n,bytes=Path(path).stat().st_size,sha256=digest.hexdigest(),seed=2913,mean=[ax/n,ay/n,az/n])
if __name__=='__main__':print(json.dumps(generate(sys.argv[1],int(sys.argv[2]) if len(sys.argv)>2 else 524288),indent=2))
