"""The campaign values of cake.js's page and session records (`utm`, static/src/source.js: the utm_* and gad_source
parameters of the page's address, each cut to 200 characters) as cake.js sends them since 0.6.9: each, as it was cut,
without the secrets in it that cake.js recognizes by the parameter's name (addresses.without_secrets, cake.js's
C.withoutSecrets), as in the page's address that they come from. An earlier cake.js sent them as they were. The cleaning
of stored data masks them so in each record (replay_mask.py), and web_props.py in what it copies of any record, so that
a page that still runs an earlier cake.js gets what one with this version's gets. Masking what is masked changes
nothing.

    masked(record) -> how many of a record's campaign values it masked
    as_sent(value) -> a campaign value, as it was cut, as cake.js sends it since 0.6.9
"""
from agentcake.addresses import without_secrets
from agentcake.replay_rules import replace

FIELD = "utm"  # protocol: the campaign values of a page or session record (static/src/source.js)


def masked(record):
    """Mask each campaign value of a record (see the module docstring); how many that changed."""
    values = record.get(FIELD)
    return sum(replace(values, name, as_sent) for name in list(values)) if isinstance(values, dict) else 0


def as_sent(value):
    """A campaign value, as it was cut, without the secrets in it that cake.js recognizes by the parameter's name."""
    return without_secrets(value)
