"""Presentation-only criterion descriptions; never rewrite private rubrics."""
from job_radar.platform.models import default_criteria, PROFILE_ROLE_INSTRUCTIONS, SIMPLE_LOCATION_INSTRUCTIONS

_DESCRIPTIONS = {
    'technical_fit':'Compares advertised technologies and responsibilities with your experience.',
    'compensation_fit':'Compares disclosed annual base pay with your minimum salary target.',
    'specialization':'Identifies the main type of work from the advertised responsibilities.',
    'product_category':'Identifies the advertised product or business area.',
    'work_mode':'Identifies whether the position requires remote, hybrid or office work.',
    'language_fit':'Checks stated mandatory languages against your working languages and CV; unlisted mandatory languages are AI mismatches when working languages are set.',
    'education_fit':'Compares required qualifications with your CV and additional education.',
    'employment_fit':'Checks advertised employment type and contract duration against your Search preferences (active when specific types or duration are selected).',
}
_PREVIEWS = {(c.id,c.kind,c.instructions):_DESCRIPTIONS[c.id] for c in default_criteria() if c.id in _DESCRIPTIONS}
_PREVIEWS.update({
    ('engineering_role','requirement',PROFILE_ROLE_INSTRUCTIONS):'Compares the work and responsibilities with the roles you want.',
    ('location','requirement',SIMPLE_LOCATION_INSTRUCTIONS):'Checks work locations and attendance against your selected destinations.',
})


def description(criterion):
    known=_PREVIEWS.get((criterion.id,criterion.kind,criterion.instructions))
    if known:return known
    # Custom/default edits describe their actual instructions, not a stale
    # built-in summary. The complete rule remains in the editor.
    text=' '.join(criterion.instructions.split())
    first=text.partition('. ')[0]
    return first if len(first)<=220 else first[:217].rsplit(' ',1)[0]+'…'
