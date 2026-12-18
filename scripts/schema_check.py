"""Small dependency-free checker for the keywords used by bundled shotlist schema.
Not a general JSON Schema validator. Unsupported validation keywords fail closed.
"""
import math
import re
import json
from pathlib import Path

TYPES = {'object':lambda v:isinstance(v,dict), 'array':lambda v:isinstance(v,list),
         'string':lambda v:isinstance(v,str), 'boolean':lambda v:type(v) is bool,
         'null':lambda v:v is None, 'number':lambda v:type(v) in (int,float) and (type(v) is int or math.isfinite(v)),
         'integer':lambda v:type(v) is int or (type(v) is float and math.isfinite(v) and v.is_integer())}
SUPPORTED={'$schema','title','description','type','enum','required','properties','additionalProperties','items','minItems','minLength','minimum','maximum','exclusiveMinimum','pattern'}

def issues(value, spec, path=()):
    unknown=set(spec)-SUPPORTED
    if unknown: raise ValueError(f'unsupported schema keywords: {unknown}')
    kinds=spec.get('type',[]); kinds=[kinds] if isinstance(kinds,str) else kinds
    if kinds and not any(TYPES[k](value) for k in kinds):
        yield path,'type',f'expected {kinds}'; return
    if 'enum' in spec and not any(type(value) is type(x) and value==x for x in spec['enum']):
        yield path,'enum',f'expected one of {spec["enum"]}'
    if isinstance(value,dict):
        for k in spec.get('required',[]):
            if k not in value: yield path+(k,),'required','required field missing'
        props=spec.get('properties',{})
        for k,v in value.items():
            sub=props.get(k,spec.get('additionalProperties',True))
            if sub is False: yield path+(k,),'additionalProperties','unexpected field'
            elif isinstance(sub,dict): yield from issues(v,sub,path+(k,))
    if isinstance(value,list):
        if len(value)<spec.get('minItems',0): yield path,'minItems','too few items'
        if 'items' in spec:
            for i,v in enumerate(value): yield from issues(v,spec['items'],path+(i,))
    if isinstance(value,str):
        if len(value)<spec.get('minLength',0): yield path,'minLength','empty string'
        if 'pattern' in spec:
            pattern = spec['pattern']
            # The bundled schemas use a terminal anchor for identifiers.
            if pattern.endswith('$') and not pattern.endswith(r'\$'):
                pattern = pattern[:-1] + r'\Z'
            if not re.search(pattern, value):
                yield path, 'pattern', 'invalid format'
    if TYPES['number'](value):
        for k,test in [('minimum',lambda a,b:a<b),('maximum',lambda a,b:a>b),('exclusiveMinimum',lambda a,b:a<=b)]:
            if k in spec and test(value,spec[k]): yield path,k,f'violates {k} {spec[k]}'

def shotlist_issues(data):
    schema=json.loads((Path(__file__).resolve().parent.parent/'schemas/shotlist.schema.json').read_text(encoding='utf-8'))
    return list(issues(data,schema))
