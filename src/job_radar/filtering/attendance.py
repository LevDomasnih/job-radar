"""Posting attendance evidence, independent of candidate geography or role fit."""
import re


def work_mode(job):
    description = ' '.join((job.get('description') or '').split())
    patterns = (
        ('onsite', r'(?:fully on-site model|office five days a week|location on-site in)'),
        ('hybrid', r'(?:du arbeitest.{0,25}hybrid|hybrid (?:work(?:ing)? (?:model|arrangement)|role)|'
                   r'(?:office|in-office).{0,70}(?:each|per|a) week|'
                   r'(?:zwei|drei|2|3) tage.{0,25}(?:homeoffice|büro))'),
    )
    for mode, pattern in patterns:
        match = re.search(pattern, description, re.I)
        if match:
            return mode, description[max(0, match.start()-80):match.end()+140].strip()
    return job.get('work_mode'), None
