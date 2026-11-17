"""Presentation-only criterion descriptions; never rewrite private rubrics."""
from job_radar.platform.models import (
    default_criteria, LEGACY_ROLE_INSTRUCTIONS, PROFILE_ROLE_INSTRUCTIONS,
    LEGACY_LOCATION_INSTRUCTIONS, PROFILE_LOCATION_INSTRUCTIONS,
    DESTINATION_LOCATION_INSTRUCTIONS, SIMPLE_LOCATION_INSTRUCTIONS,
)

_DESCRIPTIONS = {
    'technical_fit':'Compares advertised technologies and responsibilities with your experience.',
    'product_interest':'Compares the product or problem with your product interests.',
    'compensation_fit':'Compares disclosed annual base pay with your minimum salary target.',
    'specialization':'Identifies the main type of work from the advertised responsibilities.',
    'product_category':'Identifies the advertised product or business area.',
    'work_mode':'Identifies whether the position requires remote, hybrid or office work.',
    'language_fit':'Checks stated mandatory languages against your working languages and CV; uncertainty needs your confirmation.',
    'education_fit':'Compares required qualifications with your CV and additional education.',
}
_PREVIEWS = {(c.id,c.kind,c.instructions):_DESCRIPTIONS[c.id] for c in default_criteria() if c.id in _DESCRIPTIONS}
_PREVIEWS.update({
    ('engineering_role','requirement',LEGACY_ROLE_INSTRUCTIONS):'Looks for Senior, Staff or hands-on Tech Lead engineering work.',
    ('engineering_role','requirement',PROFILE_ROLE_INSTRUCTIONS):'Compares the work and responsibilities with the roles you want.',
    ('location','requirement',LEGACY_LOCATION_INSTRUCTIONS):'Checks employment from your current country and office preferences.',
    ('location','requirement',PROFILE_LOCATION_INSTRUCTIONS):'Compares work locations and attendance with your preferences.',
    ('location','requirement',DESTINATION_LOCATION_INSTRUCTIONS):'Checks destinations, attendance and your saved relocation and visa requirements.',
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
