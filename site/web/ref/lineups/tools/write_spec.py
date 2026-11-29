import json
W=json.load(open('scoring_weights.json'))['weights']
syn=open('/tmp/syn_table.md').read()
spec=open('/workspace/ffxi/lineup-work/tools/spec_template.md').read()
for k,v in W.items(): spec=spec.replace('{W[%s]}'%k,str(v))
spec=spec.replace('{SYN}',syn)
open('scoring_spec.md','w').write(spec)
