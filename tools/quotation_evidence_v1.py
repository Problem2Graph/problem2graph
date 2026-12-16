"""Trace report quotations without changing report or source text.

Only smart-quote typography is equivalent. Repeated text retains every source
location. Case differences remain invalid and receive verbatim repair hints.
"""
import re

VERSION='quotation-evidence-v1'
TRANSLATION=str.maketrans({'\u2018':"'",'\u2019':"'",'\u201c':'"','\u201d':'"'})


def typography(text):return text.translate(TRANSLATION)


def quotations(value):
    if isinstance(value,dict):
        for key,item in value.items():
            if key=='quotes' and isinstance(item,list):
                for quote in item:
                    if isinstance(quote,str):yield quote
            else:yield from quotations(item)
    elif isinstance(value,list):
        for item in value:yield from quotations(item)


def quote_spans(value,story):
    normalized=typography(story);spans=[];errors=[]
    for quote in dict.fromkeys(quotations(value)):
        if not quote:
            errors.append('Empty evidence quote');continue
        locations=list(re.finditer('(?='+re.escape(typography(quote))+')',normalized))
        if not locations:
            errors.append('Evidence quote must match unchanged story text, preserving case and words: '+quote[:100]);continue
        for index,match in enumerate(locations,1):
            start=match.start();end=start+len(quote);source=story[start:end]
            spans.append({'quote':quote,'source_quote':source,'start':start,'end':end,
                'match':'exact' if source==quote else 'smart_quote_typography',
                'occurrence_index':index,'occurrence_count':len(locations),'policy':VERSION})
    return spans,errors


def correction_candidates(value,story):
    """Case-insensitive lookup proposes source text, never accepts a quote."""
    normalized=typography(story);candidates=[]
    for quote in dict.fromkeys(quotations(value)):
        if not quote or typography(quote) in normalized:continue
        matches=list(re.finditer(re.escape(typography(quote)),normalized,re.IGNORECASE))
        if not 1<=len(matches)<=3:continue
        candidates.append({'model_quote':quote,'verbatim_source_candidates':[
            {'quote':story[m.start():m.end()],'start':m.start(),'end':m.end()} for m in matches],
            'instruction':'If this passage is your intended evidence, copy its actual source text verbatim; preserve your substantive assessment.'})
    return candidates
